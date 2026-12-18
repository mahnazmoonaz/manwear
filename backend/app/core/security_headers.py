"""هدرهای امنیتی پایه روی همهٔ پاسخ‌های API (HSTS و CSP صفحه‌ها در nginx گذاشته می‌شود)."""
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_BASE = {
    b"x-content-type-options": b"nosniff",
    b"x-frame-options": b"DENY",
    b"referrer-policy": b"no-referrer",
    b"permissions-policy": b"camera=(), microphone=(), geolocation=()",
    b"cross-origin-resource-policy": b"same-origin",
}


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() not in _BASE and k.lower() != b"cache-control"]
                headers += list(_BASE.items())
                headers.append((b"cache-control", b"no-store"))  # پاسخ‌ها شامل داده کسب‌وکار است؛ کش نشود
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_with_headers)
