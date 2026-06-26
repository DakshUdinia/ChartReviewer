from __future__ import annotations

import logging
import time

import aiohttp

from chart_rev.ingestion.rate_limiter import limiter

logger = logging.getLogger(__name__)

COINBASE_TICKER = "https://api.exchange.coinbase.com/products"
_SYMBOLS = {
    "BTCUSDT": "BTC-USD", "ETHUSDT": "ETH-USD", "SOLUSDT": "SOL-USD",
    "XRPUSDT": "XRP-USD", "DOGEUSDT": "DOGE-USD", "BNBUSDT": "BNB-USD",
    "ADAUSDT": "ADA-USD", "AVAXUSDT": "AVAX-USD", "LINKUSDT": "LINK-USD",
    "MATICUSDT": "MATIC-USD",
}


class CoinbaseSource:
    def __init__(self, cache_ttl: float = 2.0) -> None:
        self._cache: dict[str, tuple[float, float]] = {}
        self._ttl = cache_ttl
        self._limiter = limiter("coinbase", 300)

    async def get_spot(self, symbol: str) -> float | None:
        coinbase_pair = _SYMBOLS.get(symbol)
        if not coinbase_pair:
            return None
        now = time.time()
        cached = self._cache.get(symbol)
        if cached and now - cached[0] < self._ttl:
            return cached[1]
        try:
            await self._limiter.acquire("coinbase")
            timeout = aiohttp.ClientTimeout(total=6)
            url = f"{COINBASE_TICKER}/{coinbase_pair}/ticker"
            async with aiohttp.ClientSession(timeout=timeout) as s:
                async with s.get(url) as r:
                    if r.status != 200:
                        return cached[1] if cached else None
                    data = await r.json()
            price = float(data["price"])
            self._cache[symbol] = (now, price)
            return price
        except Exception:
            logger.debug("Coinbase spot fetch failed for %s", symbol)
            return cached[1] if cached else None
