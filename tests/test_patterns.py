from __future__ import annotations

from chart_rev.ta.patterns import PatternDetector
from chart_rev.ingestion.ohlcv import Candle


def _c(o, h, l, c, v=1000):
    return Candle(time=0, open=o, high=h, low=l, close=c, volume=v)


def test_doji_detection():
    candles = [
        _c(100, 101, 99, 100),
        _c(101, 102, 100, 101),
        _c(101, 107, 95, 101),  # doji: small body (0), long wicks both sides
    ]
    detector = PatternDetector()
    patterns = detector.detect_candlestick(candles)
    names = [p.name for p in patterns]
    assert "doji" in names, f"Expected doji, got {names}"


def test_bullish_engulfing():
    candles = [
        _c(100, 102, 98, 101),
        _c(103, 105, 101, 102),  # small bear body
        _c(100, 108, 99, 107),   # large bull body engulfing prior
    ]
    detector = PatternDetector()
    patterns = detector.detect_candlestick(candles)
    names = [p.name for p in patterns]
    assert "bullish_engulfing" in names, f"Expected bullish_engulfing, got {names}"


def test_morning_star():
    candles = [
        _c(100, 102, 98, 101),
        _c(103, 105, 101, 102),  # bear body
        _c(102, 103, 100, 101),  # bear body
        _c(96, 106, 95, 105),    # strong bull body = morning star
    ]
    detector = PatternDetector()
    patterns = detector.detect_candlestick(candles)
    names = [p.name for p in patterns]
    assert "morning_star" in names, f"Expected morning_star, got {names}"


def test_support_resistance():
    candles = [_c(100 + i, 102 + i, 98 + i, 101 + i) for i in range(30)]
    detector = PatternDetector()
    result = detector.analyze(candles)
    assert result.support_resistance is not None
    sr = result.support_resistance
    assert sr.get("support") is not None
    assert sr.get("resistance") is not None
    assert sr.get("support") <= sr.get("resistance")


def test_no_patterns_too_few():
    detector = PatternDetector()
    patterns = detector.detect_candlestick([Candle(time=0, open=100, high=101, low=99, close=100, volume=1000)])
    assert len(patterns) == 0
