"""Handing replies out (FR-1217, FR-1218; specs/020 contracts/messaging-core.md D3, D4, D6)."""

from __future__ import annotations

import pytest
from app.application.communication import dispatch as module

from tests.communication.conftest import World


def test_a_waiting_reply_of_every_organisation(world: World, second: World) -> None:
    for each in (world, second):
        each.write()
    mine, theirs = world.reply(), second.reply()
    assert world.dispatch() == ([], [(1, mine), (second.tenant, theirs)])
    # Not again within a minute.
    assert world.dispatch() == ([], [])
    world.age("outbound_messages", mine, dispatched_at=61)
    assert world.dispatch() == ([], [(1, mine)])


def test_the_first_of_each_conversation_only(world: World) -> None:
    world.write()
    first = [world.reply() for _ in range(3)][0]
    world.person = {"wa_bsuid": "SA.other"}
    world.write()
    other = [world.reply() for _ in range(2)][0]
    assert world.dispatch()[1] == [(1, first), (1, other)]


def test_a_suspended_organisation_waits(world: World, second: World) -> None:
    second.write()
    theirs = second.reply()
    second.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    assert world.dispatch()[1] == []
    assert second.outbound(theirs).send_state == "queued"
    second.rows("UPDATE tenants SET status = 'active' WHERE id = :t", t=second.tenant)
    assert world.dispatch()[1] == [(second.tenant, theirs)]


def test_a_suspension_stops_what_is_already_waiting(second: World) -> None:
    """023 O6: whoever finishes a reply hands out the next one, so each of them asks again."""
    replies = []
    for person in ("SA.one", "SA.two", "SA.three"):
        second.person = {"wa_bsuid": person}
        second.write()
        replies.append(second.reply(conversation=second.conversation))
    second.dispatch()
    second.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    for reply in replies:
        assert second.send(reply) is None
    assert second.channel.calls == []
    assert {second.outbound(reply).send_state for reply in replies} == {"queued"}

    second.rows("UPDATE tenants SET status = 'active' WHERE id = :t", t=second.tenant)
    second.rows("UPDATE outbound_messages SET dispatched_at = NULL WHERE tenant_id = :t",
                t=second.tenant)  # fmt: skip
    assert second.send(replies[0]) == replies[1]


@pytest.mark.parametrize(("seconds", "state"), [(119, "sending"), (121, "unknown")])
def test_two_minutes_of_sending(world: World, seconds: int, state: str) -> None:
    world.write()
    first, following = world.reply(), world.reply()
    world.rows(
        "UPDATE outbound_messages SET send_state = 'sending', claimed_at = now(), attempts = 1"
        " WHERE id = :o",
        o=first,
    )
    world.age("outbound_messages", first, claimed_at=seconds)
    handed = world.dispatch()[1]
    assert world.outbound(first).send_state == state
    # Its outcome is known to be unknown, so the next one may go.
    assert handed == ([(1, following)] if state == "unknown" else [])


def test_one_organisations_trouble_is_its_own(
    world: World, second: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D6."""
    for each in (world, second):
        each.write()
    world.reply()
    theirs = second.reply()
    real = module._due_replies

    def due(conn: object, tenant: int) -> list[int]:
        if tenant == 1:
            raise RuntimeError("trouble")
        return real(conn, tenant)  # type: ignore[arg-type]

    monkeypatch.setattr(module, "_due_replies", due)
    assert world.dispatch()[1] == [(second.tenant, theirs)]
