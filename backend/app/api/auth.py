from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_current_user, get_db
from app.models import User
from app.schemas.auth import LoginRequest, MeResponse, RefreshRequest, TokenResponse
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return auth_service.login(db, body.username, body.password, ip)


@router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest, db: Session = Depends(get_db)):
    return auth_service.refresh(db, body.refresh_token)


@router.get("/me", response_model=MeResponse)
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role_id": user.role_id,
        "role_name": auth_service.role_name(db, user),
        "permissions": auth_service.permission_codes(db, user),
    }
