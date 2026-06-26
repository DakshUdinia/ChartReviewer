from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class Pivot:
    index: int
    price: float
    kind: str  # "high" | "low"


@dataclass
class Trendline:
    kind: str  # "support" | "resistance" | "uptrend" | "downtrend" | "horizontal"
    slope: float
    intercept: float
    start_index: int
    end_index: int
    touches: int = 0
    angle_deg: float = 0.0
    strength: float = 0.0

    def price_at(self, x: int) -> float:
        return self.slope * x + self.intercept


@dataclass
class TrendlineResult:
    pivots_high: list[Pivot] = field(default_factory=list)
    pivots_low: list[Pivot] = field(default_factory=list)
    trendlines: list[Trendline] = field(default_factory=list)
    resistance: float | None = None
    support: float | None = None
    trend_direction: str = "sideways"
    detail: str = ""


class TrendlineDetector:

    def detect_pivots(self, highs: list[float], lows: list[float],
                      lookback: int = 5) -> tuple[list[Pivot], list[Pivot]]:
        pivots_high: list[Pivot] = []
        pivots_low: list[Pivot] = []
        n = len(highs)
        if n < lookback * 2 + 1:
            return pivots_high, pivots_low

        for i in range(lookback, n - lookback):
            window_high = highs[i - lookback:i + lookback + 1]
            if highs[i] == max(window_high) and window_high.count(highs[i]) == 1:
                pivots_high.append(Pivot(i, highs[i], "high"))
            window_low = lows[i - lookback:i + lookback + 1]
            if lows[i] == min(window_low) and window_low.count(lows[i]) == 1:
                pivots_low.append(Pivot(i, lows[i], "low"))
        return pivots_high, pivots_low

    def fit_trendlines(self, pivots_high: list[Pivot],
                       pivots_low: list[Pivot]) -> list[Trendline]:
        trendlines: list[Trendline] = []

        def _fit(pivots: list[Pivot], kind: str) -> Trendline | None:
            if len(pivots) < 2:
                return None
            xs = np.array([p.index for p in pivots], dtype=float)
            ys = np.array([p.price for p in pivots], dtype=float)
            if len(xs) < 2 or np.all(xs == xs[0]):
                return None
            slope, intercept = np.polyfit(xs, ys, 1)
            touches = len(pivots)
            angle_deg = float(np.degrees(np.arctan(slope)))
            strength = min(touches / 5.0, 1.0)
            return Trendline(
                kind=kind,
                slope=float(slope),
                intercept=float(intercept),
                start_index=int(xs[0]),
                end_index=int(xs[-1]),
                touches=touches,
                angle_deg=round(angle_deg, 1),
                strength=round(strength, 2),
            )

        if len(pivots_high) >= 2:
            tl = _fit(pivots_high, "resistance")
            if tl:
                trendlines.append(tl)

        if len(pivots_low) >= 2:
            tl = _fit(pivots_low, "support")
            if tl:
                trendlines.append(tl)

        return trendlines

    def detect_horizontal_sr(self, prices: list[float], num_levels: int = 5) -> list[float]:
        if len(prices) < 10:
            return []

        from scipy.stats import gaussian_kde
        try:
            arr = np.array(prices, dtype=float)
            kde = gaussian_kde(arr)
            x_grid = np.linspace(min(arr), max(arr), 200)
            density = kde(x_grid)

            peaks = []
            for i in range(1, len(density) - 1):
                if density[i] > density[i - 1] and density[i] > density[i + 1]:
                    peaks.append((x_grid[i], density[i]))
            peaks.sort(key=lambda p: p[1], reverse=True)
            return [round(p[0], 4) for p in peaks[:num_levels]]
        except Exception:
            arr = np.array(prices, dtype=float)
            step = (max(arr) - min(arr)) / num_levels if max(arr) != min(arr) else 1
            levels = [round(min(arr) + step * i, 4) for i in range(1, num_levels)]
            return levels

    def detect_hh_hl(self, pivots_high: list[Pivot],
                     pivots_low: list[Pivot]) -> dict:
        result = {"higher_highs": False, "higher_lows": False,
                  "lower_highs": False, "lower_lows": False,
                  "structure": "sideways"}

        if len(pivots_high) >= 2:
            hh = all(pivots_high[i].price <= pivots_high[i + 1].price
                     for i in range(len(pivots_high) - 1))
            lh = all(pivots_high[i].price >= pivots_high[i + 1].price
                     for i in range(len(pivots_high) - 1))
            result["higher_highs"] = hh
            result["lower_highs"] = lh

        if len(pivots_low) >= 2:
            hl = all(pivots_low[i].price <= pivots_low[i + 1].price
                     for i in range(len(pivots_low) - 1))
            ll = all(pivots_low[i].price >= pivots_low[i + 1].price
                     for i in range(len(pivots_low) - 1))
            result["higher_lows"] = hl
            result["lower_lows"] = ll

        if result["higher_highs"] and result["higher_lows"]:
            result["structure"] = "uptrend"
        elif result["lower_highs"] and result["lower_lows"]:
            result["structure"] = "downtrend"
        return result

    def analyze(self, highs: list[float], lows: list[float],
                closes: list[float]) -> TrendlineResult:
        result = TrendlineResult()

        pivots_high, pivots_low = self.detect_pivots(highs, lows)
        result.pivots_high = pivots_high
        result.pivots_low = pivots_low

        trendlines = self.fit_trendlines(pivots_high, pivots_low)
        result.trendlines = trendlines

        sr_levels = self.detect_horizontal_sr(closes)
        if len(sr_levels) >= 2:
            result.support = min(sr_levels[:3])
            result.resistance = max(sr_levels[:3])
        elif sr_levels:
            result.support = sr_levels[0] * 0.98
            result.resistance = sr_levels[0] * 1.02

        structure = self.detect_hh_hl(pivots_high, pivots_low)
        result.trend_direction = structure["structure"]
        result.detail = (
            f"trendlines={len(trendlines)}, pivots_H={len(pivots_high)}, "
            f"pivots_L={len(pivots_low)}, structure={structure['structure']}"
        )
        return result
