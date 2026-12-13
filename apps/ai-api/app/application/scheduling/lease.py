"""The scheduler's Redis keys: the holder lease and the per-job interval claims (PF-M1a;
contracts/scheduler.md L1–L3, C3; research D-PF-02; data-model.md §1).

Every key is built from `prefix`, `ai:scheduler` in production. Tests pass their own prefix so a
development `ai-scheduler` on the same Redis is never touched.

The compare-and-set scripts are the poll lease's (`app/application/moderation/ingest.py`),
re-declared here because scheduling may not import moderation. Only the token's owner can renew or
delete a key, so a stale holder's delayed call can never touch its successor's lease or claim.
Release returns whether it deleted, where the poll lease's always returns 1.
"""

from __future__ import annotations

from redis.asyncio import Redis

DEFAULT_PREFIX = "ai:scheduler"

_RENEW_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('PEXPIRE', KEYS[1], ARGV[2])
end
return 0
"""

_RELEASE_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


def lease_key(prefix: str = DEFAULT_PREFIX) -> str:
    return f"{prefix}:lease"


def job_claim_key(name: str, prefix: str = DEFAULT_PREFIX) -> str:
    return f"{prefix}:job:{name}:claim"


def heartbeat_key(prefix: str = DEFAULT_PREFIX) -> str:
    return f"{prefix}:heartbeat"


def last_dispatch_key(prefix: str = DEFAULT_PREFIX) -> str:
    return f"{prefix}:last_dispatch"


async def claim_lease(
    redis: Redis, token: str, ttl_ms: int, *, prefix: str = DEFAULT_PREFIX
) -> bool:
    """L1: `SET lease token NX PX ttl`."""
    return bool(await redis.set(lease_key(prefix), token, px=ttl_ms, nx=True))


async def renew_lease(
    redis: Redis, token: str, ttl_ms: int, *, prefix: str = DEFAULT_PREFIX
) -> bool:
    """L2: compare-and-`PEXPIRE`. False means the lease is no longer this token's."""
    result = await redis.eval(_RENEW_SCRIPT, 1, lease_key(prefix), token, ttl_ms)
    return bool(result)


async def release_lease(redis: Redis, token: str, *, prefix: str = DEFAULT_PREFIX) -> bool:
    """L3: compare-and-`DEL`. False means there was nothing of this token's to release."""
    result = await redis.eval(_RELEASE_SCRIPT, 1, lease_key(prefix), token)
    return bool(result)


async def claim_job(
    redis: Redis, name: str, token: str, interval_ms: int, *, prefix: str = DEFAULT_PREFIX
) -> bool:
    """C3.1: `SET claim token NX PX interval`. Holding it means this interval's dispatch is
    taken; it expires on its own when the interval ends."""
    return bool(await redis.set(job_claim_key(name, prefix), token, px=interval_ms, nx=True))


async def release_job(redis: Redis, name: str, token: str, *, prefix: str = DEFAULT_PREFIX) -> bool:
    """C3.4: compare-and-`DEL` after a failed send, so the next cycle retries (D-PF-04)."""
    result = await redis.eval(_RELEASE_SCRIPT, 1, job_claim_key(name, prefix), token)
    return bool(result)
