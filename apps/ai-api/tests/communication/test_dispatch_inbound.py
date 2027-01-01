"""Handing deliveries out (FR-1202, FR-1204, FR-1206; specs/020 contracts/messaging-core.md D1, D2,
D5, D6), and splitting them by organisation (FR-1431, FR-1433, SC-1402; specs/022
contracts/deliveries.md D, T, U).

Amended by PF-M4b (2026-12-28): the routing part is new. A delivery for several organisations is no
longer refused (`several_organisations`), and parts are handed out instead of deliveries.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import dramatiq
import pytest
import redis
from app.application.communication import dispatch as dispatch_module
from app.application.communication.dispatch import HandOuts, dispatch
from app.domain.communication.events import Place
from app.workers.tasks import channels
from dramatiq.brokers.redis import RedisBroker

from tests.communication.conftest import World
from tests.scheduling.conftest import redis_url
from tests.support.fake_channel import FakeChannel, business_of, deliveries, delivery, message


def _event(world: World, *accounts: str) -> int:
    return world.record(deliveries(*(delivery(a, message(world.person)) for a in accounts)))


def _state(world: World, event: int) -> tuple[str, str | None, int | None, list[str]]:
    row = world.event(event)
    return row.state, row.process_error, row.parts_expected, row.unowned_reasons


def _finish(*worlds: World) -> None:
    """The workers' share: every open part, in whatever organisation."""
    for world in worlds:
        for part in world.rows(
            "SELECT id FROM inbound_event_parts WHERE state = 'pending' AND tenant_id = :t",
            t=world.tenant,
        ):
            world.process_part(part.id)


def test_a_delivery_goes_to_its_organisation(world: World, second: World) -> None:
    mine, theirs = _event(world, world.external_id), _event(world, second.external_id)
    parts, replies = world.dispatch()
    assert parts == [(1, world.part(mine).id), (second.tenant, second.part(theirs).id)]
    assert replies == []
    # Handing it out is not a try, and changes nothing else.
    assert _state(world, mine) == ("pending", None, 1, [])
    part = world.part(mine)
    assert (part.state, part.attempts) == ("pending", 0)
    assert part.dispatched_at is not None


def test_two_organisations_in_one_delivery(world: World, second: World) -> None:
    """SC-1402: 200 deliveries, half of them for both. Each gets exactly its own."""
    both = [
        world.record(
            deliveries(
                delivery(world.external_id, message(world.person, f"one {n}")),
                delivery(second.external_id, message(world.person, f"two {n}")),
            )
        )
        for n in range(100)
    ]
    for n in range(50):
        world.record(delivery(world.external_id, message(world.person, f"one {100 + n}")))
        world.record(delivery(second.external_id, message(world.person, f"two {100 + n}")))
    for _ in range(3):
        world.dispatch()
    _finish(world, second)

    assert world.one("SELECT count(*) FROM inbound_events WHERE state = 'processed'") == 200
    assert world.one("SELECT bool_and(parse_complete) FROM inbound_events")
    for each, words in ((world, "one"), (second, "two")):
        texts = world.rows("SELECT text FROM messages WHERE tenant_id = :t", t=each.tenant)
        assert sorted(row.text for row in texts) == sorted(f"{words} {n}" for n in range(150))
    assert _state(world, both[0]) == ("processed", None, 2, [])


def test_what_cannot_be_read_or_has_no_owner_is_kept(world: World, second: World) -> None:
    """D2, T, U1. A place with an owner is not held up by one without."""
    unknown = _event(world, "77777")
    foreign = world.record({"something": "else"})
    empty = world.record({"entries": []})
    partly = _event(world, world.external_id, "77777", second.external_id)
    other_number = world.record(
        delivery("88888", message(world.person), business=business_of(world.external_id))
    )
    unsigned = world.record(delivery(world.external_id, message(world.person)), meta_app=0)

    parts = world.dispatch()[0]
    assert parts == [(1, world.part(partly).id), (second.tenant, second.part(partly).id)]
    assert _state(world, unknown) == ("unroutable", "unknown_account", 0, ["unknown_account"])
    assert _state(world, foreign) == ("failed", "bad_body", None, [])
    assert _state(world, empty) == ("unroutable", "unknown_account", 0, [])
    assert _state(world, partly) == ("pending", None, 2, ["unknown_account"])
    assert _state(world, other_number) == ("unroutable", "unknown_number", 0, ["unknown_number"])
    assert _state(world, unsigned) == ("unroutable", "not_connected", 0, ["not_connected"])
    assert world.one("SELECT count(*) FROM inbound_events WHERE body IS NULL") == 0

    world.process(partly)
    assert _state(world, partly)[0] == "pending"  # The other organisation's part is open.
    second.process(partly)
    assert _state(world, partly) == ("unroutable", "unknown_account", 2, ["unknown_account"])
    assert world.count("messages") == 2


@pytest.mark.parametrize(
    ("mine", "theirs", "reasons", "state", "error"),
    [
        ("processed", "processed", [], "processed", None),
        ("processed", "pending", [], "pending", None),
        ("failed", "pending", [], "pending", None),
        ("failed", "processed", [], "failed", "error"),
        ("failed", "processed", ["unknown_number"], "failed", "error"),
        ("processed", "processed", ["not_connected"], "unroutable", "not_connected"),
        (
            "processed", "processed", ["not_connected", "unknown_number"], "unroutable",
            "unknown_number",
        ),
        (
            "processed", "processed", ["not_connected", "unknown_account", "unknown_number"],
            "unroutable", "unknown_account",
        ),
        ("released", "processed", [], "pending", None),
    ],
)  # fmt: skip
def test_the_state_follows_from_the_parts(
    world: World,
    second: World,
    mine: str,
    theirs: str,
    reasons: list[str],
    state: str,
    error: str | None,
) -> None:
    """T, row by row. It is worked out, so asking twice changes nothing."""
    event = _event(world, world.external_id, second.external_id)
    world.split()
    world.rows("UPDATE inbound_events SET unowned_reasons = :r", r=reasons)
    for each, wanted in ((world, mine), (second, theirs)):
        world.rows(
            """
            UPDATE inbound_event_parts SET state = :s,
                processed_at = CASE WHEN :s = 'processed' THEN now() END,
                parse_complete = CASE WHEN :s = 'processed' THEN :complete END,
                process_error = CASE WHEN :s = 'failed' THEN 'error' END
            WHERE id = :id
            """,
            s=wanted, complete=each is world, id=each.part(event).id,
        )  # fmt: skip
    for _ in range(2):
        world.rows("SELECT settle_inbound_event(:e)", e=event)
        row = world.event(event)
        assert (row.state, row.process_error) == (state, error)
        assert (row.processed_at is not None) == (state == "processed")
        assert row.parse_complete == (False if state == "processed" else None)


def test_not_twice_within_a_minute_and_again_afterwards(world: World) -> None:
    event = _event(world, world.external_id)
    part = world.dispatch()[0][0][1]
    assert world.dispatch()[0] == []
    world.age("inbound_event_parts", part, dispatched_at=59)
    assert world.dispatch()[0] == []
    world.age("inbound_event_parts", part, dispatched_at=2)
    assert world.dispatch()[0] == [(1, part)]
    # Looked at again as well, a part is added once.
    world.age("inbound_events", event, dispatched_at=61)
    world.dispatch()
    assert len(world.parts(event)) == 1


def test_waiting_uses_up_no_try(world: World) -> None:
    """FR-1206: the worker was away for an hour."""
    event = _event(world, world.external_id)
    world.split()
    for _ in range(60):
        world.dispatch()
        world.age("inbound_event_parts", world.part(event).id, dispatched_at=61)
    assert (world.event(event).state, world.part(event).attempts) == ("pending", 0)
    world.process(event)
    assert world.event(event).state == "processed"


def test_a_finished_delivery_is_not_handed_out(world: World) -> None:
    event = world.receive(message(world.person))
    world.rows("UPDATE inbound_events SET dispatched_at = NULL WHERE id = :id", id=event)
    world.rows("UPDATE inbound_event_parts SET dispatched_at = NULL")
    assert world.dispatch() == ([], [])


def test_a_provider_without_a_channel_waits(world: World) -> None:
    """EC-15: production, until CM-M2."""
    event = _event(world, world.external_id)
    with world.app.connect() as conn:
        never = lambda *_: pytest.fail("handed out")  # noqa: E731
        dispatch(conn, {}, HandOuts(never, never, never, never, never))
    world.channel = FakeChannel("messenger")
    assert world.dispatch()[0] == []
    row = world.event(event)
    assert (row.state, row.dispatched_at) == ("pending", None)


def test_a_suspended_organisation_receives_and_does_not_send(world: World, second: World) -> None:
    """D6, D7, FR-1433."""
    second.write()
    second.reply()
    world.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    event = _event(world, second.external_id)
    parts, replies = world.dispatch()
    assert (parts, replies) == ([(second.tenant, second.part(event).id)], [])
    second.process(event)
    assert world.event(event).state == "processed"


def test_two_dispatchers_share_the_work(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """Amended by CM-M2 (2026-12-30), 023 Receive X6: with room for all of them at a time."""
    monkeypatch.setattr(dispatch_module, "PARTS_AT_ONCE", 100)
    ids = {_event(world, world.external_id) for _ in range(30)}
    with ThreadPoolExecutor(4) as pool:
        passes = list(pool.map(lambda _: world.dispatch()[0], range(4)))
    handed = [part for parts in passes for _, part in parts]
    assert len(handed) == len(set(handed)) == len(ids) == world.count("inbound_event_parts")


@pytest.mark.parametrize("step", ["_split", "_parts"])
def test_a_stop_after_a_step_loses_nothing(
    world: World, second: World, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """D8: the process ends when the step has committed."""

    class Killed(BaseException):
        pass

    real = getattr(dispatch_module, step)

    def then_die(*args: Any) -> Any:
        real(*args)
        raise Killed

    event = _event(world, world.external_id, second.external_id)
    with monkeypatch.context() as patch:
        patch.setattr(dispatch_module, step, then_die)
        with pytest.raises(Killed):
            world.dispatch()
    assert _state(world, event) == ("pending", None, 2, [])
    world.age("inbound_events", event, dispatched_at=61)
    world.rows("UPDATE inbound_event_parts SET dispatched_at = now() - interval '61 seconds'")
    handed = world.dispatch()[0]
    assert handed == [(1, world.part(event).id), (second.tenant, second.part(event).id)]
    _finish(world, second)
    assert _state(world, event) == ("processed", None, 2, [])


def test_one_organisations_trouble_holds_up_nobody_else(
    world: World, second: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D8, 020 D6."""
    real = dispatch_module._parts

    def parts(conn: Any, tenant_id: int, found: Any) -> Any:
        if tenant_id == world.tenant:
            raise RuntimeError("its rows are locked")
        return real(conn, tenant_id, found)

    event = _event(world, world.external_id, second.external_id)
    with monkeypatch.context() as patch:
        patch.setattr(dispatch_module, "_parts", parts)
        assert world.dispatch()[0] == [(second.tenant, second.part(event).id)]
    second.process(event)
    assert _state(world, event) == ("pending", None, 2, [])
    world.age("inbound_events", event, dispatched_at=61)
    assert world.dispatch()[0] == [(1, world.part(event).id)]


def test_a_broken_adapter_stops_only_its_own_delivery(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad, good = _event(world, world.external_id), _event(world, world.external_id)
    real, seen = world.channel.places, []

    def places(body: Any) -> frozenset[Place]:
        seen.append(body)
        if len(seen) == 1:
            raise RuntimeError("a bug")
        return real(body)

    monkeypatch.setattr(world.channel, "places", places)
    assert world.dispatch()[0] == [(1, world.part(good).id)]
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
