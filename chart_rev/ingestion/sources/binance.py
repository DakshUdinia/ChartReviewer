from __future__ import annotations

import logging
import time

import aiohttp

from chart_rev.ingestion.rate_limiter import limiter

logger = logging.getLogger(__name__)

BINANCE_TICKER = "https://api.binance.com/api/v3/ticker/price"
_SYMBOLS = {
    "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT",
    "BNBUSDT", "ADAUSDT", "AVAXUSDT", "LINKUSDT", "MATICUSDT",
}


class BinanceSource:
    def __init__(self, cache_ttl: float = 2.0) -> None:
        self._cache: dict[str, tuple[float, float]] = {}
        self._ttl = cache_ttl
        self._limiter = limiter("binance", 1200)

    async def get_spot(self, symbol: str) -> float | None:
        if symbol not in _SYMBOLS:
            return None
        now = time.time()
        cached = self._cache.get(symbol)
        if cached and now - cached[0] < self._ttl:
            return cached[1]
        try:
            await self._limiter.acquire("binance")
            timeout = aiohttp.ClientTimeout(total=6)
            async with aiohttp.ClientSession(timeout=timeout) as s:
                async with s.get(BINANCE_TICKER, params={"symbol": symbol}) as r:
                    if r.status != 200:
                        return cached[1] if cached else None
                    data = await r.json()
            price = float(data["price"])
            self._cache[symbol] = (now, price)
            return price
        except Exception:
            logger.debug("Binance spot fetch failed for %s", symbol)
            return cached[1] if cached else None
