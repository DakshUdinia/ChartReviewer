from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import aiohttp

from chart_rev.config import config, secrets

logger = logging.getLogger(__name__)


@dataclass
class AIProviderResult:
    content: str | None
    model: str
    tokens_used: int
    error: str | None = None


class OpenAIProvider:
    def __init__(self) -> None:
        self.name = "openai"
        self._api_key = secrets.openai_api_key or ""
        self._base_url = "https://api.openai.com/v1"

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    async def review(self, system_prompt: str, user_prompt: str) -> AIProviderResult:
        if not self.available:
            return AIProviderResult(None, self.name, 0, "no API key configured")

        model = config.ai.model
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": config.ai.temperature,
            "max_tokens": config.ai.max_tokens,
            "response_format": {"type": "json_object"},
        }

        timeout = aiohttp.ClientTimeout(total=config.ai.timeout_s)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, headers=headers, json=payload) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        logger.warning("OpenAI API error %d: %s", resp.status, body[:200])
                        return AIProviderResult(None, model, 0, f"HTTP {resp.status}")
                    data = await resp.json()
        except asyncio.TimeoutError:
            logger.warning("OpenAI API timeout after %ds", config.ai.timeout_s)
            return AIProviderResult(None, model, 0, "timeout")
        except Exception as e:
            logger.warning("OpenAI API request failed: %s", e)
            return AIProviderResult(None, model, 0, str(e))

        choices = data.get("choices", [])
        if not choices:
            return AIProviderResult(None, model, 0, "no choices in response")

        content = choices[0].get("message", {}).get("content", "")
        usage = data.get("usage", {})
        tokens = (usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0))

        return AIProviderResult(content, model, tokens)


class GeminiProvider:
    def __init__(self) -> None:
        self.name = "gemini"
        self._api_key = secrets.gemini_api_key or ""
        self._base_url = "https://generativelanguage.googleapis.com/v1"

    @property
    def available(self) -> bool:
        return bool(self._api_key)

    async def review(self, system_prompt: str, user_prompt: str) -> AIProviderResult:
        if not self.available:
            return AIProviderResult(None, self.name, 0, "no API key configured")

        model = config.ai.model
        url = f"{self._base_url}/models/{model}:generateContent?key={self._api_key}"
        headers = {"Content-Type": "application/json"}

        combined_prompt = f"{system_prompt}\n\n{user_prompt}"
        payload = {
            "contents": [{"parts": [{"text": combined_prompt}]}],
            "generationConfig": {
                "temperature": config.ai.temperature,
                "maxOutputTokens": config.ai.max_tokens,
            },
        }

        timeout = aiohttp.ClientTimeout(total=config.ai.timeout_s)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(url, headers=headers, json=payload) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        logger.warning("Gemini API error %d: %s", resp.status, body[:200])
                        return AIProviderResult(None, model, 0, f"HTTP {resp.status}")
                    data = await resp.json()
        except asyncio.TimeoutError:
            logger.warning("Gemini API timeout after %ds", config.ai.timeout_s)
            return AIProviderResult(None, model, 0, "timeout")
        except Exception as e:
            logger.warning("Gemini API request failed: %s", e)
            return AIProviderResult(None, model, 0, str(e))

        candidates = data.get("candidates", [])
        if not candidates:
            block_reason = (data.get("promptFeedback") or {}).get("blockReason")
            if block_reason:
                return AIProviderResult(None, model, 0, f"blocked: {block_reason}")
            return AIProviderResult(None, model, 0, "no candidates in response")

        parts = candidates[0].get("content", {}).get("parts", [])
        content = " ".join(p.get("text", "") for p in parts) if parts else ""
        usage = data.get("usageMetadata", {})
        tokens = (usage.get("promptTokenCount", 0) + usage.get("candidatesTokenCount", 0))

        return AIProviderResult(content, model, tokens)
