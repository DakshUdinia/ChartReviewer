from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram, Registry

registry = Registry()

analysis_cycles = Counter(
    "chartrev_analysis_cycles_total", "Total analysis cycles completed",
    registry=registry,
)
analysis_errors = Counter(
    "chartrev_analysis_errors_total", "Total analysis errors",
    registry=registry,
)
signals_generated = Counter(
    "chartrev_signals_total", "Total signals generated",
    ["direction"],
    registry=registry,
)
symbols_analyzed = Gauge(
    "chartrev_symbols_analyzed", "Number of symbols analyzed per cycle",
    registry=registry,
)
signal_confidence = Gauge(
    "chartrev_signal_confidence", "Confidence of latest signal per symbol",
    ["symbol"],
    registry=registry,
)
cycle_duration = Histogram(
    "chartrev_cycle_duration_seconds", "Analysis cycle duration in seconds",
    buckets=[1, 2, 5, 10, 20, 30, 60],
    registry=registry,
)
signals_per_cycle = Histogram(
    "chartrev_signals_per_cycle", "Number of signals per analysis cycle",
    buckets=[0, 1, 2, 5, 10, 20],
    registry=registry,
)
learning_version = Gauge(
    "chartrev_learning_version", "Current learning parameter version",
    registry=registry,
)
backtest_runs = Counter(
    "chartrev_backtest_runs_total", "Total backtest runs completed",
    registry=registry,
)
