from __future__ import annotations

import pytest
from httpx import AsyncClient, ASGITransport

from chart_rev.api.app import app
from chart_rev.persistence.db import init_db


@pytest.fixture(autouse=True)
async def _db():
    await init_db()
    yield
    from chart_rev.persistence.db import engine
    await engine.dispose()


@pytest.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_status_endpoint(client: AsyncClient):
    resp = await client.get("/api/status")
    assert resp.status_code == 200
    data = resp.json()
    assert "status" in data
    assert "symbols_total" in data


@pytest.mark.asyncio
async def test_symbols_endpoint(client: AsyncClient):
    resp = await client.get("/api/symbols")
    assert resp.status_code == 200
    data = resp.json()
    assert "symbols" in data


@pytest.mark.asyncio
async def test_config_endpoint(client: AsyncClient):
    resp = await client.get("/api/config")
    assert resp.status_code == 200
    data = resp.json()
    assert "symbols" in data


@pytest.mark.asyncio
async def test_learning_endpoint(client: AsyncClient):
    resp = await client.get("/api/learning")
    assert resp.status_code == 200
    data = resp.json()
    assert "version" in data


@pytest.mark.asyncio
async def test_signals_endpoint(client: AsyncClient):
    resp = await client.get("/api/signals")
    assert resp.status_code == 200
    data = resp.json()
    assert "signals" in data


@pytest.mark.asyncio
async def test_backtests_endpoint(client: AsyncClient):
    resp = await client.get("/api/backtests")
    assert resp.status_code == 200
    data = resp.json()
    assert "backtests" in data


@pytest.mark.asyncio
async def test_symbol_detail_endpoint(client: AsyncClient):
    resp = await client.get("/api/symbol/BTCUSDT")
    assert resp.status_code == 200
    data = resp.json()
    assert "symbol" in data
    assert "direction" in data


@pytest.mark.asyncio
async def test_indicators_endpoint(client: AsyncClient):
    resp = await client.get("/api/indicators/BTCUSDT?interval=1d")
    # If no data, should return error, not crash
    assert resp.status_code in (200,)
