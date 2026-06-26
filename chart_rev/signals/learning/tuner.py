from __future__ import annotations

import logging
from typing import Any

import numpy as np

from chart_rev.signals.learning.outcome import OutcomeRecord

logger = logging.getLogger(__name__)

MIN_SAMPLES = 5
LEARNING_INTERVAL = 10


class ParameterTuner:
    def compute_adjustments(self, outcomes: list[OutcomeRecord],
                            current_params: dict) -> dict[str, Any]:
        n = len(outcomes)
        if n < MIN_SAMPLES:
            return {}

        confidence = min(np.log2(max(n, 2)) / 10.0, 1.0)
        adjustments: dict[str, Any] = {}

        resolved = [o for o in outcomes if o.outcome != "open"]
        if len(resolved) < MIN_SAMPLES:
            return {}

        wins = [o for o in resolved if o.outcome in ("hit_tp1", "hit_tp2")]
        losses = [o for o in resolved if o.outcome == "hit_sl"]

        win_rate = len(wins) / len(resolved) if resolved else 0.0

        if wins:
            tp1_hits = [o for o in wins if o.outcome == "hit_tp1"]
            if tp1_hits:
                mfe_above_tp = []
                for o in tp1_hits:
                    if (o.max_favorable_excursion is not None
                            and o.take_profit_1
                            and o.take_profit_1 > 0):
                        above = (o.max_favorable_excursion - o.take_profit_1) / o.take_profit_1
                        mfe_above_tp.append(above)
                if mfe_above_tp:
                    avg_above = float(np.mean(mfe_above_tp))
                    if avg_above > 0.1:
                        delta = min(0.2 * confidence, 0.3)
                        adjustments["atr_multiple_tp"] = {
                            "delta": delta,
                            "reason": f"TP too tight (MFE avg {avg_above:.1%} above TP)",
                        }

        if losses:
            mae_below_sl = []
            for o in losses:
                if (o.max_adverse_excursion is not None
                        and o.stop_loss
                        and o.stop_loss > 0):
                    below = (o.stop_loss - o.max_adverse_excursion) / o.stop_loss
                    mae_below_sl.append(below)
            if mae_below_sl:
                avg_below = float(np.mean(mae_below_sl))
                if avg_below > 0.05:
                    delta = min(0.15 * confidence, 0.3)
                    adjustments["atr_multiple_sl"] = {
                        "delta": delta,
                        "reason": f"SL too tight (MAE avg {avg_below:.1%} below SL)",
                    }

        if win_rate < 0.4:
            adjustments["max_risk_per_trade_pct"] = {
                "delta": -0.1 * confidence,
                "reason": f"win rate {win_rate:.0%} < 40%, reducing risk",
            }

        return adjustments

    def compute_symbol_adjustments(self, outcomes: list[OutcomeRecord],
                                    current_params: dict) -> dict[str, Any]:
        adjustments: dict[str, Any] = {}
        symbols = set(o.symbol for o in outcomes)

        for symbol in symbols:
            sym_outcomes = [o for o in outcomes if o.symbol == symbol]
            resolved = [o for o in sym_outcomes if o.outcome != "open"]
            if len(resolved) < 3:
                continue
            wins = len([o for o in resolved if o.outcome in ("hit_tp1", "hit_tp2")])
            sym_win_rate = wins / len(resolved) if resolved else 0.0

            all_resolved = [o for o in outcomes if o.outcome != "open"]
            if not all_resolved:
                continue
            global_wins = sum(1 for o in all_resolved if o.outcome in ("hit_tp1", "hit_tp2"))
            global_win_rate = global_wins / len(all_resolved) if all_resolved else 0.0

            diff = sym_win_rate - global_win_rate
            n = len(resolved)
            confidence = min(np.log2(max(n, 2)) / 8.0, 1.0)

            if diff < -0.15:
                adjustments[f"symbol_offset.{symbol}.atr_multiple_sl"] = {
                    "delta": 0.15 * confidence,
                    "reason": f"{symbol} WR {sym_win_rate:.0%} vs global {global_win_rate:.0%}, widening SL",
                }
            elif diff > 0.15:
                adjustments[f"symbol_offset.{symbol}.atr_multiple_tp"] = {
                    "delta": 0.2 * confidence,
                    "reason": f"{symbol} WR {sym_win_rate:.0%} vs global {global_win_rate:.0%}, raising TP",
                }

        return adjustments
