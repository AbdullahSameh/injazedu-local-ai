"""One scheduler cycle and the process loop (contracts/scheduler.md L1–L4, C1–C5, G1–G2; research
D-PF-02…D-PF-05; spec SC-601, SC-602a, SC-603).

Amended by PF-M6b (2026-12-13). SC-708 counts sends in aligned windows. The cycle clock is
injected, while the lease and claims use real Redis with a per-test key prefix.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import socket
import time
from collections.abc import Callable, Iterator
from typing import Any, cast

import pytest
from app.application.health_service import ComponentState
from app.application.probes import scheduler as scheduler_probe
from app.application.scheduling import JobSpec
from app.application.scheduling.cycle import Role, SchedulerState, run_cycle, run_forever
from app.application.scheduling.lease import (
    claim_job,
    claim_lease,
    heartbeat_key,
    job_claim_key,
    last_dispatch_key,
    lease_key,
    release_lease,
)
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from tests.scheduling.conftest import redis_url

INTERVAL_S = 0.2
CYCLE_S = 0.05
LEASE_TTL_MS = 5_000
HEARTBEAT_TTL_S = 1
LATE_GRACE_S = 600
NOW = 2_000.0  # Window 33 for a 60 s job.
# Scheduling jitter on a busy test machine during real lease expiry.
SLACK_S = 0.15


async def _cycle(
    redis: Redis, state: SchedulerState, jobs: tuple[JobSpec, ...], prefix: str, **overrides: Any
) -> SchedulerState:
    kwargs: dict[str, Any] = {
        "lease_ttl_ms": LEASE_TTL_MS,
        "heartbeat_ttl_s": HEARTBEAT_TTL_S,
        "late_grace_s": LATE_GRACE_S,
        "cycle_s": CYCLE_S,
        "now": NOW,
        "prefix": prefix,
    }
    kwargs.update(overrides)
    return await run_cycle(redis, state, jobs, **kwargs)


# --- G1, G1a, SC-708: exactly one dispatch per aligned window -----------------------------------


async def test_two_instances_dispatch_each_job_once_in_each_of_30_windows(
    sched_redis: Redis, sched_prefix: str
) -> None:
    sends: list[str] = []
    jobs = (
        JobSpec("tick", INTERVAL_S, lambda: sends.append("tick")),
        JobSpec("sweep", INTERVAL_S, lambda: sends.append("sweep")),
    )
    a, b = SchedulerState(token="a"), SchedulerState(token="b")
    async with Redis.from_url(redis_url(), decode_responses=True) as other:
        for k in range(100, 130):
            sends.clear()
            # Advance both clocks together, half a cycle off the boundary. This avoids
            # float rounding at multiples of 0.2 and never counts a partial wall-clock window.
            for tick in range(round(INTERVAL_S / CYCLE_S)):
                now = k * INTERVAL_S + (tick + 0.5) * CYCLE_S
                a, b = await asyncio.gather(
                    _cycle(sched_redis, a, jobs, sched_prefix, now=now),
                    _cycle(other, b, jobs, sched_prefix, now=now),
                )
                assert not a.redis_failed and not b.redis_failed
                assert {a.role, b.role} == {Role.HOLDER, Role.STANDBY}
                # Already sent on the first cycle, still exactly once on the last.
                assert sends == ["tick", "sweep"], (k, tick, sends)


async def test_restart_mid_window_claims_once_and_next_boundary_dispatches(
    sched_redis: Redis, sched_prefix: str
) -> None:
    sends: list[str] = []
    jobs = (JobSpec("tick", 60, lambda: sends.append("tick")),)
    first = await _cycle(
        sched_redis,
        SchedulerState(token="a"),
        jobs,
        sched_prefix,
        now=168.87525,
        cycle_s=1,
    )
    assert first.role is Role.HOLDER
    assert sends == ["tick"]
    # Window 2 ends at 180. Round 11.12475 seconds plus a full minute up to ms.
    key = job_claim_key("tick", 2, sched_prefix)
    assert 71_125 - 1_000 <= await sched_redis.pttl(key) <= 71_125
    assert await release_lease(sched_redis, first.token, prefix=sched_prefix)

    restarted = await _cycle(
        sched_redis,
        SchedulerState(token="b"),
        jobs,
        sched_prefix,
        now=179.99,
    )
    assert restarted.role is Role.HOLDER
    assert sends == ["tick"]
    assert await sched_redis.get(key) == "a"

    await _cycle(sched_redis, restarted, jobs, sched_prefix, now=180.0)
    assert sends == ["tick", "tick"]
    assert await sched_redis.get(job_claim_key("tick", 3, sched_prefix)) == "b"
    assert await sched_redis.get(key) == "a"


async def test_a_standby_takes_over_within_ttl_plus_cycle(
    sched_redis: Redis, sched_prefix: str
) -> None:
    # L4, SC-603. Only lease expiry uses elapsed time. Keep both holders in window 33
    # through the crash, then advance the new holder to the next window.
    sends: list[str] = []
    first = (JobSpec("tick", 60, lambda: sends.append("a")),)
    second = (JobSpec("tick", 60, lambda: sends.append("b")),)
    async with Redis.from_url(redis_url(), decode_responses=True) as other:
        a = await _cycle(sched_redis, SchedulerState(token="a"), first, sched_prefix)
        assert a.role is Role.HOLDER
        b = await _cycle(other, SchedulerState(token="b"), second, sched_prefix)
        assert b.role is Role.STANDBY

        # Shorten the lease only after both clients are connected and cycling.
        ttl_ms = 200
        a = await _cycle(sched_redis, a, first, sched_prefix, lease_ttl_ms=ttl_ms)
        assert a.role is Role.HOLDER and not a.redis_failed
        dead_at = time.monotonic()  # a stops without releasing its lease
        async with asyncio.timeout(2):
            while b.role is Role.STANDBY:
                await asyncio.sleep(CYCLE_S)
                b = await _cycle(other, b, second, sched_prefix)
        assert time.monotonic() - dead_at <= ttl_ms / 1000 + CYCLE_S + SLACK_S
        assert sends == ["a"]
        await _cycle(other, b, second, sched_prefix, now=2_040.0)
        assert sends == ["a", "b"]


# --- D-PF-04: a failed send releases its claim, and the next cycle sends --------------------------


async def test_a_failed_send_releases_its_claim_and_the_next_cycle_sends(
    sched_redis: Redis, sched_prefix: str
) -> None:
    attempts = 0

    def flaky() -> None:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("broker unavailable")

    jobs = (JobSpec("flaky", 60, flaky),)
    assert await claim_job(sched_redis, "flaky", "a", 32, 60_000, prefix=sched_prefix)
    state = await _cycle(sched_redis, SchedulerState(token="a"), jobs, sched_prefix)

    assert attempts == 1
    assert await sched_redis.exists(job_claim_key("flaky", 33, sched_prefix)) == 0
    assert await sched_redis.get(job_claim_key("flaky", 32, sched_prefix)) == "a"
    assert await sched_redis.hget(last_dispatch_key(sched_prefix), "flaky") is None

    await _cycle(sched_redis, state, jobs, sched_prefix, now=NOW + CYCLE_S)

    assert attempts == 2
    assert await sched_redis.get(job_claim_key("flaky", 33, sched_prefix)) == "a"
    last = await sched_redis.hget(last_dispatch_key(sched_prefix), "flaky")
    assert last is not None and float(last) == NOW + CYCLE_S


async def test_lateness_still_uses_last_success_plus_interval_and_grace(
    sched_redis: Redis, sched_prefix: str
) -> None:
    def fail() -> None:
        raise RuntimeError("broker unavailable")

    state = await _cycle(
        sched_redis,
        SchedulerState(token="a"),
        (JobSpec("tick", 60, lambda: None),),
        sched_prefix,
    )
    deadline = NOW + 60 + LATE_GRACE_S
    await _cycle(
        sched_redis,
        state,
        (JobSpec("tick", 60, fail),),
        sched_prefix,
        now=deadline,
        heartbeat_ttl_s=30,
    )
    # FR-611a is strict. A later failed attempt cannot reset the last successful dispatch.
    on_time = await scheduler_probe.check(sched_redis, now=lambda: deadline, prefix=sched_prefix)
    late = await scheduler_probe.check(sched_redis, now=lambda: deadline + 1, prefix=sched_prefix)
    assert on_time.status == ComponentState.OK
    assert late.status == ComponentState.DEGRADED


# --- C4: one failing job stops nothing else -------------------------------------------------------


class _CaptureHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture
def cycle_log() -> Iterator[_CaptureHandler]:
    """Attaches to `cycle.py`'s own logger rather than using `caplog`, as
    `tests/moderation/classification/test_classification_logs.py` does: a migration test earlier
    in the session runs Alembic's `fileConfig`, which marks this logger `.disabled = True`. The
    logger's prior state is restored afterwards."""
    log = logging.getLogger("app.application.scheduling.cycle")
    original = (log.level, log.propagate, log.disabled)
    handler = _CaptureHandler()
    log.setLevel(logging.DEBUG)
    log.propagate = False
    log.disabled = False
    log.addHandler(handler)
    try:
        yield handler
    finally:
        log.removeHandler(handler)
        log.level, log.propagate, log.disabled = original


async def test_a_failing_job_does_not_stop_the_next_job_or_the_heartbeat(
    sched_redis: Redis, sched_prefix: str, cycle_log: _CaptureHandler
) -> None:
    fine_calls: list[float] = []

    def broken() -> None:
        raise RuntimeError("payload must never reach a log line")

    jobs = (JobSpec("broken", 60, broken), JobSpec("fine", 60, lambda: fine_calls.append(1)))

    state = await _cycle(sched_redis, SchedulerState(token="a"), jobs, sched_prefix)

    assert state.role is Role.HOLDER
    assert state.redis_failed is False
    assert fine_calls == [1]
    assert await sched_redis.exists(heartbeat_key(sched_prefix)) == 1

    warnings = [r for r in cycle_log.records if getattr(r, "actor", None) == "broken"]
    assert len(warnings) == 1
    assert warnings[0].levelno == logging.WARNING
    # N2: the exception's text is never logged, only its class.
    assert "payload" not in warnings[0].getMessage()
    # FR-607: the failure names the job (`actor`) and its interval (review fix, 2026-12-13).
    assert "interval 60s" in warnings[0].getMessage()

    # The next cycle runs: the broken job is retried; the fine job's claim still holds.
    state = await _cycle(sched_redis, state, jobs, sched_prefix)
    assert state.role is Role.HOLDER
    assert fine_calls == [1]


# --- C2, C3: heartbeat and last dispatch; a standby writes nothing --------------------------------


async def test_the_holder_writes_the_heartbeat_and_last_dispatch(
    sched_redis: Redis, sched_prefix: str
) -> None:
    sent: list[int] = []
    jobs = (JobSpec("tick", 60, lambda: sent.append(1)),)
    won_at = 1_700_000_000.5

    state = await _cycle(
        sched_redis,
        SchedulerState(token="a"),
        jobs,
        sched_prefix,
        heartbeat_ttl_s=7,
        cycle_s=5,
        now=won_at,
    )

    assert state.role is Role.HOLDER
    assert state.holder_since == won_at
    heartbeat = json.loads(cast(str, await sched_redis.get(heartbeat_key(sched_prefix))))
    assert heartbeat == {
        "ts": won_at,
        "holder": "a",
        "holder_since": won_at,
        "host": socket.gethostname(),
        "pid": os.getpid(),
        "cycle_s": 5,
        "stale_s": 7,
        "late_grace_s": LATE_GRACE_S,
        "jobs": {"tick": 60},
    }
    assert 6_000 < await sched_redis.pttl(heartbeat_key(sched_prefix)) <= 7_000
    assert sent == [1]
    last = await sched_redis.hget(last_dispatch_key(sched_prefix), "tick")
    assert last is not None and float(last) == won_at

    # A later cycle refreshes `ts` but keeps `holder_since`.
    state = await _cycle(
        sched_redis,
        state,
        jobs,
        sched_prefix,
        heartbeat_ttl_s=7,
        cycle_s=5,
        now=won_at + 5,
    )
    heartbeat = json.loads(cast(str, await sched_redis.get(heartbeat_key(sched_prefix))))
    assert heartbeat["ts"] == won_at + 5
    assert heartbeat["holder_since"] == won_at
    assert state.holder_since == won_at


async def test_a_standby_writes_no_heartbeat_and_sends_nothing(
    sched_redis: Redis, sched_prefix: str
) -> None:
    await claim_lease(sched_redis, "other", 5_000, prefix=sched_prefix)
    sent: list[int] = []

    state = await _cycle(
        sched_redis,
        SchedulerState(token="a"),
        (JobSpec("tick", 60, lambda: sent.append(1)),),
        sched_prefix,
    )

    assert state.role is Role.STANDBY
    assert state.holder_since is None
    assert sent == []
    assert await sched_redis.exists(heartbeat_key(sched_prefix)) == 0
    assert await sched_redis.exists(last_dispatch_key(sched_prefix)) == 0


async def test_a_holder_that_lost_its_lease_stands_by_and_dispatches_nothing(
    sched_redis: Redis, sched_prefix: str
) -> None:
    sent: list[int] = []
    jobs = (JobSpec("tick", 60, lambda: sent.append(1)),)
    state = await _cycle(sched_redis, SchedulerState(token="a"), jobs, sched_prefix)
    assert state.role is Role.HOLDER
    await sched_redis.set(lease_key(sched_prefix), "other", px=5_000)
    await sched_redis.delete(job_claim_key("tick", 33, sched_prefix))

    state = await _cycle(sched_redis, state, jobs, sched_prefix)

    assert state.role is Role.STANDBY
    assert state.holder_since is None
    assert sent == [1]


# --- SC-602a: a takeover keeps the dispatch history and sends what is due -------------------------


async def test_a_new_holder_keeps_last_dispatch_and_sends_a_due_job_at_once(
    sched_redis: Redis, sched_prefix: str
) -> None:
    await sched_redis.hset(
        last_dispatch_key(sched_prefix), mapping={"held": "1990.0", "due": "1970.0"}
    )
    # Both keys are live, but only `held` has a claim in the current window.
    await claim_job(sched_redis, "held", "old", 33, 60_000, prefix=sched_prefix)
    await claim_job(sched_redis, "due", "old", 32, 40_000, prefix=sched_prefix)
    held_sent: list[int] = []
    due_sent: list[int] = []
    jobs = (
        JobSpec("held", 60, lambda: held_sent.append(1)),
        JobSpec("due", 60, lambda: due_sent.append(1)),
    )

    state = await _cycle(sched_redis, SchedulerState(token="new"), jobs, sched_prefix, now=2000.0)

    assert state.role is Role.HOLDER
    assert held_sent == []
    assert due_sent == [1]
    stored = await sched_redis.hgetall(last_dispatch_key(sched_prefix))
    assert {name: float(ts) for name, ts in stored.items()} == {"held": 1990.0, "due": 2000.0}


# --- C5: a Redis error is handled, and the loop keeps going ---------------------------------------


class _DownRedis:
    """Every Redis call raises, as a connection refused would."""

    def __getattr__(self, name: str) -> Callable[..., Any]:
        async def _raise(*args: Any, **kwargs: Any) -> Any:
            raise RedisConnectionError("connection refused")

        return _raise


class _FlakyRedis:
    """Delegates to real Redis, except while `down` is set."""

    def __init__(self, real: Redis) -> None:
        self.real = real
        self.down = True

    def __getattr__(self, name: str) -> Any:
        if self.down:
            return _DownRedis().__getattr__(name)
        return getattr(self.real, name)


@pytest.mark.parametrize("role", [Role.STANDBY, Role.HOLDER])
async def test_a_redis_error_in_a_cycle_is_a_handled_result(role: Role) -> None:
    sent: list[int] = []
    before = SchedulerState(token="a", role=role, holder_since=1.0 if role is Role.HOLDER else None)

    after = await run_cycle(
        cast(Redis, _DownRedis()),
        before,
        (JobSpec("tick", 60, lambda: sent.append(1)),),
        lease_ttl_ms=LEASE_TTL_MS,
        heartbeat_ttl_s=HEARTBEAT_TTL_S,
        late_grace_s=LATE_GRACE_S,
        cycle_s=CYCLE_S,
        now=time.time(),
    )

    assert after.redis_failed is True
    assert after.role is role
    assert sent == []


async def test_the_loop_backs_off_on_redis_errors_up_to_30_s() -> None:
    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)
        if len(delays) == 6:
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await run_forever(
            cast(Redis, _DownRedis()),
            (),
            cycle_s=5,
            lease_ttl_ms=20_000,
            heartbeat_ttl_s=30,
            late_grace_s=600,
            sleep=fake_sleep,
        )

    assert delays == [5, 10, 20, 30, 30, 30]


async def test_the_loop_recovers_and_releases_the_lease_on_exit(
    sched_redis: Redis, sched_prefix: str
) -> None:
    flaky = _FlakyRedis(sched_redis)
    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        delays.append(delay)
        if len(delays) == 2:
            flaky.down = False
        if len(delays) == 4:
            assert await sched_redis.get(lease_key(sched_prefix)) == "a"
            raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await run_forever(
            cast(Redis, flaky),
            (),
            cycle_s=5,
            lease_ttl_ms=20_000,
            heartbeat_ttl_s=30,
            late_grace_s=600,
            prefix=sched_prefix,
            token="a",
            sleep=fake_sleep,
        )

    assert delays == [5, 10, 5, 5]
    # L3: the exit path released the lease.
    assert await sched_redis.exists(lease_key(sched_prefix)) == 0
