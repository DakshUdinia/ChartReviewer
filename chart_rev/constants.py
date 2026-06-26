from __future__ import annotations

import structlog

LOG = structlog.get_logger()

ANALYSIS_RUNNING = "running"
ANALYSIS_STOPPED = "stopped"
ANALYSIS_PAUSED = "paused"

TIMEFRAMES = ["1m", "5m", "15m", "1h", "4h", "1d"]
TF_MINUTES = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440}

BUY = "BUY"
SELL = "SELL"
NEUTRAL = "NEUTRAL"

DEFAULT_LOOKBACK_CANDLES = {
    "1m": 120,
    "5m": 96,
    "15m": 96,
    "1h": 96,
    "4h": 96,
    "1d": 90,
}
