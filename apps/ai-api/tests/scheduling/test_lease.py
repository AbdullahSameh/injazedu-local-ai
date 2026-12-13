"""The holder lease and per-job claims against real Redis (contracts/scheduler.md L1–L3, C3;
research D-PF-02). Keys use a per-test prefix, never `ai:scheduler`."""

from __future__ import annotations

import asyncio

from app.application.scheduling.lease import (
    claim_job,
    claim_lease,
    job_claim_key,
    lease_key,
    release_job,
    release_lease,
    renew_lease,
)
from redis.asyncio import Redis


async def test_a_second_claim_fails_while_the_lease_is_held(
    sched_redis: Redis, sched_prefix: str
) -> None:
    assert await claim_lease(sched_redis, "a", 5_000, prefix=sched_prefix) is True
    assert await claim_lease(sched_redis, "b", 5_000, prefix=sched_prefix) is False
    assert await sched_redis.get(lease_key(sched_prefix)) == "a"


async def test_the_holder_renews(sched_redis: Redis, sched_prefix: str) -> None:
    await claim_lease(sched_redis, "a", 1_000, prefix=sched_prefix)

    assert await renew_lease(sched_redis, "a", 9_000, prefix=sched_prefix) is True
    assert await sched_redis.pttl(lease_key(sched_prefix)) > 1_000


async def test_a_stale_holder_cannot_renew_or_release_the_new_holders_lease(
    sched_redis: Redis, sched_prefix: str
) -> None:
    await claim_lease(sched_redis, "stale", 100, prefix=sched_prefix)
    await asyncio.sleep(0.2)
    assert await claim_lease(sched_redis, "new", 5_000, prefix=sched_prefix) is True

    assert await renew_lease(sched_redis, "stale", 5_000, prefix=sched_prefix) is False
    assert await release_lease(sched_redis, "stale", prefix=sched_prefix) is False

    assert await sched_redis.get(lease_key(sched_prefix)) == "new"
    assert await sched_redis.pttl(lease_key(sched_prefix)) > 0


async def test_the_holder_releases_its_own_lease(sched_redis: Redis, sched_prefix: str) -> None:
    await claim_lease(sched_redis, "a", 5_000, prefix=sched_prefix)

    assert await release_lease(sched_redis, "a", prefix=sched_prefix) is True
    assert await sched_redis.exists(lease_key(sched_prefix)) == 0
    assert await claim_lease(sched_redis, "b", 5_000, prefix=sched_prefix) is True


async def test_a_job_claim_is_exclusive_until_it_expires(
    sched_redis: Redis, sched_prefix: str
) -> None:
    assert await claim_job(sched_redis, "sweep", "a", 150, prefix=sched_prefix) is True
    assert await claim_job(sched_redis, "sweep", "b", 150, prefix=sched_prefix) is False
    # Another job's claim is independent.
    assert await claim_job(sched_redis, "other", "b", 150, prefix=sched_prefix) is True

    await asyncio.sleep(0.25)

    assert await claim_job(sched_redis, "sweep", "b", 150, prefix=sched_prefix) is True


async def test_releasing_a_job_claim_deletes_only_the_callers_own(
    sched_redis: Redis, sched_prefix: str
) -> None:
    await claim_job(sched_redis, "sweep", "a", 5_000, prefix=sched_prefix)

    assert await release_job(sched_redis, "sweep", "b", prefix=sched_prefix) is False
    assert await sched_redis.get(job_claim_key("sweep", sched_prefix)) == "a"

    assert await release_job(sched_redis, "sweep", "a", prefix=sched_prefix) is True
    assert await sched_redis.exists(job_claim_key("sweep", sched_prefix)) == 0


def test_the_production_keys_are_under_ai_scheduler() -> None:
    assert lease_key() == "ai:scheduler:lease"
    assert job_claim_key("sweep") == "ai:scheduler:job:sweep:claim"
