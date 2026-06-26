from __future__ import annotations

from chart_rev.signals.learning.outcome import OutcomeRecord, OutcomeRecorder
from chart_rev.signals.learning.registry import ParamRegistry
from chart_rev.signals.learning.tuner import ParameterTuner


def test_outcome_recorder():
    r = OutcomeRecorder()
    o = OutcomeRecord(symbol="BTCUSDT", direction="BUY", entry_price=100,
                      take_profit_1=105, stop_loss=95, outcome="hit_tp1")
    r.record(o)
    assert r.total == 1
    assert len(r.get_resolved()) == 1
    summary = r.summary()
    assert summary["wins"] == 1
    assert summary["total"] == 1


def test_outcome_summary():
    r = OutcomeRecorder()
    for i in range(3):
        r.record(OutcomeRecord(symbol="BTCUSDT", direction="BUY",
                                entry_price=100, take_profit_1=105,
                                stop_loss=95, outcome="hit_tp1",
                                pnl_pct=5.0))
    for i in range(2):
        r.record(OutcomeRecord(symbol="BTCUSDT", direction="SELL",
                                entry_price=100, take_profit_1=95,
                                stop_loss=105, outcome="hit_sl",
                                pnl_pct=-5.0))
    summary = r.summary()
    assert summary["total"] == 5
    assert summary["wins"] == 3
    assert summary["losses"] == 2
    assert summary["win_rate"] == 0.6


def test_param_registry():
    reg = ParamRegistry({"tp": 2.0, "sl": 1.5})
    assert reg.current()["tp"] == 2.0
    assert reg.current_version() == 0

    v = reg.apply({"tp": {"delta": 0.5, "reason": "test"}})
    assert v == 1
    assert reg.current()["tp"] == 2.5
    assert reg.current_version() == 1

    reg.rollback(0)
    assert reg.current()["tp"] == 2.0


def test_param_registry_diff():
    reg = ParamRegistry({"tp": 2.0})
    reg.apply({"tp": {"delta": 0.5, "reason": "test"}})
    diff = reg.diff(0, 1)
    assert diff is not None
    assert "tp" in diff


def test_tuner_no_adjustments_insufficient_data():
    tuner = ParameterTuner()
    outcomes = [OutcomeRecord(outcome="open") for _ in range(3)]
    adj = tuner.compute_adjustments(outcomes, {"atr_multiple_tp": 2.0})
    assert adj == {}


def test_tuner_tp_adjustment():
    tuner = ParameterTuner()
    outcomes = []
    for i in range(15):
        mfe = 125.0 + i * 0.5
        outcomes.append(OutcomeRecord(
            symbol="BTCUSDT", direction="BUY",
            entry_price=100, take_profit_1=105, stop_loss=95,
            outcome="hit_tp1", max_favorable_excursion=mfe,
            pnl_pct=5.0,
        ))
    adj = tuner.compute_adjustments(outcomes, {"atr_multiple_tp": 2.0})
    assert "atr_multiple_tp" in adj


def test_tuner_sl_adjustment():
    tuner = ParameterTuner()
    outcomes = []
    for i in range(15):
        mae = 8.0 + i * 0.3
        outcomes.append(OutcomeRecord(
            symbol="BTCUSDT", direction="BUY",
            entry_price=100, take_profit_1=105, stop_loss=97,
            outcome="hit_sl", max_adverse_excursion=mae,
            pnl_pct=-3.0,
        ))
    adj = tuner.compute_adjustments(outcomes, {"atr_multiple_sl": 1.5})
    assert "atr_multiple_sl" in adj
