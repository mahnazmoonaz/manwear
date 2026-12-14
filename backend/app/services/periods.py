"""دوره‌های حسابداری: ایجاد، پیش‌نمایش اثر و بستن (finance.close_period).

قواعد: دوره‌ها هم‌پوشانی ندارند؛ بستن فقط برای دورهٔ open و فقط وقتی سند پیش‌نویسی در بازه نیست؛
دورهٔ بسته‌شده بازگشایی نمی‌شود (اصلاح فقط با سند معکوس در دورهٔ باز). بعد از بستن، finance.assert_period_open
ثبت/تغییر هر سندی با تاریخ داخل دوره را رد می‌کند.
"""
from datetime import date

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core import jalali
from app.core.errors import AppError
from app.models import AccountingPeriod, User
from app.services import audit, finance_reporting
from app.services import auth as auth_service

_LOCK_KEY = 7_020_203  # قفل مشورتی: ایجاد/بستن دوره‌ها پشت‌سرهم انجام می‌شود


def _lock(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})


def _load(db: Session, period_id: int, lock: bool = False) -> AccountingPeriod:
    stmt = select(AccountingPeriod).where(AccountingPeriod.id == period_id)
    if lock:
        stmt = stmt.with_for_update()
    period = db.scalar(stmt)
    if period is None:
        raise AppError(404, "period_not_found", "دورهٔ حسابداری پیدا نشد.")
    return period


def _view(db: Session, user: User, p: AccountingPeriod) -> dict:
    can = p.status == "open" and auth_service.has_permission(db, user, "finance.close_period")
    return {
        "id": p.id, "start_date": p.start_date, "end_date": p.end_date,
        "start_jalali": jalali.format_jalali(p.start_date), "end_jalali": jalali.format_jalali(p.end_date),
        "status": p.status, "created_at": p.created_at, "actions": ["close"] if can else [],
    }


def list_periods(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(AccountingPeriod).order_by(AccountingPeriod.start_date.desc(), AccountingPeriod.id.desc()))
    return [_view(db, user, p) for p in rows]


def get_period(db: Session, user: User, period_id: int) -> dict:
    return _view(db, user, _load(db, period_id))


def create_period(db: Session, actor: User, ip: str | None, start: date, end: date) -> dict:
    _lock(db)
    overlap = db.scalar(select(AccountingPeriod.id).where(AccountingPeriod.start_date <= end, AccountingPeriod.end_date >= start))
    if overlap is not None:
        raise AppError(409, "period_overlap", f"این بازه با دورهٔ شمارهٔ {overlap} هم‌پوشانی دارد.")
    period = AccountingPeriod(start_date=start, end_date=end, status="open", created_by=actor.id)
    db.add(period)
    db.flush()
    audit.record(db, user_id=actor.id, action="finance.period.create", entity="accounting_period", entity_id=period.id,
                 before=None, after=audit.snapshot(period), ip=ip)
    db.commit()
    return _view(db, actor, period)


def _blockers(period: AccountingPeriod, drafts: int) -> list[dict]:
    out = []
    if period.status != "open":
        out.append({"code": "period_already_closed", "message": "این دوره قبلاً بسته شده است."})
    if drafts > 0:
        out.append({"code": "draft_entries_exist", "message": f"{drafts} سند پیش‌نویس در این بازه هست؛ قبل از بستن باید تأیید یا لغو شوند."})
    return out


def preview_close(db: Session, user: User, period_id: int) -> dict:
    period = _load(db, period_id)
    rep = finance_reporting.report(db, period.start_date, period.end_date)
    drafts, amount = rep["summary"]["draft_count"], rep["summary"]["draft_amount"]
    blockers = _blockers(period, drafts)
    return {
        "period": _view(db, user, period), "summary": rep["summary"],
        "effective_count": finance_reporting.effective_count(db, period.start_date, period.end_date),
        "draft_count": drafts, "draft_amount": amount, "can_close": not blockers, "blockers": blockers,
    }


def close_period(db: Session, actor: User, ip: str | None, period_id: int) -> dict:
    _lock(db)
    period = _load(db, period_id, lock=True)
    if period.status != "open":
        raise AppError(409, "period_already_closed", "این دوره قبلاً بسته شده است.")
    drafts, _ = finance_reporting.draft_stats(db, period.start_date, period.end_date)
    if drafts > 0:
        raise AppError(409, "draft_entries_exist", _blockers(period, drafts)[0]["message"])
    summary = finance_reporting.report(db, period.start_date, period.end_date)["summary"]
    before = audit.snapshot(period)
    period.status = "closed"
    db.flush()
    db.refresh(period)
    audit.record(db, user_id=actor.id, action="finance.period.close", entity="accounting_period", entity_id=period.id,
                 before=before, after=audit.snapshot(period) | {"summary": summary}, ip=ip)
    db.commit()
    return _view(db, actor, period)
