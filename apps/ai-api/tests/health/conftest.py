"""Shared fixtures for `tests/health/`: a real Redis client, a per-test key prefix, and an engine on
`injaz_ai_test`.

The probes are pointed at keys under `health_prefix`, never at the production `ai:scheduler`,
`dramatiq` or `ai:gw` keys, so a development stack running against the same Redis is never read
or touched. Teardown deletes every key under the prefix.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from redis.asyncio import Redis
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def redis_url() -> str:
    return os.environ.get("REDIS_URL", "redis://localhost:6379/0")


@pytest.fixture
def health_prefix() -> str:
    return f"t_pfm1a_{uuid.uuid4().hex}"


@pytest_asyncio.fixture
async def health_redis(health_prefix: str) -> AsyncIterator[Redis]:
    """Decodes responses, as `app.state.redis` does (`make_redis_client`)."""
    client: Redis = Redis.from_url(redis_url(), decode_responses=True)
    try:
        yield client
    finally:
        async for key in client.scan_iter(match=f"{health_prefix}*", count=100):
            await client.delete(key)
        await client.aclose()


_APP_DIR = Path(__file__).resolve().parents[2]


def _ensure_schema_at_head(sqlalchemy_url: str) -> None:
    """Repairs the schema if a migration test left it torn down, as
    `tests/moderation/ingest/conftest.py` does. Only tests that request `health_engine` pay it."""
    engine = create_engine(sqlalchemy_url)
    try:
        with engine.connect() as conn:
            exists = conn.execute(text("SELECT to_regclass('model_profiles')")).scalar_one()
    finally:
        engine.dispose()

    if exists is None:
        cfg = Config(str(_APP_DIR / "alembic.ini"))
        cfg.set_main_option("script_location", str(_APP_DIR / "alembic"))
        cfg.set_main_option("sqlalchemy.url", sqlalchemy_url)
        command.upgrade(cfg, "head")


@pytest_asyncio.fixture
async def health_engine() -> AsyncIterator[AsyncEngine]:
    """An engine on `injaz_ai_test` (TEST_DATABASE_URL), for the probes that read a table."""
    url = os.environ["TEST_DATABASE_URL"]
    _ensure_schema_at_head(url)
    engine = create_async_engine(url, pool_pre_ping=True)
    try:
        yield engine
    finally:
        await engine.dispose()
