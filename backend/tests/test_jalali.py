from datetime import date

import pytest

from app.core import jalali
from app.core.timeutil import IRAN_TZ, day_range_utc, local_today


@pytest.mark.parametrize("g,j", [
    (date(2024, 3, 20), (1403, 1, 1)),
    (date(2025, 3, 20), (1403, 12, 30)),     # آخر سال کبیسهٔ ۱۴۰۳
    (date(2026, 3, 21), (1405, 1, 1)),
    (date(2026, 11, 30), (1405, 9, 9)),
])
def test_gregorian_jalali_roundtrip(g, j):
    assert jalali.to_jalali(g) == j
    assert jalali.to_gregorian(*j) == g


def test_month_range_and_label():
    assert jalali.month_range(date(2026, 11, 30)) == (date(2026, 11, 22), date(2026, 12, 21), "آذر 1405")
    assert jalali.month_range(date(2026, 3, 25))[:2] == (date(2026, 3, 21), date(2026, 4, 20))     # فروردین ۳۱ روز
    start, end, _ = jalali.month_range(date(2025, 3, 10))                                           # اسفند ۱۴۰۳ کبیسه: ۳۰ روز
    assert (end - start).days + 1 == 30
    assert jalali.format_jalali(date(2026, 11, 30)) == "1405/09/09"


def test_day_range_uses_iran_time_boundaries():
    start, end = day_range_utc(date(2026, 11, 30), date(2026, 11, 30))
    assert start.isoformat() == "2026-11-29T20:30:00+00:00" and end.isoformat() == "2026-11-30T20:30:00+00:00"
    from datetime import datetime, timezone
    assert local_today(datetime(2026, 11, 30, 20, 29, tzinfo=timezone.utc)) == date(2026, 11, 30)
    assert local_today(datetime(2026, 11, 30, 20, 30, tzinfo=timezone.utc)) == date(2026, 12, 1)
    assert IRAN_TZ.utcoffset(None).total_seconds() == 3.5 * 3600
