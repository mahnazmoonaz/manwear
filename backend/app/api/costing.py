from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.costing import CostPage, CostReport, ParamsIn, ParamsOut
from app.services import costing as costing_service

router = APIRouter(tags=["costing"])
can_read = require_permission("report:finance")
can_edit = require_permission("costing:edit")


@router.get("/costing/params", response_model=ParamsOut)
def get_params(_: User = Depends(can_read), db: Session = Depends(get_db)):
    """نرخ دستمزد هر مرحله و درصد/مبنای سربار."""
    return costing_service.get_params(db)


@router.put("/costing/params", response_model=ParamsOut)
def set_params(body: ParamsIn, actor: User = Depends(can_edit), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """ویرایش پارامترها (فقط مدیر)؛ تغییر با قبل/بعد در لاگ ممیزی ثبت می‌شود."""
    return costing_service.set_params(
        db, actor, ip, [r.model_dump() for r in body.labor_rates], body.overhead.model_dump() if body.overhead else None
    )


@router.get("/costing/orders", response_model=CostPage)
def list_costs(
    limit: int = Query(default=20, ge=1, le=200), offset: int = Query(default=0, ge=0),
    _: User = Depends(can_read), db: Session = Depends(get_db),
):
    """فهرست بهای ثابت‌شدهٔ سفارش‌های تحویل‌شده."""
    items, total = costing_service.list_orders(db, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/orders/{order_id}/cost", response_model=CostReport)
def order_cost(order_id: int, _: User = Depends(can_read), db: Session = Depends(get_db)):
    """گزارش بهای تمام‌شدهٔ یک سفارش: ثابت‌شده بعد از تحویل، یا محاسبهٔ زندهٔ موقت."""
    return costing_service.report(db, order_id)


@router.post("/orders/{order_id}/cost/refresh", response_model=CostReport)
def refresh_cost(order_id: int, actor: User = Depends(can_edit), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """محاسبهٔ مجدد آگاهانهٔ بهای سفارش تحویل‌شده با نرخ‌های فعلی (فقط مدیر)."""
    return costing_service.refresh(db, actor, ip, order_id)
