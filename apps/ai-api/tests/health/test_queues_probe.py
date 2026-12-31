"""`/health`'s `queues` component, and the contract test that pins Dramatiq's Redis layout
(PF-M1a FR-612, D-PF-10; contracts/health.md §1).

Dramatiq exposes no queue-depth API for its Redis broker, so the probe reads the broker's own keys.
These tests put real messages through a real `RedisBroker` under a per-test namespace, then read
them with the probe. A Dramatiq upgrade that moves the waiting list, the delay queue, the message
bodies or the dead-letter set fails here first.
"""

from __future__ import annotations

import time
from collections.abc import Iterator

import dramatiq
import pytest
from app.application.health_service import ComponentReport, ComponentState
from app.application.probes import queues as queues_probe
from dramatiq.brokers.redis import RedisBroker
from redis.asyncio import Redis

from tests.health.conftest import redis_url

QUEUES = ("default", "moderation_attention", "moderation_classify")


@pytest.fixture
def broker(health_prefix: str) -> Iterator[RedisBroker]:
    """A broker of its own under the test's namespace. It is never made the global broker, so no
    other test's actors are affected. `health_redis`'s teardown deletes its keys."""
    test_broker = RedisBroker(url=redis_url(), namespace=health_prefix)  # type: ignore[no-untyped-call]
    for queue in QUEUES:
        test_broker.declare_queue(queue)
    try:
        yield test_broker
    finally:
        test_broker.close()


def _message(queue: str) -> dramatiq.Message[object]:
    return dramatiq.Message(
        queue_name=queue, actor_name="pfm1a_probe_test", args=(), kwargs={}, options={}
    )


def _dead_letter_one(broker: RedisBroker, queue: str) -> None:
    """Fetches one message as a worker would and rejects it, which moves it to the dead-letter
    set. No consumer thread: `consume` returns a plain iterator."""
    consumer = broker.consume(queue, prefetch=1, timeout=100)
    try:
        for _ in range(20):
            proxy = next(consumer)
            if proxy is not None:
                consumer.nack(proxy)
                return
        raise AssertionError(f"no message fetched from {queue!r}")
    finally:
        consumer.close()


async def _check(
    redis: Redis, namespace: str, *, oldest_degraded_s: int = 900, now: float | None = None
) -> ComponentReport:
    clock = time.time if now is None else (lambda: now)
    return await queues_probe.check(
        redis, namespace=namespace, oldest_degraded_s=oldest_degraded_s, now=clock
    )


async def test_empty_queues_are_ok_and_every_declared_queue_is_listed(
    health_redis: Redis, health_prefix: str, broker: RedisBroker
) -> None:
    report = await _check(health_redis, health_prefix)

    assert report.status == ComponentState.OK
    assert report.required is False
    # Amended by CM-M1 (2026-12-26), 020 Core H1: two more queues. Amended by CM-M2 (2026-12-30),
    # 023 Panel S2: and the files.
    assert set(report.queues) == {
        *QUEUES, "channel_inbound", "channel_outbound", "channel_media",
    }  # fmt: skip
    for counts in report.queues.values():
        assert counts == {
            "waiting": 0,
            "delayed": 0,
            "oldest_waiting_age_s": None,
            "dead_letters": 0,
        }


async def test_waiting_messages_are_counted_with_the_oldest_age(
    health_redis: Redis, health_prefix: str, broker: RedisBroker
) -> None:
    broker.enqueue(_message("moderation_classify"))
    broker.enqueue(_message("moderation_classify"))

    report = await _check(health_redis, health_prefix)

    counts = report.queues["moderation_classify"]
    assert counts["waiting"] == 2
    assert counts["oldest_waiting_age_s"] is not None
    assert counts["oldest_waiting_age_s"] >= 0
    assert report.queues["default"]["waiting"] == 0
    assert report.status == ComponentState.OK


async def test_a_delayed_message_is_counted_as_delayed_not_waiting(
    health_redis: Redis, health_prefix: str, broker: RedisBroker
) -> None:
    broker.enqueue(_message("default"), delay=60_000)

    report = await _check(health_redis, health_prefix)

    assert report.queues["default"]["delayed"] == 1
    assert report.queues["default"]["waiting"] == 0
    assert report.status == ComponentState.OK


async def test_a_dead_lettered_message_is_counted_and_degrades(
    health_redis: Redis, health_prefix: str, broker: RedisBroker
) -> None:
    broker.enqueue(_message("default"))
    _dead_letter_one(broker, "default")

    report = await _check(health_redis, health_prefix)

    assert report.queues["default"]["dead_letters"] == 1
    assert report.queues["default"]["waiting"] == 0
    assert report.status == ComponentState.DEGRADED
    assert report.required is False
    assert "default" in report.detail


async def test_an_oldest_message_past_the_threshold_degrades(
    health_redis: Redis, health_prefix: str, broker: RedisBroker
) -> None:
    broker.enqueue(_message("moderation_attention"))

    fresh = await _check(health_redis, health_prefix, oldest_degraded_s=900)
    old = await _check(health_redis, health_prefix, oldest_degraded_s=900, now=time.time() + 901)

    assert fresh.status == ComponentState.OK
    assert old.status == ComponentState.DEGRADED
    assert old.queues["moderation_attention"]["oldest_waiting_age_s"] > 900
    assert "moderation_attention" in old.detail


async def test_the_payload_carries_no_message_body(
    health_redis: Redis, health_prefix: str, broker: RedisBroker
) -> None:
    """H2: counts and ages only. The probe reads a body to get its timestamp, never to report it."""
    broker.enqueue(
        dramatiq.Message(
            queue_name="default",
            actor_name="pfm1a_probe_test",
            args=("a private argument",),
            kwargs={},
            options={},
        )
    )

    report = await _check(health_redis, health_prefix)

    assert "a private argument" not in str(report.model_dump(mode="json"))
    assert "pfm1a_probe_test" not in str(report.model_dump(mode="json"))


def test_the_component_is_optional() -> None:
    assert queues_probe.REQUIRED is False
