from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings
from app.core.errors import AppError

_hasher = PasswordHasher()
# برای یکسان‌ماندن زمان پاسخ وقتی نام کاربری وجود ندارد
DUMMY_HASH = _hasher.hash("dummy-password-for-timing")

ALGORITHM = "HS256"
ACCESS = "access"
REFRESH = "refresh"


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def _create_token(user_id: int, token_type: str, lifetime: timedelta) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user_id), "type": token_type, "iat": now, "exp": now + lifetime}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def create_access_token(user_id: int) -> str:
    return _create_token(user_id, ACCESS, timedelta(minutes=settings.jwt_access_minutes))


def create_refresh_token(user_id: int) -> str:
    return _create_token(user_id, REFRESH, timedelta(days=settings.jwt_refresh_days))


def decode_token(token: str, expected_type: str) -> int:
    """شناسه کاربر را برمی‌گرداند یا AppError 401 می‌دهد."""
    headers = {"WWW-Authenticate": "Bearer"}
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]}
        )
    except jwt.ExpiredSignatureError:
        raise AppError(401, "token_expired", "نشست شما منقضی شده است؛ دوباره وارد شوید.", headers)
    except jwt.InvalidTokenError:
        raise AppError(401, "invalid_token", "توکن نامعتبر است.", headers)
    if payload.get("type") != expected_type:
        raise AppError(401, "invalid_token", "توکن نامعتبر است.", headers)
    try:
        return int(payload["sub"])
    except (TypeError, ValueError):
        raise AppError(401, "invalid_token", "توکن نامعتبر است.", headers)
