"""زمان محلی ایران برای مرزبندی روز و ماه.

ایران از ۱۴۰۱ ساعت تابستانی ندارد؛ پس منطقهٔ زمانی ثابت UTC+03:30 است و به tzdata سیستم وابسته نیستیم.
"""
from datetime import date, datetime, time, timedelta, timezone

IRAN_TZ = timezone(timedelta(hours=3, minutes=30))
MAX_RANGE_DAYS = 366


def local_today(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(IRAN_TZ).date()


def local_date(moment: datetime) -> date:
    return moment.astimezone(IRAN_TZ).date()


def day_range_utc(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """بازهٔ [شروع روز from، شروع روز بعد از to) به وقت ایران، به‌صورت UTC. هر دو سر روز کامل‌اند."""
    start = datetime.combine(date_from, time.min, tzinfo=IRAN_TZ).astimezone(timezone.utc)
    end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=IRAN_TZ).astimezone(timezone.utc)
    return start, end
