"""تحلیل‌های آماریِ قطعی (مرحلهٔ ۳.۴): ناهنجاری، پیش‌بینی مصرف و سفارش مجدد، ریسک تأخیر، اولویت تولید، روند فروش و مشتریان.

اصل: «آمار قطعی اول». همهٔ عددها اینجا با کد محاسبه می‌شود (نه مدل زبانی) و متن پیشنهاد از روی همان عددها ساخته می‌شود.
اگر داده کافی نباشد، پیشنهادی ساخته نمی‌شود و دلیلش گزارش می‌شود. همهٔ پیشنهادها فقط «مشورتی» هستند
(عملیات acknowledge)؛ تغییر واقعی داده‌ها فقط با تصمیم کاربر و از مسیر سرویس‌های دیگر ممکن است.
"""
import logging
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.ai.schemas import EvidenceItem, ProposedAction, SuggestionIn
from app.core.config import Settings, settings as default_settings
from app.core.timeutil import day_range_utc, local_date, local_today
from app.models import (
    AiSuggestion, Customer, FinancialEntry, Material, MaterialMove, Order, OrderItem, ProductionRun, ProductMove, User,
)
from app.services import ai as ai_service
from app.services import audit, inventory, production
from app.services import stats

log = logging.getLogger("manwear.analyses")
STATS_MODEL = "stats"
LOOKBACK_WEEKS = 16
FORECAST_WEEKS = 12
SAFETY_WEEKS = 2          # ذخیرهٔ اطمینان در محاسبهٔ مقدار پیشنهادیِ سفارش مجدد
DEDUPE_DAYS = 7
OPEN_STATUSES = ("approved", "materials_check", "waiting_purchase", "materials_allocated", "in_production", "qc", "rework", "ready")
IN_PRODUCTION_STATUSES = ("materials_allocated", "in_production", "qc", "rework", "ready")
ACK = ProposedAction(type="acknowledge", params={})


@dataclass
class Proposal:
    suggestion: SuggestionIn
    dedupe_key: str
    supersede: bool = False  # پیشنهاد باز قبلیِ همین تحلیل منقضی شود (برای تحلیل‌های «وضعیت فعلی»)


@dataclass
class Outcome:
    status: str = "ok"            # ok | insufficient_data
    reason: str | None = None
    proposals: list[Proposal] = field(default_factory=list)


def _insufficient(reason: str) -> Outcome:
    return Outcome(status="insufficient_data", reason=reason)


def _fmt(n: float) -> str:
    return f"{round(n):,}"


def _conf(z: float, threshold: float) -> float:
    return round(min(0.95, 0.6 + 0.05 * max(0.0, abs(z) - threshold)), 2)


def _last_week(today: date) -> date:
    return stats.week_start(today) - timedelta(days=7)


def _need(cfg: Settings, have_weeks: int, span_days: int, what: str) -> str:
    return (f"برای تحلیل {what} حداقل {cfg.ai_min_weeks} هفته داده با دست‌کم {cfg.ai_min_history_days} روز سابقه لازم است؛ "
            f"فعلاً {have_weeks} هفته داده و {span_days} روز سابقه هست.")


def _trim(series: list[tuple[date, float]]) -> list[float]:
    """هفته‌های صفر ابتدای سری (قبل از شروع کار) حذف می‌شود."""
    values = [v for _, v in series]
    i = 0
    while i < len(values) and values[i] == 0:
        i += 1
    return values[i:]


def _range_utc(first: date, last: date):
    return day_range_utc(first, last)


# ---------- فروش ----------

def _delivered_lines(db: Session, start: datetime, end: datetime) -> list[tuple[int, date, float]]:
    rows = db.execute(
        select(Order.id, Order.delivered_at, ProductMove.qty, OrderItem.unit_price)
        .join(ProductMove, and_(ProductMove.ref_type == "order", ProductMove.ref_id == Order.id, ProductMove.type == "delivery"))
        .join(OrderItem, and_(OrderItem.order_id == Order.id, OrderItem.variant_id == ProductMove.variant_id))
        .where(Order.delivered_at >= start, Order.delivered_at < end)
    ).all()
    return [(oid, local_date(at), float(-qty * price)) for oid, at, qty, price in rows]


def _top_orders(lines: list[tuple[int, date, float]], week: date, n: int = 5) -> list[tuple[int, float]]:
    per: dict[int, float] = defaultdict(float)
    for oid, d, amount in lines:
        if stats.week_start(d) == week:
            per[oid] += amount
    return sorted(per.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def sales_anomaly(db: Session, cfg: Settings, now: datetime) -> Outcome:
    today = local_today(now)
    last = _last_week(today)
    start, _ = _range_utc(last - timedelta(weeks=LOOKBACK_WEEKS - 1), last)
    _, end = _range_utc(last, last + timedelta(days=6))
    lines = _delivered_lines(db, start, end)
    earliest = db.scalar(select(func.min(Order.delivered_at)))
    span = (today - local_date(earliest)).days if earliest else 0
    series = stats.weekly_series([(d, a) for _, d, a in lines], last, LOOKBACK_WEEKS)
    values = _trim(series)
    if span < cfg.ai_min_history_days or len(values) < cfg.ai_min_weeks:
        return _insufficient(_need(cfg, len(values), span, "ناهنجاری فروش"))
    latest, history = values[-1], values[:-1]
    z = stats.zscore(latest, history)
    if z is None or abs(z) < cfg.ai_anomaly_z:
        return Outcome()
    top = _top_orders(lines, last) or _top_orders(lines, last - timedelta(days=7))
    if not top:
        return Outcome()
    direction = "بیشتر" if z > 0 else "کمتر"
    avg, sd = stats.mean(history), stats.stdev(history)
    s = SuggestionIn(
        kind="anomaly", title=f"فروش هفتهٔ گذشته به‌طور غیرعادی {direction} از معمول بود", confidence=_conf(z, cfg.ai_anomaly_z), proposed_action=ACK,
        reasons=[
            f"فروش هفتهٔ کامل منتهی به {(last + timedelta(days=6)).isoformat()}: {_fmt(latest)} ریال؛ میانگین {len(history)} هفتهٔ قبل: {_fmt(avg)} ریال.",
            f"انحراف معیار هفتگی {_fmt(sd)} ریال و Z-score برابر {z:.1f} است (آستانهٔ هشدار {cfg.ai_anomaly_z:g}).",
            "پیشنهاد: علت را بررسی کنید (سفارش بزرگ یا تأخیر در تحویل‌ها).",
        ],
        evidence=[EvidenceItem(entity="order", id=oid, metric="delivered_amount", value=round(a)) for oid, a in top],
    )
    return Outcome(proposals=[Proposal(s, f"anomaly:sales:{last.isoformat()}")])


# ---------- مصرف مواد ----------

def _material_weekly(db: Session, today: date) -> tuple[dict[int, list[float]], int]:
    last = _last_week(today)
    start, _ = _range_utc(last - timedelta(weeks=LOOKBACK_WEEKS - 1), last)
    _, end = _range_utc(last, last + timedelta(days=6))
    rows = db.execute(
        select(MaterialMove.material_id, MaterialMove.created_at, MaterialMove.qty)
        .where(MaterialMove.type.in_(("issue", "return")), MaterialMove.created_at >= start, MaterialMove.created_at < end)
    ).all()
    per: dict[int, list[tuple[date, float]]] = defaultdict(list)
    for mid, at, qty in rows:
        per[mid].append((local_date(at), float(-qty)))
    earliest = db.scalar(select(func.min(MaterialMove.created_at)).where(MaterialMove.type == "issue"))
    span = (today - local_date(earliest)).days if earliest else 0
    return {mid: _trim(stats.weekly_series(v, last, LOOKBACK_WEEKS)) for mid, v in per.items()}, span


def _materials(db: Session, ids) -> dict[int, Material]:
    return {m.id: m for m in db.scalars(select(Material).where(Material.id.in_(list(ids)), Material.is_active.is_(True)))} if ids else {}


def material_anomaly(db: Session, cfg: Settings, now: datetime) -> Outcome:
    today = local_today(now)
    series, span = _material_weekly(db, today)
    usable = {m: v for m, v in series.items() if len(v) >= cfg.ai_min_weeks}
    if span < cfg.ai_min_history_days or not usable:
        return _insufficient(_need(cfg, max((len(v) for v in series.values()), default=0), span, "ناهنجاری مصرف مواد"))
    names, last, out = _materials(db, usable), _last_week(today), Outcome()
    for mid, values in sorted(usable.items()):
        if mid not in names:
            continue
        latest, history = values[-1], values[:-1]
        z = stats.zscore(latest, history)
        if z is None or z < cfg.ai_anomaly_z or latest <= 0:
            continue
        m, avg = names[mid], stats.mean(history)
        s = SuggestionIn(
            kind="anomaly", title=f"مصرف «{m.name}» در هفتهٔ گذشته غیرعادی بالا بود", confidence=_conf(z, cfg.ai_anomaly_z), proposed_action=ACK,
            reasons=[f"مصرف هفتهٔ گذشته {latest:g} {m.unit} در برابر میانگین {avg:.1f} {m.unit} در هفته‌های قبل (Z-score = {z:.1f}).",
                     "پیشنهاد: ضایعات، خطای ثبت حواله یا سفارش‌های بزرگ را بررسی کنید."],
            evidence=[EvidenceItem(entity="material", id=mid, metric="weekly_consumption", value=latest),
                      EvidenceItem(entity="material", id=mid, metric="weekly_mean", value=round(avg, 3))],
        )
        out.proposals.append(Proposal(s, f"anomaly:material:{mid}:{last.isoformat()}"))
    return out


def reorder_forecast(db: Session, cfg: Settings, now: datetime) -> Outcome:
    today = local_today(now)
    series, span = _material_weekly(db, today)
    usable = {m: v for m, v in series.items() if len(v) >= cfg.ai_min_weeks}
    if span < cfg.ai_min_history_days or not usable:
        return _insufficient(_need(cfg, max((len(v) for v in series.values()), default=0), span, "پیش‌بینی مصرف مواد"))
    names, out = _materials(db, usable), Outcome()
    for mid, values in sorted(usable.items()):
        if mid not in names:
            continue
        weekly = stats.forecast_next(values[-FORECAST_WEEKS:])
        if weekly <= 0:
            continue
        stock = float(inventory.stock_of(db, mid))
        cover_days = stock / weekly * 7
        if cover_days >= cfg.ai_reorder_lead_days:
            continue
        qty = math.ceil(weekly * (cfg.ai_reorder_lead_days / 7 + SAFETY_WEEKS) - stock)
        if qty <= 0:
            continue
        m = names[mid]
        s = SuggestionIn(
            kind="reorder", title=f"سفارش مجدد «{m.name}» پیشنهاد می‌شود", confidence=0.7, proposed_action=ACK,
            reasons=[
                f"موجودی فعلی {stock:g} {m.unit} است و مصرف هفتگیِ پیش‌بینی‌شده (رگرسیون خطی روی {min(len(values), FORECAST_WEEKS)} هفته) {weekly:.1f} {m.unit}.",
                f"پوشش موجودی حدود {cover_days:.0f} روز است و کمتر از زمان تأمین ({cfg.ai_reorder_lead_days} روز) است.",
                f"مقدار پیشنهادی = مصرف هفتگی × ({cfg.ai_reorder_lead_days / 7:g} هفتهٔ تأمین + {SAFETY_WEEKS} هفته ذخیره) − موجودی = {qty} {m.unit}.",
                "درخواست خرید را خودتان از صفحهٔ خرید (بر اساس سفارش) ثبت کنید.",
            ],
            evidence=[EvidenceItem(entity="material", id=mid, metric="stock", value=stock),
                      EvidenceItem(entity="material", id=mid, metric="forecast_weekly_consumption", value=round(weekly, 3)),
                      EvidenceItem(entity="material", id=mid, metric="cover_days", value=round(cover_days, 1)),
                      EvidenceItem(entity="material", id=mid, metric="suggested_qty", value=qty)],
        )
        out.proposals.append(Proposal(s, f"reorder:material:{mid}"))
    return out


# ---------- ضایعات و هزینه ----------

def waste_anomaly(db: Session, cfg: Settings, now: datetime) -> Outcome:
    runs = db.scalars(select(ProductionRun).where(ProductionRun.status == "completed").order_by(ProductionRun.id.desc()).limit(200)).all()
    rates = [(r, production.ledger(db, r)["waste_rate"]) for r in runs]
    rates = [(r, x) for r, x in rates if x is not None]
    earliest = db.scalar(select(func.min(ProductionRun.created_at)))
    span = (local_today(now) - local_date(earliest)).days if earliest else 0
    if span < cfg.ai_min_history_days or len(rates) < cfg.ai_min_weeks:
        return _insufficient(f"برای تحلیل ناهنجاری ضایعات حداقل {cfg.ai_min_weeks} تولید تکمیل‌شده با دست‌کم {cfg.ai_min_history_days} روز سابقه لازم است؛ فعلاً {len(rates)} تولید و {span} روز سابقه هست.")
    out, cutoff = Outcome(), now - timedelta(days=14)
    for run, rate in rates:
        if run.updated_at < cutoff:
            continue
        others = [x for r, x in rates if r.id != run.id]
        z = stats.zscore(rate, others)
        if z is None or z < cfg.ai_anomaly_z:
            continue
        avg = stats.mean(others)
        s = SuggestionIn(
            kind="anomaly", title=f"نرخ ضایعات تولید شمارهٔ {run.id} غیرعادی بالاست", confidence=_conf(z, cfg.ai_anomaly_z), proposed_action=ACK,
            reasons=[f"نرخ ضایعات این تولید {rate * 100:.1f}٪ است و میانگین سایر تولیدها {avg * 100:.1f}٪ (Z-score = {z:.1f}).",
                     "پیشنهاد: علت عیب‌ها (جنس، مرحلهٔ دوخت، دستگاه) را بررسی کنید."],
            evidence=[EvidenceItem(entity="production_run", id=run.id, metric="waste_rate", value=rate),
                      EvidenceItem(entity="order", id=run.order_id, metric="order_of_run", value=run.order_id)],
        )
        out.proposals.append(Proposal(s, f"anomaly:waste:{run.id}"))
    return out


def expense_anomaly(db: Session, cfg: Settings, now: datetime) -> Outcome:
    today = local_today(now)
    last = _last_week(today)
    first = last - timedelta(weeks=LOOKBACK_WEEKS - 1)
    rows = db.execute(
        select(FinancialEntry.id, FinancialEntry.entry_date, FinancialEntry.amount)
        .where(FinancialEntry.type == "expense", FinancialEntry.status == "approved", FinancialEntry.entry_date >= first, FinancialEntry.entry_date <= last + timedelta(days=6))
    ).all()
    earliest = db.scalar(select(func.min(FinancialEntry.entry_date)).where(FinancialEntry.type == "expense", FinancialEntry.status == "approved"))
    span = (today - earliest).days if earliest else 0
    values = _trim(stats.weekly_series([(d, float(a)) for _, d, a in rows], last, LOOKBACK_WEEKS))
    if span < cfg.ai_min_history_days or len(values) < cfg.ai_min_weeks:
        return _insufficient(_need(cfg, len(values), span, "ناهنجاری هزینه"))
    latest, history = values[-1], values[:-1]
    z = stats.zscore(latest, history)
    if z is None or z < cfg.ai_anomaly_z:
        return Outcome()
    top = sorted(((i, a) for i, d, a in rows if stats.week_start(d) == last), key=lambda x: (-x[1], x[0]))[:3]
    if not top:
        return Outcome()
    avg = stats.mean(history)
    s = SuggestionIn(
        kind="anomaly", title="هزینه‌های هفتهٔ گذشته غیرعادی بالا بود", confidence=_conf(z, cfg.ai_anomaly_z), proposed_action=ACK,
        reasons=[f"جمع هزینه‌های تأییدشدهٔ هفتهٔ گذشته {_fmt(latest)} ریال در برابر میانگین {_fmt(avg)} ریال (Z-score = {z:.1f}).",
                 "پیشنهاد: بزرگ‌ترین اسناد هزینهٔ آن هفته را بازبینی کنید."],
        evidence=[EvidenceItem(entity="financial_entry", id=i, metric="amount", value=int(a)) for i, a in top],
    )
    return Outcome(proposals=[Proposal(s, f"anomaly:expense:{last.isoformat()}")])


# ---------- سفارش‌ها: تأخیر و اولویت ----------

def _cycles(db: Session) -> list[float]:
    """طول چرخهٔ سفارش‌های تحویل‌شده (روز) از تأیید قیمت تا تحویل."""
    rows = db.execute(select(Order.price_approved_at, Order.delivered_at).where(Order.delivered_at.is_not(None), Order.price_approved_at.is_not(None))).all()
    return sorted(c for a, d in rows if (c := (d - a).total_seconds() / 86400) >= 0)


def _history_ok(db: Session, cfg: Settings, now: datetime, cycles: list[float]) -> str | None:
    earliest = db.scalar(select(func.min(Order.delivered_at)))
    span = (local_today(now) - local_date(earliest)).days if earliest else 0
    if len(cycles) < cfg.ai_min_orders or span < cfg.ai_min_history_days:
        return (f"برای این تحلیل حداقل {cfg.ai_min_orders} سفارش تحویل‌شده با دست‌کم {cfg.ai_min_history_days} روز سابقه لازم است؛ "
                f"فعلاً {len(cycles)} سفارش و {span} روز سابقه هست.")
    return None


def _open_orders(db: Session, statuses) -> list[Order]:
    return list(db.scalars(select(Order).where(Order.status.in_(statuses), Order.due_date.is_not(None), Order.price_approved_at.is_not(None)).order_by(Order.id)))


def _due_end(o: Order) -> datetime:
    return datetime.combine(o.due_date + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc) - timedelta(hours=3, minutes=30)


def delay_risk(db: Session, cfg: Settings, now: datetime) -> Outcome:
    cycles = _cycles(db)
    if (why := _history_ok(db, cfg, now, cycles)):
        return _insufficient(why)
    out, med = Outcome(), stats.median(cycles)
    for o in _open_orders(db, OPEN_STATUSES):
        elapsed = (now - o.price_approved_at).total_seconds() / 86400
        allowed = (_due_end(o) - o.price_approved_at).total_seconds() / 86400
        if allowed <= elapsed:
            continue  # موعد گذشته؛ «تأخیر» رخ داده و موضوع هشدار دیگری است
        longer = [c for c in cycles if c > elapsed]
        if len(longer) < 5:
            continue
        p = sum(1 for c in longer if c > allowed) / len(longer)
        if p < cfg.ai_delay_prob_threshold:
            continue
        s = SuggestionIn(
            kind="delay_risk", title=f"احتمال تأخیر سفارش {o.id} بالاست ({p * 100:.0f}٪)", confidence=round(min(0.9, 0.5 + p / 2), 2), proposed_action=ACK,
            reasons=[
                f"از {len(longer)} سفارش تحویل‌شده‌ای که مثل این سفارش بیش از {elapsed:.0f} روز طول کشیده، {p * 100:.0f}٪ بیش از {allowed:.0f} روزِ مجاز (تا موعد) طول کشیده‌اند.",
                f"چرخهٔ میانهٔ سفارش‌های قبلی {med:.1f} روز است و این سفارش تا موعد {max(0.0, allowed - elapsed):.0f} روز فرصت دارد.",
                "پیشنهاد: وضعیت مواد و صف تولید این سفارش را بررسی و در صورت نیاز با مشتری هماهنگ کنید.",
            ],
            evidence=[EvidenceItem(entity="order", id=o.id, metric="delay_probability", value=round(p, 3)),
                      EvidenceItem(entity="order", id=o.id, metric="days_to_due", value=round(allowed - elapsed, 1)),
                      EvidenceItem(entity="order", id=o.id, metric="history_orders", value=len(longer))],
        )
        out.proposals.append(Proposal(s, f"delay:{o.id}"))
    return out


def production_priority(db: Session, cfg: Settings, now: datetime) -> Outcome:
    cycles = _cycles(db)
    if (why := _history_ok(db, cfg, now, cycles)):
        return _insufficient(why)
    med, rows = stats.median(cycles), []
    for o in _open_orders(db, IN_PRODUCTION_STATUSES):
        elapsed = (now - o.price_approved_at).total_seconds() / 86400
        to_due = (_due_end(o) - now).total_seconds() / 86400
        remaining = max(med - elapsed, 0.0)
        rows.append((to_due - remaining, o, to_due, remaining))
    if len(rows) < 2:
        return Outcome()
    rows.sort(key=lambda r: (r[0], r[1].id))
    top = rows[:5]
    key = "priority:" + ",".join(str(r[1].id) for r in top)
    s = SuggestionIn(
        kind="priority", title="ترتیب پیشنهادی اولویت تولید بر اساس موعد و زمان باقی‌ماندهٔ برآوردی", confidence=0.6, proposed_action=ACK,
        reasons=[f"سفارش {o.id}: {to_due:.0f} روز تا موعد، حدود {rem:.0f} روز کار باقی‌مانده (بر اساس چرخهٔ میانهٔ {med:.1f} روز)، ذخیرهٔ زمانی {slack:.0f} روز." for slack, o, to_due, rem in top]
        + ["ظرفیت کارگاه در داده‌ها ثبت نمی‌شود و در این محاسبه لحاظ نشده است. این پیشنهاد فقط مشورتی است و اولویت واقعی را خودتان تعیین می‌کنید."],
        evidence=[EvidenceItem(entity="order", id=o.id, metric="slack_days", value=round(slack, 1)) for slack, o, _, _ in top],
    )
    return Outcome(proposals=[Proposal(s, key, supersede=True)])


# ---------- روند فروش و مشتریان ----------

def sales_customers(db: Session, cfg: Settings, now: datetime) -> Outcome:
    today = local_today(now)
    last = _last_week(today)
    start, _ = _range_utc(today - timedelta(days=365), today)
    _, end = _range_utc(last, last + timedelta(days=6))
    rows = db.execute(
        select(Order.id, Order.customer_id, Order.delivered_at).where(Order.delivered_at.is_not(None), Order.delivered_at >= start)
    ).all()
    lines = _delivered_lines(db, start, end)
    cycles = _cycles(db)
    if (why := _history_ok(db, cfg, now, cycles)):
        return _insufficient(why)

    weekly = _trim(stats.weekly_series([(d, a) for _, d, a in lines], last, LOOKBACK_WEEKS))[-FORECAST_WEEKS:]
    reasons, evidence = [], []
    if len(weekly) >= cfg.ai_min_weeks and stats.mean(weekly) > 0:
        slope, _ = stats.linear_fit(weekly)
        pct = slope / stats.mean(weekly) * 100
        word = "صعودی" if pct > 5 else "نزولی" if pct < -5 else "تقریباً ثابت"
        reasons.append(f"روند فروش هفتگی در {len(weekly)} هفتهٔ اخیر {word} است (شیب {pct:+.1f}٪ از میانگین در هفته؛ میانگین هفتگی {_fmt(stats.mean(weekly))} ریال).")

    per: dict[int, list[datetime]] = defaultdict(list)
    for _, cid, at in rows:
        per[cid].append(at)
    names = {c.id: c.name for c in db.scalars(select(Customer).where(Customer.id.in_(list(per))))} if per else {}
    active = [c for c, v in per.items() if sum(1 for at in v if (now - at).days <= 180) >= 2]
    new = [c for c, v in per.items() if len(v) == 1 and (now - v[0]).days <= 60]
    at_risk = []
    for cid, v in per.items():
        v = sorted(v)
        if len(v) < 2:
            continue
        gaps = [(b - a).days for a, b in zip(v, v[1:])]
        since = (now - v[-1]).days
        if since > max(90, 2 * stats.median(gaps)):
            at_risk.append((since, cid))
    at_risk.sort(key=lambda x: (-x[0], x[1]))
    reasons.append(f"مشتریان فعال و تکراری (دست‌کم ۲ سفارش در ۶ ماه اخیر): {len(active)}؛ مشتریان جدید (۶۰ روز اخیر): {len(new)}؛ در خطر ریزش: {len(at_risk)}.")
    for since, cid in at_risk[:5]:
        reasons.append(f"«{names.get(cid, cid)}» {since} روز است سفارشی نداده (بیش از دو برابر فاصلهٔ معمول خریدش).")
        evidence.append(EvidenceItem(entity="customer", id=cid, metric="days_since_last_order", value=since))
    if not evidence:
        top = sorted(((len(v), cid) for cid, v in per.items()), reverse=True)[:3]
        evidence = [EvidenceItem(entity="customer", id=cid, metric="orders_last_12_months", value=n) for n, cid in top]
    if not evidence or len(reasons) < 1:
        return Outcome()
    s = SuggestionIn(kind="summary", title="روند فروش و گروه‌بندی مشتریان", reasons=reasons[:10], evidence=evidence[:50], confidence=0.6, proposed_action=ACK)
    return Outcome(proposals=[Proposal(s, "sales_customers", supersede=True)])


ANALYSES: list[tuple[str, str, Callable[[Session, Settings, datetime], Outcome]]] = [
    ("sales_anomaly", "ناهنجاری فروش", sales_anomaly),
    ("material_anomaly", "ناهنجاری مصرف مواد", material_anomaly),
    ("waste_anomaly", "ناهنجاری ضایعات", waste_anomaly),
    ("expense_anomaly", "ناهنجاری هزینه", expense_anomaly),
    ("reorder_forecast", "پیش‌بینی مصرف و سفارش مجدد", reorder_forecast),
    ("delay_risk", "ریسک تأخیر سفارش", delay_risk),
    ("production_priority", "اولویت تولید", production_priority),
    ("sales_customers", "روند فروش و مشتریان", sales_customers),
]


def _is_duplicate(db: Session, key: str, now: datetime) -> bool:
    since = now - timedelta(days=DEDUPE_DAYS)
    return db.scalar(
        select(func.count()).select_from(AiSuggestion).where(
            AiSuggestion.payload["dedupe_key"].as_string() == key,
            (AiSuggestion.status == "proposed") | (AiSuggestion.created_at >= since),
        )
    ) > 0


def _supersede(db: Session, name: str) -> None:
    for row in db.scalars(select(AiSuggestion).where(AiSuggestion.status == "proposed", AiSuggestion.payload["analysis"].as_string() == name).with_for_update()):
        row.status = "expired"
        audit.record(db, user_id=None, action="ai.suggestion.expire", entity="ai_suggestion", entity_id=row.id,
                     before={"status": "proposed"}, after={"status": "expired", "reason": "superseded"})


def run_all(db: Session, created_by: int | None, cfg: Settings = default_settings, now: datetime | None = None) -> dict:
    """همهٔ تحلیل‌ها را اجرا و پیشنهادهای تازه را ذخیره می‌کند. خطای یک تحلیل جلوی بقیه را نمی‌گیرد."""
    now = now or datetime.now(timezone.utc)
    report, total = [], 0
    for name, label, fn in ANALYSES:
        item = {"name": name, "label": label, "status": "ok", "created": 0, "reason": None}
        try:
            outcome = fn(db, cfg, now)
            item["status"], item["reason"] = outcome.status, outcome.reason
            for p in outcome.proposals:
                if p.supersede:
                    if db.scalar(select(func.count()).select_from(AiSuggestion).where(
                        AiSuggestion.status == "proposed", AiSuggestion.payload["dedupe_key"].as_string() == p.dedupe_key)):
                        continue  # همان وضعیتِ قبلی هنوز باز است
                    _supersede(db, name)
                elif _is_duplicate(db, p.dedupe_key, now):
                    continue
                ai_service.store_suggestion(db, created_by, p.suggestion, STATS_MODEL, extra={"analysis": name, "dedupe_key": p.dedupe_key})
                item["created"] += 1
            db.commit()
        except Exception as exc:  # noqa: BLE001 - یک تحلیل خراب نباید بقیه را از کار بیندازد
            db.rollback()
            log.warning("تحلیل %s انجام نشد: %s", name, type(exc).__name__)
            item["status"], item["reason"] = "error", "این تحلیل با خطا مواجه شد."
        total += item["created"]
        report.append(item)
    return {"created": total, "analyses": report}
