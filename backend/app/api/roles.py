from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.roles import PermissionOut, RoleCreate, RoleOut, RoleUpdate
from app.services import roles as roles_service

router = APIRouter(tags=["roles"])
admin_only = require_permission("user:manage")


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return roles_service.list_permissions(db)


@router.get("/roles", response_model=list[RoleOut])
def list_roles(_: User = Depends(admin_only), db: Session = Depends(get_db)):
    return roles_service.list_roles(db)


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(
    body: RoleCreate,
    actor: User = Depends(admin_only),
    db: Session = Depends(get_db),
    ip: str | None = Depends(client_ip),
):
    return roles_service.create_role(db, actor, ip, **body.model_dump())


@router.get("/roles/{role_id}", response_model=RoleOut)
def get_role(role_id: int, _: User = Depends(admin_only), db: Session = Depends(get_db)):
    return roles_service.get_role(db, role_id)


@router.patch("/roles/{role_id}", response_model=RoleOut)
def update_role(
    role_id: int,
    body: RoleUpdate,
    actor: User = Depends(admin_only),
    db: Session = Depends(get_db),
    ip: str | None = Depends(client_ip),
):
    return roles_service.update_role(db, actor, ip, role_id, body.model_dump(exclude_unset=True))


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(
    role_id: int,
    actor: User = Depends(admin_only),
    db: Session = Depends(get_db),
    ip: str | None = Depends(client_ip),
):
    roles_service.delete_role(db, actor, ip, role_id)
    return Response(status_code=204)
