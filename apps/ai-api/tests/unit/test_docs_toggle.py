"""The API documentation pages are off unless `API_DOCS_ENABLED` turns them on (PF-M1a, FR-619,
FR-620, SC-605, D-PF-13).

The app is built through `create_app()` with the environment set, as
`tests/integration/test_health_endpoint.py` does. Nothing is connected: the engine and the Redis
client are lazy, and only `/health/live` and the documentation paths are requested.

The working directory is moved to an empty folder first, so a developer's `.env` (which turns the
pages on, `.env.example`) can never stand in for "unset".
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from tests.support.redis_db import REDIS_URL

_DOC_PATHS = ("/docs", "/redoc", "/openapi.json")


@pytest.fixture
def app_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://ai_app:x@localhost:5432/injaz_ai")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)
    monkeypatch.delenv("API_DOCS_ENABLED", raising=False)


async def _client() -> AsyncGenerator[AsyncClient, None]:
    from app.main import create_app

    transport = ASGITransport(app=create_app())
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _DOC_PATHS)
async def test_documentation_is_404_when_the_setting_is_unset(app_env: None, path: str) -> None:
    async for client in _client():
        response = await client.get(path)
    assert response.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _DOC_PATHS)
async def test_documentation_is_404_when_the_setting_is_false(
    app_env: None, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setenv("API_DOCS_ENABLED", "false")
    async for client in _client():
        response = await client.get(path)
    assert response.status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("path", _DOC_PATHS)
async def test_documentation_is_served_when_the_setting_is_true(
    app_env: None, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    monkeypatch.setenv("API_DOCS_ENABLED", "true")
    async for client in _client():
        response = await client.get(path)
    assert response.status_code == 200


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled", [None, "false", "true"])
async def test_liveness_is_unaffected_by_the_setting(
    app_env: None, monkeypatch: pytest.MonkeyPatch, enabled: str | None
) -> None:
    if enabled is not None:
        monkeypatch.setenv("API_DOCS_ENABLED", enabled)
    async for client in _client():
        response = await client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["status"] == "alive"
