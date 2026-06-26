from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import aiohttp
import websockets

from chart_rev.config import config

_BACKOFF_INIT = 5.0
_BACKOFF_MAX = 60.0

logger = logging.getLogger(__name__)

_DEPTH_BASE = "wss://stream.binance.com:443/stream"  # try 443 first; less likely firewalled


@dataclass
class OrderBookSnapshot:
    symbol: str
    bids: list[list[float]]
    asks: list[list[float]]
    bid_volume: float
    ask_volume: float
    imbalance: float
    spread_pct: float
    mid_price: float
    ts: float = field(default_factory=time.time)


@dataclass
class MicroStructureSnapshot:
    symbol: str
    tick_direction: int
    tick_surge: bool
    cumulative_volume_delta: float
    order_book: OrderBookSnapshot | None
    ts: float = field(default_factory=time.time)


class MicroStructureFeed:
    def __init__(self, on_update: Callable[[MicroStructureSnapshot], None]) -> None:
        self._on_update = on_update
        self._running = False
        self._tasks: list[asyncio.Task] = []

        self._prev_prices: dict[str, float] = {}
        self._tick_direction: dict[str, int] = {}
        self._cvd: dict[str, float] = {}
        self._trades: dict[str, deque] = {}

    def start(self, symbols: list[str] | None = None) -> None:
        if self._running:
            return
        self._running = True
        if symbols is None:
            symbols = config.symbols
        for sym in symbols:
            self._cvd.setdefault(sym, 0.0)
            self._trades.setdefault(sym, deque(maxlen=100))
        self._tasks.append(asyncio.create_task(self._run_depth(symbols)))
        self._tasks.append(asyncio.create_task(self._run_trades(symbols)))
        logger.info("MicroStructureFeed started (%d symbols)", len(symbols))

    def stop(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()

    async def _run_depth(self, symbols: list[str]) -> None:
        streams = [f"{s.lower()}@depth{config.microstructure.order_book_depth}@100ms" for s in symbols]
        backoff = _BACKOFF_INIT
        while self._running:
            try:
                url = f"{_DEPTH_BASE}?streams={'/'.join(streams)}"
                async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                    logger.debug("Depth WS connected (%d streams)", len(streams))
                    async for raw in ws:
                        if not self._running:
                            break
                        self._handle_depth(raw)
                backoff = _BACKOFF_INIT
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("Depth WS: %s — retry %.0fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, _BACKOFF_MAX)

    async def _run_trades(self, symbols: list[str]) -> None:
        streams = [f"{s.lower()}@aggTrade" for s in symbols]
        backoff = _BACKOFF_INIT
        while self._running:
            try:
                url = f"{_DEPTH_BASE}?streams={'/'.join(streams)}"
                async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
                    logger.debug("Trade WS connected (%d streams)", len(streams))
                    async for raw in ws:
                        if not self._running:
                            break
                        self._handle_trade(raw)
                backoff = _BACKOFF_INIT
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.warning("Trade WS: %s — retry %.0fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    def _handle_depth(self, raw: str) -> None:
        try:
            payload = json.loads(raw).get("data", {})
            symbol = payload.get("s", "")
            if not symbol:
                return

            bids_raw = payload.get("b", [])
            asks_raw = payload.get("a", [])

            bids = [[float(p), float(q)] for p, q in bids_raw]
            asks = [[float(p), float(q)] for p, q in asks_raw]

            bid_vol = sum(q for _, q in bids)
            ask_vol = sum(q for _, q in asks)
            imbalance = (bid_vol / ask_vol) if ask_vol > 0 else float("inf")
            best_bid = bids[0][0] if bids else 0.0
            best_ask = asks[0][0] if asks else 0.0
            mid = (best_bid + best_ask) / 2 if best_bid and best_ask else 0.0
            spread_pct = (best_ask - best_bid) / mid * 100 if mid > 0 else 0.0

            ob = OrderBookSnapshot(
                symbol=symbol, bids=bids, asks=asks,
                bid_volume=bid_vol, ask_volume=ask_vol,
                imbalance=imbalance, spread_pct=spread_pct,
                mid_price=mid,
            )
            self._emit(symbol, ob)
        except Exception as exc:
            logger.debug("Depth parse error: %s", exc)

    def _handle_trade(self, raw: str) -> None:
        try:
            payload = json.loads(raw).get("data", {})
            symbol = payload.get("s", "")
            price = float(payload.get("p", 0))
            qty = float(payload.get("q", 0))
            is_maker = payload.get("m", False)

            if not symbol or price <= 0:
                return

            prev = self._prev_prices.get(symbol)
            if prev is not None:
                direction = 1 if price > prev else (-1 if price < prev else 0)
                self._tick_direction[symbol] = direction
            self._prev_prices[symbol] = price

            delta = -qty if is_maker else qty
            self._cvd[symbol] = self._cvd.get(symbol, 0.0) + delta

            self._trades[symbol].append({
                "price": price, "qty": qty, "is_maker": is_maker,
                "ts": time.time(),
            })
        except Exception as exc:
            logger.debug("Trade parse error: %s", exc)

    def _emit(self, symbol: str, ob: OrderBookSnapshot | None) -> None:
        direction = self._tick_direction.get(symbol, 0)
        cvd = self._cvd.get(symbol, 0.0)

        surge = False
        trades = self._trades.get(symbol, deque())
        if len(trades) >= 3:
            recent = list(trades)[-3:]
            prices = [t["price"] for t in recent]
            if len(prices) >= 2:
                change_pct = abs(prices[-1] - prices[0]) / prices[0] * 100
                surge = change_pct > config.microstructure.tick_surge_pct

        snap = MicroStructureSnapshot(
            symbol=symbol, tick_direction=direction,
            tick_surge=surge, cumulative_volume_delta=cvd,
            order_book=ob,
        )
        self._on_update(snap)
