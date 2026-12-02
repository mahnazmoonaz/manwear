from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.errors import AppError
from app.core.permissions import require_permission
from app.models import User
from app.models.orders import ORDER_STATUSES
from app.schemas.orders import OrderApprove, OrderCancel, OrderCreate, OrderDetail, OrderPage, OrderUpdate
from app.services import orders as orders_service

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("", response_model=OrderPage)
def list_orders(
    status: str | None = Query(default=None, description="یکی از وضعیت‌های سفارش"),
    customer_id: int | None = None,
    q: str | None = Query(default=None, max_length=100, description="شماره سفارش یا نام مشتری"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_permission("order:read")),
    db: Session = Depends(get_db),
):
    if status is not None and status not in ORDER_STATUSES:
        raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
    items, total = orders_service.list_orders(db, status=status, customer_id=customer_id, q=q, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("", response_model=OrderDetail, status_code=201)
def create_order(
    body: OrderCreate, actor: User = Depends(require_permission("order:create")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return orders_service.create_order(db, actor, ip, body.model_dump())


@router.get("/{order_id}", response_model=OrderDetail)
def get_order(order_id: int, user: User = Depends(require_permission("order:read")), db: Session = Depends(get_db)):
    return orders_service.get_order(db, user, order_id)


@router.patch("/{order_id}", response_model=OrderDetail)
def update_order(
    order_id: int, body: OrderUpdate, actor: User = Depends(require_permission("order:update")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return orders_service.update_order(db, actor, ip, order_id, body.model_dump(exclude_unset=True))


@router.post("/{order_id}/submit", response_model=OrderDetail)
def submit_order(
    order_id: int, actor: User = Depends(require_permission("order:update")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return orders_service.submit_order(db, actor, ip, order_id)


@router.post("/{order_id}/approve", response_model=OrderDetail)
def approve_order(
    order_id: int, body: OrderApprove | None = None, actor: User = Depends(require_permission("price.approve")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return orders_service.approve_order(db, actor, ip, order_id, body.model_dump() if body else {})


@router.post("/{order_id}/cancel", response_model=OrderDetail)
def cancel_order(
    order_id: int, body: OrderCancel, actor: User = Depends(require_permission("order:cancel")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return orders_service.cancel_order(db, actor, ip, order_id, body.reason)
