from __future__ import annotations

import math

from chart_rev.ta.trendlines import TrendlineDetector


def test_detect_pivots():
    highs = [10, 11, 12, 11, 10, 11, 13, 12, 11, 10]
    lows = [9, 10, 11, 10, 9, 10, 12, 11, 10, 9]
    detector = TrendlineDetector()
    ph, pl = detector.detect_pivots(highs, lows, lookback=2)
    assert len(ph) > 0, "Should detect at least one high pivot"
    assert len(pl) > 0, "Should detect at least one low pivot"


def test_no_pivots_short_data():
    detector = TrendlineDetector()
    ph, pl = detector.detect_pivots([1, 2, 3], [1, 2, 3], lookback=5)
    assert len(ph) == 0
    assert len(pl) == 0


def test_fit_trendline():
    detector = TrendlineDetector()
    pivots_high = [
        type("P", (), {"index": 0, "price": 10.0})(),
        type("P", (), {"index": 5, "price": 15.0})(),
        type("P", (), {"index": 10, "price": 20.0})(),
    ]
    pivots_low = [
        type("P", (), {"index": 2, "price": 8.0})(),
        type("P", (), {"index": 7, "price": 12.0})(),
        type("P", (), {"index": 12, "price": 16.0})(),
    ]
    tls = detector.fit_trendlines(pivots_high, pivots_low)
    assert len(tls) >= 2, f"Expected 2+ trendlines, got {len(tls)}"
    for tl in tls:
        assert tl.touches >= 2
        assert 0 < tl.strength <= 1.0


def test_horizontal_sr():
    detector = TrendlineDetector()
    closes = [100, 101, 99, 100, 102, 98, 100, 101, 99, 100,
              103, 97, 100, 101, 99, 100, 102, 98, 100, 101]
    levels = detector.detect_horizontal_sr(closes, 3)
    assert len(levels) <= 3, f"Expected at most 3 levels, got {len(levels)}"
    for l in levels:
        assert l > 0


def test_uptrend_detection():
    import math
    n = 60
    trend = [i * 0.3 for i in range(n)]
    wave = [math.sin(i * 0.4) * 5 for i in range(n)]
    highs = [100 + t + w + 2 for t, w in zip(trend, wave)]
    lows = [98 + t + w - 2 for t, w in zip(trend, wave)]
    closes = [99 + t + w for t, w in zip(trend, wave)]
    detector = TrendlineDetector()
    result = detector.analyze(highs, lows, closes)
    assert result.trend_direction == "uptrend", f"Expected uptrend, got {result.trend_direction}"


def test_downtrend_detection():
    import math
    n = 60
    trend = [i * -0.3 for i in range(n)]
    wave = [math.sin(i * 0.4) * 5 for i in range(n)]
    highs = [200 + t + w + 2 for t, w in zip(trend, wave)]
    lows = [198 + t + w - 2 for t, w in zip(trend, wave)]
    closes = [199 + t + w for t, w in zip(trend, wave)]
    detector = TrendlineDetector()
    result = detector.analyze(highs, lows, closes)
    assert result.trend_direction == "downtrend", f"Expected downtrend, got {result.trend_direction}"


def test_hh_hl_structure():
    detector = TrendlineDetector()
    p_high = [
        type("P", (), {"index": i, "price": 100 + i * 5})()
        for i in range(4)
    ]
    p_low = [
        type("P", (), {"index": i, "price": 90 + i * 5})()
        for i in range(4)
    ]
    structure = detector.detect_hh_hl(p_high, p_low)
    assert structure["higher_highs"] is True
    assert structure["higher_lows"] is True
    assert structure["structure"] == "uptrend"
