from __future__ import annotations

import os
from typing import AsyncGenerator

import pytest
import pytest_asyncio

from chart_rev.config import DB_URL, Config, config, load_config
from chart_rev.ingestion.ohlcv import Candle


@pytest.fixture(autouse=True)
def test_config():
    os.environ["CHARTREV_DB_URL"] = "sqlite+aiosqlite:///:memory:"
    import chart_rev.config as cfg
    cfg.DB_URL = "sqlite+aiosqlite:///:memory:"
    yield
    os.environ.pop("CHARTREV_DB_URL", None)


@pytest.fixture
def sample_candles() -> list[Candle]:
    return [
        Candle(time=1000 + i * 300000, open=100.0 + i * 0.1,
               high=101.0 + i * 0.1, low=99.0 + i * 0.1,
               close=100.5 + i * 0.1, volume=1000 + i * 10)
        for i in range(100)
    ]


@pytest.fixture
def trending_up_candles() -> list[Candle]:
    base = 100.0
    candles = []
    for i in range(100):
        close = base + i * 0.5 + (i % 5) * 0.1
        candles.append(Candle(
            time=1000 + i * 300000,
            open=base + i * 0.5,
            high=close + 1.0,
            low=base + i * 0.5 - 0.5,
            close=close,
            volume=1000 + i * 20,
        ))
    return candles


@pytest.fixture
def ranging_candles() -> list[Candle]:
    import math
    base = 100.0
    candles = []
    for i in range(100):
        close = base + math.sin(i * 0.5) * 3.0
        candles.append(Candle(
            time=1000 + i * 300000,
            open=close - 0.1,
            high=close + 1.0,
            low=close - 1.0,
            close=close,
            volume=1000,
        ))
    return candles
