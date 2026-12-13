"""`/health`'s `scheduler` component (PF-M1a FR-611, FR-611a, SC-602, SC-602a; contracts/health.md
§1, H2; research D-PF-05, D-PF-09).

The heartbeat is written here directly, in the shape `run_cycle` writes it (data-model.md §1), so
these tests pin the probe's reading of it without running a scheduler. Every key is under a
per-test prefix.
"""

from __future__ import annotations

import json
from typing import Any

from app.application.health_service import ComponentState
from app.application.probes import scheduler as scheduler_probe
from app.application.scheduling.lease import heartbeat_key, last_dispatch_key, lease_key
from redis.asyncio import Redis

NOW = 1_800_000_000.0
STALE_S = 30
GRACE_S = 600
TOKEN = "3f2a9c0d4e5f60718293a4b5c6d7e8f9"


def health_prefix_of(prefix: str) -> str:
    """The scheduler's keys for this test: `{per-test prefix}:scheduler`, not `ai:scheduler`."""
    return f"{prefix}:scheduler"


def _clock(at: float = NOW) -> Any:
    return lambda: at


async def _beat(
    redis: Redis,
    prefix: str,
    *,
    ts: float = NOW,
    holder_since: float = NOW - 60,
    stale_s: float = STALE_S,
    late_grace_s: float = GRACE_S,
    jobs: dict[str, float] | None = None,
    lease: str | None = TOKEN,
) -> None:
    """Writes the heartbeat and, unless `lease` is None, the lease the heartbeat's writer holds."""
    payload = {
        "ts": ts,
        "holder": TOKEN,
        "holder_since": holder_since,
        "host": "scheduler-host",
        "pid": 7,
        "cycle_s": 5,
        "stale_s": stale_s,
        "late_grace_s": late_grace_s,
        "jobs": jobs or {},
    }
    await redis.set(heartbeat_key(health_prefix_of(prefix)), json.dumps(payload))
    if lease is not None:
        await redis.set(lease_key(health_prefix_of(prefix)), lease)


async def _check(redis: Redis, prefix: str, at: float = NOW) -> Any:
    return await scheduler_probe.check(redis, now=_clock(at), prefix=health_prefix_of(prefix))


async def test_no_heartbeat_is_down(health_redis: Redis, health_prefix: str) -> None:
    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.DOWN
    assert report.required is True
    assert "no heartbeat" in report.detail


async def test_a_fresh_heartbeat_with_no_lease_holder_is_down(
    health_redis: Redis, health_prefix: str
) -> None:
    """Review fix (2026-12-13): a scheduler stopped by SIGTERM releases its lease but leaves its
    heartbeat for up to `stale_s`. Without this rule `/health` stayed `ok` for those seconds (27 s
    in the smoke), so a deploy whose new scheduler never started could pass `deploy.sh`."""
    await _beat(health_redis, health_prefix, ts=NOW - 1, lease=None)

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.DOWN
    assert report.required is True
    assert "lease" in report.detail


async def test_a_fresh_heartbeat_whose_writer_lost_the_lease_is_down(
    health_redis: Redis, health_prefix: str
) -> None:
    await _beat(health_redis, health_prefix, ts=NOW - 1, lease="another-instance-token")

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.DOWN
    assert "lease" in report.detail


async def test_a_heartbeat_older_than_its_stale_s_is_down(
    health_redis: Redis, health_prefix: str
) -> None:
    await _beat(health_redis, health_prefix, ts=NOW - STALE_S - 1)

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.DOWN
    assert report.scheduler is not None
    assert report.scheduler["heartbeat_age_s"] == STALE_S + 1


async def test_a_fresh_heartbeat_with_zero_jobs_is_ok(
    health_redis: Redis, health_prefix: str
) -> None:
    await _beat(health_redis, health_prefix, ts=NOW - 3)

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.OK
    assert report.scheduler == {"heartbeat_age_s": 3, "holder": TOKEN[:8], "jobs": {}}
    assert "0 jobs" in report.detail


async def test_a_job_dispatched_just_inside_interval_plus_grace_is_ok(
    health_redis: Redis, health_prefix: str
) -> None:
    interval = 3600.0
    await _beat(health_redis, health_prefix, jobs={"retention_purge": interval})
    await health_redis.hset(
        last_dispatch_key(health_prefix_of(health_prefix)),
        "retention_purge",
        NOW - (interval + GRACE_S - 1),
    )

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.OK
    assert report.scheduler["jobs"] == {
        "retention_purge": {
            "interval_s": interval,
            "last_dispatch_age_s": int(interval + GRACE_S - 1),
        }
    }


async def test_a_job_dispatched_just_past_interval_plus_grace_is_degraded_and_named(
    health_redis: Redis, health_prefix: str
) -> None:
    interval = 3600.0
    await _beat(health_redis, health_prefix, jobs={"retention_purge": interval, "other_job": 60.0})
    await health_redis.hset(
        last_dispatch_key(health_prefix_of(health_prefix)),
        mapping={"retention_purge": NOW - (interval + GRACE_S + 1), "other_job": NOW - 10},
    )

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.DEGRADED
    assert report.required is True
    assert "retention_purge" in report.detail
    assert "other_job" not in report.detail


async def test_a_never_dispatched_job_is_ok_within_the_grace_since_holder_since(
    health_redis: Redis, health_prefix: str
) -> None:
    await _beat(health_redis, health_prefix, holder_since=NOW - GRACE_S, jobs={"new_job": 60.0})

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.OK
    assert report.scheduler["jobs"] == {
        "new_job": {"interval_s": 60.0, "last_dispatch_age_s": None}
    }


async def test_a_never_dispatched_job_is_degraded_just_past_the_grace(
    health_redis: Redis, health_prefix: str
) -> None:
    await _beat(health_redis, health_prefix, holder_since=NOW - GRACE_S - 1, jobs={"new_job": 60.0})

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.DEGRADED
    assert "new_job" in report.detail


async def test_the_thresholds_come_from_the_heartbeat_not_from_settings(
    health_redis: Redis, health_prefix: str, monkeypatch: Any
) -> None:
    # ai-api's own settings would say 30 s and 600 s; the scheduler's heartbeat says 5 s and 120 s.
    monkeypatch.setenv("SCHEDULER_HEARTBEAT_STALE_S", "30")
    monkeypatch.setenv("SCHEDULER_LATE_GRACE_S", "600")

    await _beat(health_redis, health_prefix, ts=NOW - 6, stale_s=5)
    stale = await _check(health_redis, health_prefix)
    assert stale.status == ComponentState.DOWN

    await _beat(
        health_redis,
        health_prefix,
        ts=NOW,
        holder_since=NOW - 121,
        late_grace_s=120,
        jobs={"new_job": 60.0},
    )
    late = await _check(health_redis, health_prefix)
    assert late.status == ComponentState.DEGRADED


async def test_an_unreadable_heartbeat_is_down(health_redis: Redis, health_prefix: str) -> None:
    await health_redis.set(heartbeat_key(health_prefix_of(health_prefix)), "not json")

    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.DOWN
    assert "unreadable" in report.detail


async def test_the_payload_carries_only_the_contract_fields(
    health_redis: Redis, health_prefix: str
) -> None:
    """H2: counts, ages and job names only. No host, pid or full fencing token."""
    await _beat(health_redis, health_prefix, jobs={"retention_purge": 86400.0})
    await health_redis.hset(
        last_dispatch_key(health_prefix_of(health_prefix)), "retention_purge", NOW - 4210
    )

    report = await _check(health_redis, health_prefix)

    assert set(report.scheduler) == {"heartbeat_age_s", "holder", "jobs"}
    assert set(report.scheduler["jobs"]["retention_purge"]) == {"interval_s", "last_dispatch_age_s"}
    assert report.scheduler["jobs"]["retention_purge"]["last_dispatch_age_s"] == 4210
    rendered = json.dumps(report.model_dump(mode="json"))
    assert "scheduler-host" not in rendered
    assert TOKEN not in rendered


def test_the_component_is_required() -> None:
    assert scheduler_probe.REQUIRED is True
