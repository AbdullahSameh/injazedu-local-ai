"""Scheduler probe: is `ai-scheduler` alive, and is any job late (PF-M1a FR-611, FR-611a;
contracts/health.md §1; research D-PF-05, D-PF-09).

Required: a dead scheduler or a late job makes `/health` answer 503. The thresholds (`stale_s`,
`late_grace_s`) and `holder_since` are read from the heartbeat the scheduler writes, so this probe
judges with exactly the values the scheduler runs with, and `ai-api` needs no `SCHEDULER_*`
setting. The last-dispatch hash has no TTL, so a restart or a lease takeover keeps each job's
history and cannot make a job late by itself.

The heartbeat alone does not prove a live scheduler: SIGTERM releases the lease, but the heartbeat
lives on for up to `stale_s`. So the probe also reads the lease, and reports `down` unless it is
held by the instance that wrote the heartbeat (review fix, 2026-12-13). A scheduler that stops
gracefully shows `down` at once, and a deploy whose new scheduler never starts fails `deploy.sh`'s
wait instead of passing on the old instance's heartbeat (D-PF-09).

Reads Redis only, through a client with `decode_responses=True` (`app.state.redis`).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from redis.asyncio import Redis

from app.application.health_service import ComponentReport, ComponentState
from app.application.scheduling.lease import (
    DEFAULT_PREFIX,
    heartbeat_key,
    last_dispatch_key,
    lease_key,
)

REQUIRED = True

# H2: the holder is shown by a short prefix of its token. That identifies the instance without
# publishing the fencing value that guards the lease.
_HOLDER_CHARS = 8


def _no_holder(detail: str) -> ComponentReport:
    return ComponentReport(
        status=ComponentState.DOWN,
        required=REQUIRED,
        detail=detail,
        scheduler={"heartbeat_age_s": None, "holder": None, "jobs": {}},
    )


def _read_heartbeat(raw: str) -> dict[str, Any] | None:
    """The fields this probe needs, or None when the payload is not the scheduler's shape."""
    try:
        payload = json.loads(raw)
        return {
            "ts": float(payload["ts"]),
            "holder": str(payload["holder"]),
            "holder_since": float(payload["holder_since"]),
            "stale_s": float(payload["stale_s"]),
            "late_grace_s": float(payload["late_grace_s"]),
            "jobs": {str(name): float(interval) for name, interval in payload["jobs"].items()},
        }
    except (ValueError, TypeError, KeyError, AttributeError):
        return None


async def check(
    redis: Redis,
    *,
    now: Callable[[], float] = time.time,
    prefix: str = DEFAULT_PREFIX,
) -> ComponentReport:
    async with redis.pipeline(transaction=False) as pipe:
        pipe.get(heartbeat_key(prefix))
        pipe.hgetall(last_dispatch_key(prefix))
        pipe.get(lease_key(prefix))
        raw, last_dispatch, lease_holder = await pipe.execute()

    if raw is None:
        return _no_holder("no heartbeat: the scheduler is not running")
    heartbeat = _read_heartbeat(raw)
    if heartbeat is None:
        return _no_holder("heartbeat unreadable")
    if lease_holder != heartbeat["holder"]:
        return _no_holder("no live holder: the heartbeat's writer does not hold the lease")

    at = now()
    heartbeat_age = at - heartbeat["ts"]
    jobs: dict[str, dict[str, Any]] = {}
    late: list[str] = []
    for name, interval in heartbeat["jobs"].items():
        dispatched_at = last_dispatch.get(name)
        if dispatched_at is not None:
            age: float | None = at - float(dispatched_at)
            is_late = age > interval + heartbeat["late_grace_s"]
        else:
            age = None
            is_late = at - heartbeat["holder_since"] > heartbeat["late_grace_s"]
        if is_late:
            late.append(name)
        jobs[name] = {
            "interval_s": interval,
            "last_dispatch_age_s": None if age is None else int(max(age, 0)),
        }

    holder = heartbeat["holder"][:_HOLDER_CHARS]
    block = {"heartbeat_age_s": int(max(heartbeat_age, 0)), "holder": holder, "jobs": jobs}

    if heartbeat_age > heartbeat["stale_s"]:
        status = ComponentState.DOWN
        detail = f"heartbeat {int(heartbeat_age)}s old, stale after {heartbeat['stale_s']:g}s"
    elif late:
        status = ComponentState.DEGRADED
        detail = f"late: {', '.join(late)}"
    else:
        status = ComponentState.OK
        detail = f"holder {holder} alive, {len(jobs)} jobs"

    return ComponentReport(status=status, required=REQUIRED, detail=detail, scheduler=block)
