"""One scheduler cycle and the process loop (contracts/scheduler.md L1–L4, C1–C5, G1–G2; research
D-PF-02…D-PF-05; spec SC-601, SC-602a, SC-603).

Real Redis under a per-test key prefix, so a development `ai-scheduler` on the same Redis is never
touched. Timings are sub-second (interval 300 ms, cycle 50 ms, lease TTL 200 ms), and each job's
`send` is a fake that records the call.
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
from app.application.scheduling import JobSpec
from app.application.scheduling.cycle import Role, SchedulerState, run_cycle, run_forever
from app.application.scheduling.lease import (
    claim_job,
    claim_lease,
    heartbeat_key,
    job_claim_key,
    last_dispatch_key,
    lease_key,
)
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError

from tests.scheduling.conftest import redis_url

INTERVAL_S = 0.3
CYCLE_S = 0.05
LEASE_TTL_MS = 200
HEARTBEAT_TTL_S = 1
LATE_GRACE_S = 600
# Scheduling jitter on a busy test machine; PX expiry itself is millisecond-exact.
TOLERANCE_S = 0.01
SLACK_S = 0.15


class _Sends:
    """Every `send()` across instances, labelled by the instance that made it."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, float]] = []

    def job_for(self, label: str) -> JobSpec:
        def send() -> None:
            self.calls.append((label, time.monotonic()))

        return JobSpec("tick", INTERVAL_S, send)

    def gaps(self) -> list[float]:
        times = [t for _, t in self.calls]
        return [b - a for a, b in zip(times, times[1:], strict=False)]


async def _cycle(
    redis: Redis, state: SchedulerState, jobs: tuple[JobSpec, ...], prefix: str, **overrides: Any
) -> SchedulerState:
    kwargs: dict[str, Any] = {
        "lease_ttl_ms": LEASE_TTL_MS,
        "heartbeat_ttl_s": HEARTBEAT_TTL_S,
        "late_grace_s": LATE_GRACE_S,
        "cycle_s": CYCLE_S,
        "now": time.time(),
        "prefix": prefix,
    }
    kwargs.update(overrides)
    return await run_cycle(redis, state, jobs, **kwargs)


async def _cycling(
    redis: Redis,
    token: str,
    jobs: tuple[JobSpec, ...],
    prefix: str,
    stop: asyncio.Event,
    **overrides: Any,
) -> None:
    """One instance's loop with no release on exit: stopping it is a crash, not a shutdown."""
    state = SchedulerState(token=token)
    while not stop.is_set():
        state = await _cycle(redis, state, jobs, prefix, **overrides)
        await asyncio.sleep(CYCLE_S)


async def _wait_for(predicate: Callable[[], Any], timeout_s: float) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if await predicate():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("condition not met in time")


# --- G1, SC-601: two instances, one send per interval --------------------------------------------


async def test_two_instances_send_exactly_once_per_interval(
    sched_redis: Redis, sched_prefix: str
) -> None:
    sends = _Sends()
    other: Redis = Redis.from_url(redis_url(), decode_responses=True)
    stop = asyncio.Event()
    # A 1 s lease rather than LEASE_TTL_MS (200 ms): with a 50 ms cycle, 200 ms tolerates a stall of
    # only ~150 ms, and under the full suite one such stall handed the lease to the standby
    # mid-run (2026-12-13). A takeover is legitimate, but this test is about one steady holder.
    steady = {"lease_ttl_ms": 1_000}
    try:
        tasks = [
            asyncio.create_task(
                _cycling(sched_redis, "a", (sends.job_for("a"),), sched_prefix, stop, **steady)
            ),
            asyncio.create_task(
                _cycling(other, "b", (sends.job_for("b"),), sched_prefix, stop, **steady)
            ),
        ]
        await asyncio.sleep(INTERVAL_S * 30)
        stop.set()
        await asyncio.gather(*tasks)
    finally:
        await other.aclose()

    # One instance held the lease throughout and made every send.
    assert len({label for label, _ in sends.calls}) == 1
    # 30 intervals with a gap of interval..interval+cycle: between 26 and 31 sends.
    assert 24 <= len(sends.calls) <= 31
    # G1: never twice in one interval. G2: never later than interval + cycle (plus jitter).
    assert min(sends.gaps()) >= INTERVAL_S - TOLERANCE_S
    assert max(sends.gaps()) <= INTERVAL_S + CYCLE_S + SLACK_S


# --- L4, SC-603: a standby takes over, and no interval is sent twice ------------------------------


async def test_a_standby_takes_over_within_ttl_plus_cycle(
    sched_redis: Redis, sched_prefix: str
) -> None:
    sends = _Sends()
    other: Redis = Redis.from_url(redis_url(), decode_responses=True)
    stop_a, stop_b = asyncio.Event(), asyncio.Event()
    try:
        task_a = asyncio.create_task(
            _cycling(sched_redis, "a", (sends.job_for("a"),), sched_prefix, stop_a)
        )
        await _wait_for(lambda: _equals(sched_redis.get(lease_key(sched_prefix)), "a"), timeout_s=2)
        task_b = asyncio.create_task(
            _cycling(other, "b", (sends.job_for("b"),), sched_prefix, stop_b)
        )
        await asyncio.sleep(INTERVAL_S * 3)

        stop_a.set()
        await task_a  # a stops cycling without releasing: a crash
        dead_at = time.monotonic()
        await _wait_for(lambda: _equals(sched_redis.get(lease_key(sched_prefix)), "b"), timeout_s=2)
        taken_over_in = time.monotonic() - dead_at

        await asyncio.sleep(INTERVAL_S * 4)
        stop_b.set()
        await task_b
    finally:
        await other.aclose()

    assert taken_over_in <= LEASE_TTL_MS / 1000 + CYCLE_S + SLACK_S
    labels = [label for label, _ in sends.calls]
    assert "a" in labels and "b" in labels
    # Every send by a precedes every send by b: no interleaving across the handover.
    assert labels == sorted(labels)
    assert min(sends.gaps()) >= INTERVAL_S - TOLERANCE_S


async def _equals(value: Any, expected: str) -> bool:
    return bool(await value == expected)


# --- D-PF-04: a failed send releases its claim, and the next cycle sends --------------------------


async def test_a_failed_send_releases_its_claim_and_the_next_cycle_sends(
    sched_redis: Redis, sched_prefix: str
) -> None:
    calls: list[float] = []

    def flaky() -> None:
        calls.append(time.time())
        if len(calls) == 1:
            raise RuntimeError("broker unavailable")

    jobs = (JobSpec("flaky", 60, flaky),)
    state = await _cycle(sched_redis, SchedulerState(token="a"), jobs, sched_prefix)

    assert len(calls) == 1
    assert await sched_redis.exists(job_claim_key("flaky", sched_prefix)) == 0
    assert await sched_redis.hget(last_dispatch_key(sched_prefix), "flaky") is None

    state = await _cycle(sched_redis, state, jobs, sched_prefix)

    assert len(calls) == 2
    assert await sched_redis.get(job_claim_key("flaky", sched_prefix)) == "a"
    assert await sched_redis.hget(last_dispatch_key(sched_prefix), "flaky") is not None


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
        lease_ttl_ms=5_000,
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
        lease_ttl_ms=5_000,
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
    await sched_redis.delete(job_claim_key("tick", sched_prefix))

    state = await _cycle(sched_redis, state, jobs, sched_prefix)

    assert state.role is Role.STANDBY
    assert state.holder_since is None
    assert sent == [1]


# --- SC-602a: a takeover keeps the dispatch history and sends what is due -------------------------


async def test_a_new_holder_keeps_last_dispatch_and_sends_a_due_job_at_once(
    sched_redis: Redis, sched_prefix: str
) -> None:
    await sched_redis.hset(
        last_dispatch_key(sched_prefix), mapping={"held": "1000.0", "due": "1000.0"}
    )
    # The previous holder's claim on `held` is still live; `due`'s has expired.
    await claim_job(sched_redis, "held", "old", 60_000, prefix=sched_prefix)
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
    assert {name: float(ts) for name, ts in stored.items()} == {"held": 1000.0, "due": 2000.0}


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
