from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from chart_rev.ingestion.sources.binance import BinanceSource
from chart_rev.ingestion.sources.coinbase import CoinbaseSource

logger = logging.getLogger(__name__)

DISAGREE_PCT = 0.5


@dataclass
class SpotConsensus:
    price: float | None
    sources: dict[str, float]
    disagreement: bool = False


class UnifiedFeed:
    def __init__(self) -> None:
        self._binance = BinanceSource()
        self._coinbase = CoinbaseSource()

    async def get_spot(self, symbol: str) -> SpotConsensus:
        if not symbol:
            return SpotConsensus(price=None, sources={})

        binance_price, coinbase_price = await asyncio.gather(
            self._binance.get_spot(symbol),
            self._coinbase.get_spot(symbol),
            return_exceptions=True,
        )

        sources: dict[str, float] = {}
        if isinstance(binance_price, float) and binance_price > 0:
            sources["binance"] = binance_price
        if isinstance(coinbase_price, float) and coinbase_price > 0:
            sources["coinbase"] = coinbase_price

        if not sources:
            return SpotConsensus(price=None, sources=sources)

        prices = list(sources.values())
        mean = sum(prices) / len(prices)

        disagreement = False
        if len(prices) >= 2 and mean > 0:
            spread_pct = (max(prices) - min(prices)) / mean * 100.0
            if spread_pct > DISAGREE_PCT:
                disagreement = True
                logger.warning(
                    "spot price disagreement for %s: %.2f%% spread",
                    symbol, spread_pct,
                )

        return SpotConsensus(price=round(mean, 6), sources=sources, disagreement=disagreement)
