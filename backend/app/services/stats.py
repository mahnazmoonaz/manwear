"""آمار ساده و قطعی (بدون وابستگی خارجی): میانگین، انحراف معیار، Z-score، رگرسیون خطی و سطل‌بندی هفتگی."""
import math
from datetime import date, timedelta
from statistics import mean, median, stdev


def week_start(d: date) -> date:
    """شروع هفتهٔ ایرانی (شنبه)."""
    return d - timedelta(days=(d.weekday() + 2) % 7)


def weekly_series(values_by_date: list[tuple[date, float]], last_complete_week: date, weeks: int) -> list[tuple[date, float]]:
    """جمع هفتگی برای `weeks` هفتهٔ کامل منتهی به last_complete_week (شروع آخرین هفتهٔ کامل). هفتهٔ بدون رکورد = ۰."""
    first = last_complete_week - timedelta(weeks=weeks - 1)
    buckets = {first + timedelta(weeks=i): 0.0 for i in range(weeks)}
    for d, v in values_by_date:
        k = week_start(d)
        if k in buckets:
            buckets[k] += v
    return sorted(buckets.items())


def zscore(value: float, history: list[float]) -> float | None:
    """Z-score نسبت به تاریخچه؛ بدون پراکندگی یا با کمتر از ۳ نقطه تعریف‌نشده (None) است."""
    if len(history) < 3:
        return None
    sd = stdev(history)
    if sd == 0 or math.isnan(sd):
        return None
    return (value - mean(history)) / sd


def linear_fit(ys: list[float]) -> tuple[float, float]:
    """کمترین مربعات روی x=0..n-1؛ (شیب، عرض از مبدأ)."""
    n = len(ys)
    if n < 2:
        return 0.0, ys[0] if ys else 0.0
    xs = range(n)
    mx, my = (n - 1) / 2, mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    return slope, my - slope * mx


def forecast_next(ys: list[float]) -> float:
    """پیش‌بینی مقدار نقطهٔ بعد با رگرسیون ساده؛ هرگز منفی نیست."""
    slope, intercept = linear_fit(ys)
    return max(0.0, intercept + slope * len(ys))


__all__ = ["week_start", "weekly_series", "zscore", "linear_fit", "forecast_next", "mean", "median", "stdev"]
