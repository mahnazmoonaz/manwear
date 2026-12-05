from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.inventory import AdjustIn, IssueIn, MoveOut, ReceiptIn, StockPage
from app.services import inventory, planning

router = APIRouter(prefix="/stock", tags=["stock"])
can_read = require_permission("stock:read")


def _list(db: Session, *, q, below_min, is_active, limit, offset):
    items, total = inventory.list_stock(db, q=q, below_min=below_min, is_active=is_active, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("", response_model=StockPage)
def stock_levels(
    q: str | None = Query(default=None, max_length=100),
    below_min: bool = False,
    is_active: bool | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(can_read),
    db: Session = Depends(get_db),
):
    """موجودی، رزرو و موجودی قابل‌استفادهٔ هر ماده."""
    return _list(db, q=q, below_min=below_min, is_active=is_active, limit=limit, offset=offset)


@router.get("/alerts", response_model=StockPage)
def stock_alerts(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(can_read),
    db: Session = Depends(get_db),
):
    """هشدار حداقل موجودی: مواد فعالی که موجودی‌شان کمتر از min_stock است."""
    return _list(db, q=None, below_min=True, is_active=True, limit=limit, offset=offset)


@router.post("/receipt", response_model=MoveOut, status_code=201)
def stock_receipt(
    body: ReceiptIn, actor: User = Depends(require_permission("stock:receipt")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    move = inventory.receipt(db, actor, ip, body.material_id, body.qty, body.unit_cost)
    return inventory.move_view(db, move)


@router.post("/issue", response_model=list[MoveOut], status_code=201)
def stock_issue(
    body: IssueIn, actor: User = Depends(require_permission("stock:issue")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """حوالهٔ مواد به یک سفارش (تخصیص دستی)."""
    return planning.issue_materials(db, actor, ip, body.order_id, [i.model_dump() for i in body.items])


@router.post("/adjust", response_model=MoveOut, status_code=201)
def stock_adjust(
    body: AdjustIn, actor: User = Depends(require_permission("sensitive.stock_adjust")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """اصلاح دستی موجودی (عملیات حساس، فقط manager/admin)."""
    move = inventory.adjust(db, actor, ip, body.material_id, body.qty, body.reason)
    return inventory.move_view(db, move)
