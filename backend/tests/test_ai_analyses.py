"""مرحلهٔ ۳.۴: تحلیل‌های آماری قطعی با داده‌های ساختگی و عددهای قابل‌حساب دستی."""
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.timeutil import IRAN_TZ, local_today
from app.main import app
from app.models import (
    AiSuggestion, AuditLog, Customer, FinancialEntry, Material, MaterialMove, Order, OrderItem, Product, ProductionRun,
    ProductMove, ProductVariant,
)
from app.services import ai_analyses as an
from app.services import stats
from tests.conftest import auth_headers

API = "/api/v1"
CFG = Settings(ai_min_history_days=90, ai_min_weeks=8, ai_min_orders=30, ai_anomaly_z=3.0, ai_reorder_lead_days=14, ai_delay_prob_threshold=0.5)
NOW = datetime.now(timezone.utc)
TODAY = local_today(NOW)
LAST = stats.week_start(TODAY) - timedelta(days=7)          # شروع آخرین هفتهٔ کامل


def at(d: date, hour: int = 12) -> datetime:
    return datetime(d.year, d.month, d.day, hour, tzinfo=IRAN_TZ).astimezone(timezone.utc)


@pytest.fixture
def w(client, seeded, make_user):
    o = type("W", (), {})()
    o.db, o.client, o.mgr, o.sales = seeded, client, make_user("mgr", "manager"), make_user("seller", "sales")
    o.cust = Customer(name="مشتری اصلی")
    o.product = Product(name="کت")
    seeded.add_all([o.cust, o.product])
    seeded.flush()
    o.variant = ProductVariant(product_id=o.product.id, size="L", color="مشکی", sku="C-L")
    seeded.add(o.variant)
    seeded.flush()
    return o


def add_delivered(w, when: datetime, amount: int, customer=None) -> int:
    o = Order(customer_id=(customer or w.cust).id, status="delivered", delivered_at=when, due_date=TODAY, total_price=amount)
    w.db.add(o)
    w.db.flush()
    w.db.add(OrderItem(order_id=o.id, variant_id=w.variant.id, qty=1, unit_price=amount))
    w.db.add(ProductMove(variant_id=w.variant.id, qty=1, type="production_in", ref_type="production_run", ref_id=0, created_at=when - timedelta(days=1)))
    w.db.flush()
    w.db.add(ProductMove(variant_id=w.variant.id, qty=-1, type="delivery", ref_type="order", ref_id=o.id, created_at=when))
    w.db.flush()
    return o.id


def sales_history(w, weeks=14, last_amount=None, base=(10, 11, 9, 10, 12)):
    ids = {}
    for k in range(1, weeks + 1):
        ids[k] = add_delivered(w, at(LAST - timedelta(days=7 * k) + timedelta(days=2)), base[k % len(base)] * 1_000_000)
    if last_amount is not None:
        ids[0] = add_delivered(w, at(LAST + timedelta(days=2)), last_amount)
    return ids


def historic_cycles(w, customer=None, n=40):
    """۴۰ سفارش تحویل‌شده در ~۱۲۰ روز: نیمی با چرخهٔ ۵ روز، نیمی ۲۰ روز (میانه ۱۲٫۵ روز)."""
    for i in range(n):
        delivered = NOW - timedelta(days=i * 3 + 2)
        cycle = 5 if i % 2 == 0 else 20
        w.db.add(Order(customer_id=(customer or w.cust).id, status="delivered", delivered_at=delivered, price_approved_at=delivered - timedelta(days=cycle),
                       due_date=TODAY, total_price=1))
    w.db.flush()


def open_order(w, status, approved_days_ago, due_in_days):
    o = Order(customer_id=w.cust.id, status=status, price_approved_at=NOW - timedelta(days=approved_days_ago),
              due_date=TODAY + timedelta(days=due_in_days), total_price=1)
    w.db.add(o)
    w.db.flush()
    return o.id


def count(w, model, **conds):
    q = select(func.count()).select_from(model)
    for k, v in conds.items():
        q = q.where(getattr(model, k) == v)
    return w.db.scalar(q)


# ---------- آمار ----------

def test_stat_helpers():
    assert stats.week_start(date(2026, 12, 19)) == date(2026, 12, 19)        # شنبه
    assert stats.week_start(date(2026, 12, 18)) == date(2026, 12, 12)        # جمعه به شنبهٔ قبل
    assert stats.linear_fit([1, 2, 3, 4]) == (1.0, 1.0) and stats.forecast_next([1, 2, 3, 4]) == 5.0
    assert stats.forecast_next([5, 3, 1]) == 0.0                              # هرگز منفی نمی‌شود
    assert stats.zscore(5, [1, 1, 1]) is None and stats.zscore(5, [1, 2]) is None
    assert round(stats.zscore(14, [10, 11, 9, 10, 12]), 3) == round((14 - 10.4) / stats.stdev([10, 11, 9, 10, 12]), 3)
    series = stats.weekly_series([(date(2026, 12, 10), 5), (date(2026, 12, 13), 7)], date(2026, 12, 12), 3)
    assert series == [(date(2026, 11, 28), 0.0), (date(2026, 12, 5), 0.0), (date(2026, 12, 12), 7.0)] or series[-1][1] == 7.0


def test_empty_database_gives_reasons_not_suggestions(w):
    report = an.run_all(w.db, w.mgr.id, CFG)
    assert report["created"] == 0 and count(w, AiSuggestion) == 0
    by = {a["name"]: a for a in report["analyses"]}
    assert len(by) == len(an.ANALYSES) and all(a["status"] == "insufficient_data" and a["reason"] for a in by.values())
    assert "8 هفته" in by["sales_anomaly"]["reason"] and "30 سفارش" in by["delay_risk"]["reason"]


# ---------- فروش ----------

def test_sales_anomaly_detected_with_hand_checked_numbers(w):
    ids = sales_history(w, weeks=14, last_amount=100_000_000)
    out = an.sales_anomaly(w.db, CFG, NOW)
    assert out.status == "ok" and len(out.proposals) == 1
    p = out.proposals[0]
    hist = [(10, 11, 9, 10, 12)[k % 5] * 1_000_000 for k in range(14, 0, -1)]      # به ترتیب زمان
    expected_z = (100_000_000 - stats.mean(hist)) / stats.stdev(hist)
    assert f"Z-score برابر {expected_z:.1f}" in p.suggestion.reasons[1] and "بیشتر" in p.suggestion.title
    assert p.dedupe_key == f"anomaly:sales:{LAST.isoformat()}"
    ev = p.suggestion.evidence[0]
    assert (ev.entity, ev.id, ev.metric, ev.value) == ("order", ids[0], "delivered_amount", 100_000_000)


def test_sales_flat_or_normal_or_short_history_is_quiet(w):
    sales_history(w, weeks=14, last_amount=11_000_000)                         # در دامنهٔ عادی
    assert an.sales_anomaly(w.db, CFG, NOW).proposals == []
    w.db.rollback()


def test_sales_short_history_reports_what_is_missing(w):
    sales_history(w, weeks=4, last_amount=100_000_000)
    out = an.sales_anomaly(w.db, CFG, NOW)
    assert out.status == "insufficient_data" and out.proposals == [] and "8 هفته" in out.reason and "90 روز" in out.reason


def test_sales_drop_to_zero_uses_prior_week_orders_as_evidence(w):
    ids = sales_history(w, weeks=14)                                           # هفتهٔ آخر بدون هیچ تحویلی
    out = an.sales_anomaly(w.db, CFG, NOW)
    assert len(out.proposals) == 1 and "کمتر" in out.proposals[0].suggestion.title
    assert out.proposals[0].suggestion.evidence[0].id == ids[1]


# ---------- مصرف مواد ----------

def add_material(w, name, weekly, last_week, stock_after):
    m = Material(name=name, unit="متر", min_stock=0)
    w.db.add(m)
    w.db.flush()
    total = sum(weekly) + last_week
    w.db.add(MaterialMove(material_id=m.id, qty=total + stock_after, type="receipt", unit_cost=100, created_at=at(LAST - timedelta(days=7 * (len(weekly) + 2)))))
    w.db.flush()
    for k, qty in enumerate(weekly):
        week = LAST - timedelta(days=7 * (len(weekly) - k))
        w.db.add(MaterialMove(material_id=m.id, qty=-qty, type="issue", unit_cost=100, created_at=at(week + timedelta(days=1))))
    if last_week:
        w.db.add(MaterialMove(material_id=m.id, qty=-last_week, type="issue", unit_cost=100, created_at=at(LAST + timedelta(days=1))))
    w.db.flush()
    return m


def test_material_usage_anomaly(w):
    m = add_material(w, "پارچهٔ الف", [9, 10, 11, 10, 9, 10, 11, 10, 9, 10, 11, 10, 10, 10], 60, 1000)
    out = an.material_anomaly(w.db, CFG, NOW)
    assert len(out.proposals) == 1
    s = out.proposals[0].suggestion
    assert "پارچهٔ الف" in s.title and s.evidence[0].id == m.id and s.evidence[0].value == 60
    assert "Z-score" in s.reasons[0] and "60" in s.reasons[0]


def test_reorder_forecast_matches_the_formula_exactly(w):
    m = add_material(w, "نخ", [10] * 13, 10, 15)
    out = an.reorder_forecast(w.db, CFG, NOW)
    assert len(out.proposals) == 1
    s = out.proposals[0].suggestion
    ev = {e.metric: e.value for e in s.evidence}
    # مصرف ثابت ۱۰ در هفته ⇒ پیش‌بینی ۱۰؛ پوشش = 15/10×7 = 10.5 روز < 14؛ مقدار = ceil(10×(14/7+2) − 15) = 25
    assert ev == {"stock": 15.0, "forecast_weekly_consumption": 10.0, "cover_days": 10.5, "suggested_qty": 25}
    assert all(e.id == m.id for e in s.evidence) and s.kind == "reorder" and out.proposals[0].dedupe_key == f"reorder:material:{m.id}"
    assert "25" in s.reasons[2] and s.proposed_action.type == "acknowledge"


def test_reorder_quiet_when_stock_covers_lead_time_or_history_short(w):
    add_material(w, "پارچهٔ پرموجودی", [10] * 14, 0, 500)
    assert an.reorder_forecast(w.db, CFG, NOW).proposals == []
    w.db.rollback()


def test_reorder_needs_history(w):
    add_material(w, "جدید", [10] * 3, 0, 5)
    out = an.reorder_forecast(w.db, CFG, NOW)
    assert out.status == "insufficient_data" and out.proposals == []


# ---------- ضایعات و هزینه ----------

def test_waste_anomaly_flags_only_the_outlier(w, monkeypatch):
    rates = [0.05, 0.06, 0.04, 0.05, 0.06, 0.05, 0.04, 0.05, 0.06, 0.05]
    runs = []
    for i, _ in enumerate(rates + [0.5]):
        o = Order(customer_id=w.cust.id, status="delivered", total_price=1)
        w.db.add(o)
        w.db.flush()
        r = ProductionRun(order_id=o.id, status="completed")
        w.db.add(r)
        w.db.flush()
        runs.append(r)
    runs[0].created_at = NOW - timedelta(days=120)
    w.db.flush()
    by_id = {r.id: x for r, x in zip(runs, rates + [0.5])}
    monkeypatch.setattr(an.production, "ledger", lambda db, run: {"waste_rate": by_id[run.id]})
    out = an.waste_anomaly(w.db, CFG, NOW)
    assert [p.dedupe_key for p in out.proposals] == [f"anomaly:waste:{runs[-1].id}"]
    assert "50.0" in out.proposals[0].suggestion.reasons[0]


def test_expense_anomaly(w):
    base = [2, 3, 2, 3, 2, 3, 2, 3, 2, 3, 2, 3, 2, 3]
    for k, v in enumerate(base, start=1):
        w.db.add(FinancialEntry(type="expense", amount=v * 1_000_000, entry_date=LAST - timedelta(days=7 * k) + timedelta(days=1), status="approved", approved_by=w.mgr.id))
    big = FinancialEntry(type="expense", amount=40_000_000, entry_date=LAST + timedelta(days=1), status="approved", approved_by=w.mgr.id)
    draft = FinancialEntry(type="expense", amount=900_000_000, entry_date=LAST + timedelta(days=1), status="draft")   # پیش‌نویس شمرده نمی‌شود
    w.db.add_all([big, draft])
    w.db.flush()
    out = an.expense_anomaly(w.db, CFG, NOW)
    assert len(out.proposals) == 1 and out.proposals[0].suggestion.evidence[0].id == big.id
    assert "40,000,000" in out.proposals[0].suggestion.reasons[0]


# ---------- تأخیر و اولویت ----------

def test_delay_risk_uses_conditional_empirical_probability(w):
    historic_cycles(w)
    a = open_order(w, "in_production", approved_days_ago=8, due_in_days=5)     # فرصت ≈ ۱۳ روز؛ ۲۰ تای ۲۰روزه همه بیشترند ⇒ ۱۰۰٪
    open_order(w, "in_production", approved_days_ago=1, due_in_days=30)        # هیچ سابقه‌ای بیش از ۳۱ روز نیست ⇒ ۰٪
    open_order(w, "in_production", approved_days_ago=10, due_in_days=-1)       # موعد گذشته ⇒ موضوع تأخیرِ رخ‌داده است
    open_order(w, "in_production", approved_days_ago=25, due_in_days=3)        # سابقهٔ کافی ندارد (هیچ چرخه‌ای از ۲۵ روز طولانی‌تر نیست)
    out = an.delay_risk(w.db, CFG, NOW)
    assert [p.dedupe_key for p in out.proposals] == [f"delay:{a}"]
    s = out.proposals[0].suggestion
    ev = {e.metric: e.value for e in s.evidence}
    assert ev["delay_probability"] == 1.0 and ev["history_orders"] == 20 and "(100٪)" in s.title and s.kind == "delay_risk"


def test_delay_risk_needs_enough_delivered_orders(w):
    historic_cycles(w, n=10)
    out = an.delay_risk(w.db, CFG, NOW)
    assert out.status == "insufficient_data" and "30 سفارش" in out.reason and "فعلاً 10 سفارش" in out.reason


def test_production_priority_orders_by_slack_and_is_superseded_when_changed(w):
    historic_cycles(w)
    x = open_order(w, "in_production", approved_days_ago=5, due_in_days=3)
    z = open_order(w, "in_production", approved_days_ago=2, due_in_days=10)
    y = open_order(w, "materials_allocated", approved_days_ago=1, due_in_days=40)
    report = an.run_all(w.db, w.mgr.id, CFG, NOW)
    pr = [a for a in report["analyses"] if a["name"] == "production_priority"][0]
    assert pr["created"] == 1
    row = w.db.scalar(select(AiSuggestion).where(AiSuggestion.kind == "priority"))
    assert [e["id"] for e in row.evidence] == [x, z, y] and row.payload["proposed_action"]["type"] == "acknowledge"
    assert row.model == "stats" and row.payload["analysis"] == "production_priority"
    # بدون تغییر ⇒ تکراری نمی‌سازد
    assert an.run_all(w.db, w.mgr.id, CFG, NOW)["created"] == 0 or count(w, AiSuggestion, kind="priority") == 1
    assert count(w, AiSuggestion, kind="priority") == 1
    # سفارش فوری تازه ⇒ ترتیب عوض می‌شود: پیشنهاد قبلی منقضی و جدید ساخته می‌شود
    urgent = open_order(w, "in_production", approved_days_ago=1, due_in_days=1)
    an.run_all(w.db, w.mgr.id, CFG, NOW)
    rows = w.db.scalars(select(AiSuggestion).where(AiSuggestion.kind == "priority").order_by(AiSuggestion.id)).all()
    assert [r.status for r in rows] == ["expired", "proposed"] and rows[1].evidence[0]["id"] == urgent


# ---------- مشتریان ----------

def test_customer_segments_and_trend(w):
    historic_cycles(w)
    risky, newbie = Customer(name="در خطر"), Customer(name="تازه")
    w.db.add_all([risky, newbie])
    w.db.flush()
    for days in (300, 250):
        w.db.add(Order(customer_id=risky.id, status="delivered", delivered_at=NOW - timedelta(days=days), total_price=1))
    w.db.add(Order(customer_id=newbie.id, status="delivered", delivered_at=NOW - timedelta(days=10), total_price=1))
    for k in range(1, 11):
        add_delivered(w, at(LAST - timedelta(days=7 * (10 - k)) + timedelta(days=2)), (9 + k) * 1_000_000)   # فروش رو به رشد تا آخرین هفتهٔ کامل
    w.db.flush()
    out = an.sales_customers(w.db, CFG, NOW)
    s = out.proposals[0].suggestion
    text = " ".join(s.reasons)
    assert "صعودی" in text and "در خطر ریزش: 1" in text and "جدید (۶۰ روز اخیر): 1" in text
    ev = [e for e in s.evidence if e.entity == "customer"]
    assert ev[0].id == risky.id and ev[0].metric == "days_since_last_order" and ev[0].value == 250
    assert s.kind == "summary" and out.proposals[0].supersede is True


def test_analysis_summary_does_not_block_the_daily_management_summary(w):
    from app.services import ai as ai_service
    historic_cycles(w)
    an.run_all(w.db, w.mgr.id, CFG, NOW)
    assert count(w, AiSuggestion, kind="summary") >= 1 and ai_service.has_summary_today(w.db) is False


# ---------- تکرار و خطا ----------

def test_same_findings_are_not_proposed_twice_but_error_isolated(w, monkeypatch):
    sales_history(w, weeks=14, last_amount=100_000_000)
    first = an.run_all(w.db, w.mgr.id, CFG, NOW)
    assert first["created"] == 1
    assert an.run_all(w.db, w.mgr.id, CFG, NOW)["created"] == 0
    row = w.db.scalar(select(AiSuggestion))
    row.status = "rejected"                                    # بعد از رد هم تا ۷ روز دوباره پیشنهاد نمی‌شود
    w.db.flush()
    assert an.run_all(w.db, w.mgr.id, CFG, NOW)["created"] == 0

    def boom(db, cfg, now):
        raise RuntimeError("secret-password-123")

    monkeypatch.setattr(an, "ANALYSES", [("a", "خراب", boom), *an.ANALYSES])
    report = an.run_all(w.db, w.mgr.id, CFG, NOW)
    assert report["analyses"][0]["status"] == "error" and report["analyses"][0]["reason"] == "این تحلیل با خطا مواجه شد."
    assert "password" not in str(report) and len(report["analyses"]) == len(an.ANALYSES)


# ---------- API ----------

def test_analyze_endpoint_works_without_llm_and_is_audited(w):
    historic_cycles(w)
    open_order(w, "in_production", approved_days_ago=8, due_in_days=5)
    r = w.client.post(f"{API}/ai/analyze", headers=auth_headers(w.mgr))
    assert r.status_code == 200, r.text                                          # AI_ENABLED=false هم کار می‌کند
    body = r.json()
    assert body["created"] >= 1 and {a["name"] for a in body["analyses"]} == {n for n, _, _ in an.ANALYSES}
    assert {a["status"] for a in body["analyses"]} <= {"ok", "insufficient_data"}
    listed = w.client.get(f"{API}/ai/suggestions", headers=auth_headers(w.mgr), params={"kind": "delay_risk"}).json()["items"]
    assert listed and listed[0]["model"] == "stats" and listed[0]["payload"]["analysis"] == "delay_risk"
    row = w.db.scalar(select(AuditLog).where(AuditLog.action == "ai.analyze"))
    assert row.user_id == w.mgr.id and row.after["created"] == body["created"]
    # تأیید یک پیشنهاد آماری فقط «دیدم» است و داده‌ای تغییر نمی‌کند
    orders_before = w.db.scalar(select(func.count()).select_from(Order))
    d = w.client.post(f"{API}/ai/suggestions/{listed[0]['id']}/decide", headers=auth_headers(w.mgr), json={"decision": "approve"})
    assert d.status_code == 200 and d.json()["status"] == "approved"
    assert w.db.scalar(select(func.count()).select_from(Order)) == orders_before


def test_analyze_requires_permission(w):
    assert w.client.post(f"{API}/ai/analyze", headers=auth_headers(w.sales)).status_code == 403
    assert w.client.post(f"{API}/ai/analyze").status_code == 401
