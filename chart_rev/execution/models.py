from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Order:
    symbol: str
    side: str
    price: float | None
    quantity: float
    order_type: str = "LIMIT"
    order_id: str | None = None
    status: str = "NEW"
    filled_qty: float = 0.0
    avg_price: float | None = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    error: str | None = None


@dataclass
class Position:
    symbol: str
    side: str
    entry_price: float
    quantity: float
    take_profit_price: float | None = None
    stop_loss_price: float | None = None
    take_profit_order_id: str | None = None
    stop_loss_order_id: str | None = None
    entry_order_id: str | None = None
    opened_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    closed_at: datetime | None = None
    pnl: float | None = None
    status: str = "OPEN"


@dataclass
class TradeResult:
    symbol: str
    side: str
    entry_price: float
    exit_price: float
    quantity: float
    pnl: float
    pnl_pct: float
    exit_reason: str
    duration_s: float
    entry_time: datetime
    exit_time: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
