from sqlalchemy import text

from app.core.db import engine


def check_database() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def get_health() -> dict:
    return {"status": "ok", "database": "up" if check_database() else "down"}
