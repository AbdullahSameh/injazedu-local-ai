"""A worker's heartbeat names the queues it serves (PF-M3.2 FR-1020; contracts/system-health.md W;
D-PF-89). `tests/integration/test_worker_heartbeat_queues.py` proves it on a real worker."""

from __future__ import annotations

import json
import threading
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
import redis
from app.application.probes.worker import processes_by_queue
from app.infrastructure.queue import DECLARED_QUEUES, HeartbeatMiddleware
from redis.asyncio import Redis

from tests.support.redis_db import REDIS_URL


def _middleware() -> HeartbeatMiddleware:
    return HeartbeatMiddleware(REDIS_URL, interval_s=5, ttl_s=15)


def _boot(middleware: HeartbeatMiddleware, whitelist: set[str] | None) -> None:
    middleware.after_worker_boot(
        SimpleNamespace(),  # type: ignore[arg-type]
        SimpleNamespace(consumer_whitelist=whitelist),  # type: ignore[arg-type]
    )


def test_before_the_worker_boots_the_payload_is_what_it_always_was() -> None:
    assert set(json.loads(_middleware().payload())) == {"pid", "host", "ts"}


def test_after_it_boots_the_payload_adds_the_whitelisted_queues_and_nothing_else() -> None:
    middleware = _middleware()
    _boot(middleware, {"moderation_classify", "moderation_attention"})

    payload = json.loads(middleware.payload())
    assert set(payload) == {"pid", "host", "ts", "queues"}
    assert payload["queues"] == ["moderation_attention", "moderation_classify"]


def test_a_worker_without_a_whitelist_serves_every_declared_queue() -> None:
    middleware = _middleware()
    _boot(middleware, None)

    assert json.loads(middleware.payload())["queues"] == sorted(DECLARED_QUEUES)


def test_the_beat_goes_on_after_redis_was_away(monkeypatch: pytest.MonkeyPatch) -> None:
    """Research F50: a refused connection used to end the thread, so a running worker looked stopped
    until it was restarted."""
    written = threading.Event()
    answers = iter([redis.ConnectionError("refused"), redis.TimeoutError("slow")])

    class Client:
        def setex(self, *_args: object) -> None:
            if error := next(answers, None):
                raise error
            written.set()

    monkeypatch.setattr(redis.Redis, "from_url", lambda *_args, **_kwargs: Client())
    middleware = HeartbeatMiddleware("redis://unused", interval_s=0, ttl_s=15)
    middleware.after_process_boot(SimpleNamespace())  # type: ignore[arg-type]
    try:
        assert written.wait(5), "the thread ended with the first refusal"
    finally:
        middleware.stop()


@pytest_asyncio.fixture
async def beats(health_redis: Redis, health_prefix: str) -> AsyncIterator[Any]:
    async def write(name: str, payload: str) -> str:
        key = f"{health_prefix}:{name}"
        await health_redis.setex(key, 60, payload)
        return key

    yield write


async def test_processes_are_counted_per_queue_they_name(
    health_redis: Redis, health_prefix: str, beats: Any
) -> None:
    first = await beats("a:1", json.dumps({"pid": 1, "queues": ["default"]}))
    second = await beats("a:2", json.dumps({"pid": 2, "queues": ["default"]}))
    both = await beats(
        "b:1", json.dumps({"pid": 1, "queues": ["moderation_attention", "moderation_classify"]})
    )
    # W2: alive for `/health`, and serving nothing here.
    await beats("c:1", json.dumps({"pid": 1, "host": "c", "ts": 1.0}))
    await beats("d:1", "not json")
    await beats("e:1", json.dumps(["default"]))
    await beats("f:1", json.dumps({"queues": "default"}))
    await beats("g:1", json.dumps({"queues": [1, None]}))

    assert await processes_by_queue(health_redis, pattern=f"{health_prefix}:*") == {
        "default": frozenset({first, second}),
        "moderation_attention": frozenset({both}),
        "moderation_classify": frozenset({both}),
    }


async def test_no_heartbeat_at_all_is_no_process(health_redis: Redis, health_prefix: str) -> None:
    assert await processes_by_queue(health_redis, pattern=f"{health_prefix}:*") == {}
