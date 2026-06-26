from __future__ import annotations

from chart_rev.backtest.metrics import MetricsCalculator
from chart_rev.signals.learning.registry import ParamRegistry
from chart_rev.signals.learning.tuner import ParameterTuner


def test_metrics_win_rate():
    calc = MetricsCalculator()
    trades = [
        {"pnl_pct": 5.0, "outcome": "hit_tp1", "risk_abs": 5, "reward_abs": 10},
        {"pnl_pct": 3.0, "outcome": "hit_tp1", "risk_abs": 5, "reward_abs": 10},
        {"pnl_pct": -2.0, "outcome": "hit_sl", "risk_abs": 5, "reward_abs": 10},
        {"pnl_pct": 4.0, "outcome": "hit_tp2", "risk_abs": 5, "reward_abs": 10},
        {"pnl_pct": -3.0, "outcome": "hit_sl", "risk_abs": 5, "reward_abs": 10},
    ]
    m = calc.compute(trades)
    assert m.total_trades == 5
    assert m.wins == 3
    assert m.losses == 2
    assert m.win_rate == 0.6
    assert m.profit_factor > 0


def test_metrics_no_profit_factor_on_zero_loss():
    calc = MetricsCalculator()
    trades = [
        {"pnl_pct": 5.0, "outcome": "hit_tp1", "risk_abs": 5, "reward_abs": 10},
    ]
    m = calc.compute(trades)
    assert m.total_trades == 1
    assert m.win_rate == 1.0


def test_metrics_empty():
    calc = MetricsCalculator()
    m = calc.compute([])
    assert m.total_trades == 0


def test_learning_registry_with_params():
    reg = ParamRegistry({"atr_multiple_tp": 2.0, "atr_multiple_sl": 1.5})
    assert reg.current()["atr_multiple_tp"] == 2.0
    reg.apply({"atr_multiple_tp": {"delta": 0.3, "reason": "test"}})
    assert reg.current()["atr_multiple_tp"] == 2.3
    reg.apply({"atr_multiple_sl": {"delta": -0.2, "reason": "test2"}})
    assert reg.current()["atr_multiple_sl"] == 1.3
    assert reg.current_version() == 2
