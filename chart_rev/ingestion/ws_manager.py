from __future__ import annotations

import asyncio
import json
import logging
from typing import Callable

import websockets

logger = logging.getLogger(__name__)

_ASSET_STREAMS: dict[str, str] = {
    "btc": "btcusdt@miniTicker",
    "eth": "ethusdt@miniTicker",
    "sol": "solusdt@miniTicker",
    "xrp": "xrpusdt@miniTicker",
    "doge": "dogeusdt@miniTicker",
    "bnb": "bnbusdt@miniTicker",
    "ada": "adausdt@miniTicker",
    "avax": "avaxusdt@miniTicker",
    "link": "linkusdt@miniTicker",
    "matic": "maticusdt@miniTicker",
}

_SYMBOL_TO_ASSET: dict[str, str] = {
    v.split("@")[0]: k for k, v in _ASSET_STREAMS.items()
}

_WS_BASE = "wss://stream.binance.com:443/stream"  # 443 less likely firewalled than 9443
_BACKOFF_INIT = 5.0
_BACKOFF_MAX = 60.0


class WSManager:
    def __init__(self, on_tick: Callable[[str, float], None]) -> None:
        self._on_tick = on_tick
        self._running = False
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._running = True
            self._task = asyncio.create_task(self._run())
            logger.info("WSManager started (%d assets)", len(_ASSET_STREAMS))

    def stop(self) -> None:
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()

    async def _run(self) -> None:
        backoff = _BACKOFF_INIT
        while self._running:
            try:
                await self._connect()
                backoff = _BACKOFF_INIT
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("WS disconnected (%s) — retry in %.0fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, _BACKOFF_MAX)

    async def _connect(self) -> None:
        streams = "/".join(_ASSET_STREAMS.values())
        url = f"{_WS_BASE}?streams={streams}"
        async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
            logger.debug("WS connected to %d streams", len(_ASSET_STREAMS))
            async for raw in ws:
                if not self._running:
                    break
                self._handle(raw)

    def _handle(self, raw: str) -> None:
        try:
            payload = json.loads(raw).get("data", {})
            symbol = payload.get("s", "").lower()
            price_str = payload.get("c")
            if not symbol or not price_str:
                return
            asset = _SYMBOL_TO_ASSET.get(symbol)
            if not asset:
                return
            price = float(price_str)
            if price > 0:
                self._on_tick(asset, price)
        except (ValueError, KeyError, TypeError):
            pass
