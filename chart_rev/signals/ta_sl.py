from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class TASLResult:
    direction: str  # BUY / SELL / NEUTRAL
    entry: float | None = None
    take_profit_1: float | None = None
    take_profit_2: float | None = None
    stop_loss: float | None = None
    risk_reward_ratio: float = 0.0
    risk_pct: float = 0.0
    confidence: float = 0.0
    reasoning: str = ""
    atr_used: float | None = None
    support: float | None = None
    resistance: float | None = None


class TASLGenerator:

    def compute(self, current_price: float, direction: str,
                atr: float | None, indicators: dict,
                trendline_result, pattern_result,
                params: dict | None = None) -> TASLResult:
        if params is None:
            from chart_rev.config import config
            p = config.ta_sl.default
        else:
            p = type("p", (), params)() if isinstance(params, dict) else params

        if not current_price or current_price <= 0:
            return TASLResult(direction="NEUTRAL", reasoning="invalid price")

        if direction not in ("BUY", "SELL"):
            return TASLResult(direction="NEUTRAL", reasoning=f"unknown direction: {direction}")

        if atr is None:
            atr = current_price * 0.01

        atr_multiple_tp = getattr(p, "atr_multiple_tp", 2.0)
        atr_multiple_tp2 = getattr(p, "atr_multiple_tp2", 3.0)
        atr_multiple_sl = getattr(p, "atr_multiple_sl", 1.5)

        entry = current_price

        if direction == "BUY":
            take_profit_1 = round(entry + atr * atr_multiple_tp, 6)
            take_profit_2 = round(entry + atr * atr_multiple_tp2, 6)
            stop_loss = round(entry - atr * atr_multiple_sl, 6)
        else:
            take_profit_1 = round(entry - atr * atr_multiple_tp, 6)
            take_profit_2 = round(entry - atr * atr_multiple_tp2, 6)
            stop_loss = round(entry + atr * atr_multiple_sl, 6)

        if stop_loss is None or abs(stop_loss - entry) < 1e-8:
            return TASLResult(direction="NEUTRAL", reasoning="SL at entry — invalid")

        risk_abs = abs(entry - stop_loss)
        reward_abs = abs(take_profit_1 - entry)
        risk_reward_ratio = round(reward_abs / risk_abs, 2) if risk_abs > 0 else 0.0

        max_risk_pct = getattr(p, "max_risk_per_trade_pct", 1.0)
        risk_pct = round(risk_abs / entry * 100, 2) if entry > 0 else 0.0

        support = None
        resistance = None
        if trendline_result:
            support = trendline_result.support
            resistance = trendline_result.resistance

        if direction == "BUY" and support and stop_loss < support:
            stop_loss = max(stop_loss, round(support * 0.995, 6))
        elif direction == "SELL" and resistance and stop_loss > resistance:
            stop_loss = min(stop_loss, round(resistance * 1.005, 6))

        confidence = self._compute_confidence(indicators, trendline_result,
                                              pattern_result, direction)

        return TASLResult(
            direction=direction,
            entry=entry,
            take_profit_1=take_profit_1,
            take_profit_2=take_profit_2,
            stop_loss=stop_loss,
            risk_reward_ratio=risk_reward_ratio,
            risk_pct=risk_pct,
            confidence=confidence,
            reasoning=(
                f"ATR={atr:.4f}, TP1={take_profit_1}, TP2={take_profit_2}, "
                f"SL={stop_loss}, RR={risk_reward_ratio}, confidence={confidence:.2f}"
            ),
            atr_used=atr,
            support=support,
            resistance=resistance,
        )

    def _compute_confidence(self, indicators: dict,
                            trendline_result, pattern_result,
                            direction: str) -> float:
        score = 0.5

        for tf, ind in indicators.items():
            if ind is None:
                continue
            if ind.trend == "bullish" and direction == "BUY":
                score += 0.05
            elif ind.trend == "bearish" and direction == "SELL":
                score += 0.05
            elif ind.trend in ("bullish", "bearish") and direction.upper() != ind.trend.upper()[:3]:
                score -= 0.05

            if ind.rsi14 is not None:
                if direction == "BUY" and 30 <= ind.rsi14 <= 50:
                    score += 0.05
                elif direction == "SELL" and 50 <= ind.rsi14 <= 70:
                    score += 0.05

            if ind.bb_percent_b is not None:
                if direction == "BUY" and ind.bb_percent_b < 0.2:
                    score += 0.05
                elif direction == "SELL" and ind.bb_percent_b > 0.8:
                    score += 0.05

            if ind.macd_histogram is not None:
                if direction == "BUY" and ind.macd_histogram > 0:
                    score += 0.05
                elif direction == "SELL" and ind.macd_histogram < 0:
                    score += 0.05

        if trendline_result:
            if trendline_result.trend_direction == "uptrend" and direction == "BUY":
                score += 0.1
            elif trendline_result.trend_direction == "downtrend" and direction == "SELL":
                score += 0.1
            elif trendline_result.trend_direction == "sideways":
                score -= 0.1

        if pattern_result and pattern_result.candlestick:
            for p in pattern_result.candlestick:
                if direction == "BUY" and p.direction == "bullish":
                    score += p.strength * 0.1
                elif direction == "SELL" and p.direction == "bearish":
                    score += p.strength * 0.1

        score = max(0.0, min(1.0, score))
        return round(score, 3)
