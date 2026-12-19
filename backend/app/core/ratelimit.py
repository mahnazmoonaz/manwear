"""محدودکنندهٔ ورود ناموفق (درون‌حافظه، پنجرهٔ لغزان).

با یک worker از uvicorn (تنظیم پیش‌فرض Docker) درست کار می‌کند. اگر چند worker بالا می‌آید،
شمارنده‌ها بین آن‌ها مشترک نیست و باید به ذخیرهٔ مشترک منتقل شود.
"""
import math
import threading
import time
from collections import defaultdict, deque


class LoginLimiter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._fails: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, key: str, window: float) -> deque[float]:
        q = self._fails[key]
        cutoff = self._clock() - window
        while q and q[0] <= cutoff:
            q.popleft()
        if not q:
            self._fails.pop(key, None)
            return deque()
        return q

    def retry_after(self, keys_limits: list[tuple[str, int]], window: float) -> int:
        """اگر یکی از کلیدها از سقف گذشته باشد، ثانیه‌های باقی‌مانده تا آزاد شدن؛ وگرنه ۰."""
        with self._lock:
            wait = 0.0
            for key, limit in keys_limits:
                q = self._prune(key, window)
                if len(q) >= limit:
                    wait = max(wait, q[0] + window - self._clock())
            return math.ceil(wait) if wait > 0 else 0

    def record_failure(self, keys: list[str]) -> None:
        with self._lock:
            now = self._clock()
            for key in keys:
                self._fails[key].append(now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._fails.clear()


login_limiter = LoginLimiter()


# سقف تعداد پرسش به دستیار برای هر کاربر در ساعت (کنترل هزینه)؛ از همان پنجرهٔ لغزان استفاده می‌کند
ask_limiter = LoginLimiter()
