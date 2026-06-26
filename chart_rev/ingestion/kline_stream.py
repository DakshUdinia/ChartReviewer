from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

import aiohttp
import websockets

from chart_rev.config import config

logger = logging.getLogger(__name__)

_STREAM_BASE = "wss://stream.binance.com:443/stream"  # 443 less likely firewalled than 9443
_BACKOFF_INIT = 5.0
_BACKOFF_MAX = 60.0


@dataclass
class KlineTick:
    symbol: str
    interval: str
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    is_final: bool
    ts: float = field(default_factory=lambda: datetime.now(timezone.utc).timestamp())

    def as_candle(self):
        from chart_rev.ingestion.ohlcv import Candle
        return Candle(time=self.time, open=self.open, high=self.high,
                      low=self.low, close=self.close, volume=self.volume)


class KlineStream:
    def __init__(self, on_kline: Callable[[KlineTick], None]) -> None:
        self._on_kline = on_kline
        self._running = False
        self._task: asyncio.Task | None = None
        self._streams: dict[str, list[str]] = {}

    def start(self, symbols: list[str] | None = None) -> None:
        if self._task and not self._task.done():
            return
        self._running = True
        self._task = asyncio.create_task(self._run(symbols))
        logger.info("KlineStream started")

    def stop(self) -> None:
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()

    async def _run(self, symbols: list[str] | None) -> None:
        tfs = config.analysis.default_timeframes
        if symbols is None:
            symbols = config.symbols

        streams = []
        for sym in symbols:
            sym_lower = sym.lower()
            for tf in tfs:
                streams.append(f"{sym_lower}@kline_{tf}")
                self._streams.setdefault(sym, []).append(tf)

        backoff = _BACKOFF_INIT
        while self._running:
            try:
                await self._connect(streams)
                backoff = _BACKOFF_INIT
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("Kline WS disconnected (%s) — retry in %.0fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, _BACKOFF_MAX)

    async def _connect(self, streams: list[str]) -> None:
        url = f"{_STREAM_BASE}?streams={'/'.join(streams)}"
        async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
            logger.debug("Kline WS connected (%d streams)", len(streams))
            async for raw in ws:
                if not self._running:
                    break
                self._handle(raw)

    def _handle(self, raw: str) -> None:
        try:
            payload = json.loads(raw).get("data", {})
            k = payload.get("k", {})
            if not k:
                return
            tick = KlineTick(
                symbol=str(k.get("s", "")),
                interval=str(k.get("i", "")),
                time=int(k.get("t", 0)),
                open=float(k.get("o", 0)),
                high=float(k.get("h", 0)),
                low=float(k.get("l", 0)),
                close=float(k.get("c", 0)),
                volume=float(k.get("v", 0)),
                is_final=bool(k.get("x", False)),
            )
            if tick.symbol and tick.interval in self._streams.get(tick.symbol, []):
                self._on_kline(tick)
        except (ValueError, KeyError, TypeError) as exc:
            logger.debug("Kline parse error: %s", exc)
