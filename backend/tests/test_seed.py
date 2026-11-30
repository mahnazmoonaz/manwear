import pytest
from sqlalchemy import func, select, text

from app.models import Permission, ProductionStep, Role, RolePermission, User
from app.services import seed

from tests.conftest import alembic_config, temp_database
from alembic import command


def counts(db):
    return tuple(
        db.scalar(select(func.count()).select_from(m))
        for m in (Role, Permission, RolePermission, ProductionStep, User)
    )


def perms_of(db, role_name):
    return set(
        db.scalars(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .join(Role, Role.id == RolePermission.role_id)
            .where(Role.name == role_name)
        )
    )


def test_seed_twice_creates_no_duplicates(session):
    seed.run_seed(session, "admin1", "S3cret-pass!")
    first = counts(session)
    seed.run_seed(session, "admin1", "S3cret-pass!")
    assert counts(session) == first
    roles, perms, _, steps, users = first
    assert (roles, steps, users) == (7, 5, 1)
    assert perms == len(seed.PERMISSIONS)


def test_production_steps_order(session):
    seed.run_seed(session)
    rows = session.execute(select(ProductionStep.name, ProductionStep.seq).order_by(ProductionStep.seq)).all()
    assert [r.name for r in rows] == ["برش", "دوخت", "اتو", "کنترل کیفیت", "بسته‌بندی"]
    assert [r.seq for r in rows] == [1, 2, 3, 4, 5]


def test_admin_password_is_hashed_and_not_overwritten(session):
    seed.run_seed(session, "boss", "First-pass-1")
    user = session.scalar(select(User).where(User.username == "boss"))
    assert user.password_hash.startswith("$argon2") and "First-pass-1" not in user.password_hash
    old_hash = user.password_hash
    seed.run_seed(session, "boss", "Other-pass-2")
    session.refresh(user)
    assert user.password_hash == old_hash


def test_no_admin_without_credentials(session):
    result = seed.run_seed(session, "", "")
    assert result["admin_created"] is False
    assert session.scalar(select(func.count()).select_from(User)) == 0


def test_role_permission_mapping(session):
    seed.run_seed(session)
    assert perms_of(session, "admin") == set(seed.PERMISSIONS)
    manager = perms_of(session, "manager")
    assert "user:manage" not in manager
    assert {"price.approve", "purchase.approve", "schedule.change", "quality.decide",
            "finance.close_period", "marketing.send", "audit:read", "ai:use"} <= manager
    sales = perms_of(session, "sales")
    assert "order:create" in sales and not any(c.startswith(("finance", "price", "sensitive")) for c in sales)
    assert "stock:issue" in perms_of(session, "warehouse")
    assert "quality.decide" not in perms_of(session, "quality")


def test_migrations_upgrade_twice_and_roundtrip():
    with temp_database() as url:
        cfg = alembic_config(url)
        command.upgrade(cfg, "head")  # دوباره: بدون خطا
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
