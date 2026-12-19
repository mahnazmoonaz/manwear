"""«هر عدد باید به داده واقعی ارجاع داشته باشد»: عددهای متن مدل با عددهای خروجی ابزارها تطبیق داده می‌شود."""
import re
from decimal import Decimal, InvalidOperation

from app.core.text import normalize_digits

_NUM = re.compile(r"\d+(?:\.\d+)?")


def _canon(token: str) -> Decimal | None:
    try:
        return Decimal(token).normalize()
    except InvalidOperation:
        return None


def numbers_in(text: str) -> set[Decimal]:
    """عددهای یک متن؛ جداکنندهٔ هزارگان (، ٬ ,) و اعشار فارسی (٫) نرمال می‌شود."""
    t = normalize_digits(text).replace("٫", ".").replace("٬", "").replace("،", "")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    return {c for tok in _NUM.findall(t) if (c := _canon(tok)) is not None}


def collect_numbers(obj) -> set[Decimal]:
    """همهٔ عددهای داخل ساختار JSON (مقدارهای عددی و عددهای داخل رشته‌ها، مثل تاریخ)."""
    out: set[Decimal] = set()
    if isinstance(obj, bool) or obj is None:
        return out
    if isinstance(obj, (int, float, Decimal)):
        c = _canon(str(obj))
        return {c} if c is not None else out
    if isinstance(obj, str):
        return numbers_in(obj)
    if isinstance(obj, dict):
        for v in obj.values():
            out |= collect_numbers(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            out |= collect_numbers(v)
    return out


def ungrounded_numbers(text: str, tool_results: list[dict]) -> list[str]:
    """عددهای متن که در هیچ‌کدام از خروجی ابزارها نیست (مرتب‌شده)."""
    known: set[Decimal] = set()
    for r in tool_results:
        known |= collect_numbers(r)
    return sorted((format(n, "f") for n in numbers_in(text) - known), key=lambda s: (len(s), s))
