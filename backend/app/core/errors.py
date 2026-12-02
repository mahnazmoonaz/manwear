"""خطاهای یکدست API: همیشه JSON با code و message فارسی."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.headers = headers


_HTTP_MESSAGES = {
    401: ("unauthorized", "احراز هویت لازم است."),
    403: ("forbidden", "شما اجازه انجام این کار را ندارید."),
    404: ("not_found", "مورد درخواستی پیدا نشد."),
    405: ("method_not_allowed", "این روش برای این آدرس مجاز نیست."),
}

_VALIDATION_MESSAGES = {
    "missing": "این فیلد الزامی است.",
    "string_too_short": "مقدار واردشده کوتاه‌تر از حد مجاز است.",
    "string_too_long": "مقدار واردشده بلندتر از حد مجاز است.",
    "string_pattern_mismatch": "قالب مقدار واردشده درست نیست.",
    "int_parsing": "یک عدد صحیح معتبر وارد کنید.",
    "int_type": "یک عدد صحیح معتبر وارد کنید.",
    "greater_than_equal": "مقدار واردشده کمتر از حد مجاز است.",
    "less_than_equal": "مقدار واردشده بیشتر از حد مجاز است.",
    "datetime_parsing": "تاریخ و زمان معتبر نیست.",
    "datetime_from_date_parsing": "تاریخ و زمان معتبر نیست.",
    "extra_forbidden": "این فیلد مجاز نیست.",
    "greater_than": "مقدار باید بزرگ‌تر از صفر باشد.",
    "less_than": "مقدار واردشده بیشتر از حد مجاز است.",
    "decimal_parsing": "یک عدد معتبر وارد کنید.",
    "decimal_type": "یک عدد معتبر وارد کنید.",
    "decimal_max_digits": "تعداد ارقام عدد بیشتر از حد مجاز است.",
    "decimal_whole_digits": "تعداد ارقام عدد بیشتر از حد مجاز است.",
    "decimal_max_places": "تعداد ارقام اعشار بیشتر از حد مجاز است.",
    "bool_parsing": "مقدار باید درست یا نادرست باشد.",
    "bool_type": "مقدار باید درست یا نادرست باشد.",
    "string_type": "مقدار باید متن باشد.",
    "date_parsing": "تاریخ معتبر نیست.",
    "date_from_datetime_parsing": "تاریخ معتبر نیست.",
    "date_type": "تاریخ معتبر نیست.",
    "too_short": "تعداد موارد کمتر از حد مجاز است.",
    "too_long": "تعداد موارد بیشتر از حد مجاز است.",
    "list_type": "فهرست معتبر وارد کنید.",
}


def _json(status_code: int, code: str, message: str, headers=None, **extra) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"code": code, "message": message, **extra}, headers=headers
    )


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return _json(exc.status_code, exc.code, exc.message, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError):
        details = [
            {
                "field": ".".join(str(x) for x in err["loc"][1:]),
                "message": _VALIDATION_MESSAGES.get(err["type"], "مقدار نامعتبر است."),
            }
            for err in exc.errors()
        ]
        return _json(422, "validation_error", "داده‌های ورودی نامعتبر است.", details=details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException):
        code, message = _HTTP_MESSAGES.get(exc.status_code, ("http_error", "خطا در پردازش درخواست."))
        return _json(exc.status_code, code, message, exc.headers)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        return _json(500, "internal_error", "خطای داخلی سرور.")
