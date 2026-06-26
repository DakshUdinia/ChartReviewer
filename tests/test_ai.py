from __future__ import annotations

import json

import pytest

from chart_rev.ai.schema import (
    AIReview,
    SYSTEM_PROMPT,
    build_chart_context,
    build_user_prompt,
    parse_review,
)
from chart_rev.ai.provider import OpenAIProvider, GeminiProvider, AIProviderResult
from chart_rev.ai.brain import AIBrain
from chart_rev.config import config, secrets
from chart_rev.signals.generator import SignalResult
from chart_rev.ta.indicators import IndicatorResult
from chart_rev.ta.trendlines import TrendlineResult, Trendline
from chart_rev.ta.patterns import PatternResult, CandlestickPattern
from chart_rev.ta.filters import FilterResult
from chart_rev.signals.ta_sl import TASLResult


class TestParseReview:
    def test_valid_json(self):
        raw = json.dumps({
            "direction": "BUY",
            "confidence": 0.85,
            "reasoning": "Strong uptrend with RSI room",
        })
        r = parse_review(raw)
        assert r is not None
        assert r.direction == "BUY"
        assert r.confidence == 0.85
        assert "Strong uptrend" in r.reasoning

    def test_markdown_fence(self):
        raw = f"```json\n{json.dumps({'direction': 'SELL', 'confidence': 0.7, 'reasoning': 'Bear flag'})}\n```"
        r = parse_review(raw)
        assert r is not None
        assert r.direction == "SELL"
        assert r.confidence == 0.7

    def test_no_json(self):
        assert parse_review("") is None
        assert parse_review("not json") is None

    def test_invalid_direction_defaults_neutral(self):
        raw = json.dumps({"direction": "HODL", "confidence": 0.5, "reasoning": "test"})
        r = parse_review(raw)
        assert r is not None
        assert r.direction == "NEUTRAL"

    def test_clamped_confidence(self):
        raw = json.dumps({"direction": "BUY", "confidence": 2.5, "reasoning": "test"})
        r = parse_review(raw)
        assert r is not None
        assert r.confidence == 1.0

    def test_full_fields(self):
        raw = json.dumps({
            "direction": "BUY",
            "confidence": 0.8,
            "reasoning": "test",
            "key_levels": {"support": 100.0, "resistance": 110.0},
            "risk_assessment": "low",
            "suggested_tp_atr_multiple": 2.5,
            "suggested_sl_atr_multiple": 1.2,
        })
        r = parse_review(raw)
        assert r is not None
        assert r.key_levels["support"] == 100.0
        assert r.risk_assessment == "low"
        assert r.suggested_tp_atr_multiple == 2.5
        assert r.suggested_sl_atr_multiple == 1.2


class TestBuildChartContext:
    def test_basic(self):
        ind = IndicatorResult(
            high_session=50000.0, low_session=49000.0,
            rsi14=55.0, macd_histogram=0.001, ema9=49500.0,
            ema21=49200.0, bb_percent_b=0.5, bb_width_pct=3.0,
            atr14=800.0, volume_ratio=1.2, momentum_5c_pct=0.5,
        )
        ctx = build_chart_context("BTCUSDT", {"1h": ind}, None, None, None, None)
        assert "BTCUSDT" in ctx
        assert "RSI(14)=55.0" in ctx
        assert "ATR=800.00" in ctx

    def test_with_trendline(self):
        tl = TrendlineResult(
            trend_direction="uptrend", support=49000.0, resistance=51000.0,
            pivots_high=[50500.0], pivots_low=[49500.0],
            trendlines=[
                Trendline(kind="support", touches=3, angle_deg=15.0, strength=0.8, slope=0.0, intercept=0.0, start_index=0, end_index=10),
            ],
        )
        ctx = build_chart_context("ETHUSDT", {}, tl, None, None, None)
        assert "uptrend" in ctx
        assert "touches=3" in ctx

    def test_with_pattern(self):
        pat = PatternResult(
            candlestick=[CandlestickPattern(name="hammer", direction="bullish", strength=0.9)],
            support_resistance={"support": 100.0, "resistance": 110.0},
        )
        ctx = build_chart_context("SOLUSDT", {}, None, pat, None, None)
        assert "hammer" in ctx
        assert "S/R From Patterns" in ctx

    def test_with_filters(self):
        flt = [
            FilterResult(name="trend", passes=True, strength=0.7, reason="aligned"),
            FilterResult(name="volatility", passes=False, strength=0.0, reason="too high"),
        ]
        ctx = build_chart_context("DOGEUSDT", {}, None, None, flt, None)
        assert "trend" in ctx
        assert "aligned" in ctx
        assert "too high" in ctx

    def test_with_signal(self):
        sig = TASLResult(
            direction="BUY", confidence=0.8, entry=100.0,
            take_profit_1=110.0, stop_loss=95.0, risk_reward_ratio=2.0,
        )
        ctx = build_chart_context("LINKUSDT", {}, None, None, None, sig)
        assert "Risk/Reward" in ctx
        assert "2.00" in ctx


class TestBuildUserPrompt:
    def test_includes_context(self):
        ctx = "test context data"
        prompt = build_user_prompt(ctx)
        assert ctx in prompt
        assert "direction" in prompt.lower()


class TestAIReviewToDict:
    def test_all_fields(self):
        r = AIReview(
            direction="BUY", confidence=0.8, reasoning="test",
            key_levels={"support": 100.0}, risk_assessment="low",
            suggested_tp_atr_multiple=2.0, suggested_sl_atr_multiple=1.5,
        )
        d = r.to_dict()
        assert d["direction"] == "BUY"
        assert d["confidence"] == 0.8
        assert d["key_levels"]["support"] == 100.0

    def test_minimal(self):
        r = AIReview(direction="NEUTRAL", confidence=0.0, reasoning="")
        d = r.to_dict()
        assert d["direction"] == "NEUTRAL"


class TestProvider:
    def test_not_available_no_key(self):
        secrets.openai_api_key = ""
        p = OpenAIProvider()
        assert not p.available

    def test_not_available_returns_error(self):
        secrets.openai_api_key = ""
        p = OpenAIProvider()
        result = AIProviderResult(None, "openai", 0, "no API key configured")
        assert result.error is not None


class TestAIBrain:
    def test_not_available_when_disabled(self):
        old = config.ai.enabled
        config.ai.enabled = False
        brain = AIBrain()
        assert not brain.available
        config.ai.enabled = old

    def test_not_available_no_key(self):
        old_key = secrets.openai_api_key
        old_gemini = secrets.gemini_api_key
        secrets.openai_api_key = ""
        secrets.gemini_api_key = ""
        config.ai.enabled = True
        brain = AIBrain()
        assert not brain.available
        secrets.openai_api_key = old_key
        secrets.gemini_api_key = old_gemini

    def test_provider_selection(self):
        brain = AIBrain()
        assert brain._openai is not None
        assert brain._gemini is not None
        assert brain.provider_name in ("openai", "gemini")

    def test_provider_uses_gemini_when_configured(self):
        old_provider = config.ai.provider
        config.ai.provider = "gemini"
        brain = AIBrain()
        assert brain.provider_name == "gemini"
        config.ai.provider = old_provider


class TestGeminiProvider:
    def test_not_available_no_key(self):
        old_key = secrets.gemini_api_key
        secrets.gemini_api_key = ""
        p = GeminiProvider()
        assert not p.available
        secrets.gemini_api_key = old_key

    def test_not_available_returns_error(self):
        old_key = secrets.gemini_api_key
        secrets.gemini_api_key = ""
        p = GeminiProvider()
        result = AIProviderResult(None, "gemini", 0, "no API key configured")
        assert result.error is not None
        secrets.gemini_api_key = old_key
