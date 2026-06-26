from __future__ import annotations

import pytest

from chart_rev.constants import BUY, SELL, NEUTRAL
from chart_rev.ta.filters import FilterResult


def test_direction_buy_wins():
    from chart_rev.ta.indicators import IndicatorResult
    indicators = {
        "1h": IndicatorResult(trend="bullish", rsi14=40, bb_percent_b=0.1,
                               macd_histogram=0.001),
    }
    from chart_rev.ta.trendlines import TrendlineResult
    tl = TrendlineResult(trend_direction="uptrend")
    from chart_rev.ta.patterns import PatternResult
    pr = PatternResult()
    from chart_rev.signals.generator import SignalGenerator
    gen = SignalGenerator()
    direction, price = gen._determine_direction(indicators, tl, pr, [
        FilterResult("trend", True, strength=1.0),
    ])
    assert direction == BUY, f"Expected BUY, got {direction}"


def test_direction_sell_wins():
    from chart_rev.ta.indicators import IndicatorResult
    indicators = {
        "1h": IndicatorResult(trend="bearish", rsi14=60, bb_percent_b=0.9,
                               macd_histogram=-0.001),
    }
    from chart_rev.ta.trendlines import TrendlineResult
    tl = TrendlineResult(trend_direction="downtrend")
    from chart_rev.ta.patterns import PatternResult
    pr = PatternResult()
    from chart_rev.signals.generator import SignalGenerator
    gen = SignalGenerator()
    direction, price = gen._determine_direction(indicators, tl, pr, [
        FilterResult("trend", True, strength=1.0),
    ])
    assert direction == SELL, f"Expected SELL, got {direction}"


def test_direction_neutral_conflicting():
    from chart_rev.ta.indicators import IndicatorResult
    indicators = {
        "1h": IndicatorResult(trend="neutral", rsi14=50, bb_percent_b=0.5),
    }
    from chart_rev.ta.trendlines import TrendlineResult
    tl = TrendlineResult(trend_direction="sideways")
    from chart_rev.ta.patterns import PatternResult
    pr = PatternResult()
    from chart_rev.signals.generator import SignalGenerator
    gen = SignalGenerator()
    direction, price = gen._determine_direction(indicators, tl, pr, [])
    assert direction == NEUTRAL, f"Expected NEUTRAL, got {direction}"


def test_atr_precedence():
    from chart_rev.ta.indicators import IndicatorResult
    indicators = {
        "5m": IndicatorResult(atr14=0.5),
        "1h": IndicatorResult(atr14=2.0),
        "4h": IndicatorResult(atr14=5.0),
    }
    from chart_rev.signals.generator import SignalGenerator
    gen = SignalGenerator()
    atr = gen._get_atr(indicators)
    assert atr == 2.0, f"Expected 2.0 (1h precedence), got {atr}"
