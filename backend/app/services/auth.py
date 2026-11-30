from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import security
from app.core.errors import AppError
from app.models import Permission, Role, RolePermission, User

_BEARER = {"WWW-Authenticate": "Bearer"}


def _tokens(user_id: int) -> dict:
    return {
        "access_token": security.create_access_token(user_id),
        "refresh_token": security.create_refresh_token(user_id),
        "token_type": "bearer",
    }


def login(db: Session, username: str, password: str) -> dict:
    user = db.scalar(select(User).where(User.username == username.strip()))
    # حتی اگر کاربر وجود نداشته باشد، یک هش بررسی می‌شود تا زمان پاسخ فرقی نکند
    ok = security.verify_password(password, user.password_hash if user else security.DUMMY_HASH)
    if user is None or not ok:
        raise AppError(401, "invalid_credentials", "نام کاربری یا رمز عبور اشتباه است.")
    if not user.is_active:
        raise AppError(403, "account_disabled", "حساب کاربری غیرفعال است.")
    return _tokens(user.id)


def _active_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AppError(401, "invalid_token", "توکن نامعتبر است.", _BEARER)
    if not user.is_active:
        raise AppError(401, "account_disabled", "حساب کاربری غیرفعال است.", _BEARER)
    return user


def get_user_from_access_token(db: Session, token: str) -> User:
    return _active_user(db, security.decode_token(token, security.ACCESS))


def refresh(db: Session, refresh_token: str) -> dict:
    user = _active_user(db, security.decode_token(refresh_token, security.REFRESH))
    return _tokens(user.id)


def permission_codes(db: Session, user: User) -> list[str]:
    return sorted(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == user.role_id)
        )
    )


def has_permission(db: Session, user: User, code: str) -> bool:
    return (
        db.scalar(
            select(Permission.id)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == user.role_id, Permission.code == code)
        )
        is not None
    )


def role_name(db: Session, user: User) -> str:
    return db.scalar(select(Role.name).where(Role.id == user.role_id))
