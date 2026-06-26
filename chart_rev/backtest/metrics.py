from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class BacktestMetrics:
    total_signals: int = 0
    total_trades: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float = 0.0
    profit_factor: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown_pct: float = 0.0
    avg_rr: float = 0.0
    avg_pnl_pct: float = 0.0
    total_pnl_pct: float = 0.0
    avg_bars_held: float = 0.0
    profit_factor_log: str = ""


class MetricsCalculator:

    @staticmethod
    def compute(trades: list[dict]) -> BacktestMetrics:
        m = BacktestMetrics()
        m.total_signals = len(trades)
        m.total_trades = len(trades)

        wins = [t for t in trades if t.get("pnl_pct", 0) > 0]
        losses = [t for t in trades if t.get("pnl_pct", 0) < 0]
        m.wins = len(wins)
        m.losses = len(losses)
        m.win_rate = round(m.wins / m.total_trades, 4) if m.total_trades > 0 else 0.0

        gross_profit = sum(t.get("pnl_pct", 0) for t in wins) if wins else 0.0
        gross_loss = abs(sum(t.get("pnl_pct", 0) for t in losses)) if losses else 1.0
        m.profit_factor = round(gross_profit / gross_loss, 3) if gross_loss > 0 else 0.0

        returns = [t.get("pnl_pct", 0) / 100.0 for t in trades]
        if len(returns) > 1:
            std = float(np.std(returns, ddof=1))
            mean_ret = float(np.mean(returns))
            m.sharpe_ratio = round(mean_ret / std * np.sqrt(365) if std > 0 else 0.0, 3)

        equity_curve = []
        running = 0.0
        for t in trades:
            running += t.get("pnl_pct", 0) if t.get("outcome") != "open" else 0
            equity_curve.append(running)

        if len(equity_curve) > 1:
            arr = np.array(equity_curve, dtype=float)
            peak = np.maximum.accumulate(arr)
            dd = (peak - arr) / (peak + 1e-10)
            m.max_drawdown_pct = round(float(np.max(dd)) * 100, 2)

        rr_values = []
        for t in trades:
            risk = t.get("risk_abs", 0)
            if risk <= 0:
                continue
            if t.get("outcome") in ("hit_tp1", "hit_tp2"):
                reward = t.get("reward_abs", 0)
                rr_values.append(reward / risk if risk > 0 else 0)
            elif t.get("outcome") == "hit_sl":
                rr_values.append(-1.0)
        m.avg_rr = round(float(np.mean(rr_values)), 3) if rr_values else 0.0

        pnl_values = [t.get("pnl_pct", 0) for t in trades if t.get("pnl_pct") is not None]
        m.avg_pnl_pct = round(float(np.mean(pnl_values)), 3) if pnl_values else 0.0
        m.total_pnl_pct = round(sum(pnl_values), 2)

        bars = [t.get("bars_held", 0) for t in trades if t.get("bars_held") is not None]
        m.avg_bars_held = round(float(np.mean(bars)), 1) if bars else 0.0

        return m
