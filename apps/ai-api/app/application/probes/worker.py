"""Worker probe: at least one unexpired heartbeat key means the worker is alive (research D-09).

Expired keys vanish on their own (SETEX TTL) — a heartbeat key existing at all means unexpired.
"""

from __future__ import annotations

import json

from redis.asyncio import Redis

from app.application.health_service import ComponentReport, ComponentState

REQUIRED = True

HEARTBEAT_PATTERN = "ai:worker:heartbeat:*"


async def check(redis_client: Redis, ttl_s: int) -> ComponentReport:
    live_count = 0
    async for _ in redis_client.scan_iter(match=HEARTBEAT_PATTERN, count=100):
        live_count += 1
        break

    if live_count == 0:
        return ComponentReport(
            status=ComponentState.DOWN,
            required=REQUIRED,
            detail=f"no heartbeat within {ttl_s}s",
        )

    return ComponentReport(
        status=ComponentState.OK,
        required=REQUIRED,
        detail="at least one worker heartbeat is live",
    )


async def processes_by_queue(
    redis_client: Redis, pattern: str = HEARTBEAT_PATTERN
) -> dict[str, frozenset[str]]:
    """The live worker processes that serve each queue, by heartbeat key (PF-M3.2 FR-1020).

    A heartbeat that names no queues, or cannot be read, serves none here. `check()` above still
    counts it (specs/018 contracts/system-health.md W2).
    """
    keys = [key async for key in redis_client.scan_iter(match=pattern, count=100)]
    if not keys:
        return {}
    serving: dict[str, set[str]] = {}
    for key, raw in zip(keys, await redis_client.mget(keys), strict=True):
        for queue in _queues_of(raw):
            serving.setdefault(queue, set()).add(key)
    return {queue: frozenset(processes) for queue, processes in serving.items()}


def _queues_of(raw: str | bytes | None) -> list[str]:
    try:
        beat = json.loads(raw or "")
    except ValueError:
        return []
    queues = beat.get("queues") if isinstance(beat, dict) else None
    if not isinstance(queues, list):
        return []
    return [queue for queue in queues if isinstance(queue, str)]
