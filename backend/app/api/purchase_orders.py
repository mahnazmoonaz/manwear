from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.errors import AppError
from app.core.permissions import require_permission
from app.models import User
from app.models.purchasing import PURCHASE_STATUSES
from app.schemas.purchasing import PurchaseOrderCreate, PurchaseOrderOut, PurchaseOrderPage, ReceiveIn
from app.services import purchasing as purchasing_service

router = APIRouter(prefix="/purchase-orders", tags=["purchasing"])


@router.get("", response_model=PurchaseOrderPage)
def list_orders(
    status: str | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_permission("purchase:read")),
    db: Session = Depends(get_db),
):
    if status is not None and status not in PURCHASE_STATUSES:
        raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
    items, total = purchasing_service.list_orders(db, status=status, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("", response_model=PurchaseOrderOut, status_code=201)
def create_order(
    body: PurchaseOrderCreate, actor: User = Depends(require_permission("purchase:request")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """انتخاب تأمین‌کننده و قیمت برای یک درخواست خرید؛ سفارش «درخواست‌شده» ساخته می‌شود و تأیید جداست."""
    return purchasing_service.create_order(db, actor, ip, body.model_dump())


@router.get("/{po_id}", response_model=PurchaseOrderOut)
def get_order(po_id: int, user: User = Depends(require_permission("purchase:read")), db: Session = Depends(get_db)):
    return purchasing_service.get_order(db, user, po_id)


@router.post("/{po_id}/approve", response_model=PurchaseOrderOut)
def approve_order(
    po_id: int, actor: User = Depends(require_permission("purchase.approve")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return purchasing_service.approve_order(db, actor, ip, po_id)


@router.post("/{po_id}/receive", response_model=PurchaseOrderOut)
def receive(
    po_id: int, body: ReceiveIn, actor: User = Depends(require_permission("purchase:receive")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """دریافت کالا (کامل یا جزئی): رسید انبار + ثبت بدهی تأمین‌کننده."""
    return purchasing_service.receive(db, actor, ip, po_id, [i.model_dump() for i in body.items])
