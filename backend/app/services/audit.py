"""لاگ ممیزی: همه سرویس‌ها برای ثبت عملیات تغییردهنده از record() استفاده می‌کنند.

record() فقط به جلسه جاری اضافه می‌کند؛ commit را سرویس صدازننده می‌زند تا تغییر و لاگ آن
در یک تراکنش ثبت شوند (یا هر دو یا هیچ‌کدام).
"""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AuditLog

# هرگز در before/after ثبت نمی‌شوند
SENSITIVE_FIELDS = frozenset({"password_hash"})


def _json_safe(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def snapshot(obj, exclude: frozenset[str] | set[str] = frozenset()) -> dict:
    """ستون‌های یک رکورد را به dict سازگار با JSON تبدیل می‌کند (بدون فیلدهای حساس)."""
    skip = SENSITIVE_FIELDS | set(exclude)
    return {
        col.key: _json_safe(getattr(obj, col.key))
        for col in obj.__table__.columns
        if col.key not in skip
    }


def record(
    db: Session,
    *,
    user_id: int | None,
    action: str,
    entity: str,
    entity_id: int | None = None,
    before: dict | None = None,
    after: dict | None = None,
    result: str = "success",
    ip: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=user_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        before=before,
        after=after,
        result=result,
        ip=ip,
    )
    db.add(entry)
    db.flush()
    return entry


def list_entries(
    db: Session,
    *,
    entity: str | None = None,
    user_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    conditions = []
    if entity:
        conditions.append(AuditLog.entity == entity)
    if user_id is not None:
        conditions.append(AuditLog.user_id == user_id)
    if date_from is not None:
        conditions.append(AuditLog.at >= date_from)
    if date_to is not None:
        conditions.append(AuditLog.at <= date_to)
    total = db.scalar(select(func.count()).select_from(AuditLog).where(*conditions)) or 0
    rows = db.scalars(
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.at.desc(), AuditLog.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(rows), total
