"""The Messaging line of System health (FR-1235; specs/020 contracts/messaging-core.md H2, H3)."""

from __future__ import annotations

from dataclasses import asdict

import pytest
from app.application.communication.health import MessagingCounts, check, count
from sqlalchemy.ext.asyncio import create_async_engine

from tests.communication.conftest import World, role_url
from tests.support.fake_channel import delivery, message


def _count(world: World) -> MessagingCounts:
    with world.app.connect() as conn:
        return count(conn)


def test_an_empty_system_is_quiet(world: World) -> None:
    assert _count(world) == MessagingCounts()
    assert not _count(world).needs_attention


@pytest.mark.parametrize(("seconds", "attention"), [(60, False), (118, False), (125, True)])
def test_a_waiting_delivery(world: World, seconds: int, attention: bool) -> None:
    event = world.record(delivery(world.external_id, message(world.person)))
    world.age("inbound_events", event, received_at=seconds)
    found = _count(world)
    assert found.events_waiting == 1
    assert seconds <= found.events_oldest_s <= seconds + 2
    assert found.needs_attention is attention


@pytest.mark.parametrize(
    ("state", "error", "field"),
    [("failed", "error", "events_failed"), ("unroutable", "unknown_account", "events_unroutable")],
)
def test_a_delivery_that_needs_somebody(world: World, state: str, error: str, field: str) -> None:
    world.record(delivery("nobody"))
    world.rows("UPDATE inbound_events SET state = :s, process_error = :e", s=state, e=error)
    found = _count(world)
    assert found == MessagingCounts(**{field: 1})
    assert found.needs_attention


def test_a_processed_delivery_is_not_counted(world: World) -> None:
    world.write()
    assert _count(world) == MessagingCounts()


def test_replies_of_every_organisation(world: World, second: World) -> None:
    """H3: each in its own context."""
    for each in (world, second):
        each.write()
        reply = each.reply()
        each.age("outbound_messages", reply, not_before=130)
    found = _count(world)
    assert found.sends_waiting == 2
    assert 130 <= found.sends_oldest_s <= 133
    assert found.needs_attention


def test_a_reply_for_later_is_not_waiting(world: World) -> None:
    world.write()
    world.age("outbound_messages", world.reply(), not_before=-60)
    assert _count(world) == MessagingCounts()


@pytest.mark.parametrize(("hours", "seen"), [(1, True), (23.9, True), (24.1, False)])
def test_a_reply_that_was_not_confirmed(world: World, hours: float, seen: bool) -> None:
    world.write()
    reply = world.reply()
    world.rows(
        "UPDATE outbound_messages SET send_state = 'unknown', finished_at = now() WHERE id = :o",
        o=reply,
    )
    world.age("outbound_messages", reply, finished_at=hours * 3600)
    found = _count(world)
    assert (found.sends_unconfirmed, found.needs_attention) == (int(seen), seen)


async def test_the_probe_reads_the_same(world: World) -> None:
    world.record(delivery(world.external_id, message(world.person, "a secret")))
    engine = create_async_engine(role_url("ai_app"))
    try:
        found = await check(engine)
    finally:
        await engine.dispose()
    assert found.events_waiting == 1
    # Counts and ages only.
    assert all(type(value) is int for value in asdict(found).values())
