from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

from chart_rev.constants import BUY, SELL, NEUTRAL
from chart_rev.config import config
from chart_rev.ingestion.ohlcv import Candle, OHLCVFeed, OHLCVResult
from chart_rev.ta.indicators import IndicatorEngine, IndicatorResult
from chart_rev.ta.trendlines import TrendlineDetector, TrendlineResult
from chart_rev.ta.patterns import PatternDetector, PatternResult
from chart_rev.ta.filters import FilterResult, evaluate_all
from chart_rev.signals.ta_sl import TASLGenerator, TASLResult
from chart_rev.ai.brain import AIBrain
from chart_rev.ai.schema import AIReview  # noqa: F401
from chart_rev.ingestion.microstructure import MicroStructureSnapshot

logger = logging.getLogger(__name__)


@dataclass
class SignalResult:
    symbol: str
    direction: str
    entry: float | None = None
    take_profit_1: float | None = None
    take_profit_2: float | None = None
    stop_loss: float | None = None
    confidence: float = 0.0
    risk_reward_ratio: float = 0.0
    indicators: dict[str, IndicatorResult] = field(default_factory=dict)
    trendline: TrendlineResult | None = None
    pattern: PatternResult | None = None
    filters: list[FilterResult] = field(default_factory=list)
    filters_passed: list[str] = field(default_factory=list)
    filters_failed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    ts: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    ai_review: AIReview | None = None
    details: str = ""


class SignalGenerator:
    def __init__(self) -> None:
        self.ohlcv = OHLCVFeed()
        self.indicators = IndicatorEngine()
        self.trendlines = TrendlineDetector()
        self.patterns = PatternDetector()
        self.ta_sl = TASLGenerator()
        self.ai_brain = AIBrain()
        self._last_signals: dict[str, dict] = {}

    async def evaluate(
        self, symbol: str,
        candle_cache: dict[str, list[Candle]] | None = None,
        micro_snap: MicroStructureSnapshot | None = None,
    ) -> SignalResult:
        timeframes = config.analysis.default_timeframes

        ohlcv_results: dict[str, OHLCVResult] = {}
        if candle_cache:
            for tf in timeframes:
                candles = candle_cache.get(tf, [])
                if candles:
                    ohlcv_results[tf] = OHLCVResult(symbol, tf, candles=candles)
        if not ohlcv_results:
            ohlcv_results = await self.ohlcv.get_multi_timeframe(symbol, timeframes)

        if not ohlcv_results:
            return SignalResult(symbol=symbol, direction=NEUTRAL,
                                errors=["no OHLCV data"])

        indicators: dict[str, IndicatorResult] = {}
        closes_by_tf: dict[str, list[float]] = {}
        highs_by_tf: dict[str, list[float]] = {}
        lows_by_tf: dict[str, list[float]] = {}

        for tf, result in ohlcv_results.items():
            if result.error or not result.candles:
                continue
            ind = self.indicators.compute_all(result.candles, config.analysis.default_indicators)
            indicators[tf] = ind
            closes_by_tf[tf] = [c.close for c in result.candles]
            highs_by_tf[tf] = [c.high for c in result.candles]
            lows_by_tf[tf] = [c.low for c in result.candles]

        if not indicators:
            return SignalResult(symbol=symbol, direction=NEUTRAL,
                                errors=["no indicators computed"])

        trendline_result = TrendlineResult()
        pattern_result = PatternResult()

        primary_tf = config.filters.trend.primary_tf
        primary_closes = closes_by_tf.get(primary_tf, [])
        primary_highs = highs_by_tf.get(primary_tf, [])
        primary_lows = lows_by_tf.get(primary_tf, [])

        if primary_closes and len(primary_closes) >= 10:
            trendline_result = self.trendlines.analyze(
                primary_highs, primary_lows, primary_closes
            )
            pattern_result = self.patterns.analyze(
                ohlcv_results.get(primary_tf, OHLCVResult(symbol, primary_tf)).candles
                if primary_tf in ohlcv_results else []
            )

        filter_results = evaluate_all(indicators, trendline_result)
        filters_passed = [f.name for f in filter_results if f.passes]
        filters_failed = [f.name for f in filter_results if not f.passes]

        direction, current_price = self._determine_direction(
            indicators, trendline_result, pattern_result, filter_results, micro_snap
        )

        entry = None
        ta_sl_result = TASLResult(direction=NEUTRAL)

        atr_val = self._get_atr(indicators)
        current_price = primary_closes[-1] if primary_closes else None

        if direction != NEUTRAL and current_price and current_price > 0:
            entry = current_price
            ta_sl_result = self.ta_sl.compute(
                current_price=current_price,
                direction=direction,
                atr=atr_val,
                indicators=indicators,
                trendline_result=trendline_result,
                pattern_result=pattern_result,
            )

            if ta_sl_result.confidence < config.signals.min_confidence:
                direction = NEUTRAL

            if config.signals.require_filter_alignment and filters_failed:
                if direction != NEUTRAL:
                    direction = NEUTRAL

        cooldown_hit = self._check_cooldown(symbol, direction)
        if cooldown_hit:
            direction = NEUTRAL

        ai_review: AIReview | None = None
        merged_confidence = ta_sl_result.confidence

        if config.ai.enabled and config.ai.review_on_every_cycle:
            try:
                ai_review = await self.ai_brain.review(
                    symbol=symbol,
                    indicators=indicators,
                    trendline=trendline_result,
                    pattern=pattern_result,
                    filters=filter_results,
                    ta_sl_result=ta_sl_result,
                    ohlcv_results=ohlcv_results,
                    primary_tf=config.filters.trend.primary_tf,
                    micro_snap=micro_snap,
                )
            except Exception:
                logger.warning("AI review failed for %s", symbol, exc_info=True)

        if ai_review is not None:
            # Gemini always has final authority on direction
            direction = ai_review.direction
            merged_confidence = ai_review.confidence

            if ai_review.entry_price:
                entry = ai_review.entry_price

            if direction != NEUTRAL:
                sign = 1.0 if direction == BUY else -1.0
                if ai_review.take_profit_price:
                    ta_sl_result.take_profit_1 = ai_review.take_profit_price
                    ta_sl_result.take_profit_2 = (
                        ai_review.take_profit_price + sign * (abs(ai_review.take_profit_price - entry) * 0.5)
                        if entry else None
                    )
                elif ai_review.suggested_tp_atr_multiple and atr_val and entry:
                    ta_sl_result.take_profit_1 = entry + sign * atr_val * ai_review.suggested_tp_atr_multiple
                    ta_sl_result.take_profit_2 = entry + sign * atr_val * ai_review.suggested_tp_atr_multiple * 1.5

                if ai_review.stop_loss_price:
                    ta_sl_result.stop_loss = ai_review.stop_loss_price
                elif ai_review.suggested_sl_atr_multiple and atr_val and entry:
                    ta_sl_result.stop_loss = entry - sign * atr_val * ai_review.suggested_sl_atr_multiple
            else:
                # Gemini chose NEUTRAL — clear deterministic TP/SL
                entry = None
                ta_sl_result.take_profit_1 = None
                ta_sl_result.take_profit_2 = None
                ta_sl_result.stop_loss = None
                ta_sl_result.risk_reward_ratio = 0.0

        signal = SignalResult(
            symbol=symbol,
            direction=direction,
            entry=entry,
            take_profit_1=ta_sl_result.take_profit_1,
            take_profit_2=ta_sl_result.take_profit_2,
            stop_loss=ta_sl_result.stop_loss,
            confidence=merged_confidence,
            risk_reward_ratio=ta_sl_result.risk_reward_ratio,
            indicators=indicators,
            trendline=trendline_result,
            pattern=pattern_result,
            filters=filter_results,
            filters_passed=filters_passed,
            filters_failed=filters_failed,
            ai_review=ai_review,
            details=(
                f"trend={trendline_result.trend_direction}, "
                f"patterns={len(pattern_result.candlestick)}, "
                f"filters={len(filters_passed)}/{len(filter_results)} passed, "
                f"RR={ta_sl_result.risk_reward_ratio}"
                + (f", AI={ai_review.direction}@{ai_review.confidence:.2f}" if ai_review else "")
            ),
        )

        self._last_signals[symbol] = {
            "direction": direction, "ts": datetime.now(timezone.utc).timestamp()
        }
        return signal

    def _determine_direction(self, indicators: dict,
                              trendline: TrendlineResult,
                              pattern: PatternResult,
                              filters: list[FilterResult],
                              micro_snap: MicroStructureSnapshot | None = None,
                              ) -> tuple[str, float | None]:
        buy_score = 0.0
        sell_score = 0.0

        if micro_snap and micro_snap.order_book:
            ob = micro_snap.order_book
            if ob.imbalance > config.microstructure.imbalance_threshold:
                buy_score += 0.8
            elif ob.imbalance < 1.0 / config.microstructure.imbalance_threshold:
                sell_score += 0.8
            if ob.spread_pct < config.microstructure.order_book_depth * 0.001:
                buy_score += 0.3
            if micro_snap.tick_surge:
                if micro_snap.tick_direction > 0:
                    buy_score += 0.6
                elif micro_snap.tick_direction < 0:
                    sell_score += 0.6
            if micro_snap.cumulative_volume_delta > 0:
                buy_score += 0.4
            elif micro_snap.cumulative_volume_delta < 0:
                sell_score += 0.4

        primary = indicators.get(config.filters.trend.primary_tf)
        if primary:
            if primary.trend == "bullish":
                buy_score += 2.0
            elif primary.trend == "bearish":
                sell_score += 2.0

        if trendline:
            if trendline.trend_direction == "uptrend":
                buy_score += 1.5
            elif trendline.trend_direction == "downtrend":
                sell_score += 1.5

        if pattern and pattern.candlestick:
            for p in pattern.candlestick:
                if p.direction == "bullish":
                    buy_score += p.strength
                elif p.direction == "bearish":
                    sell_score += p.strength

        for f in filters:
            if f.passes and f.name == "trend":
                buy_score *= (1.0 + f.strength * 0.3 if buy_score > 0 else 1.0)
                sell_score *= (1.0 + f.strength * 0.3 if sell_score > 0 else 1.0)

        for tf, ind in indicators.items():
            if ind is None:
                continue
            if ind.rsi14 is not None:
                if ind.rsi14 < 30:
                    buy_score += 0.5
                elif ind.rsi14 > 70:
                    sell_score += 0.5
            if ind.bb_percent_b is not None:
                if ind.bb_percent_b < 0.05:
                    buy_score += 0.5
                elif ind.bb_percent_b > 0.95:
                    sell_score += 0.5
            if ind.macd_histogram is not None:
                if ind.macd_histogram > 0:
                    buy_score += 0.3
                elif ind.macd_histogram < 0:
                    sell_score += 0.3

        price = None
        if primary:
            price = primary.high_session

        if buy_score > sell_score and buy_score >= 1.0:
            return BUY, price
        elif sell_score > buy_score and sell_score >= 1.0:
            return SELL, price
        return NEUTRAL, None

    def _get_atr(self, indicators: dict) -> float | None:
        for tf in ["1h", "4h", "1d", "15m", "5m"]:
            ind = indicators.get(tf)
            if ind and ind.atr14:
                return ind.atr14
        return None

    def _check_cooldown(self, symbol: str, direction: str) -> bool:
        if direction == NEUTRAL:
            return False
        last = self._last_signals.get(symbol)
        if not last:
            return False
        if last.get("direction") != direction:
            return False
        elapsed = datetime.now(timezone.utc).timestamp() - last["ts"]
        cooldown_s = config.signals.cooldown_candles * 300
        if elapsed < cooldown_s:
            logger.debug("Cooldown for %s %s: %.0fs < %ds",
                         symbol, direction, elapsed, cooldown_s)
            return True
        return False
