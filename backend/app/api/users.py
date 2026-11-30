from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.users import UserCreate, UserOut, UserUpdate
from app.services import users as users_service

router = APIRouter(prefix="/users", tags=["users"])
admin_only = require_permission("user:manage")


@router.get("", response_model=list[UserOut])
def list_users(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return users_service.list_users(db)


@router.post("", response_model=UserOut, status_code=201)
def create_user(
    body: UserCreate,
    actor: User = Depends(admin_only),
    db: Session = Depends(get_db),
    ip: str | None = Depends(client_ip),
):
    return users_service.create_user(db, actor, ip, **body.model_dump())


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, _: User = Depends(admin_only), db: Session = Depends(get_db)):
    return users_service.get_user(db, user_id)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdate,
    actor: User = Depends(admin_only),
    db: Session = Depends(get_db),
    ip: str | None = Depends(client_ip),
):
    return users_service.update_user(db, actor, ip, user_id, body.model_dump(exclude_unset=True))


@router.delete("/{user_id}", response_model=UserOut)
def deactivate_user(
    user_id: int,
    actor: User = Depends(admin_only),
    db: Session = Depends(get_db),
    ip: str | None = Depends(client_ip),
):
    """حذف نرم: کاربر غیرفعال می‌شود، رکورد پاک نمی‌شود."""
    return users_service.deactivate_user(db, actor, ip, user_id)
