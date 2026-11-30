from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.core.errors import AppError
from app.core.permissions import require_permission
from app.models import User
from app.schemas.audit import AuditPage
from app.services import audit as audit_service

router = APIRouter(prefix="/audit", tags=["audit"])


def _utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


@router.get("", response_model=AuditPage)
def list_audit(
    entity: str | None = None,
    user: int | None = Query(default=None, description="شناسه کاربر"),
    date_from: datetime | None = Query(default=None, alias="from"),
    date_to: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
):
    date_from, date_to = _utc(date_from), _utc(date_to)
    if date_from and date_to and date_from > date_to:
        raise AppError(422, "invalid_range", "تاریخ شروع نباید بعد از تاریخ پایان باشد.")
    items, total = audit_service.list_entries(
        db, entity=entity, user_id=user, date_from=date_from, date_to=date_to,
        limit=limit, offset=offset,
    )
    return {"items": items, "total": total, "limit": limit, "offset": offset}
