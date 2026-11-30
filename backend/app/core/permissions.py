from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, get_db
from app.core.errors import AppError
from app.models import User
from app.services import auth as auth_service


def require_permission(code: str):
    """dependency مجوز (resource:action یا کدهای HITL مثل price.approve).

    نگاشت نقش→مجوز در هر درخواست از دیتابیس خوانده می‌شود، پس تغییر آن فوراً اثر می‌کند.
    """

    def checker(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if not auth_service.has_permission(db, user, code):
            raise AppError(403, "forbidden", "شما اجازه انجام این کار را ندارید.")
        return user

    return checker
