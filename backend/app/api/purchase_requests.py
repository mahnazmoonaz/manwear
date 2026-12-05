from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.errors import AppError
from app.core.permissions import require_permission
from app.models import User
from app.models.purchasing import PURCHASE_STATUSES
from app.schemas.purchasing import RequestCreate, RequestOut, RequestPage
from app.services import purchasing as purchasing_service

router = APIRouter(prefix="/purchase-requests", tags=["purchasing"])


@router.get("", response_model=RequestPage)
def list_requests(
    status: str | None = None,
    order_id: int | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_permission("purchase:read")),
    db: Session = Depends(get_db),
):
    if status is not None and status not in PURCHASE_STATUSES:
        raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
    items, total = purchasing_service.list_requests(db, status=status, order_id=order_id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("", response_model=RequestOut, status_code=201)
def create_request(
    body: RequestCreate, actor: User = Depends(require_permission("purchase:request")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """ساخت قطعی درخواست خرید از کسری مواد یک سفارش «در انتظار خرید»."""
    return purchasing_service.create_request(db, actor, ip, body.order_id)


@router.get("/{request_id}", response_model=RequestOut)
def get_request(request_id: int, _: User = Depends(require_permission("purchase:read")), db: Session = Depends(get_db)):
    return purchasing_service.get_request(db, request_id)
