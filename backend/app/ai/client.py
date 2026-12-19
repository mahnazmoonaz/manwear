"""کلاینت سازگار با OpenAI-API (مثلاً DeepSeek). کلید فقط از تنظیمات خوانده می‌شود و هرگز در لاگ/خطا نمی‌آید."""
from typing import Protocol

import httpx

from app.core.errors import AppError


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
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            raise AiUnavailable() from None  # متن خطای اصلی (ممکن است هدرها را داشته باشد) نگه داشته نمی‌شود
