"""The lane's `since` key (PF-M1a D-PF-11, data-model.md §1).

`Lane.acquire` records when the lease was won in a sibling key, `…:lane:{name}:since`, as
`"{token}|{epoch_ms}"`, so `/health` can report how long a lane has been held. The watchdog
extends it with the lease. The lease key, its token and M1's Lua scripts are unchanged: every
test in `test_lanes.py` still passes as it was.
"""

from __future__ import annotations

import asyncio
import time

from app.application.gateway.lanes import Lane
from redis.asyncio import Redis


def _lane(redis: Redis, namespace: str) -> Lane:
    return Lane(
        redis,
        "llm",
        lease_ttl_s=1.0,
        renew_interval_s=0.3,
        poll_interval_s=0.2,
        key_prefix=f"ai:gw:{namespace}",
    )


async def test_acquire_writes_since_with_the_token_and_the_claim_time(
    gateway_redis: Redis, gateway_redis_namespace: str
) -> None:
    lane = _lane(gateway_redis, gateway_redis_namespace)
    before_ms = int(time.time() * 1000)

    token = await lane.acquire(timeout_s=2.0)
    after_ms = int(time.time() * 1000)

    since_name = f"ai:gw:{gateway_redis_namespace}:lane:llm:since"
    value = await gateway_redis.get(since_name)
    assert value is not None
    since_holder, since_ms = value.split("|")
    assert since_holder == token
    assert before_ms <= int(since_ms) <= after_ms

    pttl = await gateway_redis.pttl(since_name)
    assert 0 < pttl <= 1000

    # The lease itself still holds the bare token.
    assert await gateway_redis.get(f"ai:gw:{gateway_redis_namespace}:lane:llm:lease") == token
    await lane.release(token)


async def test_the_watchdog_extends_since_with_the_lease(
    gateway_redis: Redis, gateway_redis_namespace: str
) -> None:
    lane = _lane(gateway_redis, gateway_redis_namespace)
    since_name = f"ai:gw:{gateway_redis_namespace}:lane:llm:since"

    async with lane.hold(timeout_s=2.0) as token:
        first = await gateway_redis.get(since_name)
        # Renewals at 0.3 s and 0.6 s. Without them, 1 s of TTL would be down to about 250 ms.
        await asyncio.sleep(0.75)
        pttl = await gateway_redis.pttl(since_name)
        assert pttl > 500
        # Renewal extends; it never rewrites the claim time.
        assert await gateway_redis.get(since_name) == first
        assert first is not None and first.startswith(f"{token}|")


async def test_release_leaves_since_to_expire_and_the_lease_is_gone(
    gateway_redis: Redis, gateway_redis_namespace: str
) -> None:
    lane = _lane(gateway_redis, gateway_redis_namespace)

    async with lane.hold(timeout_s=2.0):
        pass

    assert await gateway_redis.get(f"ai:gw:{gateway_redis_namespace}:lane:llm:lease") is None
    pttl = await gateway_redis.pttl(f"ai:gw:{gateway_redis_namespace}:lane:llm:since")
    assert pttl == -2 or 0 < pttl <= 1000


class _StalledSinceLane(Lane):
    """A lane whose `since` write never finishes, so a test can cancel the caller inside it."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        self.writing_since = asyncio.Event()

    async def _mark_since(self, token: str, ttl_ms: int) -> None:
        self.writing_since.set()
        await asyncio.Event().wait()


async def test_a_caller_cancelled_while_since_is_written_releases_the_lease(
    gateway_redis: Redis, gateway_redis_namespace: str
) -> None:
    """Review fix (2026-12-13). The `since` write is an await between winning the lease and
    `hold`'s watchdog and `finally`. A cancellation there (a call deadline, a worker shutdown) must
    still release the lease (M1 FR-034), not leave the lane held until its TTL with nobody to
    release it."""
    lane = _StalledSinceLane(
        gateway_redis,
        "llm",
        lease_ttl_s=30.0,
        renew_interval_s=10.0,
        poll_interval_s=0.2,
        key_prefix=f"ai:gw:{gateway_redis_namespace}",
    )
    lease_name = f"ai:gw:{gateway_redis_namespace}:lane:llm:lease"

    task = asyncio.create_task(lane.acquire(timeout_s=2.0))
    await asyncio.wait_for(lane.writing_since.wait(), timeout=2.0)
    assert await gateway_redis.get(lease_name) is not None

    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    assert await gateway_redis.get(lease_name) is None
