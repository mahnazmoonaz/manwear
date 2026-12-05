from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.reporting import Dashboard
from app.services import reporting

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("", response_model=Dashboard, response_model_by_alias=True)
def get_dashboard(user: User = Depends(require_permission("dashboard:read")), db: Session = Depends(get_db)):
    """کارت‌ها و هشدارهای داشبورد؛ هر بخش فقط برای نقش دارای مجوز مربوطه محاسبه می‌شود."""
    return reporting.dashboard(db, user)
