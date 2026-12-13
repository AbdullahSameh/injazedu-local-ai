"""Shared fixtures for `tests/scheduling/`: a real Redis client and a per-test key prefix.

Every scheduler key a test touches is built from `sched_prefix`, never from the production
`ai:scheduler`, so a development `ai-scheduler` running against the same Redis is never touched.
Teardown deletes every key under the prefix, as `tests/gateway/conftest.py` does for lane keys.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from redis.asyncio import Redis


def redis_url() -> str:
    return os.environ.get("REDIS_URL", "redis://localhost:6379/0")


@pytest.fixture
def sched_prefix() -> str:
    return f"t_sched_{uuid.uuid4().hex}"


@pytest_asyncio.fixture
async def sched_redis(sched_prefix: str) -> AsyncIterator[Redis]:
    client: Redis = Redis.from_url(redis_url(), decode_responses=True)
    try:
        yield client
    finally:
        async for key in client.scan_iter(match=f"{sched_prefix}:*", count=100):
            await client.delete(key)
        await client.aclose()
