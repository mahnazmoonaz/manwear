from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import hash_password
from app.models import Role, User
from app.services import audit


def _view(user: User, role_name: str) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "full_name": user.full_name,
        "role_id": user.role_id,
        "role_name": role_name,
        "is_active": user.is_active,
        "created_at": user.created_at,
    }


def _get(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise AppError(404, "user_not_found", "کاربر پیدا نشد.")
    return user


def _role(db: Session, role_id: int) -> Role:
    role = db.get(Role, role_id)
    if role is None:
        raise AppError(422, "role_not_found", "نقش انتخاب‌شده وجود ندارد.")
    return role


def list_users(db: Session) -> list[dict]:
    rows = db.execute(select(User, Role.name).join(Role, Role.id == User.role_id).order_by(User.id)).all()
    return [_view(u, name) for u, name in rows]


def get_user(db: Session, user_id: int) -> dict:
    user = _get(db, user_id)
    return _view(user, db.get(Role, user.role_id).name)


def _ensure_admin_remains(db: Session, user: User, new_role: Role, new_active: bool) -> None:
    """سیستم نباید بدون admin فعال بماند."""
    current_role = db.get(Role, user.role_id)
    was_active_admin = user.is_active and current_role.name == "admin"
    stays_active_admin = new_active and new_role.name == "admin"
    if not was_active_admin or stays_active_admin:
        return
    others = db.scalar(
        select(func.count())
        .select_from(User)
        .join(Role, Role.id == User.role_id)
        .where(User.id != user.id, User.is_active.is_(True), Role.name == "admin")
    )
    if not others:
        raise AppError(
            409, "last_admin", "نمی‌توان آخرین مدیر سیستم فعال را غیرفعال کرد یا نقش او را تغییر داد."
        )


def create_user(
    db: Session, actor: User, ip: str | None, *, username: str, password: str,
    full_name: str | None, role_id: int,
) -> dict:
    username = username.strip()
    if db.scalar(select(User.id).where(User.username == username)):
        raise AppError(409, "username_taken", "این نام کاربری قبلاً ثبت شده است.")
    role = _role(db, role_id)
    user = User(
        username=username,
        password_hash=hash_password(password),
        full_name=full_name,
        role_id=role.id,
        is_active=True,
        created_by=actor.id,
    )
    db.add(user)
    db.flush()
    audit.record(
        db, user_id=actor.id, action="user.create", entity="user", entity_id=user.id,
        before=None, after=audit.snapshot(user), ip=ip,
    )
    db.commit()
    return _view(user, role.name)


def update_user(
    db: Session, actor: User, ip: str | None, user_id: int, changes: dict,
    action: str = "user.update",
) -> dict:
    user = _get(db, user_id)
    for key in ("role_id", "is_active", "password"):
        if key in changes and changes[key] is None:
            raise AppError(422, "validation_error", "مقدار این فیلد نمی‌تواند خالی باشد.")

    before = audit.snapshot(user)
    new_role = _role(db, changes["role_id"]) if "role_id" in changes else db.get(Role, user.role_id)
    new_active = changes.get("is_active", user.is_active)
    _ensure_admin_remains(db, user, new_role, new_active)

    if "full_name" in changes:
        user.full_name = changes["full_name"]
    user.role_id = new_role.id
    user.is_active = new_active
    password_changed = "password" in changes
    if password_changed:
        user.password_hash = hash_password(changes["password"])
    db.flush()

    after = audit.snapshot(user)
    if before == after and not password_changed:
        return _view(user, new_role.name)  # تغییری نبوده؛ چیزی ثبت نمی‌شود
    if password_changed:
        after["password_changed"] = True  # خود رمز/هش هرگز ثبت نمی‌شود
    audit.record(
        db, user_id=actor.id, action=action, entity="user", entity_id=user.id,
        before=before, after=after, ip=ip,
    )
    db.commit()
    return _view(user, new_role.name)


def deactivate_user(db: Session, actor: User, ip: str | None, user_id: int) -> dict:
    """حذف نرم: کاربر غیرفعال می‌شود و رکورد (و ارجاع‌های آن) می‌ماند."""
    return update_user(db, actor, ip, user_id, {"is_active": False}, action="user.deactivate")
