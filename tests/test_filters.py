from __future__ import annotations

from chart_rev.ta.filters import TrendFilter, VolatilityFilter, VolumeFilter, SpreadFilter
from chart_rev.ta.indicators import IndicatorResult
from chart_rev.ta.trendlines import TrendlineResult


def test_trend_filter_passes():
    tf = TrendFilter()
    indicators = {
        "1m": IndicatorResult(trend="bullish", ema9=110, ema21=105),
        "5m": IndicatorResult(trend="bullish"),
        "15m": IndicatorResult(trend="bullish"),
    }
    trendline = TrendlineResult(trend_direction="uptrend")
    result = tf.evaluate(indicators, trendline)
    assert result.passes is True


def test_trend_filter_fails_neutral():
    tf = TrendFilter()
    indicators = {"1m": IndicatorResult(trend="neutral")}
    trendline = TrendlineResult(trend_direction="sideways")
    result = tf.evaluate(indicators, trendline)
    assert result.passes is False


def test_volatility_filter_passes():
    vf = VolatilityFilter()
    indicators = {
        "1h": IndicatorResult(atr14=2.0, ema21=100.0),
    }
    result = vf.evaluate(indicators)
    assert result.passes is True


def test_volatility_filter_fails_low():
    vf = VolatilityFilter()
    indicators = {
        "1h": IndicatorResult(atr14=0.01, ema21=100.0),
    }
    result = vf.evaluate(indicators)
    assert result.passes is False


def test_volatility_filter_fails_high():
    vf = VolatilityFilter()
    indicators = {
        "1h": IndicatorResult(atr14=50.0, ema21=100.0),
    }
    result = vf.evaluate(indicators)
    assert result.passes is False


def test_volume_filter_passes():
    vf = VolumeFilter()
    indicators = {
        "1m": IndicatorResult(volume_ratio=2.0, volume_sma20=1000),
    }
    result = vf.evaluate(indicators)
    assert result.passes is True


def test_volume_filter_fails_low():
    vf = VolumeFilter()
    indicators = {
        "1m": IndicatorResult(volume_ratio=0.5, volume_sma20=1000),
    }
    result = vf.evaluate(indicators)
    assert result.passes is False


def test_spread_filter():
    sf = SpreadFilter()
    result = sf.evaluate(100.0, 100.03)
    assert result.passes is True


def test_spread_filter_fails():
    sf = SpreadFilter()
    result = sf.evaluate(100.0, 100.1)
    assert result.passes is False


def test_spread_filter_disabled():
    sf = SpreadFilter()
    result = sf.evaluate(None, None)
    assert result.passes is True
