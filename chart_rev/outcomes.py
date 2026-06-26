from __future__ import annotations

import logging
import time
from datetime import datetime

from chart_rev.constants import BUY, SELL, NEUTRAL
from chart_rev.ingestion.ohlcv import OHLCVFeed
from chart_rev.persistence import repo

logger = logging.getLogger(__name__)

CHECK_INTERVAL_S = 15
MAX_PREDICTION_AGE_H = 24


async def check_pending_predictions(ohlcv: OHLCVFeed | None = None) -> int:
    if ohlcv is None:
        ohlcv = OHLCVFeed()

    predictions = await repo.get_predictions(outcome="pending", limit=100)
    if not predictions:
        predictions = await repo.get_predictions(outcome="", limit=100)

    if not predictions:
        return 0

    resolved = 0
    now_s = time.time()

    for pred in predictions:
        pred_id = pred["id"]
        symbol = pred["symbol"]
        direction = pred["direction"]
        entry = pred["entry"]
        tp1 = pred.get("take_profit_1")
        tp2 = pred.get("take_profit_2")
        sl = pred.get("stop_loss")

        if direction in (NEUTRAL, None) or entry is None or entry <= 0:
            await repo.update_prediction_outcome(pred_id, {"outcome": "expired"})
            resolved += 1
            continue

        if not sl and not tp1:
            continue

        created_ts = pred.get("created_at")
        prediction_ts = now_s
        if created_ts:
            try:
                prediction_dt = datetime.fromisoformat(created_ts)
                prediction_ts = prediction_dt.timestamp()
                age_h = (now_s - prediction_ts) / 3600
                if age_h > MAX_PREDICTION_AGE_H:
                    await repo.update_prediction_outcome(pred_id, {"outcome": "expired"})
                    resolved += 1
                    continue
            except (ValueError, TypeError):
                pass

        try:
            result = await ohlcv.get_candles(symbol, interval="1m", limit=2)
            if result.error or not result.candles:
                continue
        except Exception:
            logger.debug("Outcome check: no candles for %s", symbol, exc_info=True)
            continue

        latest = result.candles[-1]
        high = latest.high
        low = latest.low

        mfe = None
        mae = None

        if direction == BUY:
            hit_tp1 = tp1 is not None and high >= tp1
            hit_tp2 = tp2 is not None and high >= tp2
            hit_sl = sl is not None and low <= sl

            best = max(high, entry)
            worst = min(low, entry)
            mfe = (best - entry) / entry * 100
            mae = (entry - worst) / entry * 100

        elif direction == SELL:
            hit_tp1 = tp1 is not None and low <= tp1
            hit_tp2 = tp2 is not None and low <= tp2
            hit_sl = sl is not None and high >= sl

            best = min(low, entry)
            worst = max(high, entry)
            mfe = (entry - best) / entry * 100
            mae = (worst - entry) / entry * 100
        else:
            continue

        outcome = None
        exit_price = None
        pnl_pct = None

        if hit_sl:
            outcome = "hit_sl"
            exit_price = sl
            pnl_pct = -abs((sl - entry) / entry * 100)
        elif hit_tp2:
            outcome = "hit_tp2"
            exit_price = tp2
            pnl_pct = abs((tp2 - entry) / entry * 100)
        elif hit_tp1:
            outcome = "hit_tp1"
            exit_price = tp1
            pnl_pct = abs((tp1 - entry) / entry * 100)

        if outcome:
            hit_time_s = now_s - prediction_ts
            outcome_data = {
                "outcome": outcome,
                "exit_price": exit_price,
                "pnl_pct": round(pnl_pct, 4) if pnl_pct is not None else None,
                "hit_time_s": round(abs(hit_time_s), 1) if hit_time_s else None,
                "mfe": round(mfe, 4) if mfe is not None else None,
                "mae": round(mae, 4) if mae is not None else None,
            }
            ok = await repo.update_prediction_outcome(pred_id, outcome_data)
            if ok:
                resolved += 1
                d = pred.get("direction", "?")
                logger.info("Outcome: %s %s %s → %s (pnl=%s%%)",
                            symbol, d, pred_id, outcome,
                            f"{pnl_pct:+.2f}" if pnl_pct else "?")

    return resolved
