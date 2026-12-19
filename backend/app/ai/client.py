"""کلاینت سازگار با OpenAI-API (مثلاً DeepSeek). کلید فقط از تنظیمات خوانده می‌شود و هرگز در لاگ/خطا نمی‌آید."""
from typing import Protocol

import logging

import httpx

from app.core.errors import AppError

log = logging.getLogger("manwear.ai")

# پیام فارسی برای هر کد وضعیت DeepSeek/OpenAI-سازگار؛ هیچ‌کدام کلید یا متن خطای خام سرویس را ندارد
_STATUS_HINTS = {
    400: "درخواست به سرویس هوش مصنوعی پذیرفته نشد. نام مدل (AI_MODEL) را بررسی کنید.",
    401: "کلید سرویس هوش مصنوعی (AI_API_KEY) نامعتبر است. کلید را بدون فاصله و گیومه در .env بگذارید.",
    402: "موجودی حساب سرویس هوش مصنوعی کافی نیست. حساب را شارژ کنید.",
    404: "آدرس یا نام مدل سرویس هوش مصنوعی پیدا نشد. AI_BASE_URL و AI_MODEL را بررسی کنید.",
    422: "درخواست به سرویس هوش مصنوعی پذیرفته نشد. نام مدل (AI_MODEL) را بررسی کنید.",
    429: "سرویس هوش مصنوعی فعلاً درخواست بیشتری نمی‌پذیرد. کمی بعد دوباره تلاش کنید.",
}


class LLM(Protocol):
    model: str

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """پیام assistant (dict با content و/یا tool_calls) را برمی‌گرداند."""


class AiUnavailable(AppError):
    def __init__(self, message: str = "ارتباط با سرویس هوش مصنوعی برقرار نشد. کمی بعد دوباره تلاش کنید."):
        super().__init__(502, "ai_unavailable", message)


class OpenAICompatClient:
    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 60.0):
        self._url = f"{base_url.rstrip('/')}/chat/completions"
        self._key = api_key
        self.model = model
        self._timeout = timeout

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        body: dict = {"model": self.model, "messages": messages, "temperature": 0.2}
        if tools:
            body["tools"] = tools
        try:
            resp = httpx.post(self._url, json=body, headers={"Authorization": f"Bearer {self._key}"}, timeout=self._timeout)
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            log.warning("AI service returned HTTP %s", code)
            raise AiUnavailable(_STATUS_HINTS.get(code) or (
                "سرویس هوش مصنوعی خطای داخلی داد. کمی بعد دوباره تلاش کنید." if code >= 500 else None
            ) or "درخواست به سرویس هوش مصنوعی پذیرفته نشد.") from None
        except httpx.TimeoutException:
            log.warning("AI service timeout")
            raise AiUnavailable("سرویس هوش مصنوعی در زمان مجاز پاسخ نداد. کمی بعد دوباره تلاش کنید.") from None
        except httpx.TransportError as exc:
            log.warning("AI service connection failed: %s", type(exc).__name__)
            raise AiUnavailable("اتصال سرور به سرویس هوش مصنوعی برقرار نشد (شبکه، DNS یا فیلترینگ). اتصال اینترنت سرور و AI_BASE_URL را بررسی کنید.") from None
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            log.warning("AI service returned an unreadable response")
            raise AiUnavailable("پاسخ سرویس هوش مصنوعی قابل‌خواندن نبود. AI_BASE_URL و AI_MODEL را بررسی کنید.") from None  # متن خطای اصلی نگه داشته نمی‌شود
