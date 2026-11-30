from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Permission, Role, RolePermission, User
from app.services import audit
from app.services.seed import ROLES as SYSTEM_ROLES

ADMIN_ROLE = "admin"


def _codes(db: Session, role_id: int) -> list[str]:
    return sorted(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role_id)
        )
    )


def _view(db: Session, role: Role) -> dict:
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description,
        "permissions": _codes(db, role.id),
        "is_system": role.name in SYSTEM_ROLES,
    }


def _snapshot(db: Session, role: Role) -> dict:
    return {
        "id": role.id,
        "name": role.name,
        "description": role.description,
        "permissions": _codes(db, role.id),
    }


def _get(db: Session, role_id: int) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise AppError(404, "role_not_found", "نقش پیدا نشد.")
    return role


def _permission_map(db: Session, codes: list[str]) -> dict[str, Permission]:
    wanted = set(codes)
    found = {p.code: p for p in db.scalars(select(Permission).where(Permission.code.in_(wanted)))}
    unknown = sorted(wanted - set(found))
    if unknown:
        raise AppError(422, "unknown_permission", f"مجوز ناشناخته: {'، '.join(unknown)}")
    return found


def list_permissions(db: Session) -> list[Permission]:
    return list(db.scalars(select(Permission).order_by(Permission.code)))


def list_roles(db: Session) -> list[dict]:
    return [_view(db, r) for r in db.scalars(select(Role).order_by(Role.id))]


def get_role(db: Session, role_id: int) -> dict:
    return _view(db, _get(db, role_id))


def create_role(
    db: Session, actor: User, ip: str | None, *, name: str, description: str | None,
    permissions: list[str],
) -> dict:
    name = name.strip()
    if db.scalar(select(Role.id).where(Role.name == name)):
        raise AppError(409, "role_name_taken", "این نام نقش قبلاً ثبت شده است.")
    perms = _permission_map(db, permissions)
    role = Role(name=name, description=description, created_by=actor.id)
    db.add(role)
    db.flush()
    for perm in perms.values():
        db.add(RolePermission(role_id=role.id, permission_id=perm.id, created_by=actor.id))
    db.flush()
    audit.record(
        db, user_id=actor.id, action="role.create", entity="role", entity_id=role.id,
        before=None, after=_snapshot(db, role), ip=ip,
    )
    db.commit()
    return _view(db, role)


def update_role(db: Session, actor: User, ip: str | None, role_id: int, changes: dict) -> dict:
    role = _get(db, role_id)
    if role.name == ADMIN_ROLE:
        raise AppError(409, "role_protected", "نقش admin قابل تغییر نیست.")
    if "name" in changes:
        if changes["name"] is None:
            raise AppError(422, "validation_error", "نام نقش نمی‌تواند خالی باشد.")
        new_name = changes["name"].strip()
        if new_name != role.name:
            if role.name in SYSTEM_ROLES:
                raise AppError(409, "role_protected", "نام نقش‌های پایه قابل تغییر نیست.")
            if db.scalar(select(Role.id).where(Role.name == new_name)):
                raise AppError(409, "role_name_taken", "این نام نقش قبلاً ثبت شده است.")
    if changes.get("permissions") is None and "permissions" in changes:
        raise AppError(422, "validation_error", "فهرست مجوزها نمی‌تواند خالی (null) باشد.")
    new_perms = _permission_map(db, changes["permissions"]) if "permissions" in changes else None

    before = _snapshot(db, role)
    if "name" in changes:
        role.name = changes["name"].strip()
    if "description" in changes:
        role.description = changes["description"]
    if new_perms is not None:
        current = {
            rp.permission_id: rp
            for rp in db.scalars(select(RolePermission).where(RolePermission.role_id == role.id))
        }
        wanted_ids = {p.id for p in new_perms.values()}
        for perm_id, rp in current.items():
            if perm_id not in wanted_ids:
                db.delete(rp)
        for perm_id in wanted_ids - set(current):
            db.add(RolePermission(role_id=role.id, permission_id=perm_id, created_by=actor.id))
    db.flush()
    db.expire_all()
    after = _snapshot(db, role)
    if before == after:
        return _view(db, role)
    audit.record(
        db, user_id=actor.id, action="role.update", entity="role", entity_id=role.id,
        before=before, after=after, ip=ip,
    )
    db.commit()
    return _view(db, role)


def delete_role(db: Session, actor: User, ip: str | None, role_id: int) -> None:
    role = _get(db, role_id)
    if role.name in SYSTEM_ROLES:
        raise AppError(409, "role_protected", "نقش‌های پایه قابل حذف نیستند.")
    if db.scalar(select(func.count()).select_from(User).where(User.role_id == role.id)):
        raise AppError(409, "role_in_use", "این نقش به کاربر اختصاص دارد و حذف نمی‌شود.")
    before = _snapshot(db, role)
    db.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
    db.delete(role)
    db.flush()
    audit.record(
        db, user_id=actor.id, action="role.delete", entity="role", entity_id=role_id,
        before=before, after=None, ip=ip,
    )
    db.commit()
