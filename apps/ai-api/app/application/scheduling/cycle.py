"""One scheduler cycle, and the loop that runs it (PF-M1a; contracts/scheduler.md L1–L3, C1–C5,
N1–N2; research D-PF-02…D-PF-05, D-PF-07; data-model.md §1, §4).

A STANDBY instance tries to take the lease. A HOLDER renews it, writes the heartbeat, and for each
job, in registry order, claims its aligned window and enqueues. Nothing here opens a database
connection or runs a job body (S3).
"""

from __future__ import annotations

import asyncio
import enum
import json
import logging
import math
import os
import socket
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace

from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.application.scheduling.lease import (
    DEFAULT_PREFIX,
    claim_job,
    claim_lease,
    heartbeat_key,
    last_dispatch_key,
    release_job,
    release_lease,
    renew_lease,
)
from app.application.scheduling.registry import JobSpec

logger = logging.getLogger(__name__)

# C5: while Redis errors continue, the wait between cycles doubles from one cycle up to this.
MAX_BACKOFF_S = 30.0


class Role(enum.Enum):
    STANDBY = "standby"
    HOLDER = "holder"


@dataclass(frozen=True)
class SchedulerState:
    """One instance between cycles. `holder_since` is when this instance won the lease (None in
    STANDBY). `redis_failed` is True when the last cycle ended on a Redis error (C5)."""

    token: str
    role: Role = Role.STANDBY
    holder_since: float | None = None
    redis_failed: bool = False


async def run_cycle(
    redis: Redis,
    state: SchedulerState,
    jobs: Sequence[JobSpec],
    *,
    lease_ttl_ms: int,
    heartbeat_ttl_s: float,
    late_grace_s: float,
    cycle_s: float,
    now: float,
    prefix: str = DEFAULT_PREFIX,
) -> SchedulerState:
    """Runs one cycle and returns the instance's next state. A Redis error is logged and returned
    as `redis_failed=True` with the role reached so far, never raised (C5). Every dispatch
    happens with the lease renewed or won in this same cycle and the job's claim held (N1)."""
    current = replace(state, redis_failed=False)
    try:
        if current.role is Role.STANDBY:
            if not await claim_lease(redis, current.token, lease_ttl_ms, prefix=prefix):
                return current
            current = replace(current, role=Role.HOLDER, holder_since=now)
            logger.info("scheduler lease won; dispatching")
        elif not await renew_lease(redis, current.token, lease_ttl_ms, prefix=prefix):
            logger.warning("scheduler lease lost; standing by")
            return replace(current, role=Role.STANDBY, holder_since=None)

        await _write_heartbeat(
            redis,
            current,
            jobs,
            heartbeat_ttl_s=heartbeat_ttl_s,
            late_grace_s=late_grace_s,
            cycle_s=cycle_s,
            now=now,
            prefix=prefix,
        )
        for job in jobs:
            await _dispatch(redis, job, current.token, now=now, prefix=prefix)
        return current
    except RedisError as exc:
        logger.warning("scheduler cycle stopped on a Redis error (%s)", type(exc).__name__)
        return replace(current, redis_failed=True)


async def _write_heartbeat(
    redis: Redis,
    state: SchedulerState,
    jobs: Sequence[JobSpec],
    *,
    heartbeat_ttl_s: float,
    late_grace_s: float,
    cycle_s: float,
    now: float,
    prefix: str,
) -> None:
    """C2. The thresholds travel in the payload, so `/health` judges with exactly the values the
    scheduler runs with and needs no `SCHEDULER_*` setting of its own (D-PF-05)."""
    payload = {
        "ts": now,
        "holder": state.token,
        "holder_since": state.holder_since,
        "host": socket.gethostname(),
        "pid": os.getpid(),
        "cycle_s": cycle_s,
        "stale_s": heartbeat_ttl_s,
        "late_grace_s": late_grace_s,
        "jobs": {job.name: job.interval_s for job in jobs},
    }
    await redis.set(heartbeat_key(prefix), json.dumps(payload), px=int(heartbeat_ttl_s * 1000))


async def _dispatch(redis: Redis, job: JobSpec, token: str, *, now: float, prefix: str) -> None:
    """C3 (PF-M6b D-PF-31). Claim the current Unix-epoch window. The extra interval
    protects against clock skew while the next window can use its own key immediately.
    C4 keeps a failed send local to this job and allows a retry in the same window.
    """
    interval_s = job.interval_s
    k = math.floor(now / interval_s)
    ttl_ms = math.ceil(((k + 1) * interval_s - now + interval_s) * 1000)
    if not await claim_job(redis, job.name, token, k, ttl_ms, prefix=prefix):
        return
    try:
        job.send()
    except Exception as exc:
        await release_job(redis, job.name, token, k, prefix=prefix)
        # N2: the exception's class only — its text could carry an argument. FR-607: the job's
        # name (`actor`) and its interval.
        logger.warning(
            "scheduler job send failed (%s, interval %gs); claim released, retrying next cycle",
            type(exc).__name__,
            job.interval_s,
            extra={"actor": job.name},
        )
        return
    await redis.hset(last_dispatch_key(prefix), job.name, now)


async def run_forever(
    redis: Redis,
    jobs: Sequence[JobSpec],
    *,
    cycle_s: float,
    lease_ttl_ms: int,
    heartbeat_ttl_s: float,
    late_grace_s: float,
    prefix: str = DEFAULT_PREFIX,
    token: str | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    clock: Callable[[], float] = time.time,
) -> None:
    """Cycles until cancelled. After a Redis error the wait doubles from one cycle up to 30 s
    while errors continue (C5); the process never exits on one. Every exit path, cancellation
    by SIGTERM included, releases the lease by compare-and-`DEL` (L3)."""
    state = SchedulerState(token=token or uuid.uuid4().hex)
    failures = 0
    logger.info("scheduler started with %d jobs; standing by until the lease is free", len(jobs))
    try:
        while True:
            state = await run_cycle(
                redis,
                state,
                jobs,
                lease_ttl_ms=lease_ttl_ms,
                heartbeat_ttl_s=heartbeat_ttl_s,
                late_grace_s=late_grace_s,
                cycle_s=cycle_s,
                now=clock(),
                prefix=prefix,
            )
            if state.redis_failed:
                failures = min(failures + 1, 16)
                delay = min(MAX_BACKOFF_S, cycle_s * 2 ** (failures - 1))
            else:
                failures = 0
                delay = cycle_s
            await sleep(delay)
    finally:
        try:
            await release_lease(redis, state.token, prefix=prefix)
        except RedisError as exc:
            logger.warning(
                "scheduler lease not released on exit (%s); it expires on its own",
                type(exc).__name__,
            )
