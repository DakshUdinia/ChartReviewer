from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field

import aiohttp

from chart_rev.ingestion.rate_limiter import limiter
from chart_rev.constants import TIMEFRAMES, TF_MINUTES, DEFAULT_LOOKBACK_CANDLES

logger = logging.getLogger(__name__)

BINANCE_BASE = "https://api.binance.com"

BINANCE_INTERVAL_MAP = {
    "1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "4h", "1d": "1d",
}


@dataclass
class Candle:
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float

    def as_dict(self) -> dict:
        return {
            "time": self.time,
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }


@dataclass
class OHLCVResult:
    symbol: str
    interval: str
    candles: list[Candle] = field(default_factory=list)
    error: str | None = None


class OHLCVFeed:
    def __init__(self) -> None:
        self._cache: dict[str, tuple[float, list[Candle]]] = {}
        self._cache_ttl = 30
        self._limiter = limiter("binance_ohlcv", 1200)

    async def get_candles(
        self, symbol: str, interval: str = "5m", limit: int | None = None
    ) -> OHLCVResult:
        if interval not in BINANCE_INTERVAL_MAP:
            return OHLCVResult(symbol, interval, error=f"unsupported interval: {interval}")
        if limit is None:
            limit = DEFAULT_LOOKBACK_CANDLES.get(interval, 96)

        cache_key = f"{symbol}:{interval}:{limit}"
        now = time.monotonic()
        cached = self._cache.get(cache_key)
        if cached and now - cached[0] < self._cache_ttl:
            return OHLCVResult(symbol, interval, candles=cached[1])

        url = f"{BINANCE_BASE}/api/v3/klines"
        params = {
            "symbol": symbol,
            "interval": BINANCE_INTERVAL_MAP[interval],
            "limit": str(limit),
        }
        try:
            await self._limiter.acquire("binance_ohlcv")
            timeout = aiohttp.ClientTimeout(total=15)
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.get(url, params=params) as resp:
                    resp.raise_for_status()
                    raw = await resp.json()
        except Exception as e:
            logger.warning("OHLCV fetch failed for %s %s: %s", symbol, interval, e)
            return OHLCVResult(symbol, interval, error=str(e))

        candles = [
            Candle(
                time=int(c[0]),
                open=float(c[1]),
                high=float(c[2]),
                low=float(c[3]),
                close=float(c[4]),
                volume=float(c[5]),
            )
            for c in raw
        ]
        self._cache[cache_key] = (now, candles)
        return OHLCVResult(symbol, interval, candles=candles)

    async def get_multi_timeframe(
        self, symbol: str, timeframes: list[str] | None = None
    ) -> dict[str, OHLCVResult]:
        if timeframes is None:
            timeframes = TIMEFRAMES
        import asyncio
        results = await asyncio.gather(
            *(self.get_candles(symbol, tf) for tf in timeframes),
            return_exceptions=True,
        )
        return {
            tf: r for tf, r in zip(timeframes, results)
            if isinstance(r, OHLCVResult) and not r.error
        }

    def clear_cache(self) -> None:
        self._cache.clear()
