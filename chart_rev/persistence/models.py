from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, Float, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class AnalyzedSymbol(Base):
    __tablename__ = "analyzed_symbols"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), unique=True, nullable=False)
    active = Column(Integer, default=1)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime, default=utcnow)
    symbols_analyzed = Column(Integer, default=0)
    signals_generated = Column(Integer, default=0)
    duration_s = Column(Float, default=0.0)


class Signal(Base):
    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False)
    direction = Column(String(10), nullable=False)  # BUY / SELL / NEUTRAL
    confidence = Column(Float, default=0.0)
    entry = Column(Float)
    take_profit_1 = Column(Float)
    take_profit_2 = Column(Float)
    stop_loss = Column(Float)
    risk_reward_ratio = Column(Float, default=0.0)
    filters_passed = Column(Text, default="")  # JSON
    filters_failed = Column(Text, default="")  # JSON
    details = Column(Text, default="")
    ts = Column(DateTime, default=utcnow)

    # outcome (filled after backtest or live follow-through)
    outcome = Column(String(20), default="")      # hit_tp1 / hit_tp2 / hit_sl / expired / open
    outcome_pnl_pct = Column(Float)
    outcome_ts = Column(DateTime)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False)
    start_date = Column(String(20))
    end_date = Column(String(20))
    interval = Column(String(5), default="5m")
    params_json = Column(Text, default="{}")  # JSON of params used
    total_candles = Column(Integer, default=0)
    signals_generated = Column(Integer, default=0)
    trades_executed = Column(Integer, default=0)
    win_rate = Column(Float, default=0.0)
    profit_factor = Column(Float, default=0.0)
    sharpe_ratio = Column(Float, default=0.0)
    max_drawdown_pct = Column(Float, default=0.0)
    avg_rr = Column(Float, default=0.0)
    total_pnl_pct = Column(Float, default=0.0)
    learning_passes = Column(Integer, default=0)
    param_history = Column(Text, default="[]")  # JSON
    created_at = Column(DateTime, default=utcnow)


class LearningState(Base):
    __tablename__ = "learning_state"

    id = Column(Integer, primary_key=True, default=1)
    version = Column(Integer, default=0)
    params_json = Column(Text, default="{}")
    total_outcomes = Column(Integer, default=0)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    symbol = Column(String(20), nullable=False)
    side = Column(String(10), nullable=False)
    entry_price = Column(Float)
    exit_price = Column(Float)
    quantity = Column(Float)
    pnl = Column(Float)
    pnl_pct = Column(Float)
    exit_reason = Column(String(50))
    duration_s = Column(Float)
    ts_entry = Column(DateTime)
    ts_exit = Column(DateTime, default=utcnow)


class LearningVersion(Base):
    __tablename__ = "learning_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    version = Column(Integer, nullable=False)
    params_json = Column(Text, default="{}")
    adjustments_json = Column(Text, default="[]")
    summary = Column(String(255), default="")
    created_at = Column(DateTime, default=utcnow)


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(Integer)  # FK to signals.id, nullable
    symbol = Column(String(20), nullable=False, index=True)
    timeframe = Column(String(5), default="1m")
    direction = Column(String(10), nullable=False)
    confidence = Column(Float, default=0.0)
    entry = Column(Float)
    take_profit_1 = Column(Float)
    take_profit_2 = Column(Float)
    stop_loss = Column(Float)
    risk_reward_ratio = Column(Float, default=0.0)
    price_at_prediction = Column(Float)  # close price when prediction was made
    buy_score = Column(Float)
    sell_score = Column(Float)

    # JSON snapshots of full analysis context
    indicators_json = Column(Text, default="{}")       # dict[tf, IndicatorResult]
    trendlines_json = Column(Text, default="{}")        # TrendlineResult
    patterns_json = Column(Text, default="{}")           # PatternResult
    filters_json = Column(Text, default="[]")            # list[FilterResult]
    microstructure_json = Column(Text, default="{}")     # MicroStructureSnapshot
    ai_review_json = Column(Text, default="{}")          # AIReview
    errors_json = Column(Text, default="[]")             # list[str]

    # AI metadata
    ai_provider = Column(String(20))
    ai_model = Column(String(50))
    ai_tokens_used = Column(Integer)

    # Outcome (filled later via follow-up review)
    outcome = Column(String(20), default="")       # hit_tp1 / hit_tp2 / hit_sl / expired / open / pending
    outcome_pnl_pct = Column(Float)
    outcome_exit_price = Column(Float)
    outcome_hit_time_s = Column(Float)              # seconds from entry to exit
    outcome_mfe = Column(Float)                      # max favorable excursion
    outcome_mae = Column(Float)                      # max adverse excursion
    outcome_ts = Column(DateTime)

    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
