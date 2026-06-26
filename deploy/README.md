# ChartReviwer Deployment

## Quick Start

```bash
cd ~/ChartReviwer
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m chart_rev.main
```

Open http://localhost:8000

## Run Tests

```bash
.venv/bin/python -m pytest tests/ -v
```

## Backtest

```bash
curl -X POST "http://localhost:8000/api/backtest?symbol=BTCUSDT&interval=1h"
```
