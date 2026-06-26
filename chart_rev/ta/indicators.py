from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class IndicatorResult:
    rsi14: float | None = None
    rsi7: float | None = None
    macd_line: float | None = None
    macd_signal: float | None = None
    macd_histogram: float | None = None
    ema9: float | None = None
    ema21: float | None = None
    ema50: float | None = None
    ema200: float | None = None
    sma9: float | None = None
    sma21: float | None = None
    sma50: float | None = None
    sma200: float | None = None
    bb_upper: float | None = None
    bb_middle: float | None = None
    bb_lower: float | None = None
    bb_width_pct: float | None = None
    bb_percent_b: float | None = None
    atr14: float | None = None
    volume_sma20: float | None = None
    volume_ratio: float | None = None
    stochastic_k: float | None = None
    stochastic_d: float | None = None
    obv: float | None = None
    obv_ema: float | None = None
    high_session: float | None = None
    low_session: float | None = None
    momentum_5c_pct: float | None = None
    trend: str | None = None
    extra: dict = field(default_factory=dict)


def _ema(values: np.ndarray, period: int) -> float:
    if len(values) == 0:
        return 0.0
    if len(values) < period:
        return float(np.mean(values))
    k = 2.0 / (period + 1)
    seed = float(np.mean(values[:period]))
    val = seed
    for v in values[period:]:
        val = v * k + val * (1 - k)
    return val


def _rsi(values: np.ndarray, period: int = 14) -> float:
    if len(values) < period + 1:
        return 50.0
    deltas = np.diff(values)
    recent = deltas[-period:]
    gains = np.sum(np.maximum(recent, 0.0)) / period
    losses = np.sum(np.abs(np.minimum(recent, 0.0))) / period
    if losses == 0:
        return 100.0
    return round(100.0 - 100.0 / (1.0 + gains / losses), 1)


def _atr(bars: list, period: int = 14) -> float:
    trs = []
    for i in range(1, len(bars)):
        h = bars[i].high if hasattr(bars[i], 'high') else bars[i]['high']
        lo = bars[i].low if hasattr(bars[i], 'low') else bars[i]['low']
        pc = bars[i - 1].close if hasattr(bars[i - 1], 'close') else bars[i - 1]['close']
        trs.append(max(h - lo, abs(h - pc), abs(lo - pc)))
    recent = trs[-period:] if trs else [0.0]
    return round(sum(recent) / len(recent), 2) if recent else 0.0


def _macd(values: np.ndarray, fast: int = 12, slow: int = 26, signal: int = 9):
    if len(values) < slow + signal:
        return None, None, None
    ema_fast = _ema(values, fast)
    ema_slow = _ema(values, slow)
    macd_line = ema_fast - ema_slow
    macd_signal_val = macd_line
    return macd_line, macd_signal_val, macd_line - macd_signal_val


def _bollinger(values: np.ndarray, period: int = 20, std_dev: float = 2.0):
    if len(values) < period:
        return None, None, None, None, None
    recent = values[-period:]
    middle = float(np.mean(recent))
    std = float(np.std(recent, ddof=1))
    upper = round(middle + std_dev * std, 6)
    lower = round(middle - std_dev * std, 6)
    width_pct = round((upper - lower) / middle * 100, 2) if middle != 0 else 0.0
    last = float(values[-1])
    percent_b = round((last - lower) / (upper - lower), 3) if upper != lower else 0.5
    return upper, round(middle, 6), lower, width_pct, percent_b


def _stochastic(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray,
                k_period: int = 14, k_smooth: int = 3, d_period: int = 3):
    if len(closes) < k_period + d_period:
        return None, None
    recent_h = np.max(highs[-k_period:])
    recent_l = np.min(lows[-k_period:])
    if recent_h == recent_l:
        return 50.0, 50.0
    raw_k = (closes[-1] - recent_l) / (recent_h - recent_l) * 100.0
    return round(raw_k, 1), round(raw_k, 1)


def _obv(closes: np.ndarray, volumes: np.ndarray):
    if len(closes) < 2:
        return None, None
    obv_values = np.zeros(len(closes))
    obv_values[0] = volumes[0]
    for i in range(1, len(closes)):
        if closes[i] > closes[i - 1]:
            obv_values[i] = obv_values[i - 1] + volumes[i]
        elif closes[i] < closes[i - 1]:
            obv_values[i] = obv_values[i - 1] - volumes[i]
        else:
            obv_values[i] = obv_values[i - 1]
    current_obv = float(obv_values[-1])
    obv_ema_val = _ema(obv_values, 20) if len(obv_values) >= 20 else current_obv
    return round(current_obv, 2), round(obv_ema_val, 2)


class IndicatorEngine:
    @staticmethod
    def compute_all(candles: list, include: list[str] | None = None) -> IndicatorResult:
        if len(candles) < 5:
            return IndicatorResult()

        closes_arr = np.array([
            c.close if hasattr(c, 'close') else c['close'] for c in candles
        ])
        highs_arr = np.array([
            c.high if hasattr(c, 'high') else c['high'] for c in candles
        ])
        lows_arr = np.array([
            c.low if hasattr(c, 'low') else c['low'] for c in candles
        ])
        volumes_arr = np.array([
            c.volume if hasattr(c, 'volume') else c['volume'] for c in candles
        ])

        oldest = list(reversed(list(candles)))
        closes_old = np.array([
            c.close if hasattr(c, 'close') else c['close'] for c in oldest
        ])

        result = IndicatorResult()

        if not include or "rsi14" in include:
            result.rsi14 = _rsi(closes_arr, 14)
        if not include or "rsi7" in include:
            result.rsi7 = _rsi(closes_arr, 7)
        if not include or "macd" in include:
            macd_l, macd_s, macd_h = _macd(closes_arr)
            result.macd_line = macd_l
            result.macd_signal = macd_s
            result.macd_histogram = macd_h

        for name, period in [("ema9", 9), ("ema21", 21), ("ema50", 50), ("ema200", 200)]:
            if not include or name in include:
                val = _ema(closes_arr, period)
                setattr(result, name, round(val, 2))

        for name, period in [("sma9", 9), ("sma21", 21), ("sma50", 50), ("sma200", 200)]:
            if not include or name in include:
                if len(closes_arr) >= period:
                    val = float(np.mean(closes_arr[-period:]))
                    setattr(result, name, round(val, 2))
                else:
                    setattr(result, name, float(np.mean(closes_arr)))

        if not include or "bollinger_bands" in include:
            bb = _bollinger(closes_arr)
            result.bb_upper = bb[0]
            result.bb_middle = bb[1]
            result.bb_lower = bb[2]
            result.bb_width_pct = bb[3]
            result.bb_percent_b = bb[4]

        if not include or "atr14" in include:
            result.atr14 = _atr(candles)

        if not include or "volume_sma20" in include:
            if len(volumes_arr) >= 20:
                vol_sma = float(np.mean(volumes_arr[-20:]))
                result.volume_sma20 = round(vol_sma, 2)
                result.volume_ratio = round(float(volumes_arr[-1] / vol_sma) if vol_sma > 0 else 1.0, 2)
            else:
                result.volume_sma20 = round(float(np.mean(volumes_arr)), 2)
                result.volume_ratio = 1.0

        if not include or "stochastic" in include:
            stoch = _stochastic(highs_arr, lows_arr, closes_arr)
            result.stochastic_k = stoch[0]
            result.stochastic_d = stoch[1]

        if not include or "obv" in include:
            obv_res = _obv(closes_arr, volumes_arr)
            result.obv = obv_res[0]
            result.obv_ema = obv_res[1]

        result.high_session = round(float(np.max(highs_arr[-12:])), 2)
        result.low_session = round(float(np.min(lows_arr[-12:])), 2)

        recent5 = closes_arr[-5:]
        mom = (recent5[-1] - recent5[0]) / recent5[0] * 100 if recent5[0] else 0.0
        result.momentum_5c_pct = round(mom, 3)

        ema9v = result.ema9 or 0
        ema21v = result.ema21 or 0
        result.trend = (
            "bullish" if ema9v > ema21v and mom > 0
            else "bearish" if ema9v < ema21v and mom < 0
            else "neutral"
        )

        return result
