from __future__ import annotations

import logging
import math
from typing import Any

from chart_rev.config import config
from chart_rev.signals.learning.outcome import OutcomeRecord, OutcomeRecorder
from chart_rev.signals.learning.registry import ParamRegistry
from chart_rev.signals.learning.tuner import ParameterTuner, MIN_SAMPLES, LEARNING_INTERVAL

logger = logging.getLogger(__name__)


class LearningEngine:
    def __init__(self, registry: ParamRegistry | None = None) -> None:
        self.recorder = OutcomeRecorder()
        self.registry = registry or ParamRegistry()
        self.tuner = ParameterTuner()
        self._enabled = config.learning.enabled

    async def record_outcome(self, outcome: OutcomeRecord) -> dict | None:
        if not self._enabled:
            return None

        self.recorder.record(outcome)
        n = self.recorder.total

        if n >= MIN_SAMPLES and n % LEARNING_INTERVAL == 0:
            return await self._learn()

        return None

    async def _learn(self) -> dict:
        outcomes = self.recorder.get_resolved()
        current = self.registry.current()
        summary = self.recorder.summary()

        adj: dict[str, Any] = {}
        adj.update(self.tuner.compute_adjustments(outcomes, current))

        if config.learning.per_symbol_enabled:
            adj.update(self.tuner.compute_symbol_adjustments(outcomes, current))

        if not adj:
            return {"updated": False, "reason": "no adjustments needed", **summary}

        version = self.registry.apply(adj)
        logger.info("Learning: version %d — %d adjustments, WR=%.1f%%",
                     version, len(adj), summary.get("win_rate", 0) * 100)
        return {
            "updated": True,
            "new_version": version,
            "adjustments": len(adj),
            **summary,
        }

    def get_params(self) -> dict:
        return self.registry.current()

    def get_status(self) -> dict:
        summary = self.recorder.summary()
        return {
            "enabled": self._enabled,
            "version": self.registry.current_version(),
            "total_trades": self.recorder.total,
            "resolved_trades": summary.get("total", 0),
            "win_rate": summary.get("win_rate", 0.0),
            "avg_rr": summary.get("avg_rr", 0.0),
            "current_params": self.registry.current(),
            "history": self.registry.history()[-5:],
        }
