from __future__ import annotations

import json
import logging

from sqlalchemy import or_, select

from chart_rev.persistence.db import async_session
from chart_rev.persistence.models import (
    AnalysisRun,
    BacktestRun,
    LearningState,
    LearningVersion,
    Prediction,
    Signal,
    Trade,
)

logger = logging.getLogger(__name__)


async def get_latest_signal(symbol: str) -> dict | None:
    async with async_session() as s:
        result = await s.execute(
            select(Signal)
            .where(Signal.symbol == symbol)
            .order_by(Signal.id.desc())
            .limit(1)
        )
        row = result.scalar_one_or_none()
        if row:
            return {
                "id": row.id,
                "symbol": row.symbol,
                "direction": row.direction,
                "confidence": row.confidence,
                "entry": row.entry,
                "take_profit_1": row.take_profit_1,
                "take_profit_2": row.take_profit_2,
                "stop_loss": row.stop_loss,
                "rr": row.risk_reward_ratio,
                "details": row.details,
                "ts": row.ts.isoformat() if row.ts else None,
            }
        return None


async def get_signals(symbol: str | None = None, limit: int = 50) -> list[dict]:
    async with async_session() as s:
        q = select(Signal).order_by(Signal.id.desc()).limit(limit)
        if symbol:
            q = q.where(Signal.symbol == symbol)
        rows = (await s.execute(q)).scalars().all()
        return [
            {
                "id": r.id,
                "symbol": r.symbol,
                "direction": r.direction,
                "confidence": r.confidence,
                "entry": r.entry,
                "tp1": r.take_profit_1,
                "sl": r.stop_loss,
                "outcome": r.outcome,
                "rr": r.risk_reward_ratio,
                "ts": r.ts.isoformat() if r.ts else None,
            }
            for r in rows
        ]


async def save_signal(signal_data: dict) -> int:
    async with async_session() as s:
        row = Signal(
            symbol=signal_data.get("symbol", ""),
            direction=signal_data.get("direction", ""),
            confidence=signal_data.get("confidence", 0.0),
            entry=signal_data.get("entry"),
            take_profit_1=signal_data.get("take_profit_1"),
            take_profit_2=signal_data.get("take_profit_2"),
            stop_loss=signal_data.get("stop_loss"),
            risk_reward_ratio=signal_data.get("risk_reward_ratio", 0.0),
            filters_passed=json.dumps(signal_data.get("filters_passed", [])),
            filters_failed=json.dumps(signal_data.get("filters_failed", [])),
            details=signal_data.get("details", ""),
        )
        s.add(row)
        await s.commit()
        return row.id


async def save_backtest_run(run_data: dict) -> int:
    async with async_session() as s:
        row = BacktestRun(
            symbol=run_data.get("symbol", ""),
            start_date=run_data.get("start"),
            end_date=run_data.get("end"),
            interval=run_data.get("interval", "5m"),
            params_json=json.dumps(run_data.get("params", {})),
            total_candles=run_data.get("total_candles", 0),
            signals_generated=run_data.get("signals_generated", 0),
            trades_executed=run_data.get("trades_executed", 0),
            win_rate=run_data.get("win_rate", 0.0),
            profit_factor=run_data.get("profit_factor", 0.0),
            sharpe_ratio=run_data.get("sharpe_ratio", 0.0),
            max_drawdown_pct=run_data.get("max_drawdown_pct", 0.0),
            avg_rr=run_data.get("avg_rr", 0.0),
            total_pnl_pct=run_data.get("total_pnl_pct", 0.0),
            learning_passes=run_data.get("learning_passes", 0),
            param_history=json.dumps(run_data.get("param_history", [])),
        )
        s.add(row)
        await s.commit()
        return row.id


async def get_backtest_runs(limit: int = 20) -> list[dict]:
    async with async_session() as s:
        rows = (await s.execute(
            select(BacktestRun).order_by(BacktestRun.id.desc()).limit(limit)
        )).scalars().all()
        return [
            {
                "id": r.id,
                "symbol": r.symbol,
                "start": r.start_date,
                "end": r.end_date,
                "win_rate": r.win_rate,
                "profit_factor": r.profit_factor,
                "sharpe": r.sharpe_ratio,
                "max_dd": r.max_drawdown_pct,
                "trades": r.trades_executed,
                "learning_passes": r.learning_passes,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]


async def save_trade(trade_data: dict) -> int:
    async with async_session() as s:
        row = Trade(
            symbol=trade_data.get("symbol", ""),
            side=trade_data.get("side", ""),
            entry_price=trade_data.get("entry_price"),
            exit_price=trade_data.get("exit_price"),
            quantity=trade_data.get("quantity"),
            pnl=trade_data.get("pnl"),
            pnl_pct=trade_data.get("pnl_pct"),
            exit_reason=trade_data.get("exit_reason", ""),
            duration_s=trade_data.get("duration_s"),
        )
        s.add(row)
        await s.commit()
        return row.id


async def get_learning_state() -> dict:
    async with async_session() as s:
        row = (await s.execute(
            select(LearningState).where(LearningState.id == 1)
        )).scalar_one_or_none()
        if not row:
            return {"version": 0, "params": {}, "total_outcomes": 0}
        return {
            "version": row.version,
            "params": json.loads(row.params_json) if row.params_json else {},
            "total_outcomes": row.total_outcomes,
        }


async def save_learning_state(version: int, params: dict,
                               total_outcomes: int) -> None:
    async with async_session() as s:
        row = (await s.execute(
            select(LearningState).where(LearningState.id == 1)
        )).scalar_one_or_none()
        if row:
            row.version = version
            row.params_json = json.dumps(params)
            row.total_outcomes = total_outcomes
        else:
            s.add(LearningState(
                id=1, version=version,
                params_json=json.dumps(params),
                total_outcomes=total_outcomes,
            ))
        await s.commit()


async def save_learning_version(version: int, params: dict,
                                 adjustments: list[dict],
                                 summary: str) -> int:
    async with async_session() as s:
        row = LearningVersion(
            version=version,
            params_json=json.dumps(params),
            adjustments_json=json.dumps(adjustments),
            summary=summary,
        )
        s.add(row)
        await s.commit()
        return row.id


async def record_analysis_run(symbols: int, signals: int,
                               duration_s: float) -> int:
    async with async_session() as s:
        row = AnalysisRun(
            symbols_analyzed=symbols,
            signals_generated=signals,
            duration_s=duration_s,
        )
        s.add(row)
        await s.commit()
        return row.id


async def save_prediction(pred_data: dict) -> int:
    async with async_session() as s:
        row = Prediction(
            signal_id=pred_data.get("signal_id"),
            symbol=pred_data.get("symbol", ""),
            timeframe=pred_data.get("timeframe", "1m"),
            direction=pred_data.get("direction", "NEUTRAL"),
            confidence=pred_data.get("confidence", 0.0),
            entry=pred_data.get("entry"),
            take_profit_1=pred_data.get("take_profit_1"),
            take_profit_2=pred_data.get("take_profit_2"),
            stop_loss=pred_data.get("stop_loss"),
            risk_reward_ratio=pred_data.get("risk_reward_ratio", 0.0),
            price_at_prediction=pred_data.get("price_at_prediction"),
            buy_score=pred_data.get("buy_score"),
            sell_score=pred_data.get("sell_score"),
            indicators_json=json.dumps(pred_data.get("indicators", {})),
            trendlines_json=json.dumps(pred_data.get("trendlines", {})),
            patterns_json=json.dumps(pred_data.get("patterns", {})),
            filters_json=json.dumps(pred_data.get("filters", [])),
            microstructure_json=json.dumps(pred_data.get("microstructure", {})),
            ai_review_json=json.dumps(pred_data.get("ai_review", {})),
            errors_json=json.dumps(pred_data.get("errors", [])),
            ai_provider=pred_data.get("ai_provider"),
            ai_model=pred_data.get("ai_model"),
            ai_tokens_used=pred_data.get("ai_tokens_used"),
        )
        s.add(row)
        await s.commit()
        return row.id


async def get_predictions(
    symbol: str | None = None,
    direction: str | None = None,
    outcome: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    async with async_session() as s:
        q = select(Prediction).order_by(Prediction.id.desc()).limit(limit).offset(offset)
        if symbol:
            q = q.where(Prediction.symbol == symbol)
        if direction:
            q = q.where(Prediction.direction == direction)
        if outcome is not None:
            if outcome == "pending":
                q = q.where(or_(Prediction.outcome == "", Prediction.outcome == "pending"))
            else:
                q = q.where(Prediction.outcome == outcome)
        rows = (await s.execute(q)).scalars().all()
        return [_pred_to_dict(r) for r in rows]


async def get_prediction(pred_id: int) -> dict | None:
    async with async_session() as s:
        row = (await s.execute(
            select(Prediction).where(Prediction.id == pred_id)
        )).scalar_one_or_none()
        if not row:
            return None
        return _pred_to_dict(row)


async def update_prediction_outcome(pred_id: int, outcome_data: dict) -> bool:
    async with async_session() as s:
        row = (await s.execute(
            select(Prediction).where(Prediction.id == pred_id)
        )).scalar_one_or_none()
        if not row:
            return False
        if "outcome" in outcome_data:
            row.outcome = outcome_data["outcome"]
        if "pnl_pct" in outcome_data:
            row.outcome_pnl_pct = outcome_data["pnl_pct"]
        if "exit_price" in outcome_data:
            row.outcome_exit_price = outcome_data["exit_price"]
        if "hit_time_s" in outcome_data:
            row.outcome_hit_time_s = outcome_data["hit_time_s"]
        if "mfe" in outcome_data:
            row.outcome_mfe = outcome_data["mfe"]
        if "mae" in outcome_data:
            row.outcome_mae = outcome_data["mae"]
        await s.commit()
        return True


async def get_prediction_stats(symbol: str | None = None) -> dict:
    async with async_session() as s:
        q = select(Prediction)
        if symbol:
            q = q.where(Prediction.symbol == symbol)
        rows = (await s.execute(q)).scalars().all()

        total = len(rows)
        outcomes = {}
        for r in rows:
            o = r.outcome or "pending"
            outcomes[o] = outcomes.get(o, 0) + 1
        return {
            "total": total,
            "by_outcome": outcomes,
        }


def _pred_to_dict(r: Prediction) -> dict:
    return {
        "id": r.id,
        "signal_id": r.signal_id,
        "symbol": r.symbol,
        "timeframe": r.timeframe,
        "direction": r.direction,
        "confidence": r.confidence,
        "entry": r.entry,
        "take_profit_1": r.take_profit_1,
        "take_profit_2": r.take_profit_2,
        "stop_loss": r.stop_loss,
        "risk_reward_ratio": r.risk_reward_ratio,
        "price_at_prediction": r.price_at_prediction,
        "buy_score": r.buy_score,
        "sell_score": r.sell_score,
        "indicators": json.loads(r.indicators_json) if r.indicators_json else {},
        "trendlines": json.loads(r.trendlines_json) if r.trendlines_json else {},
        "patterns": json.loads(r.patterns_json) if r.patterns_json else {},
        "filters": json.loads(r.filters_json) if r.filters_json else [],
        "microstructure": json.loads(r.microstructure_json) if r.microstructure_json else {},
        "ai_review": json.loads(r.ai_review_json) if r.ai_review_json else {},
        "errors": json.loads(r.errors_json) if r.errors_json else [],
        "ai_provider": r.ai_provider,
        "ai_model": r.ai_model,
        "ai_tokens_used": r.ai_tokens_used,
        "outcome": r.outcome or "pending",
        "outcome_pnl_pct": r.outcome_pnl_pct,
        "outcome_exit_price": r.outcome_exit_price,
        "outcome_hit_time_s": r.outcome_hit_time_s,
        "outcome_mfe": r.outcome_mfe,
        "outcome_mae": r.outcome_mae,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }
