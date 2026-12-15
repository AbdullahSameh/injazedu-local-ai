"""The scheduler's Redis keys for the holder lease and per-job window claims
(PF-M1a L1–L3, C3 as amended by PF-M6b A1–A3, D-PF-31).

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


def job_claim_key(name: str, k: int, prefix: str = DEFAULT_PREFIX) -> str:
    """One claim per job per Unix-epoch window, shared across lease handovers."""
    return f"{prefix}:job:{name}:claim:{k}"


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
    redis: Redis, name: str, token: str, k: int, ttl_ms: int, prefix: str = DEFAULT_PREFIX
) -> bool:
    """C3.1: reserve window k until one interval past its end to tolerate clock skew."""
    return bool(await redis.set(job_claim_key(name, k, prefix), token, px=ttl_ms, nx=True))


async def release_job(
    redis: Redis, name: str, token: str, k: int, prefix: str = DEFAULT_PREFIX
) -> bool:
    """C3.4: after a failed send, release only this token's claim on window k for retry."""
    result = await redis.eval(_RELEASE_SCRIPT, 1, job_claim_key(name, k, prefix), token)
    return bool(result)
