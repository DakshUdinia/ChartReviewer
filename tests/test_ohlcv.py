from __future__ import annotations

import pytest
from chart_rev.ingestion.ohlcv import OHLCVFeed, Candle


def test_candle_as_dict():
    c = Candle(time=1000, open=10.0, high=11.0, low=9.0, close=10.5, volume=1000)
    d = c.as_dict()
    assert d["time"] == 1000
    assert d["open"] == 10.0
    assert d["close"] == 10.5


@pytest.mark.asyncio
async def test_ohlcv_result_error():
    feed = OHLCVFeed()
    result = await feed.get_candles("INVALID", "1m", 10)
    assert result is not None
    assert result.error is not None or len(result.candles) > 0
