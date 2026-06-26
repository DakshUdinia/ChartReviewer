from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ParamVersion:
    version: int
    params: dict
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    adjustments: list[dict] = field(default_factory=list)
    summary: str = ""


class ParamRegistry:
    def __init__(self, initial_params: dict | None = None) -> None:
        self._versions: list[ParamVersion] = []
        self._current_version = 0

        if initial_params:
            self._versions.append(ParamVersion(
                version=0,
                params=dict(initial_params),
                summary="initial defaults",
            ))
        else:
            self._versions.append(ParamVersion(
                version=0,
                params={
                    "atr_multiple_tp": 2.0,
                    "atr_multiple_sl": 1.5,
                    "atr_multiple_tp2": 3.0,
                    "trailing_activation_pct": 1.0,
                    "trailing_distance_pct": 0.5,
                    "max_risk_per_trade_pct": 1.0,
                },
                summary="initial defaults",
            ))

    def current(self) -> dict:
        return dict(self._versions[-1].params)

    def current_version(self) -> int:
        return self._versions[-1].version

    def apply(self, adjustments: dict[str, Any]) -> int:
        if not adjustments:
            return self.current_version()

        current = dict(self._versions[-1].params)
        adj_list = []

        for key, change in adjustments.items():
            delta = change.get("delta", 0) if isinstance(change, dict) else change
            reason = change.get("reason", "") if isinstance(change, dict) else ""
            old_val = current.get(key, 0.0)
            new_val = round(old_val + delta, 4)
            current[key] = new_val
            adj_list.append({
                "key": key,
                "old": old_val,
                "new": new_val,
                "delta": round(delta, 4),
                "reason": reason,
            })
            logger.info("Param %s: %.4f -> %.4f (%s)", key, old_val, new_val, reason)

        new_version = self._versions[-1].version + 1
        self._versions.append(ParamVersion(
            version=new_version,
            params=dict(current),
            adjustments=adj_list,
            summary=f"{len(adj_list)} adjustments from {len(adjustments)} keys",
        ))
        return new_version

    def rollback(self, version: int) -> bool:
        for v in self._versions:
            if v.version == version:
                while self._versions[-1].version > version:
                    self._versions.pop()
                logger.info("Rolled back to version %d", version)
                return True
        logger.warning("Version %d not found", version)
        return False

    def diff(self, v1: int, v2: int) -> dict | None:
        p1 = None
        p2 = None
        for v in self._versions:
            if v.version == v1:
                p1 = v.params
            if v.version == v2:
                p2 = v.params
        if p1 is None or p2 is None:
            return None
        changes = {}
        all_keys = set(list(p1.keys()) + list(p2.keys()))
        for key in all_keys:
            v1v = p1.get(key)
            v2v = p2.get(key)
            if v1v != v2v:
                changes[key] = {"from": v1v, "to": v2v}
        return changes

    def history(self) -> list[dict]:
        return [
            {
                "version": v.version,
                "summary": v.summary,
                "created_at": v.created_at.isoformat(),
                "adjustments": v.adjustments,
            }
            for v in self._versions
        ]
