from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from datetime import datetime, timezone
from typing import Callable
from urllib.parse import urlencode

import aiohttp

from chart_rev.config import config, secrets
from chart_rev.execution.models import Order, Position, TradeResult

logger = logging.getLogger(__name__)

_BASE = "https://api.binance.com"


def _sign(params: dict, secret: str) -> dict:
    query = urlencode(sorted(params.items()))
    sig = hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()
    params["signature"] = sig
    return params


class BinanceExecutor:
    def __init__(self, on_trade: Callable[[TradeResult], None] | None = None) -> None:
        self._api_key = secrets.binance_api_key
        self._secret_key = secrets.binance_secret_key
        self._on_trade = on_trade
        self._positions: dict[str, Position] = {}
        self._daily_trades = 0
        self._daily_reset_ts = time.time()

    @property
    def available(self) -> bool:
        return bool(self._api_key) and bool(self._secret_key)

    @property
    def positions(self) -> list[Position]:
        return [p for p in self._positions.values() if p.status == "OPEN"]

    def has_position(self, symbol: str) -> bool:
        p = self._positions.get(symbol)
        return p is not None and p.status == "OPEN"

    def get_position(self, symbol: str) -> Position | None:
        p = self._positions.get(symbol)
        return p if p and p.status == "OPEN" else None

    def _check_daily_limit(self) -> bool:
        now = time.time()
        if now - self._daily_reset_ts > 86400:
            self._daily_trades = 0
            self._daily_reset_ts = now
        return self._daily_trades < config.execution.max_daily_trades

    async def place_order(self, symbol: str, side: str, price: float | None,
                          quantity: float) -> Order:
        if config.bot.dry_run:
            oid = f"dry_{symbol}_{side}_{int(time.time())}"
            order = Order(symbol=symbol, side=side, price=price,
                          quantity=quantity, status="FILLED",
                          order_id=oid, filled_qty=quantity,
                          avg_price=price)
            logger.info("DRY: %s %s %.4f @ %s", side, symbol, quantity, price)
            return order

        if not self.available:
            return Order(symbol=symbol, side=side, price=price,
                         quantity=quantity, status="REJECTED",
                         error="no API keys")

        if not self._check_daily_limit():
            return Order(symbol=symbol, side=side, price=price,
                         quantity=quantity, status="REJECTED",
                         error="daily trade limit")

        params = {
            "symbol": symbol,
            "side": side.upper(),
            "type": "MARKET" if price is None else "LIMIT",
            "quantity": str(quantity),
            "timestamp": int(time.time() * 1000),
        }
        if price is not None:
            params["price"] = str(price)
            params["timeInForce"] = "GTC"

        params = _sign(params, self._secret_key)
        headers = {"X-MBX-APIKEY": self._api_key}
        timeout = aiohttp.ClientTimeout(total=10)

        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(f"{_BASE}/api/v3/order",
                                        headers=headers, params=params) as resp:
                    data = await resp.json()
                    if resp.status != 200:
                        return Order(symbol=symbol, side=side,
                                     price=price, quantity=quantity,
                                     status="REJECTED",
                                     error=data.get("msg", "unknown"))
                    return Order(
                        symbol=symbol, side=side, price=price,
                        quantity=quantity, status=data.get("status", "NEW"),
                        order_id=str(data.get("orderId", "")),
                        filled_qty=float(data.get("executedQty", 0)),
                        avg_price=float(data.get("cummulativeQuoteQty", 0)) /
                        max(float(data.get("executedQty", 0)), 0.001),
                    )
        except Exception as e:
            return Order(symbol=symbol, side=side, price=price,
                         quantity=quantity, status="REJECTED",
                         error=str(e))

    async def place_oco(self, symbol: str, side: str, quantity: float,
                        price: float, stop_price: float,
                        stop_limit_price: float | None = None) -> list[Order]:
        if config.bot.dry_run:
            oid = f"oco_dry_{symbol}_{side}_{int(time.time())}"
            results = [
                Order(symbol=symbol, side=side, price=price,
                      quantity=quantity, status="NEW",
                      order_id=f"{oid}_limit"),
                Order(symbol=symbol, side="SELL" if side == "BUY" else "BUY",
                      price=stop_price, quantity=quantity,
                      status="NEW", order_id=f"{oid}_stop"),
            ]
            logger.info("DRY OCO: %s %s qty=%.4f tp=%.2f sl=%.2f",
                        side, symbol, quantity, price, stop_price)
            return results

        if not self.available or not self._check_daily_limit():
            return [Order(symbol, side, price, quantity, status="REJECTED",
                          error="unavailable")]

        params = {
            "symbol": symbol,
            "side": "SELL" if side.upper() == "BUY" else "BUY",
            "quantity": str(quantity),
            "price": str(price),
            "stopPrice": str(stop_price),
            "stopLimitPrice": str(stop_limit_price or stop_price),
            "stopLimitTimeInForce": "GTC",
            "timestamp": int(time.time() * 1000),
        }
        params = _sign(params, self._secret_key)
        headers = {"X-MBX-APIKEY": self._api_key}
        timeout = aiohttp.ClientTimeout(total=10)

        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(f"{_BASE}/api/v3/orderList/oco",
                                        headers=headers, params=params) as resp:
                    data = await resp.json()
                    if resp.status != 200:
                        return [Order(symbol, side, price, quantity,
                                      status="REJECTED",
                                      error=data.get("msg", "unknown"))]
                    orders = data.get("orders", [])
                    return [
                        Order(symbol=symbol, side=o.get("side", side),
                              price=float(o.get("price", 0)) or None,
                              quantity=quantity,
                              status=o.get("status", "NEW"),
                              order_id=str(o.get("orderListId", "")))
                        for o in orders
                    ]
        except Exception as e:
            return [Order(symbol, side, price, quantity,
                          status="REJECTED", error=str(e))]

    async def open_position(self, symbol: str, side: str,
                            entry_price: float, quantity: float,
                            tp_price: float | None = None,
                            sl_price: float | None = None) -> Position | None:
        if self.has_position(symbol):
            logger.warning("Position already open for %s", symbol)
            return None

        if len(self.positions) >= config.execution.max_open_positions:
            logger.warning("Max open positions reached")
            return None

        entry = await self.place_order(symbol, side, entry_price, quantity)
        if entry.status not in ("FILLED", "NEW"):
            logger.warning("Entry order failed for %s: %s", symbol, entry.error)
            return None

        tp_order_id = None
        sl_order_id = None
        if tp_price and sl_price and config.execution.tp_mode == "oco":
            oco_side = "SELL" if side.upper() == "BUY" else "BUY"
            oco_results = await self.place_oco(
                symbol, side, quantity, tp_price, sl_price,
            )
            for o in oco_results:
                if o.side.upper() == oco_side and o.price == tp_price:
                    tp_order_id = o.order_id
                else:
                    sl_order_id = o.order_id

        pos = Position(
            symbol=symbol, side=side.upper(),
            entry_price=entry.avg_price or entry_price,
            quantity=quantity,
            take_profit_price=tp_price,
            stop_loss_price=sl_price,
            take_profit_order_id=tp_order_id,
            stop_loss_order_id=sl_order_id,
            entry_order_id=entry.order_id,
        )
        self._positions[symbol] = pos
        self._daily_trades += 1
        logger.info("Position opened: %s %s @ %.2f qty=%.4f tp=%.2f sl=%.2f",
                    side, symbol, pos.entry_price, quantity,
                    tp_price or 0, sl_price or 0)
        return pos

    async def close_position(self, symbol: str, exit_price: float,
                             reason: str = "MANUAL") -> TradeResult | None:
        pos = self._positions.get(symbol)
        if not pos or pos.status != "OPEN":
            return None

        exit_side = "SELL" if pos.side == "BUY" else "BUY"
        exit_order = await self.place_order(symbol, exit_side, None, pos.quantity)
        if exit_order.status not in ("FILLED", "NEW"):
            logger.warning("Position close failed for %s", symbol)
            return None

        exit_px = exit_order.avg_price or exit_price
        pnl = pos.quantity * (exit_px - pos.entry_price) if pos.side == "BUY" else \
              pos.quantity * (pos.entry_price - exit_px)
        pnl_pct = (exit_px - pos.entry_price) / pos.entry_price * 100 if pos.side == "BUY" else \
                  (pos.entry_price - exit_px) / pos.entry_price * 100
        duration = (datetime.now(timezone.utc) - pos.opened_at).total_seconds()

        pos.status = "CLOSED"
        pos.closed_at = datetime.now(timezone.utc)
        pos.pnl = round(pnl, 6)

        trade = TradeResult(
            symbol=symbol, side=pos.side,
            entry_price=pos.entry_price, exit_price=exit_px,
            quantity=pos.quantity, pnl=round(pnl, 6),
            pnl_pct=round(pnl_pct, 4),
            exit_reason=reason, duration_s=round(duration, 1),
            entry_time=pos.opened_at,
        )

        if self._on_trade:
            self._on_trade(trade)

        logger.info("Position closed: %s %s pnl=%.4f (%+.2f%%) reason=%s",
                    pos.side, symbol, pnl, pnl_pct, reason)
        return trade

    async def cancel_oco(self, symbol: str, pos: Position) -> None:
        if not pos.take_profit_order_id and not pos.stop_loss_order_id:
            return
        if config.bot.dry_run:
            return
        headers = {"X-MBX-APIKEY": self._api_key}
        timeout = aiohttp.ClientTimeout(total=5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            for oid in [pos.take_profit_order_id, pos.stop_loss_order_id]:
                if oid:
                    params = {
                        "symbol": symbol,
                        "orderId": oid,
                        "timestamp": int(time.time() * 1000),
                    }
                    params = _sign(params, self._secret_key)
                    try:
                        await session.delete(f"{_BASE}/api/v3/order",
                                             headers=headers, params=params)
                    except Exception:
                        pass
