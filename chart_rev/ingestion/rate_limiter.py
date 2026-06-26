from __future__ import annotations

import asyncio
import time


class RateLimiter:
    def __init__(self, max_per_minute: int = 1200) -> None:
        self._max = max_per_minute
        self._tokens = float(max_per_minute)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, source: str = "") -> None:
        while True:
            async with self._lock:
                self._refill()
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
            await asyncio.sleep(0.1)

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        rate = self._max / 60.0
        self._tokens = min(float(self._max), self._tokens + elapsed * rate)
        self._last_refill = now


_instances: dict[str, RateLimiter] = {}


def limiter(source: str = "default", max_per_minute: int = 1200) -> RateLimiter:
    if source not in _instances:
        _instances[source] = RateLimiter(max_per_minute)
    return _instances[source]
