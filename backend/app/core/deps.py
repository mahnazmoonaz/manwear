from collections.abc import Iterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.models import User
from app.services import auth as auth_service

_bearer = HTTPBearer(auto_error=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if creds is None:
        raise AppError(401, "unauthorized", "ابتدا وارد شوید.", {"WWW-Authenticate": "Bearer"})
    return auth_service.get_user_from_access_token(db, creds.credentials)


def client_ip(request: Request) -> str | None:
    """IP کلاینت. فقط وقتی TRUST_PROXY روشن است از X-Real-IP (که nginx خودمان می‌گذارد) خوانده می‌شود."""
    if settings.trust_proxy:
        real = request.headers.get("x-real-ip", "").strip()
        if real:
            return real[:64]
    return request.client.host if request.client else None
