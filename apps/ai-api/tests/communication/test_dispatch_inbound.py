"""Handing deliveries out (FR-1202, FR-1204, FR-1206; specs/020 contracts/messaging-core.md D1, D2,
D5, D6)."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import dramatiq
import pytest
import redis
from app.application.communication.dispatch import dispatch
from app.workers.tasks import channels
from dramatiq.brokers.redis import RedisBroker

from tests.communication.conftest import World
from tests.scheduling.conftest import redis_url
from tests.support.fake_channel import FakeChannel, deliveries, delivery, message


def _event(world: World, *accounts: str) -> int:
    return world.record(deliveries(*(delivery(a, message(world.person)) for a in accounts)))


def test_a_delivery_goes_to_its_organisation(world: World, second: World) -> None:
    mine, theirs = _event(world, world.external_id), _event(world, second.external_id)
    events, replies = world.dispatch()
    assert events == [(1, mine), (second.tenant, theirs)]
    assert replies == []
    assert world.event(mine).dispatched_at is not None
    # Handing it out is not a try, and changes nothing else.
    assert (world.event(mine).state, world.event(mine).attempts) == ("pending", 0)


def test_a_delivery_without_a_destination_is_kept_and_marked(world: World, second: World) -> None:
    unknown = _event(world, "nobody")
    both = _event(world, world.external_id, second.external_id)
    foreign = world.record({"something": "else"})
    partly = _event(world, world.external_id, "nobody")

    assert world.dispatch()[0] == [(1, partly)]
    found = {i: world.event(i) for i in (unknown, both, foreign)}
    assert [(row.state, row.process_error) for row in found.values()] == [
        ("unroutable", "unknown_account"),
        ("unroutable", "several_organisations"),
        ("failed", "bad_body"),
    ]
    for row in found.values():
        assert row.body is not None and row.processed_at is None


def test_not_twice_within_a_minute_and_again_afterwards(world: World) -> None:
    event = _event(world, world.external_id)
    assert world.dispatch()[0] == [(1, event)]
    assert world.dispatch()[0] == []
    world.age("inbound_events", event, dispatched_at=59)
    assert world.dispatch()[0] == []
    world.age("inbound_events", event, dispatched_at=2)
    assert world.dispatch()[0] == [(1, event)]


def test_waiting_uses_up_no_try(world: World) -> None:
    """FR-1206: the worker was away for an hour."""
    event = _event(world, world.external_id)
    for _ in range(60):
        world.dispatch()
        world.age("inbound_events", event, dispatched_at=61)
    assert (world.event(event).state, world.event(event).attempts) == ("pending", 0)
    world.process(event)
    assert world.event(event).state == "processed"


def test_a_finished_delivery_is_not_handed_out(world: World) -> None:
    event = world.receive(message(world.person))
    world.rows("UPDATE inbound_events SET dispatched_at = NULL WHERE id = :id", id=event)
    assert world.dispatch() == ([], [])


def test_a_provider_without_a_channel_waits(world: World) -> None:
    """EC-15: production, until CM-M2."""
    event = _event(world, world.external_id)
    with world.app.connect() as conn:
        dispatch(conn, {}, lambda *_: pytest.fail("handed out"), lambda *_: None)
    world.channel = FakeChannel("messenger")
    assert world.dispatch()[0] == []
    row = world.event(event)
    assert (row.state, row.dispatched_at) == ("pending", None)


def test_two_dispatchers_share_the_work(world: World) -> None:
    ids = {_event(world, world.external_id) for _ in range(30)}
    with ThreadPoolExecutor(4) as pool:
        passes = list(pool.map(lambda _: world.dispatch()[0], range(4)))
    handed = [event for events in passes for _, event in events]
    assert sorted(handed) == sorted(ids)


def test_a_broken_adapter_stops_only_its_own_delivery(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad, good = _event(world, world.external_id), _event(world, world.external_id)
    real, seen = world.channel.accounts, []

    def accounts(body: Any) -> frozenset[str]:
        seen.append(body)
        if len(seen) == 1:
            raise RuntimeError("a bug")
        return real(body)

    monkeypatch.setattr(world.channel, "accounts", accounts)
    assert world.dispatch()[0] == [(1, good)]
    assert (world.event(bad).state, world.event(bad).process_error) == ("failed", "error")


# --- D1: the mark in Redis ---


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch) -> Iterator[RedisBroker]:
    """A broker of its own namespace, so development's worker never sees these tasks."""
    before = dramatiq.get_broker()
    own = RedisBroker(url=redis_url(), namespace="cm-m1-test")
    dramatiq.set_broker(own)
    monkeypatch.setattr(channels, "WAITING_MARK", "cm-m1-test:waiting")
    monkeypatch.setattr(channels.dispatch_channel_work, "broker", own)
    own.declare_queue("channel_inbound")
    yield own
    for key in own.client.scan_iter("cm-m1-test*"):
        own.client.delete(key)
    own.close()
    dramatiq.set_broker(before)


def _waiting(broker: RedisBroker) -> int:
    return int(broker.client.llen("cm-m1-test:channel_inbound"))


def test_one_dispatch_a_minute_waits_for_a_stopped_worker(broker: RedisBroker) -> None:
    for _ in range(12):
        channels.request_dispatch()
    assert _waiting(broker) == 1
    assert 55 <= broker.client.ttl(channels.WAITING_MARK) <= 60
    broker.client.delete(channels.WAITING_MARK)  # The minute is over.
    channels.request_dispatch()
    assert _waiting(broker) == 2


def test_the_task_takes_the_mark_away(broker: RedisBroker, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[object] = []
    monkeypatch.setattr(channels, "load_settings", lambda: None)
    monkeypatch.setattr(
        channels, "run_with_worker_connection",
        lambda body, settings: seen.append(broker.client.exists(channels.WAITING_MARK)),
    )  # fmt: skip
    channels.request_dispatch()
    channels.dispatch_channel_work()
    assert seen == [0]


def test_a_failed_request_leaves_no_mark(
    broker: RedisBroker, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object) -> None:
        raise redis.ConnectionError("away")

    monkeypatch.setattr(channels.dispatch_channel_work, "send", fail)
    with pytest.raises(redis.ConnectionError):
        channels.request_dispatch()
    assert not broker.client.exists(channels.WAITING_MARK)
