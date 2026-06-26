from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

from chart_rev.ta.indicators import IndicatorResult
from chart_rev.ta.trendlines import TrendlineResult
from chart_rev.config import config

logger = logging.getLogger(__name__)


@dataclass
class FilterResult:
    name: str
    passes: bool
    reason: str = ""
    strength: float = 1.0


class TrendFilter:
    name = "trend"

    def evaluate(self, indicators: dict[str, IndicatorResult],
                 trendline: TrendlineResult) -> FilterResult:
        cfg = config.filters.trend
        if not cfg.enabled:
            return FilterResult(self.name, True, "disabled")

        primary = indicators.get(cfg.primary_tf)
        if not primary:
            return FilterResult(self.name, False, f"no primary tf {cfg.primary_tf}")

        trend = primary.trend or "neutral"
        if trend == "neutral":
            return FilterResult(self.name, False, "neutral trend on primary tf")

        structure = trendline.trend_direction
        trend_map = {"bullish": "uptrend", "bearish": "downtrend"}
        trend_match = trend_map.get(trend, "")
        structure_match = structure == trend_match

        if cfg.align_tfs:
            aligned = 0
            for tf in cfg.align_tfs:
                ind = indicators.get(tf)
                if ind and ind.trend == trend:
                    aligned += 1
            alignment_ratio = aligned / max(len(cfg.align_tfs), 1)
            if alignment_ratio < 0.5:
                return FilterResult(
                    self.name, False,
                    f"alignment {alignment_ratio:.0%} < 50% across timeframes",
                )

        result = FilterResult(self.name, True,
                              f"{trend} primary, structure={structure}")
        if not structure_match:
            result.strength = 0.5
            result.reason += " (structural conflict)"
        return result


class VolatilityFilter:
    name = "volatility"

    def evaluate(self, indicators: dict[str, IndicatorResult]) -> FilterResult:
        cfg = config.filters.volatility
        if not cfg.enabled:
            return FilterResult(self.name, True, "disabled")

        primary = list(indicators.keys())
        target_tf = "1h" if "1h" in primary else (primary[0] if primary else "1h")
        ind = indicators.get(target_tf)
        if not ind or ind.atr14 is None or not ind.ema21:
            return FilterResult(self.name, False, f"no ATR data for {target_tf}")

        atr_pct = (ind.atr14 / ind.ema21) * 100 if ind.ema21 > 0 else 0
        if atr_pct < cfg.min_atr_pct:
            return FilterResult(self.name, False,
                                f"ATR {atr_pct:.1f}% < min {cfg.min_atr_pct}%")
        if atr_pct > cfg.max_atr_pct:
            return FilterResult(self.name, False,
                                f"ATR {atr_pct:.1f}% > max {cfg.max_atr_pct}%")

        return FilterResult(self.name, True,
                            f"ATR {atr_pct:.1f}% in [{cfg.min_atr_pct}%, {cfg.max_atr_pct}%]")


class VolumeFilter:
    name = "volume"

    def evaluate(self, indicators: dict[str, IndicatorResult]) -> FilterResult:
        cfg = config.filters.volume
        if not cfg.enabled:
            return FilterResult(self.name, True, "disabled")

        ind = indicators.get(cfg.volume_tf)
        if not ind or ind.volume_ratio is None:
            return FilterResult(self.name, False, f"no volume data for {cfg.volume_tf}")

        if ind.volume_ratio < cfg.min_ratio:
            return FilterResult(self.name, False,
                                f"vol ratio {ind.volume_ratio:.1f}x < {cfg.min_ratio}x")

        return FilterResult(self.name, True,
                            f"vol ratio {ind.volume_ratio:.1f}x (min {cfg.min_ratio}x)")


class SpreadFilter:
    name = "spread"

    def evaluate(self, bid: float | None, ask: float | None) -> FilterResult:
        cfg = config.filters.spread
        if not cfg.enabled or bid is None or ask is None or bid <= 0:
            return FilterResult(self.name, True, "disabled or no data")

        spread_pct = (ask - bid) / ((ask + bid) / 2) * 100
        if spread_pct > cfg.max_spread_pct:
            return FilterResult(self.name, False,
                                f"spread {spread_pct:.2f}% > {cfg.max_spread_pct}%")
        return FilterResult(self.name, True,
                            f"spread {spread_pct:.2f}%")


def evaluate_all(indicators: dict[str, IndicatorResult],
                 trendline: TrendlineResult,
                 bid: float | None = None,
                 ask: float | None = None) -> list[FilterResult]:
    results: list[FilterResult] = []

    tf = TrendFilter()
    results.append(tf.evaluate(indicators, trendline))

    vf = VolatilityFilter()
    results.append(vf.evaluate(indicators))

    volf = VolumeFilter()
    results.append(volf.evaluate(indicators))

    sf = SpreadFilter()
    results.append(sf.evaluate(bid, ask))

    return results
