from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from chart_rev.constants import BUY, SELL, NEUTRAL
from chart_rev.config import DASHBOARD_DIR, config
from chart_rev.engine import get_engine
from chart_rev.persistence.db import init_db, close_db
from chart_rev.predictions import build_prediction_data

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    engine = get_engine()
    await engine.start_analysis()
    yield
    engine = get_engine()
    await engine.shutdown()
    await close_db()


app = FastAPI(title="ChartReviwer", version="0.1.0", lifespan=lifespan)


@app.get("/api/status")
async def get_status():
    engine = get_engine()
    return engine.get_status()


@app.get("/api/symbols")
async def get_symbols():
    engine = get_engine()
    results = []
    for symbol in engine.symbols.active_symbols:
        ctx = engine.symbols.get(symbol)
        latest = None
        if ctx and ctx.current_signal:
            latest = ctx.current_signal
        results.append({
            "symbol": symbol,
            "active": ctx.active if ctx else True,
            "last_spot": ctx.last_spot if ctx else None,
            "current_signal": latest,
        })
    return {"symbols": results}


@app.get("/api/symbol/{symbol}")
async def get_symbol_detail(symbol: str):
    from chart_rev.signals.generator import SignalGenerator
    gen = SignalGenerator()
    result = await gen.evaluate(symbol)
    ai_model = f"{config.ai.provider}/{config.ai.model}" if config.ai.enabled else None
    return {
        "symbol": result.symbol,
        "direction": result.direction,
        "entry": result.entry,
        "take_profit_1": result.take_profit_1,
        "take_profit_2": result.take_profit_2,
        "stop_loss": result.stop_loss,
        "confidence": result.confidence,
        "risk_reward_ratio": result.risk_reward_ratio,
        "filters_passed": result.filters_passed,
        "filters_failed": result.filters_failed,
        "trend_direction": result.trendline.trend_direction if result.trendline else None,
        "pattern_count": len(result.pattern.candlestick) if result.pattern else 0,
        "details": result.details,
        "ai_review": result.ai_review.to_dict() if result.ai_review else None,
        "ai_model": ai_model,
    }


@app.get("/api/signals")
async def get_signals(symbol: str | None = None, limit: int = 50):
    from chart_rev.persistence import repo
    signals = await repo.get_signals(symbol, limit)
    return {"signals": signals}


@app.get("/api/ai/status")
async def get_ai_status():
    from chart_rev.signals.generator import SignalGenerator
    gen = SignalGenerator()
    last = gen.ai_brain.get_last_review()
    return {
        "available": gen.ai_brain.available,
        "enabled": config.ai.enabled,
        "model": config.ai.model,
        "provider": config.ai.provider,
        "review_on_every_cycle": config.ai.review_on_every_cycle,
        "last_review": last.to_dict() if last else None,
    }


@app.get("/api/backtests")
async def get_backtests(limit: int = 10):
    from chart_rev.persistence import repo
    runs = await repo.get_backtest_runs(limit)
    return {"backtests": runs}


@app.post("/api/backtest")
async def run_backtest(symbol: str = "BTCUSDT", start: str = "",
                       end: str = "", interval: str = "5m"):
    from datetime import datetime, timedelta, timezone
    if not end:
        end = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if not start:
        start = (datetime.now(timezone.utc) - timedelta(days=90)).strftime("%Y-%m-%d")
    engine = get_engine()
    result = await engine.run_backtest(symbol, start, end, interval)
    return result


@app.get("/api/learning")
async def get_learning_status():
    engine = get_engine()
    return engine.learning.get_status()


@app.get("/api/config")
async def get_config():
    from chart_rev.config import config
    return config.model_dump()


@app.get("/api/predictions")
async def list_predictions(
    symbol: str | None = None,
    direction: str | None = None,
    outcome: str | None = None,
    limit: int = 50,
    offset: int = 0,
):
    from chart_rev.persistence import repo
    preds = await repo.get_predictions(symbol, direction, outcome, limit, offset)
    return {"predictions": preds, "total": len(preds)}


@app.get("/api/predictions/{pred_id}")
async def get_prediction(pred_id: int):
    from chart_rev.persistence import repo
    pred = await repo.get_prediction(pred_id)
    if not pred:
        return {"error": "prediction not found"}
    return pred


@app.post("/api/predictions/{pred_id}/outcome")
async def update_prediction_outcome(pred_id: int, outcome: str,
                                     pnl_pct: float | None = None,
                                     exit_price: float | None = None,
                                     hit_time_s: float | None = None,
                                     mfe: float | None = None,
                                     mae: float | None = None):
    from chart_rev.persistence import repo
    outcome_data = {"outcome": outcome}
    if pnl_pct is not None:
        outcome_data["pnl_pct"] = pnl_pct
    if exit_price is not None:
        outcome_data["exit_price"] = exit_price
    if hit_time_s is not None:
        outcome_data["hit_time_s"] = hit_time_s
    if mfe is not None:
        outcome_data["mfe"] = mfe
    if mae is not None:
        outcome_data["mae"] = mae
    ok = await repo.update_prediction_outcome(pred_id, outcome_data)
    if not ok:
        return {"error": "prediction not found"}
    return {"success": True}


@app.get("/api/predictions/stats")
async def prediction_stats(symbol: str | None = None):
    from chart_rev.persistence import repo
    stats = await repo.get_prediction_stats(symbol)
    return stats


@app.get("/api/predictions/outcomes/review")
async def outcome_review(symbol: str | None = None, limit: int = 50):
    from chart_rev.persistence import repo
    preds = await repo.get_predictions(symbol=symbol, limit=limit)
    total = len(preds)
    outcomes = {}
    for p in preds:
        o = p.get("outcome", "pending")
        outcomes[o] = outcomes.get(o, 0) + 1
    wins = outcomes.get("hit_tp1", 0) + outcomes.get("hit_tp2", 0)
    losses = outcomes.get("hit_sl", 0)
    return {
        "total": total,
        "by_outcome": outcomes,
        "win_rate": round(wins / (wins + losses) * 100, 1) if (wins + losses) > 0 else 0,
        "total_wins": wins,
        "total_losses": losses,
    }


@app.get("/api/candles/{symbol}")
async def get_candles(symbol: str, interval: str = "1h", limit: int = 100):
    from chart_rev.ingestion.ohlcv import OHLCVFeed
    feed = OHLCVFeed()
    result = await feed.get_candles(symbol, interval, limit)
    if result.error:
        return {"error": result.error}
    return {"symbol": symbol, "interval": interval, "candles": [c.as_dict() for c in result.candles]}


@app.get("/api/indicators/{symbol}")
async def get_indicators(symbol: str, interval: str = "1h"):
    from chart_rev.ingestion.ohlcv import OHLCVFeed
    from chart_rev.ta.indicators import IndicatorEngine
    feed = OHLCVFeed()
    result = await feed.get_candles(symbol, interval)
    if result.error or not result.candles:
        return {"error": "no data"}
    ind = IndicatorEngine.compute_all(result.candles)
    return {
        "symbol": symbol,
        "interval": interval,
        "indicators": {
            k: v for k, v in ind.__dict__.items()
            if v is not None and k != "extra"
        },
    }


@app.get("/api/chart-drawings/{symbol}")
async def get_chart_drawings(symbol: str, interval: str | None = None):
    from chart_rev.signals.generator import SignalGenerator
    from chart_rev.ingestion.ohlcv import OHLCVFeed

    from chart_rev.constants import DEFAULT_LOOKBACK_CANDLES

    tf = interval or config.filters.trend.primary_tf
    gen = SignalGenerator()
    result = await gen.evaluate(symbol)
    feed = OHLCVFeed()
    candles_result = await feed.get_candles(symbol, tf, limit=DEFAULT_LOOKBACK_CANDLES.get(tf, 120))
    candles = candles_result.candles if not candles_result.error else []
    timestamps = [c.time // 1000 for c in candles]  # ms → s for TV

    def _ts_at(idx: int) -> int | None:
        if 0 <= idx < len(timestamps):
            return timestamps[idx]
        return None

    trendlines = []
    if result.trendline:
        for tl in result.trendline.trendlines:
            p1_ts = _ts_at(tl.start_index)
            p2_ts = _ts_at(tl.end_index)
            if p1_ts is not None and p2_ts is not None:
                trendlines.append({
                    "kind": tl.kind,
                    "strength": round(tl.strength, 2),
                    "touches": tl.touches,
                    "slope": round(tl.slope, 6),
                    "angle_deg": round(tl.angle_deg, 1),
                    "p1": {"time": p1_ts, "price": round(tl.price_at(tl.start_index), 2)},
                    "p2": {"time": p2_ts, "price": round(tl.price_at(tl.end_index), 2)},
                })

    levels = []
    if result.trendline:
        if result.trendline.support is not None:
            levels.append({"kind": "support", "price": round(result.trendline.support, 2), "label": "S1"})
        if result.trendline.resistance is not None:
            levels.append({"kind": "resistance", "price": round(result.trendline.resistance, 2), "label": "R1"})
    if result.direction != NEUTRAL and result.entry:
        levels.append({"kind": "entry_zone", "price_low": round(result.entry * 0.999, 2),
                        "price_high": round(result.entry * 1.001, 2), "label": "ENTRY"})
    if result.take_profit_1:
        levels.append({"kind": "take_profit", "price": round(result.take_profit_1, 2), "label": "TP1"})
    if result.take_profit_2:
        levels.append({"kind": "take_profit", "price": round(result.take_profit_2, 2), "label": "TP2"})
    if result.stop_loss:
        levels.append({"kind": "stop_loss", "price": round(result.stop_loss, 2), "label": "SL"})

    latest_ts = timestamps[-1] if timestamps else None
    patterns = []
    if result.pattern:
        for pat in result.pattern.candlestick:
            patterns.append({
                "name": pat.name,
                "direction": pat.direction,
                "strength": round(pat.strength, 2),
                "detail": pat.detail,
                "time": latest_ts,
            })

    indicators_out = {}
    for tf_key, ind in result.indicators.items():
        d = {}
        for k in ("rsi14", "rsi7", "macd_line", "macd_signal", "macd_histogram",
                  "ema9", "ema21", "ema50", "ema200",
                  "sma9", "sma21", "sma50", "sma200",
                  "bb_upper", "bb_middle", "bb_lower",
                  "atr14", "volume_sma", "volume"):
            v = getattr(ind, k, None)
            if v is not None:
                try:
                    d[k] = round(float(v), 6)
                except (TypeError, ValueError):
                    d[k] = v
        if d:
            indicators_out[tf_key] = d

    current_price = round(candles[-1].close, 2) if candles else None

    return {
        "symbol": result.symbol,
        "interval": tf,
        "ts": latest_ts,
        "price": current_price,
        "trendlines": trendlines,
        "levels": levels,
        "patterns": patterns,
        "pivots": {
            "highs": [{"index": p.index, "price": round(p.price, 2),
                       "time": _ts_at(p.index)}
                      for p in (result.trendline.pivots_high if result.trendline else [])],
            "lows": [{"index": p.index, "price": round(p.price, 2),
                      "time": _ts_at(p.index)}
                     for p in (result.trendline.pivots_low if result.trendline else [])],
        },
        "indicators": indicators_out,
        "signal": {
            "direction": result.direction,
            "confidence": round(result.confidence, 4),
            "entry": round(result.entry, 2) if result.entry else None,
            "take_profit_1": round(result.take_profit_1, 2) if result.take_profit_1 else None,
            "take_profit_2": round(result.take_profit_2, 2) if result.take_profit_2 else None,
            "stop_loss": round(result.stop_loss, 2) if result.stop_loss else None,
            "risk_reward_ratio": round(result.risk_reward_ratio, 2),
            "trend_direction": result.trendline.trend_direction if result.trendline else None,
            "filters_passed": result.filters_passed,
            "filters_failed": result.filters_failed,
        },
    }


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    engine = get_engine()
    q = engine.subscribe()
    try:
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=30)
                await websocket.send_json(event)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "ping"})
    except WebSocketDisconnect:
        engine.unsubscribe(q)


if DASHBOARD_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DASHBOARD_DIR), html=True), name="dashboard")
