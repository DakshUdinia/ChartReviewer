from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class AnalysisStarted:
    type: ClassVar[str] = "analysis_started"
    symbols: int

    def as_dict(self) -> dict:
        return {"type": "analysis_started", "symbols": self.symbols}


@dataclass(frozen=True)
class AnalysisComplete:
    type: ClassVar[str] = "analysis_complete"
    symbols_analyzed: int
    signals_generated: int
    duration_s: float

    def as_dict(self) -> dict:
        return {
            "type": "analysis_complete",
            "symbols_analyzed": self.symbols_analyzed,
            "signals_generated": self.signals_generated,
            "duration_s": round(self.duration_s, 2),
        }


@dataclass(frozen=True)
class SignalGenerated:
    type: ClassVar[str] = "signal"
    symbol: str
    direction: str
    confidence: float
    entry: float | None
    take_profit: float | None
    stop_loss: float | None

    def as_dict(self) -> dict:
        return {
            "type": "signal",
            "symbol": self.symbol,
            "direction": self.direction,
            "confidence": round(self.confidence, 3),
            "entry": round(self.entry, 6) if self.entry else None,
            "take_profit": round(self.take_profit, 6) if self.take_profit else None,
            "stop_loss": round(self.stop_loss, 6) if self.stop_loss else None,
        }


@dataclass(frozen=True)
class LearningUpdate:
    type: ClassVar[str] = "learning"
    version: int
    total_trades: int
    adjustments: int

    def as_dict(self) -> dict:
        return {
            "type": "learning",
            "version": self.version,
            "total_trades": self.total_trades,
            "adjustments": self.adjustments,
        }


@dataclass(frozen=True)
class BacktestComplete:
    type: ClassVar[str] = "backtest_complete"
    run_id: int
    symbol: str
    win_rate: float
    profit_factor: float
    total_signals: int

    def as_dict(self) -> dict:
        return {
            "type": "backtest_complete",
            "run_id": self.run_id,
            "symbol": self.symbol,
            "win_rate": round(self.win_rate, 3),
            "profit_factor": round(self.profit_factor, 3),
            "total_signals": self.total_signals,
        }


@dataclass(frozen=True)
class StopLossUpdated:
    type: ClassVar[str] = "sl_updated"
    symbol: str
    stop_loss: float | None
    trail_pct: float

    def as_dict(self) -> dict:
        return {
            "type": "sl_updated",
            "symbol": self.symbol,
            "stop_loss": round(self.stop_loss, 6) if self.stop_loss else None,
            "trail_pct": round(self.trail_pct, 2),
        }


BotEvent = (
    AnalysisStarted
    | AnalysisComplete
    | SignalGenerated
    | LearningUpdate
    | BacktestComplete
    | StopLossUpdated
)
