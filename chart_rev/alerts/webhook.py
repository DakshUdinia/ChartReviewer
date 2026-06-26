from __future__ import annotations

import json
import logging

import aiohttp

from chart_rev.config import config, secrets

logger = logging.getLogger(__name__)


async def send_webhook(signal: dict) -> bool:
    url = config.alerts.webhook_url or secrets.alert_webhook_url
    if not url:
        return False

    direction = signal.get("direction", "")
    symbol = signal.get("symbol", "")
    confidence = signal.get("confidence", 0)
    entry = signal.get("entry", "")
    tp = signal.get("take_profit_1", "")
    sl = signal.get("stop_loss", "")
    rr = signal.get("risk_reward_ratio", "")

    emoji = "🟢" if direction == "BUY" else "🔴"
    text = (
        f"{emoji} *ChartReviwer Signal*\n"
        f"Symbol: {symbol}\n"
        f"Direction: {direction}\n"
        f"Confidence: {confidence:.1%}\n"
        f"Entry: {entry}\n"
        f"TP: {tp} | SL: {sl}\n"
        f"R:R: {rr}"
    )

    payload = {
        "text": text,
        "username": "ChartReviwer",
        "icon_emoji": ":chart_with_upwards_trend:",
    }

    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=payload) as resp:
                if resp.status >= 400:
                    body = await resp.text()
                    logger.warning("Webhook returned %d: %s", resp.status, body[:200])
                    return False
                logger.info("Alert sent for %s %s", symbol, direction)
                return True
    except Exception as e:
        logger.warning("Webhook send failed: %s", e)
        return False
