from __future__ import annotations

import logging

from chart_rev.ai.provider import OpenAIProvider, GeminiProvider
from chart_rev.ai.schema import (
    AIReview,
    SYSTEM_PROMPT,
    build_chart_context,
    build_user_prompt,
    parse_review,
)
from chart_rev.config import config

logger = logging.getLogger(__name__)


class AIBrain:
    def __init__(self) -> None:
        self._openai = OpenAIProvider()
        self._gemini = GeminiProvider()
        self._last_review: AIReview | None = None
        self._last_tokens: int = 0
        self._last_provider: str = ""
        self._last_model: str = ""

    @property
    def _provider(self):
        if config.ai.provider == "gemini":
            return self._gemini
        return self._openai

    @property
    def available(self) -> bool:
        if not config.ai.enabled:
            return False
        return self._provider.available

    @property
    def provider_name(self) -> str:
        return self._provider.name

    async def review(self, symbol: str, indicators: dict,
                     trendline, pattern, filters,
                     ta_sl_result,
                     ohlcv_results: dict | None = None,
                     primary_tf: str = "1m",
                     micro_snap=None) -> AIReview | None:
        if not self.available:
            return None

        ctx = build_chart_context(
            symbol=symbol,
            indicators=indicators,
            trendline=trendline,
            pattern=pattern,
            filters=filters,
            ta_sl_result=ta_sl_result,
            ohlcv_results=ohlcv_results,
            primary_tf=primary_tf,
            micro_snap=micro_snap,
        )
        user_prompt = build_user_prompt(ctx)

        logger.info("AI reviewing %s (%s via %s)", symbol, config.ai.model, config.ai.provider)

        result = await self._provider.review(SYSTEM_PROMPT, user_prompt)
        if result.error or not result.content:
            logger.warning("AI review failed for %s: %s", symbol, result.error)
            return None

        review = parse_review(result.content)
        if review is None:
            logger.warning("AI review parse failed for %s", symbol)
            return None

        self._last_review = review
        self._last_tokens = result.tokens_used
        self._last_provider = config.ai.provider
        self._last_model = config.ai.model
        logger.info(
            "AI review %s: %s conf=%.2f risk=%s tokens=%d",
            symbol, review.direction, review.confidence,
            review.risk_assessment, result.tokens_used,
        )
        return review

    def get_last_review(self) -> AIReview | None:
        return self._last_review

    @property
    def last_tokens(self) -> int:
        return self._last_tokens

    @property
    def last_provider(self) -> str:
        return self._last_provider

    @property
    def last_model(self) -> str:
        return self._last_model
