"""کارهای زمان‌بندی‌شده (APScheduler): خلاصهٔ مدیریتی روزانه و انقضای پیشنهادهای کهنه. فقط با AI_ENABLED=true فعال است."""
import logging
import re

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import agent
from app.ai.client import LLM, OpenAICompatClient
from app.core.config import Settings, settings as default_settings
from app.core.db import SessionLocal
from app.core.timeutil import IRAN_TZ
from app.models import Role, User
from app.services import ai as ai_service
from app.services import ai_analyses

log = logging.getLogger("manwear.jobs")
_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def parse_time(value: str) -> tuple[int, int]:
    m = _TIME.match(value.strip())
    if not m:
        log.warning("AI_DAILY_SUMMARY_TIME نامعتبر است؛ ۰۷:۰۰ استفاده می‌شود.")
        return 7, 0
    return int(m.group(1)), int(m.group(2))


def pick_summary_user(db: Session) -> User | None:
    """خلاصه با دسترسی یک مدیر فعال ساخته می‌شود (اول manager، بعد admin)."""
    for role_name in ("manager", "admin"):
        user = db.scalar(select(User).join(Role, Role.id == User.role_id).where(Role.name == role_name, User.is_active.is_(True)).order_by(User.id))
        if user is not None:
            return user
    return None


def run_daily_summary(session_factory=SessionLocal, llm: LLM | None = None, cfg: Settings = default_settings) -> int | None:
    """خلاصهٔ امروز را می‌سازد (روزی یک‌بار). هر خطا فقط لاگ می‌شود؛ هیچ پیشنهاد ناقصی ذخیره نمی‌شود."""
    with session_factory() as db:
        try:
            if ai_service.has_summary_today(db):
                return None
            user = pick_summary_user(db)
            if user is None:
                log.warning("کاربر مدیر برای خلاصهٔ روزانه پیدا نشد.")
                return None
            client = llm or OpenAICompatClient(cfg.ai_base_url, cfg.ai_api_key, cfg.ai_model)
            suggestion = agent.generate_summary(client, db, user)
            return ai_service.store_suggestion(db, user.id, suggestion, getattr(client, "model", None))["id"]
        except Exception as exc:  # noqa: BLE001 - کار پس‌زمینه نباید برنامه را بیندازد
            db.rollback()
            log.warning("خلاصهٔ روزانه ساخته نشد: %s", type(exc).__name__)
            return None


def run_daily_analyses(session_factory=SessionLocal, cfg: Settings = default_settings) -> int | None:
    """تحلیل‌های آماری قطعی (بدون مدل زبانی)؛ تعداد پیشنهادهای تازه را برمی‌گرداند."""
    with session_factory() as db:
        try:
            user = pick_summary_user(db)
            return ai_analyses.run_all(db, user.id if user else None, cfg)["created"]
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            log.warning("تحلیل‌های روزانه انجام نشد: %s", type(exc).__name__)
            return None


def run_expiry(session_factory=SessionLocal) -> int:
    with session_factory() as db:
        try:
            return ai_service.expire_old(db)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            log.warning("انقضای پیشنهادها انجام نشد: %s", type(exc).__name__)
            return 0


def build_scheduler(cfg: Settings = default_settings) -> BackgroundScheduler | None:
    if not cfg.ai_enabled:
        return None
    hour, minute = parse_time(cfg.ai_daily_summary_time)
    scheduler = BackgroundScheduler(timezone=IRAN_TZ)
    # تحلیل‌های آماری نیازی به کلید مدل ندارند؛ خلاصهٔ مدیریتی فقط با کلید ساخته می‌شود
    scheduler.add_job(run_daily_analyses, CronTrigger(hour=6, minute=50, timezone=IRAN_TZ), id="daily_analyses", replace_existing=True, misfire_grace_time=3600, coalesce=True)
    if cfg.ai_api_key:
        scheduler.add_job(run_daily_summary, CronTrigger(hour=hour, minute=minute, timezone=IRAN_TZ), id="daily_summary", replace_existing=True, misfire_grace_time=3600, coalesce=True)
    scheduler.add_job(run_expiry, CronTrigger(hour=3, minute=0, timezone=IRAN_TZ), id="expire_suggestions", replace_existing=True)
    return scheduler
