from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from chart_rev.backtest.metrics import BacktestMetrics, MetricsCalculator
from chart_rev.config import config
from chart_rev.ingestion.ohlcv import OHLCVFeed, Candle
from chart_rev.signals.generator import SignalGenerator
from chart_rev.signals.learning.outcome import OutcomeRecord
from chart_rev.signals.learning.registry import ParamRegistry
from chart_rev.signals.learning.tuner import ParameterTuner
from chart_rev.signals.ta_sl import TASLGenerator

logger = logging.getLogger(__name__)


@dataclass
class BacktestRunResult:
    symbol: str
    start: str
    end: str
    total_candles: int = 0
    signals_generated: int = 0
    trades_executed: int = 0
    metrics: BacktestMetrics = field(default_factory=BacktestMetrics)
    trades: list[dict] = field(default_factory=list)
    param_history: list[dict] = field(default_factory=list)
    learning_passes: int = 0
    errors: list[str] = field(default_factory=list)


class BacktestRunner:
    def __init__(self) -> None:
        self.ohlcv = OHLCVFeed()
        self.generator = SignalGenerator()
        self.ta_sl = TASLGenerator()
        self.metrics = MetricsCalculator()

    async def run(self, symbol: str, start: str, end: str,
                  interval: str = "5m",
                  learning_passes: int | None = None) -> BacktestRunResult:
        result = BacktestRunResult(symbol=symbol, start=start, end=end)

        if learning_passes is None:
            learning_passes = config.learning.backtest_learning_passes

        ohlcv_result = await self.ohlcv.get_candles(symbol, interval, limit=10000)
        if ohlcv_result.error or not ohlcv_result.candles:
            result.errors.append(f"no candle data: {ohlcv_result.error}")
            return result

        candles = [
            c for c in ohlcv_result.candles
            if start <= datetime.utcfromtimestamp(c.time / 1000).strftime("%Y-%m-%d") <= end
        ]
        if not candles:
            result.errors.append("no candles in date range")
            return result

        slider = _CandleSlider(candles)
        result.total_candles = len(candles)

        registry = ParamRegistry()
        tuner = ParameterTuner()
        trades: list[dict] = []

        for pass_num in range(1, learning_passes + 1):
            slider.reset()
            pass_trades: list[dict] = []
            outcomes: list[OutcomeRecord] = []
            params = registry.current()

            while slider.has_next():
                batch = slider.next_chunk(100)
                if len(batch) < 50:
                    break
                last = batch[-1]
                mid = (last.high + last.low) / 2
                atr = self._estimate_atr(batch)

                direction = self._simple_direction(batch)
                if direction == "NEUTRAL" or mid <= 0 or atr is None:
                    continue

                ta_sl = self.ta_sl.compute(
                    current_price=mid,
                    direction=direction,
                    atr=atr,
                    indicators={},
                    trendline_result=None,
                    pattern_result=None,
                    params=params,
                )

                if ta_sl.confidence < 0.4:
                    continue

                outcome, exit_price, bars_held = self._simulate_trade(
                    batch, slider.get_remaining()[:100],
                    direction.upper(), mid, ta_sl.take_profit_1,
                    ta_sl.take_profit_2, ta_sl.stop_loss
                )

                pnl_pct = 0.0
                risk_abs = abs(mid - (ta_sl.stop_loss or mid))
                reward_abs = abs((ta_sl.take_profit_1 or mid) - mid)

                if outcome == "hit_tp1":
                    pnl_pct = (ta_sl.take_profit_1 - mid) / mid * 100 if direction == "BUY" else (mid - ta_sl.take_profit_1) / mid * 100
                elif outcome == "hit_tp2":
                    tp2 = ta_sl.take_profit_2 or ta_sl.take_profit_1 or mid
                    pnl_pct = (tp2 - mid) / mid * 100 if direction == "BUY" else (mid - tp2) / mid * 100
                elif outcome == "hit_sl":
                    sl = ta_sl.stop_loss or mid
                    pnl_pct = (sl - mid) / mid * 100 if direction == "BUY" else (mid - sl) / mid * 100
                    pnl_pct = -abs(pnl_pct)

                trade = {
                    "timestamp": datetime.utcfromtimestamp(last.time / 1000).isoformat(),
                    "direction": direction,
                    "entry": mid,
                    "take_profit_1": ta_sl.take_profit_1,
                    "take_profit_2": ta_sl.take_profit_2,
                    "stop_loss": ta_sl.stop_loss,
                    "outcome": outcome,
                    "exit_price": exit_price,
                    "pnl_pct": pnl_pct,
                    "bars_held": bars_held,
                    "risk_abs": risk_abs,
                    "reward_abs": reward_abs,
                    "confidence": ta_sl.confidence,
                    "rr": round(reward_abs / risk_abs, 2) if risk_abs > 0 else 0.0,
                }
                pass_trades.append(trade)

                outcome_record = OutcomeRecord(
                    symbol=symbol,
                    direction=direction,
                    entry_price=mid,
                    take_profit_1=ta_sl.take_profit_1,
                    take_profit_2=ta_sl.take_profit_2,
                    stop_loss=ta_sl.stop_loss,
                    outcome=outcome,
                    exit_price=exit_price,
                    pnl_pct=pnl_pct,
                    hit_time_s=bars_held * 300,
                )
                outcomes.append(outcome_record)

            metrics = self.metrics.compute(pass_trades)
            result.param_history.append({
                "pass": pass_num,
                "params": dict(params),
                "metrics": {
                    "total_signals": metrics.total_signals,
                    "win_rate": metrics.win_rate,
                    "profit_factor": metrics.profit_factor,
                    "sharpe": metrics.sharpe_ratio,
                    "max_dd": metrics.max_drawdown_pct,
                },
            })

            if pass_num < learning_passes:
                adj = tuner.compute_adjustments(outcomes, params)
                if adj:
                    registry.apply(adj)
                    result.learning_passes += 1

        trades.sort(key=lambda t: t["timestamp"])
        result.trades = trades
        result.trades_executed = len(trades)
        result.signals_generated = len(trades)
        result.metrics = self.metrics.compute(trades)

        return result

    def _estimate_atr(self, candles: list[Candle]) -> float | None:
        if len(candles) < 14:
            return None
        trs = []
        for i in range(1, 14):
            h, lo, pc = candles[-i].high, candles[-i].low, candles[-i - 1].close
            trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
        return sum(trs) / len(trs) if trs else None

    def _simple_direction(self, candles: list[Candle]) -> str:
        if len(candles) < 10:
            return "NEUTRAL"
        recent = candles[-10:]
        closes = [c.close for c in recent]
        ema9 = sum(closes[-9:]) / 9
        ema21 = sum(closes[-5:]) / 5
        mom = (closes[-1] - closes[0]) / closes[0] if closes[0] else 0
        if ema9 > ema21 and mom > 0.005:
            return "BUY"
        elif ema9 < ema21 and mom < -0.005:
            return "SELL"
        return "NEUTRAL"

    def _simulate_trade(self, entry_batch: list[Candle], future: list[Candle],
                        direction: str, entry: float,
                        tp1: float | None, tp2: float | None,
                        sl: float | None) -> tuple[str, float | None, int]:
        for bar_count, c in enumerate(future, 1):
            if direction == "BUY":
                if tp1 and c.high >= tp1:
                    return ("hit_tp1", tp1, bar_count)
                if tp2 and c.high >= tp2:
                    return ("hit_tp2", tp2, bar_count)
                if sl and c.low <= sl:
                    return ("hit_sl", sl, bar_count)
            else:
                if tp1 and c.low <= tp1:
                    return ("hit_tp1", tp1, bar_count)
                if tp2 and c.low <= tp2:
                    return ("hit_tp2", tp2, bar_count)
                if sl and c.high >= sl:
                    return ("hit_sl", sl, bar_count)

        last = future[-1] if future else entry_batch[-1]
        exit_px = last.close if hasattr(last, 'close') else last['close']
        return ("expired", exit_px, len(future))


class _CandleSlider:
    def __init__(self, candles: list[Candle], chunk_size: int = 100) -> None:
        self._all = candles
        self._chunk_size = chunk_size
        self._pos = 0

    def reset(self) -> None:
        self._pos = 0

    def has_next(self) -> bool:
        return self._pos < len(self._all)

    def next_chunk(self, size: int | None = None) -> list[Candle]:
        s = size or self._chunk_size
        chunk = self._all[self._pos:self._pos + s]
        self._pos += s // 2
        return chunk

    def get_remaining(self) -> list[Candle]:
        return self._all[self._pos:]
