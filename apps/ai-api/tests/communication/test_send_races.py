"""Two real sessions on one reply (CM-M1-A2; SC-1202; specs/020 contracts/messaging-core.md O2, S3,
D-CM-21)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from app.application.communication import sending
from app.domain.communication.events import Accepted, Rejected, SendRequest, Unknown
from psycopg.errors import DeadlockDetected
from sqlalchemy.exc import OperationalError

from tests.communication.conftest import World
from tests.support.fake_channel import delivery, new_id, status


async def test_two_workers_make_one_call(world: World) -> None:
    """A2, SC-1202: 50 rounds, exactly 50 calls. Amended by CM-M2 (2026-12-30), 023 Send R2: five
    minutes between them, or the 46th would wait."""
    world.write()
    for number in range(50):
        reply = world.reply(str(number))
        await asyncio.gather(world.send_async(reply), world.send_async(reply))
        assert world.outbound(reply).send_state == "accepted"
        assert len(world.channel.calls) == number + 1
        world.age("outbound_messages", reply, claimed_at=300)
    assert world.count("policy_decisions") == 50
    assert world.one("SELECT max(attempts) FROM outbound_messages") == 1


def test_a_status_that_comes_before_the_answer(world: World) -> None:
    """S3: the provider's webhook is faster than its reply to us."""

    def deliver_first(request: SendRequest) -> Accepted:
        number = new_id("wamid")
        item = status(number, "delivered", reference=request.reference)
        world.process(world.record(delivery(world.external_id, item)))
        assert world.outbound(request.reference).send_state == "accepted"
        return Accepted(number)

    world.write()
    world.channel.outcomes = [deliver_first]
    reply = world.reply()
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.delivery_state) == ("accepted", "delivered")
    assert world.one("SELECT count(*) FROM messages WHERE direction = 'out'") == 1
    assert world.one("SELECT count(*) FROM conversation_events WHERE kind = 'message_sent'") == 1


@pytest.mark.parametrize("answer", [Unknown("timeout"), Rejected("busy", True, True)])
def test_a_status_beats_an_answer_that_says_less(world: World, answer: Unknown | Rejected) -> None:
    """S3: the provider reported the message, so no later answer may undo that or send it again."""

    def deliver_first(request: SendRequest) -> Unknown | Rejected:
        item = status(new_id("wamid"), "sent", reference=request.reference)
        world.process(world.record(delivery(world.external_id, item)))
        return answer

    world.write()
    world.channel.outcomes = [deliver_first]
    reply = world.reply()
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.delivery_state, row.error_code) == ("accepted", "sent", None)
    world.age("outbound_messages", reply, not_before=300, dispatched_at=300)
    assert world.dispatch()[1] == []
    assert len(world.channel.calls) == 1


@pytest.mark.parametrize(("refusals", "state"), [(1, "accepted"), (2, "accepted"), (3, "sending")])
def test_an_outcome_is_stored_again_after_a_deadlock(
    world: World, monkeypatch: pytest.MonkeyPatch, refusals: int, state: str
) -> None:
    """D-CM-21: the outcome is known, and nothing is sent again."""
    real, left = sending._settle, [refusals]

    def refuse(*args: Any) -> None:
        if left[0]:
            left[0] -= 1
            raise OperationalError("SELECT", {}, DeadlockDetected("deadlock detected"))
        real(*args)

    monkeypatch.setattr(sending, "_settle", refuse)
    monkeypatch.setattr(sending, "_STORE_AGAIN_S", (0.0, 0.0))
    world.write()
    reply = world.reply()
    world.send(reply)
    assert world.outbound(reply).send_state == state
    assert len(world.channel.calls) == 1
    if state == "sending":
        world.age("outbound_messages", reply, claimed_at=121)
        world.dispatch()
        assert world.outbound(reply).send_state == "unknown"
