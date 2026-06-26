from __future__ import annotations

from chart_rev.ta.indicators import IndicatorEngine, _ema, _rsi


def test_rsi_overbought():
    values = [50.0] * 10 + [55.0 + i for i in range(10)]
    rsi = _rsi(values, 14)
    assert rsi > 70, f"Expected overbought RSI, got {rsi}"


def test_rsi_oversold():
    values = [50.0] * 10 + [45.0 - i for i in range(10)]
    rsi = _rsi(values, 14)
    assert rsi < 30, f"Expected oversold RSI, got {rsi}"


def test_rsi_neutral():
    import random
    random.seed(0)
    values = [50.0 + random.uniform(-1, 1) for _ in range(30)]
    rsi = _rsi(values, 14)
    assert 30 <= rsi <= 70, f"Expected neutral RSI, got {rsi}"


def test_ema():
    values = [10.0, 11.0, 12.0, 13.0, 14.0, 15.0]
    ema3 = _ema(values, 3)
    assert ema3 > 0, f"EMA should be positive, got {ema3}"
    ema5 = _ema(values, 5)
    assert ema5 > 0


def test_compute_all_needs_minimum_candles(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles[:3])
    assert result.rsi14 is None


def test_compute_all_basic(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles)
    assert result.rsi14 is not None
    assert result.ema9 is not None
    assert result.ema21 is not None
    assert result.atr14 is not None
    assert result.volume_sma20 is not None
    assert result.trend in ("bullish", "bearish", "neutral")


def test_compute_all_trend_up(trending_up_candles):
    result = IndicatorEngine.compute_all(trending_up_candles)
    assert result.trend == "bullish", f"Expected bullish, got {result.trend}"


def test_compute_all_limited_indicators(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles, include=["rsi14", "ema9"])
    assert result.rsi14 is not None
    assert result.ema9 is not None
    assert result.macd_line is None


def test_bollinger_bands(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles)
    assert result.bb_upper is not None
    assert result.bb_lower is not None
    assert result.bb_middle is not None
    if result.bb_upper and result.bb_middle and result.bb_lower:
        assert result.bb_upper > result.bb_middle > result.bb_lower


def test_stochastic(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles)
    assert result.stochastic_k is not None
    assert 0 <= result.stochastic_k <= 100


def test_obv(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles)
    assert result.obv is not None


def test_macd(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles)
    if result.macd_line is not None:
        assert isinstance(result.macd_line, float)


def test_momentum(sample_candles):
    result = IndicatorEngine.compute_all(sample_candles)
    assert result.momentum_5c_pct is not None
