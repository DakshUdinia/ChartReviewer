from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


@dataclass
class OutcomeRecord:
    signal_id: int | None = None
    symbol: str = ""
    direction: str = ""
    entry_price: float = 0.0
    take_profit_1: float | None = None
    take_profit_2: float | None = None
    stop_loss: float | None = None
    outcome: str = "open"  # hit_tp1 / hit_tp2 / hit_sl / expired / open
    exit_price: float | None = None
    pnl_pct: float | None = None
    hit_time_s: float | None = None
    max_favorable_excursion: float | None = None
    max_adverse_excursion: float | None = None
    market_regime: str = "unknown"
    ts_entry: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ts_exit: datetime | None = None


class OutcomeRecorder:
    def __init__(self) -> None:
        self._outcomes: list[OutcomeRecord] = []

    @property
    def total(self) -> int:
        return len(self._outcomes)

    def record(self, outcome: OutcomeRecord) -> None:
        self._outcomes.append(outcome)
        logger.debug("Outcome recorded: %s %s -> %s (pnl=%s)",
                     outcome.symbol, outcome.direction, outcome.outcome,
                     f"{outcome.pnl_pct:.1f}%" if outcome.pnl_pct else "N/A")

    def get_symbol_outcomes(self, symbol: str) -> list[OutcomeRecord]:
        return [o for o in self._outcomes if o.symbol == symbol]

    def get_resolved(self) -> list[OutcomeRecord]:
        return [o for o in self._outcomes if o.outcome != "open"]

    def get_recent(self, n: int = 50) -> list[OutcomeRecord]:
        return self._outcomes[-n:]

    def clear(self) -> None:
        self._outcomes.clear()

    def summary(self) -> dict:
        resolved = self.get_resolved()
        if not resolved:
            return {"total": 0, "win_rate": 0.0, "avg_rr": 0.0, "avg_pnl_pct": 0.0}

        wins = [o for o in resolved if o.outcome in ("hit_tp1", "hit_tp2")]
        losses = [o for o in resolved if o.outcome == "hit_sl"]

        win_rate = len(wins) / len(resolved) if resolved else 0.0
        pnl_values = [o.pnl_pct or 0.0 for o in resolved if o.pnl_pct is not None]
        avg_pnl = sum(pnl_values) / len(pnl_values) if pnl_values else 0.0

        rr_values = []
        for r in resolved:
            if r.entry_price and r.stop_loss:
                risk = abs(r.entry_price - r.stop_loss)
                if r.outcome == "hit_tp1" and r.take_profit_1:
                    rr = abs(r.take_profit_1 - r.entry_price) / risk if risk > 0 else 0
                    rr_values.append(rr)
                elif r.outcome == "hit_tp2" and r.take_profit_2:
                    rr = abs(r.take_profit_2 - r.entry_price) / risk if risk > 0 else 0
                    rr_values.append(rr)
                elif r.outcome == "hit_sl":
                    rr_values.append(-1.0)

        avg_rr = sum(rr_values) / len(rr_values) if rr_values else 0.0

        return {
            "total": len(resolved),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": round(win_rate, 3),
            "avg_pnl_pct": round(avg_pnl, 3),
            "avg_rr": round(avg_rr, 3),
        }
