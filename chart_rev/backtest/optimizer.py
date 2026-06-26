from __future__ import annotations

import asyncio
import itertools
import logging
from dataclasses import dataclass, field
from typing import Any

from chart_rev.backtest.runner import BacktestRunner, BacktestRunResult

logger = logging.getLogger(__name__)


@dataclass
class OptimizationResult:
    symbol: str
    best_params: dict
    best_metrics: dict
    all_runs: list[dict] = field(default_factory=list)
    total_runs: int = 0


class ParameterOptimizer:
    def __init__(self) -> None:
        self.runner = BacktestRunner()

    async def optimize(self, symbol: str, start: str, end: str,
                       param_grid: dict[str, list[Any]]) -> OptimizationResult:
        keys = list(param_grid.keys())
        values = list(param_grid.values())
        combinations = list(itertools.product(*values))

        result = OptimizationResult(symbol=symbol)
        result.total_runs = len(combinations)

        best_score = -float("inf")
        best_params = {}
        best_metrics = {}

        for combo in combinations:
            params = dict(zip(keys, combo))
            try:
                run_result = await self.runner.run(
                    symbol=symbol,
                    start=start,
                    end=end,
                    interval="5m",
                    learning_passes=1,
                )
            except Exception as e:
                logger.warning("Optimization run failed for %s: %s", params, e)
                continue

            metrics = run_result.metrics
            score = (
                metrics.win_rate * 0.3
                + min(metrics.profit_factor, 5.0) / 5.0 * 0.3
                + min(metrics.sharpe_ratio, 3.0) / 3.0 * 0.2
                + (1.0 - min(metrics.max_drawdown_pct / 50.0, 1.0)) * 0.2
            )

            run_data = {
                "params": params,
                "score": round(score, 4),
                "win_rate": metrics.win_rate,
                "profit_factor": metrics.profit_factor,
                "sharpe": metrics.sharpe_ratio,
                "max_dd": metrics.max_drawdown_pct,
                "total_trades": metrics.total_trades,
            }
            result.all_runs.append(run_data)

            if score > best_score and metrics.total_trades >= 10:
                best_score = score
                best_params = params
                best_metrics = run_data

        result.best_params = best_params
        result.best_metrics = best_metrics
        result.all_runs.sort(key=lambda r: r["score"], reverse=True)

        logger.info("Optimization complete for %s: best score=%.4f params=%s",
                     symbol, best_score, best_params)
        return result
