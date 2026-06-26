# ChartReviwer

Self-learning crypto chart analysis engine. Ingests multi-timeframe OHLCV data from Binance, computes technical indicators, detects trendlines and patterns, applies configurable filters, and generates BUY/SELL signals with TP/SL levels. Features a proportional learning loop that tunes parameters automatically from trade outcomes.

**Zero AI/LLM dependencies.** Pure deterministic TA — explainable, auditable, cheap to run.

---

## Table of Contents

- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Data Pipeline](#data-pipeline)
- [Technical Analysis Engine](#technical-analysis-engine)
- [Filter Pipeline](#filter-pipeline)
- [Signal Generation](#signal-generation)
- [TP / SL Computation](#tp--sl-computation)
- [Learning System](#learning-system)
- [Backtesting](#backtesting)
- [API Reference](#api-reference)
- [Dashboard](#dashboard)
- [WebSocket Events](#websocket-events)
- [Alerting](#alerting)
- [Testing](#testing)
- [Directory Map](#directory-map)
- [Operational Guide](#operational-guide)

---

## Architecture

```
┌───────────────────────────────────────────────────────────┐
│                    ChartReviwer                            │
│                                                           │
│  main.py → FastAPI lifespan → ChartAnalysisEngine         │
│    ├── ingestion/                                          │
│    │   ├── ohlcv.py        Multi-tf OHLCV (10 symbols)    │
│    │   ├── sources/        Binance + Coinbase spot         │
│    │   ├── ws_manager.py   Live tick stream                │
│    │   └── store.py        In-memory symbol context        │
│    ├── ta/                                                 │
│    │   ├── indicators.py   11 indicators (numpy)           │
│    │   ├── trendlines.py   Pivot detection + linear fits   │
│    │   ├── patterns.py     Candlestick + S/R patterns      │
│    │   └── filters.py      4 configurable gates            │
│    ├── signals/                                            │
│    │   ├── generator.py    Full pipeline → SignalResult    │
│    │   ├── ta_sl.py        ATR-based TP/SL levels          │
│    │   └── learning/       Proportional feedback loop      │
│    │       ├── engine.py   Orchestrator                    │
│    │       ├── outcome.py  Outcome recording               │
│    │       ├── tuner.py    Proportional parameter tuning   │
│    │       └── registry.py Versioned param state           │
│    ├── backtest/                                           │
│    │   ├── runner.py       Historical replay               │
│    │   ├── metrics.py      Sharpe, DD, win rate, PF        │
│    │   └── optimizer.py    Grid search over params         │
│    ├── api/                                                │
│    │   └── app.py          FastAPI + WebSocket             │
│    ├── dashboard/           Candlestick chart SPA          │
│    ├── persistence/        SQLite (SQLAlchemy async)       │
│    ├── monitoring/         Prometheus metrics              │
│    └── alerts/             Discord/Telegram webhook        │
└───────────────────────────────────────────────────────────┘
```

**Key design properties:**

- Single-process asyncio — one Python process serves REST, WS, static files, and the analysis loop.
- Zero external AI dependencies (no Anthropic, no OpenAI, no MCP).
- Every component degrades gracefully — a failed Binance poll returns cached data, not an error.
- The learning loop is versioned and revertible — every parameter change is logged with a reason.

---

## Quick Start

```bash
# 1. Clone and enter
cd ~/ChartReviwer

# 2. Create virtual environment
python3 -m venv .venv

# 3. Install
.venv/bin/pip install -e ".[dev]"

# 4. Run
.venv/bin/python -m chart_rev.main

# 5. Open dashboard
open http://localhost:8000
```

### Run tests

```bash
.venv/bin/python -m pytest tests/ -v
```

### Run a backtest

```bash
curl -X POST "http://localhost:8000/api/backtest?symbol=BTCUSDT&interval=1h&start=2025-01-01&end=2025-04-01"
```

---

## Configuration

All tunable parameters live in `config/default.yaml`. Every key can be overridden via environment variables with the `CHARTREV_` prefix:

```bash
CHARTREV_ANALYSIS__POLL_INTERVAL_S=30 CHARTREV_RISK__MAX_KELLY_FRACTION=0.2
```

### Full config structure

```yaml
bot:
  http_host: 0.0.0.0
  http_port: 8000

analysis:
  poll_interval_s: 60            # How often to re-run full analysis
  max_symbols: 20                # Concurrent symbols to analyze
  default_timeframes: [1m, 5m, 15m, 1h, 4h, 1d]
  default_indicators:
    - rsi14, macd, ema9, ema21, ema50, ema200
    - bollinger_bands, atr14, volume_sma20, stochastic, obv

exchanges:
  binance:
    enabled: true
    rest_base: https://api.binance.com
    ws_base: wss://stream.binance.com:9443/stream
    rate_limit_per_minute: 1200
  coinbase:
    enabled: true

symbols:
  - BTCUSDT, ETHUSDT, SOLUSDT, XRPUSDT, DOGEUSDT
  - BNBUSDT, ADAUSDT, AVAXUSDT, LINKUSDT, MATICUSDT

filters:
  trend:
    enabled: true
    primary_tf: 1h
    align_tfs: [15m, 4h, 1d]
  volatility:
    enabled: true
    min_atr_pct: 0.3
    max_atr_pct: 8.0
  volume:
    enabled: true
    min_ratio: 1.5
  spread:
    enabled: false

ta_sl:
  default:
    atr_multiple_tp: 2.0
    atr_multiple_sl: 1.5
    atr_multiple_tp2: 3.0
    max_risk_per_trade_pct: 1.0

signals:
  min_confidence: 0.6
  require_filter_alignment: true
  cooldown_candles: 4

learning:
  enabled: true
  min_samples: 10
  learning_interval: 10
  max_adjustment_per_pass: 0.3
  target_win_rate: 0.55
  per_symbol_enabled: true
  backtest_learning_passes: 5

backtest:
  default_period_days: 90
  min_trades_for_valid: 20

alerts:
  webhook_url: ""                 # Discord/Telegram/Slack URL
  min_confidence_for_alert: 0.8
```

---

## Data Pipeline

### Ingestion (`chart_rev/ingestion/`)

| Module | Function | Data Source |
|---|---|---|
| `ohlcv.py` | Multi-timeframe OHLCV candles | Binance REST (`/api/v3/klines`) |
| `sources/binance.py` | Spot price (latest) | Binance REST (`/api/v3/ticker/price`) |
| `sources/coinbase.py` | Spot price (fallback) | Coinbase REST |
| `sources/unified.py` | Consensus price (both + disagreement flag) | Binance + Coinbase |
| `ws_manager.py` | Live miniTicker stream | Binance WebSocket |
| `rate_limiter.py` | Token-bucket per-source rate limiting | Internal |
| `store.py` | In-memory symbol context cache | Internal |

**Caching:** OHLCV responses are cached for 30s (configurable). Spot prices cached for 2s. WebSocket ticks are real-time (no cache).

**Rate limiting:** Token-bucket algorithm with configurable `rate_limit_per_minute` per exchange source. Blocks (sleeps) rather than failing when at capacity.

---

## Technical Analysis Engine

### Indicators (`chart_rev/ta/indicators.py`)

Pure numpy implementations — no TA-Lib dependency. See `IndicatorResult` dataclass for all outputs.

| Indicator | Default Period | Notes |
|---|---|---|
| RSI | 14, 7 | Relative Strength Index |
| MACD | 12, 26, 9 | Line, signal, histogram |
| EMA | 9, 21, 50, 200 | Exponential Moving Average |
| SMA | 9, 21, 50, 200 | Simple Moving Average |
| Bollinger Bands | 20, 2 | Upper, lower, middle, width %, %b |
| ATR | 14 | Average True Range |
| Volume SMA | 20 | Volume moving average + ratio |
| Stochastic | 14, 3, 3 | %K, %D |
| OBV | - | On-Balance Volume + EMA |
| Momentum | 5 candles | Percentage change |
| Trend | - | bullish/bearish/neutral (EMA9 vs EMA21 + momentum) |

Usage:

```python
from chart_rev.ta.indicators import IndicatorEngine

result = IndicatorEngine.compute_all(candles)
print(result.rsi14, result.macd_histogram, result.trend)
```

### Trendlines (`chart_rev/ta/trendlines.py`)

ZigZag-style pivot detection with configurable lookback:

1. **`detect_pivots(highs, lows, lookback=5)`** — Swing high/low detection. A point is a pivot if it's the highest/lowest in the `lookback` candles on each side.
2. **`fit_trendlines(pivots_high, pivots_low)`** — Linear regression through pivot sequences. Returns trendlines with slope, intercept, touch count, angle, and strength.
3. **`detect_horizontal_sr(closes, num_levels=5)`** — KDE-based support/resistance level clustering.
4. **`detect_hh_hl(pivots_high, pivots_low)`** — HH/HL / LH/LL structure analysis (uptrend/downtrend/sideways).

Returns `TrendlineResult` with trend direction, support/resistance levels, and full pivot list.

### Patterns (`chart_rev/ta/patterns.py`)

| Pattern | Type | Confidence |
|---|---|---|
| Doji | Neutral | 0.3 |
| Dragonfly Doji | Bullish | 0.5 |
| Bullish Engulfing | Bullish | 0.6 |
| Bearish Engulfing | Bearish | 0.6 |
| Hammer | Bullish | 0.5 |
| Shooting Star | Bearish | 0.5 |
| Morning Star | Bullish | 0.7 |
| Evening Star | Bearish | 0.7 |

Plus automatic support/resistance zone detection.

---

## Filter Pipeline

Four configurable filters gate every signal. Each filter returns `FilterResult(passes, reason, strength)`.

| Filter | Logic | Config Keys |
|---|---|---|
| **Trend** | Primary timeframe trend must align with 50%+ of aligned timeframes | `primary_tf`, `align_tfs` |
| **Volatility** | ATR% must be within `[min_atr_pct, max_atr_pct]` | `min_atr_pct`, `max_atr_pct` |
| **Volume** | Volume ratio must exceed `min_ratio` × 20-period SMA | `min_ratio`, `volume_tf` |
| **Spread** | Bid-ask spread must be below `max_spread_pct` | `max_spread_pct` |

Filters run in order. Any filter failing (`passes=False`) with `signals.require_filter_alignment: true` will suppress the signal.

---

## Signal Generation

The signal generator (`chart_rev/signals/generator.py`) runs the full pipeline for one symbol:

```
OHLCV → Indicators → Trendlines → Patterns → Filters → Direction → TP/SL → SignalResult
```

**Direction scoring:**
- Trend direction: +2 to BUY or SELL
- Trendline structure: +1.5
- Candlestick patterns: +0.3-0.7 per pattern
- RSI oversold (<30): +0.5 to BUY; overbought (>70): +0.5 to SELL
- Bollinger %b < 0.05: +0.5 to BUY; > 0.95: +0.5 to SELL
- MACD histogram sign: +0.3 to matching direction
- Filter alignment multiplier: 1.0-1.3×

Minimum threshold to produce a non-NEUTRAL signal: **total score ≥ 1.0**.

**Cooldown:** After a BUY or SELL signal, the same symbol-direction pair enters a cooldown (default: 4 candles × 5 min = 20 min) to prevent signal spam.

---

## TP / SL Computation

The TA/SL generator (`chart_rev/signals/ta_sl.py`) computes levels from ATR:

```
BUY:
  TP1 = entry + ATR × atr_multiple_tp    (default: 2.0×)
  TP2 = entry + ATR × atr_multiple_tp2   (default: 3.0×)
  SL  = entry - ATR × atr_multiple_sl    (default: 1.5×)

SELL: (inverse of BUY)
```

**S/R anchoring:** If a support level exists and SL is below it, SL is pulled up to support × 0.995. If a resistance level exists and SL is above it, SL is pulled down to resistance × 1.005.

**Confidence scoring:** Ranges 0-1, computed from:
- Trend direction alignment (primary timeframe + trendline structure)
- RSI zone (oversold enhances BUY, overbought enhances SELL)
- Bollinger %b zone (near lower band enhances BUY, near upper band enhances SELL)
- MACD histogram direction
- Candlestick pattern support

---

## Learning System

The learning engine (`chart_rev/signals/learning/`) implements the **Law of Proportionality**: `improvement ∝ log₂(total_trades)`.

### How it works

1. Every signal outcome is recorded as an `OutcomeRecord` with entry price, TP, SL, actual outcome (`hit_tp1` / `hit_tp2` / `hit_sl` / `expired`), PnL, max favorable excursion (MFE), and max adverse excursion (MAE).
2. Every `learning_interval` resolved outcomes (default: 10), the `ParameterTuner` computes adjustments:
   - **TP too tight?** If MFE consistently exceeds TP1 by >10%, widen `atr_multiple_tp`.
   - **SL too tight?** If MAE exceeds SL by >5%, widen `atr_multiple_sl`.
   - **Low win rate?** If win rate <40%, reduce `max_risk_per_trade_pct`.
3. Adjustments are bounded by `max_adjustment_per_pass` (default: 0.3) — no single learning pass can move a parameter by more than 0.3.
4. The `ParamRegistry` stores every version of the parameter set. You can rollback at any time.

### Proportionality math

```
confidence = min(log₂(max(n, 2)) / 10.0, 1.0)
delta = computed_delta × confidence
```

Early trades have meaningful impact. After ~1000 trades, confidence approaches 1.0 and learning naturally plateaus — preventing overfitting.

### Per-symbol learning

When `per_symbol_enabled: true`, the system learns symbol-specific offsets. If BTC's win rate deviates from the global average by >15%, it gets a custom SL/TP multiplier.

### Backtest learning passes

During backtests, `backtest_learning_passes: 5` means the system replays history multiple times, learning from each pass:
- Pass 1: default params → measure outcomes
- Pass 2: apply learned delta → measure improvement
- Pass 3+: repeat until diminishing returns
- Final report shows the learning curve per version

---

## Backtesting

### Runner (`chart_rev/backtest/runner.py`)

Replays historical OHLCV data through the full pipeline:

```bash
curl -X POST "http://localhost:8000/api/backtest?symbol=BTCUSDT&interval=1h&start=2025-01-01&end=2025-04-01"
```

Returns:

```json
{
  "symbol": "BTCUSDT",
  "signal": 142,
  "trades": 48,
  "metrics": {
    "win_rate": 0.562,
    "profit_factor": 1.48,
    "sharpe_ratio": 1.23,
    "max_drawdown_pct": 12.4,
    "avg_rr": 1.52,
    "total_pnl_pct": 34.2
  },
  "param_history": [
    {"pass": 1, "metrics": {"win_rate": 0.42, ...}},
    {"pass": 2, "metrics": {"win_rate": 0.51, ...}},
    {"pass": 3, "metrics": {"win_rate": 0.55, ...}}
  ]
}
```

### Metrics (`chart_rev/backtest/metrics.py`)

| Metric | Formula | Notes |
|---|---|---|
| Win Rate | wins / total | |
| Profit Factor | gross profit / gross loss | >1.0 = profitable |
| Sharpe Ratio | mean(returns) / std(returns) × √365 | Annualized |
| Max Drawdown | max(peak - trough) | Percentage |
| Avg R:R | mean(reward/risk) | Negative for losses |
| Avg PnL % | mean(pnl%) | Per trade |

### Optimizer (`chart_rev/backtest/optimizer.py`)

Grid search over parameter combinations. Optimizes for a composite score:

```
score = win_rate × 0.3 + min(PF, 5)/5 × 0.3 + min(Sharpe, 3)/3 × 0.2 + (1 - DD/50) × 0.2
```

---

## API Reference

All endpoints are at `http://localhost:8000`. The dashboard SPA is served at `/`.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/status` | Engine status, active symbols, learning state |
| `GET` | `/api/symbols` | List all symbols with current signals |
| `GET` | `/api/symbol/{symbol}` | Full analysis for one symbol |
| `GET` | `/api/signals?symbol=&limit=` | Historical signals |
| `GET` | `/api/candles/{symbol}?interval=&limit=` | Raw OHLCV candle data |
| `GET` | `/api/indicators/{symbol}?interval=` | Computed indicators |
| `POST` | `/api/backtest?symbol=&start=&end=&interval=` | Run backtest |
| `GET` | `/api/backtests` | Past backtest runs |
| `GET` | `/api/learning` | Learning engine status + version history |
| `GET` | `/api/config` | Current configuration |
| `WS` | `/ws` | Real-time event stream (signals, learning updates) |

### Example: getting a signal

```bash
curl -s http://localhost:8000/api/symbol/BTCUSDT | python -m json.tool
```

```json
{
  "symbol": "BTCUSDT",
  "direction": "BUY",
  "entry": 67500.0,
  "take_profit_1": 68100.0,
  "take_profit_2": 68400.0,
  "stop_loss": 67200.0,
  "confidence": 0.72,
  "risk_reward_ratio": 2.0,
  "filters_passed": ["trend", "volatility", "volume"],
  "filters_failed": [],
  "trend_direction": "uptrend",
  "pattern_count": 1,
  "details": "trend=uptrend, patterns=1, filters=3/3 passed, RR=2.0"
}
```

---

## Dashboard

Single-page application served at `/`. Built with:
- **Charts:** TradingView light weight-charts (CDN)
- **CSS:** Dark theme, zero framework
- **JS:** Vanilla ES6 with WebSocket for live updates

### Layout

```
┌──────────────────────────────────────────────────┐
│  Header: Status dot, signal count, learning v#   │
├──────────┬───────────────────────────────────────┤
│ Sidebar  │ Main Panel                            │
│ Watchlist│  Candlestick Chart                     │
│ (click   │  (timeframe buttons: 5m/15m/1h/4h/1d) │
│  to      ├───────────────────────────────────────┤
│  select) │  Signal Panel: Direction, Confidence, │
│          │  Entry, TP, SL, R:R                   │
│ Learning ├───────────────────────────────────────┤
│ Panel    │  Indicator Grid                        │
│ v#,      │  RSI, MACD, EMA9/21, BB%b, ATR,      │
│ trades,  │  Vol Ratio, Trend                     │
│ win rate │                                        │
└──────────┴───────────────────────────────────────┘
```

---

## WebSocket Events

Connect to `ws://localhost:8000/ws` for real-time updates:

```json
{"type": "signal", "symbol": "BTCUSDT", "direction": "BUY", "confidence": 0.72, "entry": 67500, "take_profit": 68100, "stop_loss": 67200}
{"type": "analysis_complete", "symbols_analyzed": 10, "signals_generated": 3, "duration_s": 4.2}
{"type": "learning", "version": 4, "total_trades": 87, "adjustments": 2}
{"type": "analysis_started", "symbols": 10}
```

---

## Alerting

Configure a webhook URL in `config/default.yaml` or `.env`:

```yaml
alerts:
  webhook_url: "https://discord.com/api/webhooks/..."
  min_confidence_for_alert: 0.8
```

The system POSTs a JSON payload for every signal above the confidence threshold:

```json
{
  "text": "🟢 *ChartReviwer Signal*\nSymbol: BTCUSDT\nDirection: BUY\nConfidence: 85%\nEntry: 67500\nTP: 68100 | SL: 67200\nR:R: 2.0",
  "username": "ChartReviwer"
}
```

---

## Testing

64 tests across 11 files covering every module.

```bash
# Run all tests
.venv/bin/python -m pytest tests/ -v

# Run specific test file
.venv/bin/python -m pytest tests/test_indicators.py -v

# Run with coverage
.venv/bin/python -m pytest tests/ --cov=chart_rev
```

### Test categories

| File | What it tests | Count |
|---|---|---|
| `test_indicators.py` | RSI, EMA, MACD, BB, ATR, Stochastic, OBV, momentum | 13 |
| `test_trendlines.py` | Pivot detection, linear fits, S/R levels, HH/HL structure | 8 |
| `test_patterns.py` | Doji, engulfing, morning/evening star, S/R zones | 5 |
| `test_filters.py` | Trend, volatility, volume, spread gates | 9 |
| `test_ta_sl.py` | TP/SL math, R:R, confidence, S/R anchoring | 5 |
| `test_generator.py` | Direction scoring, ATR precedence, cooldown | 4 |
| `test_learning.py` | Outcome recording, param registry, tuner math, rollbacks | 7 |
| `test_backtest.py` | Metrics computation, profit factor, Sharpe, DD | 4 |
| `test_ohlcv.py` | Candle data model | 2 |
| `test_api.py` | All REST endpoints, WebSocket, error handling | 7 |

Test isolation: `conftest.py` sets an in-memory SQLite database and applies test configuration overrides via `CHARTREV_DB_URL`.

---

## Directory Map

```
~/ChartReviwer/
├── pyproject.toml              # Project metadata + dependencies
├── config/default.yaml         # All tunable parameters
├── .env.example                # Secrets template
├── chart_rev/
│   ├── main.py                 # Entry point: python -m chart_rev.main
│   ├── config.py               # YAML + env loader (pydantic)
│   ├── constants.py            # Shared constants
│   ├── engine.py               # ChartAnalysisEngine (orchestrator)
│   ├── bus.py                  # Typed EventBus (pub/sub)
│   ├── events.py               # Event dataclasses
│   ├── ingestion/              # Market data pipeline
│   │   ├── ohlcv.py            # Multi-tf multi-symbol OHLCV
│   │   ├── rate_limiter.py     # Token-bucket per source
│   │   ├── store.py            # Symbol context cache
│   │   ├── ws_manager.py       # Binance WS stream
│   │   └── sources/            # Spot price adapters
│   ├── ta/                     # Technical analysis
│   │   ├── indicators.py       # numpy indicator engine
│   │   ├── trendlines.py       # Pivot + trendline detection
│   │   ├── patterns.py         # Candlestick + S/R patterns
│   │   └── filters.py          # 4 configurable gates
│   ├── signals/                # Signal generation
│   │   ├── generator.py        # Full pipeline orchestrator
│   │   ├── ta_sl.py            # TP/SL level computation
│   │   └── learning/           # Proportional feedback loop
│   ├── backtest/               # Historical validation
│   │   ├── runner.py           # OHLCV replay
│   │   ├── metrics.py          # Performance metrics
│   │   └── optimizer.py        # Parameter grid search
│   ├── api/app.py              # FastAPI + WebSocket
│   ├── dashboard/              # SPA: index.html, style.css, app.js
│   ├── persistence/            # SQLAlchemy async + models
│   ├── monitoring/metrics.py   # Prometheus gauges
│   └── alerts/webhook.py       # Discord/Telegram dispatch
├── tests/                      # 64 pytest tests
└── data/                       # Runtime (SQLite DB, logs)
```

---

## Operational Guide

### Running in production

```bash
cd ~/ChartReviwer
.venv/bin/python -m chart_rev.main &
```

The process serves REST + WebSocket + static dashboard on port 8000. Use a process manager (systemd, supervisord, or tmux) to keep it alive.

### Monitoring

- **Dashboard:** `http://localhost:8000` — real-time signals, charts, indicators, learning status
- **Prometheus:** Available at `/metrics` (if `prometheus_client` is installed). Gauges track cycle duration, signals per cycle, learning version, and error counts.
- **Logs:** Structured logging via `structlog` to stdout. Filter with `grep` / `journalctl` / your log aggregator.

### Autonomous validation workflow

The recommended process for proving the system works before any real use:

1. **90-day backtest** — Run on BTCUSDT with default params
   ```bash
   curl -X POST "http://localhost:8000/api/backtest?symbol=BTCUSDT&interval=1h"
   ```
2. **Parameter sweep** — Enable `backtest.parameter_sweep.enabled: true` and run optimizer
3. **Cross-symbol validation** — Backtest on ETH, SOL, BNB to verify generalization
4. **7-day live dry-run** — Let the system run on live data in read-only mode. Every signal is logged with simulated outcome tracking. The learning engine still learns from simulated TP/SL hits.
5. **Audit the learning curve** — Check `/api/learning` for version history. Verify win rate improves with each version.
6. **Deploy** — Once metrics stabilize above target thresholds, the system is ready.

### Health checks

```bash
# Is the process running?
curl -s http://localhost:8000/api/status | python -c "import sys,json; d=json.load(sys.stdin); print('OK' if d.get('running') else 'STOPPED')"

# Latest signals
curl -s http://localhost:8000/api/signals?limit=5

# Learning progress
curl -s http://localhost:8000/api/learning
```

### Troubleshooting

| Symptom | Likely Cause | Fix |
|---|---|---|
| Dashboard shows "Initializing..." | Engine hasn't completed first cycle | Wait for `analysis.poll_interval_s` (default 60s) |
| All indicators show "—" | Binance API unreachable | Check network, increase `rate_limit_per_minute` |
| No signals generated | Filters blocking everything | Check `filters.*.enabled`, lower `min_confidence` |
| Backtest returns 0 trades | No signals in date range | Increase `default_period_days`, check interval |
| Learning never triggers | `min_samples` not reached | Lower `min_samples` in config |
| WebSocket disconnects | Proxy/timeout | Dashboard auto-reconnects every 3s |

### Data storage

- **SQLite database:** `data/chart_rev.db` — stores signals, backtest runs, learning state, analysis runs
- **Reset:** Delete the DB file to clear all history. The engine recreates tables on restart.

### Dependencies

Core (no AI, no LLM): `fastapi`, `uvicorn`, `aiohttp`, `websockets`, `sqlalchemy[asyncio]`, `aiosqlite`, `pydantic`, `pydantic-settings`, `pyyaml`, `prometheus-client`, `structlog`, `numpy`, `pandas`, `scipy`.

Dev: `pytest`, `pytest-asyncio`, `httpx`.

---

## License

Internal use. Built for autonomous crypto chart analysis with zero AI dependency.
