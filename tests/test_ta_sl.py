from __future__ import annotations

from chart_rev.signals.ta_sl import TASLGenerator
from chart_rev.ta.trendlines import TrendlineResult
from chart_rev.ta.patterns import PatternResult


def test_buy_tp_sl():
    gen = TASLGenerator()
    result = gen.compute(
        current_price=100.0,
        direction="BUY",
        atr=2.0,
        indicators={},
        trendline_result=None,
        pattern_result=None,
        params={"atr_multiple_tp": 2.0, "atr_multiple_sl": 1.5,
                "atr_multiple_tp2": 3.0, "max_risk_per_trade_pct": 1.0},
    )
    assert result.direction == "BUY"
    assert result.entry == 100.0
    assert result.take_profit_1 == 104.0
    assert result.stop_loss == 97.0
    assert result.risk_reward_ratio > 0
    assert result.confidence > 0


def test_sell_tp_sl():
    gen = TASLGenerator()
    result = gen.compute(
        current_price=100.0,
        direction="SELL",
        atr=2.0,
        indicators={},
        trendline_result=None,
        pattern_result=None,
        params={"atr_multiple_tp": 2.0, "atr_multiple_sl": 1.5,
                "atr_multiple_tp2": 3.0, "max_risk_per_trade_pct": 1.0},
    )
    assert result.direction == "SELL"
    assert result.take_profit_1 == 96.0
    assert result.stop_loss == 103.0


def test_neutral_no_price():
    gen = TASLGenerator()
    result = gen.compute(
        current_price=0.0,
        direction="BUY",
        atr=1.0,
        indicators={},
        trendline_result=None,
        pattern_result=None,
    )
    assert result.direction == "NEUTRAL"


def test_rr_calculation():
    gen = TASLGenerator()
    result = gen.compute(
        current_price=100.0,
        direction="BUY",
        atr=2.0,
        indicators={},
        trendline_result=None,
        pattern_result=None,
        params={"atr_multiple_tp": 2.0, "atr_multiple_sl": 1.0,
                "atr_multiple_tp2": 3.0, "max_risk_per_trade_pct": 1.0},
    )
    assert result.risk_reward_ratio == 2.0  # TP=4 away, SL=2 away = 2:1


def test_confidence_with_trendline():
    gen = TASLGenerator()
    tl = TrendlineResult(trend_direction="uptrend")
    result = gen.compute(
        current_price=100.0,
        direction="BUY",
        atr=2.0,
        indicators={},
        trendline_result=tl,
        pattern_result=PatternResult(),
        params={"atr_multiple_tp": 2.0, "atr_multiple_sl": 1.5,
                "atr_multiple_tp2": 3.0, "max_risk_per_trade_pct": 1.0},
    )
    assert result.confidence >= 0.5
