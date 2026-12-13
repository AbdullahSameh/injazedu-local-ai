"""Gateway-state probe: open breakers by profile name, and how long each lane has been held
(PF-M1a FR-614; contracts/health.md §1; research D-PF-11).

Optional: it never changes the overall verdict. It reads M1's keys and writes nothing:
- a breaker is open while `ai:gw:breaker:{profile_id}:open_until` exists (`breaker.py`). The ids
  are named with one `model_profiles` query, made only when a breaker is open;
- a lane is held while `ai:gw:lane:{name}:lease` exists (`lanes.py`). Its age comes from the
  sibling `…:since` key, `"{token}|{epoch_ms}"`, trusted only when its token is the lease's, so a
  key left by an earlier holder is never attributed to the current one.

`degraded` when a breaker is open or a lane has been held longer than `2 × call_timeout_s`: a call
holds its lane for at most its deadline, so twice that is a stuck holder (FR-614). Tokens are never
reported (H2).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.health_service import ComponentReport, ComponentState
from app.infrastructure.models import model_profiles

REQUIRED = False

_OPEN_UNTIL_SUFFIX = ":open_until"


async def _open_breaker_ids(redis: Redis, key_prefix: str) -> list[int]:
    breaker_prefix = f"{key_prefix}:breaker:"
    ids: set[int] = set()
    async for key in redis.scan_iter(match=f"{breaker_prefix}*{_OPEN_UNTIL_SUFFIX}", count=100):
        profile_id = key[len(breaker_prefix) : -len(_OPEN_UNTIL_SUFFIX)]
        if profile_id.isdigit():
            ids.add(int(profile_id))
    return sorted(ids)


async def _profile_names(engine: AsyncEngine, ids: list[int]) -> list[str]:
    """Names in id order. An id with no row (a deleted profile) is shown as `#id`."""
    async with engine.connect() as conn:
        result = await conn.execute(
            select(model_profiles.c.id, model_profiles.c.name).where(model_profiles.c.id.in_(ids))
        )
        by_id = {row.id: row.name for row in result}
    return [by_id.get(profile_id, f"#{profile_id}") for profile_id in ids]


def _held_since_s(lease: str | None, since: str | None) -> float | None:
    if lease is None or since is None:
        return None
    token, _, epoch_ms = since.partition("|")
    if token != lease or not epoch_ms.isdigit():
        return None
    return int(epoch_ms) / 1000


async def check(
    redis: Redis,
    engine: AsyncEngine,
    *,
    lanes: Sequence[str] = ("llm", "embed"),
    call_timeout_s: float,
    now: Callable[[], float] = time.time,
    key_prefix: str = "ai:gw",
) -> ComponentReport:
    async with redis.pipeline(transaction=False) as pipe:
        for lane in lanes:
            pipe.get(f"{key_prefix}:lane:{lane}:lease")
            pipe.get(f"{key_prefix}:lane:{lane}:since")
        values = await pipe.execute()

    breaker_ids = await _open_breaker_ids(redis, key_prefix)
    open_breakers = await _profile_names(engine, breaker_ids) if breaker_ids else []

    at = now()
    limit_s = 2 * call_timeout_s
    lane_report: dict[str, dict[str, Any]] = {}
    problems = [f"breaker open: {name}" for name in open_breakers]
    for index, lane in enumerate(lanes):
        lease, since = values[2 * index], values[2 * index + 1]
        since_s = _held_since_s(lease, since)
        age = None if since_s is None else max(at - since_s, 0.0)
        lane_report[lane] = {"held": lease is not None, "age_s": None if age is None else int(age)}
        if age is not None and age > limit_s:
            problems.append(f"lane {lane} held {int(age)}s, over {limit_s:g}s")

    block = {"open_breakers": open_breakers, "lanes": lane_report}
    if problems:
        return ComponentReport(
            status=ComponentState.DEGRADED,
            required=REQUIRED,
            detail="; ".join(problems),
            gateway_state=block,
        )
    return ComponentReport(status=ComponentState.OK, required=REQUIRED, gateway_state=block)
