from __future__ import annotations

import logging
from datetime import datetime

from chart_rev.ai.schema import AIReview
from chart_rev.signals.generator import SignalResult
from chart_rev.ta.indicators import IndicatorResult
from chart_rev.ta.trendlines import TrendlineResult
from chart_rev.ta.patterns import PatternResult
from chart_rev.ta.filters import FilterResult
from chart_rev.ingestion.microstructure import MicroStructureSnapshot

logger = logging.getLogger(__name__)


def _indicator_to_dict(ind: IndicatorResult | None) -> dict:
    if ind is None:
        return {}
    return {k: v for k, v in ind.__dict__.items() if v is not None and k != "extra"}


def _indicators_to_dict(indicators: dict[str, IndicatorResult]) -> dict:
    return {tf: _indicator_to_dict(ind) for tf, ind in indicators.items()}


def _trendline_to_dict(tl: TrendlineResult | None) -> dict:
    if tl is None:
        return {}
    return {
        "trend_direction": tl.trend_direction,
        "support": tl.support,
        "resistance": tl.resistance,
        "detail": tl.detail,
        "pivots_high": [{"index": p.index, "price": p.price, "kind": p.kind}
                         for p in tl.pivots_high],
        "pivots_low": [{"index": p.index, "price": p.price, "kind": p.kind}
                        for p in tl.pivots_low],
        "trendlines": [
            {"kind": t.kind, "slope": t.slope, "intercept": t.intercept,
             "start_index": t.start_index, "end_index": t.end_index,
             "touches": t.touches, "angle_deg": t.angle_deg, "strength": t.strength}
            for t in tl.trendlines
        ],
    }


def _patterns_to_dict(pat: PatternResult | None) -> dict:
    if pat is None:
        return {}
    return {
        "candlestick": [
            {"name": p.name, "direction": p.direction,
             "strength": p.strength, "detail": p.detail}
            for p in pat.candlestick
        ],
        "support_resistance": pat.support_resistance,
        "detail": pat.detail,
    }


def _filters_to_dict(filters: list[FilterResult]) -> list[dict]:
    return [
        {"name": f.name, "passes": f.passes,
         "reason": f.reason, "strength": f.strength}
        for f in filters
    ]


def _micro_to_dict(micro: MicroStructureSnapshot | None) -> dict:
    if micro is None:
        return {}
    result = {
        "symbol": micro.symbol,
        "tick_direction": micro.tick_direction,
        "tick_surge": micro.tick_surge,
        "cumulative_volume_delta": micro.cumulative_volume_delta,
        "ts": micro.ts,
    }
    if micro.order_book:
        ob = micro.order_book
        result["order_book"] = {
            "bid_volume": ob.bid_volume,
            "ask_volume": ob.ask_volume,
            "imbalance": ob.imbalance,
            "spread_pct": ob.spread_pct,
            "mid_price": ob.mid_price,
            "bids": ob.bids[:10],
            "asks": ob.asks[:10],
            "ts": ob.ts,
        }
    return result


def _ai_review_to_dict(rev: AIReview | None) -> dict:
    if rev is None:
        return {}
    return rev.to_dict()


def build_prediction_data(
    signal: SignalResult,
    signal_id: int | None = None,
    micro_snap: MicroStructureSnapshot | None = None,
    ai_tokens_used: int | None = None,
    ai_provider: str | None = None,
    ai_model: str | None = None,
    buy_score: float | None = None,
    sell_score: float | None = None,
    price_at_prediction: float | None = None,
    timeframe: str | None = None,
) -> dict:
    if price_at_prediction is None:
        price_at_prediction = signal.entry
    return {
        "signal_id": signal_id,
        "symbol": signal.symbol,
        "timeframe": timeframe or "1m",
        "direction": signal.direction,
        "confidence": signal.confidence,
        "entry": signal.entry,
        "take_profit_1": signal.take_profit_1,
        "take_profit_2": signal.take_profit_2,
        "stop_loss": signal.stop_loss,
        "risk_reward_ratio": signal.risk_reward_ratio,
        "price_at_prediction": price_at_prediction,
        "buy_score": buy_score,
        "sell_score": sell_score,
        "indicators": _indicators_to_dict(signal.indicators),
        "trendlines": _trendline_to_dict(signal.trendline),
        "patterns": _patterns_to_dict(signal.pattern),
        "filters": _filters_to_dict(signal.filters),
        "microstructure": _micro_to_dict(micro_snap),
        "ai_review": _ai_review_to_dict(signal.ai_review),
        "errors": signal.errors,
        "ai_provider": ai_provider,
        "ai_model": ai_model,
        "ai_tokens_used": ai_tokens_used,
    }
