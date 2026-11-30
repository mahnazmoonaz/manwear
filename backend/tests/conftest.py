"""فیکسچرهای دیتابیس واقعی (PostgreSQL).

هر اجرا یک دیتابیس موقت می‌سازد، مهاجرت‌ها را روی آن اجرا می‌کند و در پایان آن را حذف می‌کند؛
دیتابیس اصلی هرگز لمس نمی‌شود. اگر سرور PostgreSQL در دسترس نباشد این تست‌ها skip می‌شوند.
سرور از TEST_DATABASE_URL (در غیر این صورت DATABASE_URL) خوانده می‌شود و کاربر باید اجازه CREATE DATABASE داشته باشد.
"""
import os
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import settings

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _server_url():
    return make_url(os.environ.get("TEST_DATABASE_URL") or settings.database_url)


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


@contextmanager
def temp_database(migrate: bool = True):
    """یک دیتابیس موقت می‌سازد و آدرس آن را (به‌صورت رشته) می‌دهد."""
    server = _server_url()
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    name = f"manwear_test_{uuid.uuid4().hex[:10]}"
    try:
        with admin.connect() as conn:
            conn.execute(text(f'CREATE DATABASE "{name}"'))
    except Exception as exc:  # سرور در دسترس نیست یا مجوز ندارد
        admin.dispose()
        pytest.skip(f"PostgreSQL برای تست در دسترس نیست: {exc.__class__.__name__}")
    url = server.set(database=name).render_as_string(hide_password=False)
    try:
        if migrate:
            command.upgrade(alembic_config(url), "head")
        yield url
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture(scope="session")
def migrated_url():
    with temp_database() as url:
        yield url


@pytest.fixture
def session(migrated_url):
    """جلسه‌ای که همه تغییراتش (حتی commit) در پایان تست برگردانده می‌شود."""
    engine = create_engine(migrated_url)
    conn = engine.connect()
    outer = conn.begin()
    db = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield db
    finally:
        db.close()
        outer.rollback()
        conn.close()
        engine.dispose()
