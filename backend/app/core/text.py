"""ابزارهای متنی مشترک."""

_FA = "۰۱۲۳۴۵۶۷۸۹"
_AR = "٠١٢٣٤٥٦٧٨٩"
_TABLE = {ord(c): str(i) for i, c in enumerate(_FA)} | {ord(c): str(i) for i, c in enumerate(_AR)}


def normalize_digits(value: str) -> str:
    """ارقام فارسی و عربی را به لاتین تبدیل می‌کند (برای تلفن، sku و ...)."""
    return value.translate(_TABLE)
