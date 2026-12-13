"""`/health`'s `gateway_state` component (PF-M1a FR-614, D-PF-11; contracts/health.md §1, H2).

Open breakers are reported by profile name, looked up in `model_profiles` on `injaz_ai_test`. Lane
ages come from the `since` key that `Lane.acquire` writes beside the lease, trusted only while its
token matches the lease. Every Redis key is under a per-test prefix standing in for `ai:gw`.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator

import pytest_asyncio
from app.application.health_service import ComponentReport, ComponentState
from app.application.probes import gateway_state as gateway_state_probe
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

CALL_TIMEOUT_S = 180
NOW = 1_800_000_000.0


@pytest_asyncio.fixture
async def profile(health_engine: AsyncEngine) -> AsyncIterator[tuple[int, str]]:
    """One inactive profile row of this test's own, deleted on teardown."""
    name = f"t-pfm1a-gw-{uuid.uuid4().hex[:8]}"
    async with health_engine.begin() as conn:
        profile_id = (
            await conn.execute(
                text(
                    "INSERT INTO model_profiles "
                    "(name, provider, base_url, model, role, params, dim, is_active) VALUES "
                    "(:name, 'fake', NULL, 'fake-llm', 'llm', '{}'::jsonb, NULL, false) "
                    "RETURNING id"
                ),
                {"name": name},
            )
        ).scalar_one()
    try:
        yield profile_id, name
    finally:
        async with health_engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM model_profiles WHERE id = :id"), {"id": profile_id}
            )


async def _check(
    redis: Redis, engine: AsyncEngine, prefix: str, *, now: float = NOW
) -> ComponentReport:
    return await gateway_state_probe.check(
        redis,
        engine,
        call_timeout_s=CALL_TIMEOUT_S,
        now=lambda: now,
        key_prefix=f"{prefix}:gw",
    )


async def _hold_lane(
    redis: Redis, prefix: str, lane: str, *, token: str, since_holder: str, since_s: float
) -> None:
    await redis.set(f"{prefix}:gw:lane:{lane}:lease", token, px=30_000)
    await redis.set(
        f"{prefix}:gw:lane:{lane}:since", f"{since_holder}|{int(since_s * 1000)}", px=30_000
    )


async def test_nothing_open_and_lanes_free_is_ok(
    health_redis: Redis, health_engine: AsyncEngine, health_prefix: str
) -> None:
    report = await _check(health_redis, health_engine, health_prefix)

    assert report.status == ComponentState.OK
    assert report.required is False
    assert report.gateway_state == {
        "open_breakers": [],
        "lanes": {
            "llm": {"held": False, "age_s": None},
            "embed": {"held": False, "age_s": None},
        },
    }


async def test_an_open_breaker_is_named_and_degrades(
    health_redis: Redis,
    health_engine: AsyncEngine,
    health_prefix: str,
    profile: tuple[int, str],
) -> None:
    profile_id, name = profile
    await health_redis.set(f"{health_prefix}:gw:breaker:{profile_id}:open_until", "1", ex=30)

    report = await _check(health_redis, health_engine, health_prefix)

    assert report.gateway_state["open_breakers"] == [name]
    assert report.status == ComponentState.DEGRADED
    assert name in report.detail
    assert report.required is False


async def test_a_breakers_failure_counter_alone_is_not_open(
    health_redis: Redis,
    health_engine: AsyncEngine,
    health_prefix: str,
    profile: tuple[int, str],
) -> None:
    profile_id, _ = profile
    await health_redis.set(f"{health_prefix}:gw:breaker:{profile_id}:failures", "3", ex=30)

    report = await _check(health_redis, health_engine, health_prefix)

    assert report.gateway_state["open_breakers"] == []
    assert report.status == ComponentState.OK


async def test_a_held_lane_with_a_matching_since_reports_its_age(
    health_redis: Redis, health_engine: AsyncEngine, health_prefix: str
) -> None:
    await _hold_lane(
        health_redis, health_prefix, "llm", token="tok-a", since_holder="tok-a", since_s=NOW - 6
    )

    report = await _check(health_redis, health_engine, health_prefix)

    assert report.gateway_state["lanes"]["llm"] == {"held": True, "age_s": 6}
    assert report.gateway_state["lanes"]["embed"] == {"held": False, "age_s": None}
    assert report.status == ComponentState.OK


async def test_a_mismatched_since_gives_no_age(
    health_redis: Redis, health_engine: AsyncEngine, health_prefix: str
) -> None:
    """A `since` left by an earlier holder is never attributed to the current one."""
    await _hold_lane(
        health_redis,
        health_prefix,
        "embed",
        token="tok-new",
        since_holder="tok-old",
        since_s=NOW - 10_000,
    )

    report = await _check(health_redis, health_engine, health_prefix)

    assert report.gateway_state["lanes"]["embed"] == {"held": True, "age_s": None}
    assert report.status == ComponentState.OK


async def test_a_since_without_a_lease_is_free(
    health_redis: Redis, health_engine: AsyncEngine, health_prefix: str
) -> None:
    """Release deletes the lease but leaves `since` to expire: the lane reads free."""
    await health_redis.set(
        f"{health_prefix}:gw:lane:llm:since", f"tok-gone|{int((NOW - 5) * 1000)}", px=30_000
    )

    report = await _check(health_redis, health_engine, health_prefix)

    assert report.gateway_state["lanes"]["llm"] == {"held": False, "age_s": None}


async def test_a_lane_held_past_twice_the_call_timeout_degrades(
    health_redis: Redis, health_engine: AsyncEngine, health_prefix: str
) -> None:
    limit = 2 * CALL_TIMEOUT_S
    await _hold_lane(
        health_redis, health_prefix, "llm", token="t", since_holder="t", since_s=NOW - limit
    )
    at_limit = await _check(health_redis, health_engine, health_prefix)

    await _hold_lane(
        health_redis, health_prefix, "llm", token="t", since_holder="t", since_s=NOW - limit - 1
    )
    past_limit = await _check(health_redis, health_engine, health_prefix)

    assert at_limit.status == ComponentState.OK
    assert past_limit.status == ComponentState.DEGRADED
    assert past_limit.gateway_state["lanes"]["llm"]["age_s"] == limit + 1
    assert "llm" in past_limit.detail


async def test_the_payload_carries_no_token(
    health_redis: Redis, health_engine: AsyncEngine, health_prefix: str
) -> None:
    """H2: names and ages only. A holder token is a fencing value, not something to publish."""
    token = uuid.uuid4().hex
    await _hold_lane(
        health_redis, health_prefix, "llm", token=token, since_holder=token, since_s=time.time()
    )

    report = await _check(health_redis, health_engine, health_prefix, now=time.time())

    assert token not in str(report.model_dump(mode="json"))


def test_the_component_is_optional() -> None:
    assert gateway_state_probe.REQUIRED is False
