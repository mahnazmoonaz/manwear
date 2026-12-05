from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.errors import AppError
from app.core.permissions import require_permission
from app.models import User
from app.models.production import RUN_STATUSES
from app.schemas.production import DecisionIn, LogIn, QcIn, RunCreate, RunDetail, RunPage
from app.services import production as production_service

router = APIRouter(prefix="/runs", tags=["production"])


@router.get("", response_model=RunPage)
def list_runs(
    status: str | None = None,
    order_id: int | None = None,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_permission("production:read")),
    db: Session = Depends(get_db),
):
    if status is not None and status not in RUN_STATUSES:
        raise AppError(422, "validation_error", "وضعیت واردشده معتبر نیست.")
    items, total = production_service.list_runs(db, status=status, order_id=order_id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("", response_model=RunDetail, status_code=201)
def start_run(
    body: RunCreate, actor: User = Depends(require_permission("production:log")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """شروع تولید برای سفارش «مواد تخصیص‌یافته»؛ سفارش به in_production می‌رود."""
    run = production_service.start_run(db, actor, ip, body.order_id)
    return production_service.get_run(db, actor, run["id"])


@router.get("/{run_id}", response_model=RunDetail)
def get_run(run_id: int, user: User = Depends(require_permission("production:read")), db: Session = Depends(get_db)):
    return production_service.get_run(db, user, run_id)


@router.post("/{run_id}/log", response_model=RunDetail)
def log_result(
    run_id: int, body: LogIn, actor: User = Depends(require_permission("production:log")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """ثبت نتیجهٔ یک مرحله (سالم، معیوب، ضایعات)؛ مجموع نباید از ورودی مرحله بیشتر شود."""
    production_service.log_result(db, actor, ip, run_id, body.step_code, body.good, body.defective, body.scrap)
    return production_service.get_run(db, actor, run_id)


@router.post("/{run_id}/qc", response_model=RunDetail)
def record_qc(
    run_id: int, body: QcIn, actor: User = Depends(require_permission("quality:check")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """کنترل کیفیت: قبول ⇒ ready؛ رد (با علت) ⇒ منتظر تصمیم مدیر."""
    production_service.record_qc(db, actor, ip, run_id, body.result, body.reason, body.defective_qty)
    return production_service.get_run(db, actor, run_id)


@router.post("/{run_id}/decision", response_model=RunDetail)
def decide(
    run_id: int, body: DecisionIn, actor: User = Depends(require_permission("quality.decide")),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """تصمیم مدیر برای قطعات معیوب: دوباره‌کاری (برگشت به مرحله)، پذیرش یا رد."""
    production_service.decide(db, actor, ip, run_id, body.decision, body.step_code)
    return production_service.get_run(db, actor, run_id)
