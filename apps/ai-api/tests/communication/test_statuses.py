"""What the provider reports (CM-M1-A4; FR-1219, FR-1220, SC-1204; specs/020
contracts/messaging-core.md S)."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta

import pytest
from app.domain.communication.events import Accepted, Rejected

from tests.communication.conftest import World, add_account
from tests.support.fake_channel import status

STATES = ("sent", "failed", "delivered", "read")
NOW = datetime.now(UTC)


@pytest.fixture
def sent(world: World) -> tuple[World, int]:
    world.write()
    world.channel.outcomes = [Accepted("wamid.1")]
    reply = world.reply()
    world.send(reply)
    return world, reply


@pytest.mark.parametrize("order", list(itertools.permutations(STATES)), ids="-".join)
def test_every_order_ends_in_the_same_state(
    sent: tuple[World, int], order: tuple[str, ...]
) -> None:
    world, reply = sent
    furthest = 0
    for state in (*order, *order):
        event = world.receive(status("wamid.1", state, when=NOW), status("wamid.x", "sent"))
        assert world.event(event).parse_complete
        furthest = max(furthest, STATES.index(state))
        assert world.outbound(reply).delivery_state == STATES[furthest]
    assert world.outbound(reply).delivery_state == "read"
    assert world.outbound(reply).send_state == "accepted"
    stored = world.rows("""
        SELECT status, outbound_message_id FROM message_status_events
        WHERE provider_message_id = 'wamid.1'
    """)
    assert sorted(row.status for row in stored) == sorted(STATES)
    assert {row.outbound_message_id for row in stored} == {reply}


def test_a_failure_keeps_its_code_until_it_was_delivered_after_all(
    sent: tuple[World, int],
) -> None:
    world, reply = sent
    world.receive(status("wamid.1", "failed", error="131026"))
    assert world.outbound(reply).error_code == "131026"
    world.receive(status("wamid.1", "delivered"))
    assert (world.outbound(reply).delivery_state, world.outbound(reply).error_code) == (
        "delivered", None,
    )  # fmt: skip


def test_an_error_text_is_never_stored(sent: tuple[World, int]) -> None:
    world, reply = sent
    world.receive(status("wamid.1", "failed", error="Message to +966500000000 undeliverable"))
    assert world.outbound(reply).error_code == "other"
    assert world.one("SELECT error_code FROM message_status_events") == "other"


def test_the_same_status_at_another_time_is_another_row(sent: tuple[World, int]) -> None:
    world, _ = sent
    for minutes in (0, 0, 5):
        world.receive(status("wamid.1", "sent", when=NOW + timedelta(minutes=minutes)))
    assert world.count("message_status_events") == 2


def test_a_status_for_an_unknown_message_is_kept(world: World) -> None:
    event = world.receive(status("wamid.nobody", "delivered"))
    assert world.one("SELECT outbound_message_id FROM message_status_events") is None
    assert world.event(event).state == "processed"


def test_a_status_before_we_know_the_number(world: World) -> None:
    """S1, S4: without our reference it waits, and is applied when the reply is accepted."""
    world.write()
    reply = world.reply()
    world.receive(status("wamid.early", "delivered"), status("wamid.early", "sent"))
    world.channel.outcomes = [Accepted("wamid.early")]
    world.send(reply)
    assert world.outbound(reply).delivery_state == "delivered"


def test_a_reference_counts_only_in_its_own_account(world: World, second: World) -> None:
    """S5."""
    second.write()
    theirs = second.reply()
    second.rows("UPDATE outbound_messages SET send_state = 'unknown' WHERE id = :o", o=theirs)
    world.receive(status("wamid.a", "read", reference=theirs))

    world.write()
    mine = world.reply()
    world.rows("UPDATE outbound_messages SET send_state = 'unknown' WHERE id = :o", o=mine)
    first = world.external_id
    world.account, world.external_id = add_account(world.migrator, world.tenant)
    world.receive(status("wamid.b", "read", reference=mine))

    for world_, reply in ((second, theirs), (world, mine)):
        assert world_.outbound(reply).send_state == "unknown"
    world.external_id = first
    world.receive(status("wamid.c", "read", reference=mine))
    assert world.outbound(mine).send_state == "accepted"


@pytest.mark.parametrize("state", ["queued", "blocked", "rejected", "cancelled"])
def test_a_reference_to_a_reply_that_was_never_sent(world: World, state: str) -> None:
    world.write()
    reply = world.reply()
    world.rows("UPDATE outbound_messages SET send_state = :s WHERE id = :o", s=state, o=reply)
    world.receive(status("wamid.d", "read", reference=reply))
    assert world.outbound(reply).send_state == state
    assert world.one("SELECT count(*) FROM messages WHERE direction = 'out'") == 0


BUSY = Rejected("131016", True, True)


def _tried_and_waiting(world: World) -> int:
    world.write()
    world.channel.outcomes = [BUSY]
    reply = world.reply()
    world.send(reply)
    assert world.outbound(reply).send_state == "queued"
    return reply


@pytest.mark.parametrize("state", ["sent", "delivered", "read"])
def test_a_proof_stops_the_next_try(world: World, state: str) -> None:
    """023 S5: Meta said "later", and sent it all the same. It must not leave a second time."""
    reply = _tried_and_waiting(world)
    world.receive(status("wamid.after_all", state, reference=reply))
    row = world.outbound(reply)
    assert (row.send_state, row.delivery_state, row.provider_message_id) == (
        "accepted", state, "wamid.after_all",
    )  # fmt: skip
    world.rows("UPDATE outbound_messages SET not_before = now() WHERE id = :o", o=reply)
    assert world.dispatch()[1] == []
    world.send(reply)
    assert len(world.channel.calls) == 1


def test_a_failure_is_no_proof_that_it_left(world: World) -> None:
    reply = _tried_and_waiting(world)
    world.receive(status("wamid.no", "failed", reference=reply, error="131026"))
    assert world.outbound(reply).send_state == "queued"
    world.rows("UPDATE outbound_messages SET not_before = now() WHERE id = :o", o=reply)
    world.channel.outcomes = [Accepted("wamid.yes")]
    world.send(reply)
    assert world.outbound(reply).provider_message_id == "wamid.yes"


@pytest.mark.parametrize("state", ["rejected", "blocked"])
def test_a_proof_after_the_last_try(world: World, state: str) -> None:
    """Otherwise the panel would say "refused" of a message that the customer has."""
    reply = _tried_and_waiting(world)
    world.rows(
        "UPDATE outbound_messages SET send_state = :s, finished_at = now(), waiting_rule = NULL"
        " WHERE id = :o", s=state, o=reply,
    )  # fmt: skip
    world.receive(status("wamid.late", "delivered", reference=reply))
    row = world.outbound(reply)
    assert (row.send_state, row.delivery_state, row.error_code) == ("accepted", "delivered", None)


def test_a_proof_ends_the_waiting(world: World) -> None:
    world.write()
    world.channel.outcomes = [Rejected("130429", True, True, 30, "THROUGHPUT")]
    reply = world.reply()
    world.send(reply)
    assert world.outbound(reply).waiting_rule == "THROUGHPUT"
    world.receive(status("wamid.w", "sent", reference=reply))
    row = world.outbound(reply)
    assert (row.send_state, row.waiting_rule, row.waiting_since) == ("accepted", None, None)
