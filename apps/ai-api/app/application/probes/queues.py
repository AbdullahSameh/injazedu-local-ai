"""Queues probe: depth, oldest waiting age and dead letters per declared queue (PF-M1a FR-612;
contracts/health.md §1; research D-PF-10).

Optional: it never changes the overall verdict, because queue age and dead letters have no
baseline yet. Dramatiq exposes no depth API for its Redis broker, so this reads the broker's own
layout (Dramatiq 2.2.1, `brokers/redis/dispatch.lua`):

| Signal | Key |
|---|---|
| `waiting` | `LLEN {ns}:{q}`, the list of message ids |
| `delayed` | `LLEN {ns}:{q}.DQ`, the delay queue's list |
| `oldest_waiting_age_s` | `LINDEX {ns}:{q} 0`, then that id's body in the hash `{ns}:{q}.msgs` |
| `dead_letters` | `ZCARD {ns}:{q}.XQ` |

`tests/health/test_queues_probe.py` puts real messages through a real broker, so an upgrade that
changes the layout fails there. Two pipelines: the counts and head ids, then the head bodies. A
body is read only for its `message_timestamp`; nothing from it is reported (H2).
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from typing import Any

from redis.asyncio import Redis

from app.application.health_service import ComponentReport, ComponentState
from app.infrastructure.queue import DECLARED_QUEUES

REQUIRED = False


def _enqueued_at_s(body: str | None) -> float | None:
    """The message's `message_timestamp` (milliseconds) in seconds, or None when the body is gone
    (fetched and acknowledged between the two pipelines) or not Dramatiq's JSON."""
    if body is None:
        return None
    try:
        return float(json.loads(body)["message_timestamp"]) / 1000
    except (ValueError, TypeError, KeyError):
        return None


async def check(
    redis: Redis,
    *,
    queues: Sequence[str] = DECLARED_QUEUES,
    namespace: str = "dramatiq",
    oldest_degraded_s: int,
    now: Callable[[], float] = time.time,
) -> ComponentReport:
    async with redis.pipeline(transaction=False) as pipe:
        for queue in queues:
            base = f"{namespace}:{queue}"
            pipe.llen(base)
            pipe.llen(f"{base}.DQ")
            pipe.lindex(base, 0)
            pipe.zcard(f"{base}.XQ")
        counts = await pipe.execute()

    rows = [counts[i : i + 4] for i in range(0, len(counts), 4)]
    heads = [(queue, row[2]) for queue, row in zip(queues, rows, strict=True) if row[2] is not None]

    bodies: dict[str, str | None] = {}
    if heads:
        async with redis.pipeline(transaction=False) as pipe:
            for queue, message_id in heads:
                pipe.hget(f"{namespace}:{queue}.msgs", message_id)
            for (queue, _), body in zip(heads, await pipe.execute(), strict=True):
                bodies[queue] = body

    at = now()
    report: dict[str, dict[str, Any]] = {}
    problems: list[str] = []
    for queue, (waiting, delayed, _, dead_letters) in zip(queues, rows, strict=True):
        enqueued_at = _enqueued_at_s(bodies.get(queue))
        oldest = None if enqueued_at is None else max(at - enqueued_at, 0.0)
        report[queue] = {
            "waiting": int(waiting),
            "delayed": int(delayed),
            "oldest_waiting_age_s": None if oldest is None else int(oldest),
            "dead_letters": int(dead_letters),
        }
        if dead_letters:
            problems.append(f"dead letters in {queue}")
        if oldest is not None and oldest > oldest_degraded_s:
            problems.append(f"oldest waiting {int(oldest)}s in {queue}")

    if problems:
        return ComponentReport(
            status=ComponentState.DEGRADED,
            required=REQUIRED,
            detail="; ".join(problems),
            queues=report,
        )
    return ComponentReport(
        status=ComponentState.OK,
        required=REQUIRED,
        detail=f"{len(report)} queues read",
        queues=report,
    )
