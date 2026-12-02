"""CRUD مشترک برای موجودیت‌های پایه (مشتری، تأمین‌کننده، ماده، محصول) با حذف نرم و ممیزی.

هر تغییر و لاگ ممیزی آن در یک تراکنش commit می‌شود. این ماژول فقط ابزار مشترک است؛
قواعد مخصوص هر موجودیت در سرویس خودش می‌آید.
"""
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.text import normalize_digits
from app.services import audit


def like_patterns(q: str) -> list[str]:
    """الگوی جستجو برای متن خام و نسخه با ارقام لاتین؛ نویسه‌های % و _ خنثی می‌شوند."""
    out = []
    for text in {q.strip(), normalize_digits(q.strip())}:
        escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        out.append(f"%{escaped}%")
    return out


def require_not_null(changes: dict, keys: tuple[str, ...]) -> None:
    for key in keys:
        if key in changes and changes[key] is None:
            raise AppError(422, "validation_error", "مقدار این فیلد نمی‌تواند خالی باشد.")


def create_record(db: Session, actor, ip: str | None, entity: str, obj):
    obj.created_by = actor.id
    db.add(obj)
    db.flush()
    audit.record(
        db, user_id=actor.id, action=f"{entity}.create", entity=entity, entity_id=obj.id,
        before=None, after=audit.snapshot(obj), ip=ip,
    )
    db.commit()
    return obj


def apply_update(
    db: Session, actor, ip: str | None, entity: str, obj, changes: dict,
    action: str | None = None, extra_checks=None,
):
    """تغییرات را اعمال می‌کند؛ اگر چیزی عوض نشده باشد لاگی ثبت نمی‌شود."""
    before = audit.snapshot(obj)
    if extra_checks:
        extra_checks(obj, changes)
    for key, value in changes.items():
        setattr(obj, key, value)
    db.flush()
    db.refresh(obj)  # مقدارهای Numeric را به شکل ذخیره‌شده در دیتابیس برمی‌گرداند تا مقایسه دقیق باشد
    after = audit.snapshot(obj)
    if before == after:
        return obj
    audit.record(
        db, user_id=actor.id, action=action or f"{entity}.update", entity=entity,
        entity_id=obj.id, before=before, after=after, ip=ip,
    )
    db.commit()
    return obj


@dataclass(frozen=True)
class CrudService:
    model: type
    entity: str  # نام در audit_log و پیشوند action
    not_found_code: str
    not_found_message: str
    search_columns: tuple
    non_nullable: tuple[str, ...] = ("name", "is_active")

    def list(self, db: Session, *, q: str | None, is_active: bool | None, limit: int, offset: int):
        conditions = []
        if q and q.strip():
            conditions.append(
                or_(*[col.ilike(p, escape="\\") for col in self.search_columns for p in like_patterns(q)])
            )
        if is_active is not None:
            conditions.append(self.model.is_active.is_(is_active))
        total = db.scalar(select(func.count()).select_from(self.model).where(*conditions)) or 0
        rows = db.scalars(
            select(self.model).where(*conditions)
            .order_by(self.model.name, self.model.id).limit(limit).offset(offset)
        ).all()
        return list(rows), total

    def get(self, db: Session, item_id: int):
        obj = db.get(self.model, item_id)
        if obj is None:
            raise AppError(404, self.not_found_code, self.not_found_message)
        return obj

    def create(self, db: Session, actor, ip: str | None, data: dict):
        return create_record(db, actor, ip, self.entity, self.model(**data))

    def update(self, db: Session, actor, ip: str | None, item_id: int, changes: dict, action: str | None = None):
        obj = self.get(db, item_id)
        require_not_null(changes, self.non_nullable)
        return apply_update(db, actor, ip, self.entity, obj, changes, action)

    def deactivate(self, db: Session, actor, ip: str | None, item_id: int):
        """حذف نرم: رکورد غیرفعال می‌شود و پاک نمی‌شود."""
        return self.update(db, actor, ip, item_id, {"is_active": False}, action=f"{self.entity}.deactivate")
