from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone


logger = logging.getLogger(__name__)


@dataclass
class SymbolContext:
    symbol: str
    active: bool = True
    last_analysis_ts: datetime | None = None
    last_candle_close: float | None = None
    last_spot: float | None = None
    current_signal: dict | None = None
    candle_counts: dict[str, int] = field(default_factory=dict)


class SymbolStore:
    def __init__(self, symbols: list[str]) -> None:
        self._symbols: dict[str, SymbolContext] = {
            s: SymbolContext(symbol=s) for s in symbols
        }

    @property
    def active_symbols(self) -> list[str]:
        return [s for s, ctx in self._symbols.items() if ctx.active]

    def get(self, symbol: str) -> SymbolContext | None:
        return self._symbols.get(symbol)

    def set_signal(self, symbol: str, signal: dict) -> None:
        ctx = self._symbols.get(symbol)
        if ctx:
            ctx.current_signal = signal
            ctx.last_analysis_ts = datetime.now(timezone.utc)
