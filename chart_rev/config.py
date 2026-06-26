from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "default.yaml"
DATA_DIR = ROOT / "data"
DASHBOARD_DIR = Path(__file__).resolve().parent / "dashboard"


class BotCfg(BaseModel):
    mode: str = "scalping"
    http_host: str = "0.0.0.0"
    http_port: int = 8000
    dry_run: bool = True


class AnalysisCfg(BaseModel):
    poll_interval_s: int = 60
    max_symbols: int = 6
    default_timeframes: list[str] = ["1m", "5m"]
    default_indicators: list[str] = [
        "rsi14", "macd", "ema9", "ema21", "ema50",
        "bollinger_bands", "atr14", "volume_sma20", "stochastic",
    ]


class ExchangeCfg(BaseModel):
    enabled: bool = True
    rest_base: str = ""
    ws_base: str = ""
    rate_limit_per_minute: int = 1200


class ExchangesCfg(BaseModel):
    binance: ExchangeCfg = ExchangeCfg(
        rest_base="https://api.binance.com",
        ws_base="wss://stream.binance.com:9443/stream",
    )
    coinbase: ExchangeCfg = ExchangeCfg(
        rest_base="https://api.exchange.coinbase.com",
        rate_limit_per_minute=300,
    )


class TrendFilterCfg(BaseModel):
    enabled: bool = True
    primary_tf: str = "1m"
    align_tfs: list[str] = ["5m", "15m"]


class VolatilityFilterCfg(BaseModel):
    enabled: bool = True
    min_atr_pct: float = 0.02
    max_atr_pct: float = 2.0


class VolumeFilterCfg(BaseModel):
    enabled: bool = True
    min_ratio: float = 1.2
    volume_tf: str = "1m"


class SpreadFilterCfg(BaseModel):
    enabled: bool = True
    max_spread_pct: float = 0.05


class MicrostructureCfg(BaseModel):
    enabled: bool = True
    order_book_depth: int = 10
    imbalance_threshold: float = 1.5
    tick_surge_pct: float = 0.05
    cvd_window_seconds: int = 60
    ws_retry_delay_s: float = 5.0


class FiltersCfg(BaseModel):
    trend: TrendFilterCfg = TrendFilterCfg()
    volatility: VolatilityFilterCfg = VolatilityFilterCfg()
    volume: VolumeFilterCfg = VolumeFilterCfg()
    spread: SpreadFilterCfg = SpreadFilterCfg()
    microstructure: MicrostructureCfg = MicrostructureCfg()


class DefaultTASLCfg(BaseModel):
    atr_multiple_tp: float = 1.5
    atr_multiple_sl: float = 1.0
    atr_multiple_tp2: float = 2.5
    trailing_activation_pct: float = 0.3
    trailing_distance_pct: float = 0.15
    max_risk_per_trade_pct: float = 0.5


class TASLCfg(BaseModel):
    default: DefaultTASLCfg = DefaultTASLCfg()


class SignalsCfg(BaseModel):
    min_confidence: float = 0.3
    require_filter_alignment: bool = False
    cooldown_candles: int = 0


class ExecutionCfg(BaseModel):
    enabled: bool = False
    max_position_size_usdt: float = 50.0
    min_position_size_usdt: float = 10.0
    max_open_positions: int = 3
    max_daily_trades: int = 50
    tp_mode: str = "oco"
    sl_mode: str = "oco"
    use_futures: bool = False
    leverage: int = 1
    auto_trade: bool = False


class LearningCfg(BaseModel):
    enabled: bool = True
    min_samples: int = 5
    learning_interval: int = 5
    max_adjustment_per_pass: float = 0.2
    target_win_rate: float = 0.55
    per_symbol_enabled: bool = True
    regime_aware: bool = True
    backtest_learning_passes: int = 5
    per_trade_update: bool = True


class ParameterSweepCfg(BaseModel):
    enabled: bool = False
    max_combinations: int = 100


class BacktestCfg(BaseModel):
    default_period_days: int = 7
    min_trades_for_valid: int = 50
    parameter_sweep: ParameterSweepCfg = ParameterSweepCfg()


class AlertsCfg(BaseModel):
    webhook_url: str = ""
    min_confidence_for_alert: float = 0.7


class AICfg(BaseModel):
    enabled: bool = True
    provider: str = "gemini"
    model: str = "gemini-2.5-flash"
    temperature: float = 0.3
    max_tokens: int = 250000
    timeout_s: int = 30
    analysis_depth: str = "quick"
    review_on_every_cycle: bool = True
    override_confidence: bool = True
    fpem: str = ""


class Config(BaseModel):
    bot: BotCfg = BotCfg()
    analysis: AnalysisCfg = AnalysisCfg()
    exchanges: ExchangesCfg = ExchangesCfg()
    symbols: list[str] = [
        "BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT",
    ]
    filters: FiltersCfg = FiltersCfg()
    microstructure: MicrostructureCfg = MicrostructureCfg()
    ta_sl: TASLCfg = TASLCfg()
    signals: SignalsCfg = SignalsCfg()
    execution: ExecutionCfg = ExecutionCfg()
    learning: LearningCfg = LearningCfg()
    backtest: BacktestCfg = BacktestCfg()
    alerts: AlertsCfg = AlertsCfg()
    ai: AICfg = AICfg()


class Secrets(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"), env_file_encoding="utf-8", extra="ignore"
    )
    alert_webhook_url: str = ""
    openai_api_key: str = ""
    gemini_api_key: str = ""
    binance_api_key: str = ""
    binance_secret_key: str = ""


def _apply_env_overrides(data: dict[str, Any], prefix: str = "CHARTREV_") -> dict[str, Any]:
    for key, val in os.environ.items():
        if not key.startswith(prefix):
            continue
        path = key[len(prefix):].lower().split("__")
        node = data
        for part in path[:-1]:
            node = node.setdefault(part, {})
            if not isinstance(node, dict):
                break
        else:
            leaf = path[-1]
            existing = node.get(leaf)
            node[leaf] = _coerce(val, existing)
    return data


def _coerce(val: str, like: Any) -> Any:
    if isinstance(like, bool):
        return val.lower() in ("1", "true", "yes", "on")
    if isinstance(like, int):
        try:
            return int(val)
        except ValueError:
            return val
    if isinstance(like, float):
        try:
            return float(val)
        except ValueError:
            return val
    return val


def load_config() -> Config:
    raw: dict[str, Any] = {}
    if CONFIG_PATH.exists():
        raw = yaml.safe_load(CONFIG_PATH.read_text()) or {}
    raw = _apply_env_overrides(raw)
    return Config(**raw)


DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_URL = os.environ.get("CHARTREV_DB_URL") or f"sqlite+aiosqlite:///{DATA_DIR / 'chart_rev.db'}"

config: Config = load_config()
secrets: Secrets = Secrets()
