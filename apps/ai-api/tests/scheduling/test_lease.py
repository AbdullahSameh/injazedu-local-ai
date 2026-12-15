"""The holder lease and per-job claims against real Redis (contracts/scheduler.md L1–L3, C3;
research D-PF-02). Keys use a per-test prefix, never `ai:scheduler`.

Amended by PF-M6b (2026-12-13). C3 claims belong to a job and an aligned window (D-PF-31).
"""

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


async def test_a_claim_excludes_only_the_same_job_and_window(
    sched_redis: Redis, sched_prefix: str
) -> None:
    key = job_claim_key("sweep", 42, sched_prefix)
    assert key == f"{sched_prefix}:job:sweep:claim:42"
    assert await claim_job(sched_redis, "sweep", "a", 42, 5_000, prefix=sched_prefix)
    assert 4_000 <= await sched_redis.pttl(key) <= 5_000
    assert not await claim_job(sched_redis, "sweep", "b", 42, 5_000, prefix=sched_prefix)
    assert await claim_job(sched_redis, "other", "b", 42, 5_000, prefix=sched_prefix)
    assert await claim_job(sched_redis, "sweep", "b", 43, 5_000, prefix=sched_prefix)
    assert await sched_redis.get(key) == "a"


async def test_releasing_a_claim_matches_both_token_and_window(
    sched_redis: Redis, sched_prefix: str
) -> None:
    for k in (42, 43):
        assert await claim_job(sched_redis, "sweep", "a", k, 5_000, prefix=sched_prefix)

    assert not await release_job(sched_redis, "sweep", "b", 42, prefix=sched_prefix)
    assert await sched_redis.get(job_claim_key("sweep", 42, sched_prefix)) == "a"

    assert await release_job(sched_redis, "sweep", "a", 42, prefix=sched_prefix)
    assert await sched_redis.exists(job_claim_key("sweep", 42, sched_prefix)) == 0
    assert await sched_redis.get(job_claim_key("sweep", 43, sched_prefix)) == "a"


def test_the_production_keys_are_under_ai_scheduler() -> None:
    assert lease_key() == "ai:scheduler:lease"
    assert job_claim_key("sweep", 42) == "ai:scheduler:job:sweep:claim:42"
