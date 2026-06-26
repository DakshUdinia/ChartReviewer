from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class CandlestickPattern:
    name: str
    direction: str  # "bullish" | "bearish" | "neutral"
    strength: float  # 0..1
    detail: str = ""


@dataclass
class PatternResult:
    candlestick: list[CandlestickPattern] = field(default_factory=list)
    support_resistance: dict = field(default_factory=dict)
    detail: str = ""


class PatternDetector:

    def detect_candlestick(self, candles: list) -> list[CandlestickPattern]:
        patterns: list[CandlestickPattern] = []
        if len(candles) < 3:
            return patterns

        def _get(i, attr):
            c = candles[i]
            if hasattr(c, attr):
                return getattr(c, attr)
            return c[attr]

        last = candles[-1]
        prev = candles[-2] if len(candles) >= 2 else None
        prev2 = candles[-3] if len(candles) >= 3 else None

        last_open = _get(-1, 'open')
        last_close = _get(-1, 'close')
        last_high = _get(-1, 'high')
        last_low = _get(-1, 'low')

        body = abs(last_close - last_open)
        upper_wick = last_high - max(last_open, last_close)
        lower_wick = min(last_open, last_close) - last_low
        total_range = last_high - last_low

        if total_range == 0:
            return patterns

        body_pct = body / total_range if total_range > 0 else 1.0
        upper_pct = upper_wick / total_range if total_range > 0 else 0.0
        lower_pct = lower_wick / total_range if total_range > 0 else 0.0

        if body_pct < 0.1 and upper_pct > 0.4 and lower_pct > 0.4:
            patterns.append(CandlestickPattern(
                "doji", "neutral", 0.3, "indecision, small body with long wicks"))
        elif body_pct < 0.1 and lower_pct > 0.6:
            patterns.append(CandlestickPattern(
                "dragonfly_doji", "bullish", 0.5, "long lower wick, small body"))

        is_bullish = last_close > last_open
        if prev:
            prev_close = _get(-2, 'close')
            prev_open = _get(-2, 'open')
            prev_body = abs(prev_close - prev_open)
            prev_prev_close = _get(-2, 'close')

            if (not is_bullish and prev_close > prev_open and
                    abs(last_close - prev_close) > prev_body * 0.7 and
                    body > prev_body * 0.7):
                patterns.append(CandlestickPattern(
                    "bearish_engulfing", "bearish", 0.6,
                    "bear candle engulfs prior bull body"))
            elif (is_bullish and prev_close < prev_open and
                  abs(last_close - prev_close) > prev_body * 0.7 and
                  body > prev_body * 0.7):
                patterns.append(CandlestickPattern(
                    "bullish_engulfing", "bullish", 0.6,
                    "bull candle engulfs prior bear body"))

            if lower_wick > body * 2 and is_bullish and prev_close < prev_open:
                patterns.append(CandlestickPattern(
                    "hammer", "bullish", 0.5,
                    f"hammer with long lower wick ({lower_wick:.2f})"))

            if upper_wick > body * 2 and not is_bullish and prev_close > prev_open:
                patterns.append(CandlestickPattern(
                    "shooting_star", "bearish", 0.5,
                    f"shooting star with long upper wick ({upper_wick:.2f})"))

        if prev2 and prev:
            c1_close = _get(-3, 'close')
            c1_open = _get(-3, 'open')
            c2_close = _get(-2, 'close')
            c2_open = _get(-2, 'open')

            c1_bear = c1_close < c1_open
            c2_bear = c2_close < c2_open
            c3_bull = last_close > last_open

            if c1_bear and c2_bear and c3_bull:
                body3 = body
                body1 = abs(c1_close - c1_open)
                if body3 > body1 * 0.5:
                    patterns.append(CandlestickPattern(
                        "morning_star", "bullish", 0.7,
                        "3-candle reversal: bear, bear/doji, strong bull"))
            elif not c1_bear and not c2_bear and not c3_bull:
                body3 = body
                body1 = abs(c1_close - c1_open)
                if body3 > body1 * 0.5:
                    patterns.append(CandlestickPattern(
                        "evening_star", "bearish", 0.7,
                        "3-candle reversal: bull, bull/doji, strong bear"))

        return patterns

    def support_resistance_zones(self, highs: list[float], lows: list[float],
                                 closes: list[float], num_zones: int = 4) -> dict:
        if not closes:
            return {"support": None, "resistance": None, "zones": []}

        recent_max = max(highs[-20:]) if len(highs) >= 20 else max(highs)
        recent_min = min(lows[-20:]) if len(lows) >= 20 else min(lows)
        current = closes[-1] if closes else 0

        range_size = (recent_max - recent_min) / num_zones if num_zones > 0 else 1
        zones = []
        for i in range(num_zones):
            level = recent_min + range_size * i
            proximity = 1.0 - abs(current - level) / (recent_max - recent_min + 0.0001)
            zones.append({"level": round(level, 4), "proximity": round(proximity, 3)})

        support = recent_min
        resistance = recent_max
        return {
            "support": round(support, 4),
            "resistance": round(resistance, 4),
            "zones": zones,
            "current_price": round(current, 4),
        }

    def analyze(self, candles: list) -> PatternResult:
        result = PatternResult()

        highs = [c.high if hasattr(c, 'high') else c['high'] for c in candles]
        lows = [c.low if hasattr(c, 'low') else c['low'] for c in candles]
        closes = [c.close if hasattr(c, 'close') else c['close'] for c in candles]

        result.candlestick = self.detect_candlestick(candles)
        result.support_resistance = self.support_resistance_zones(highs, lows, closes)
        result.detail = (
            f"{len(result.candlestick)} patterns, "
            f"S={result.support_resistance.get('support')}, "
            f"R={result.support_resistance.get('resistance')}"
        )
        return result
