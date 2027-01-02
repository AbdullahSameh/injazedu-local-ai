"""A reply that waits can be cancelled until somebody has begun to send it (FR-1630; specs/024
contracts/working-together.md C)."""

from __future__ import annotations

import asyncio
import time

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World, add_agent
from tests.communication.test_contact_races import _together

ROUNDS = 50


def _cancel(panel: World, reply: int, by: int | None = None) -> bool:
    ((done,),) = panel.call("cancel_outbound(:t, :o, :u)", o=reply, u=by or panel.agent)
    return bool(done)


def test_it_waits_for_a_rule_and_is_cancelled(world: World, panel: World) -> None:
    """Nothing says any more that it waits, and the history says who took it back, without a word of
    it."""
    world.write()
    reply = world.reply("a mistake")
    world.rows(
        "UPDATE outbound_messages SET waiting_rule = 'number_busy', waiting_since = now()"
        " WHERE id = :o",
        o=reply,
    )
    boss = add_agent(world.migrator, world.tenant, role="admin")
    assert _cancel(panel, reply, boss)
    row = world.outbound(reply)
    assert (row.send_state, row.waiting_rule, row.waiting_since) == ("cancelled", None, None)
    assert row.finished_at is not None
    (event,) = world.rows("SELECT * FROM conversation_events WHERE kind = 'reply_cancelled'")
    assert (event.conversation_id, event.actor_kind, event.actor_user_id, event.payload) == (
        world.conversation, "user", boss, {"outbound_id": reply},
    )  # fmt: skip
    # Pressed twice, it is cancelled once.
    assert not _cancel(panel, reply)
    assert len(world.rows("SELECT FROM conversation_events WHERE kind = 'reply_cancelled'")) == 1
    world.send(reply)
    assert world.channel.calls == []


@pytest.mark.parametrize(
    "state", ["sending", "accepted", "rejected", "blocked", "unknown", "cancelled"]
)
def test_too_late(world: World, panel: World, state: str) -> None:
    """Each of them has begun or ended. "Unknown" too: it may have arrived."""
    world.write()
    reply = world.reply()
    world.rows(
        "UPDATE outbound_messages SET send_state = :s, provider_message_id = 'x' WHERE id = :o",
        s=state, o=reply,
    )  # fmt: skip
    before = world.outbound(reply)
    assert not _cancel(panel, reply)
    assert world.outbound(reply) == before
    assert world.one("SELECT count(*) FROM conversation_events WHERE actor_kind = 'user'") == 0


def test_its_author_or_who_may_assign(world: World, panel: World) -> None:
    """C1. Who may cancel is asked here and not only in the panel: whatever calls this function, a
    colleague's reply is not taken back. Whose conversation it is by now does not matter."""
    world.write()
    colleague = add_agent(world.migrator, world.tenant)
    world.rows("UPDATE conversations SET assignee_user_id = :u", u=colleague)
    reply = world.reply()
    with pytest.raises(DBAPIError, match="not_allowed"):
        _cancel(panel, reply, colleague)
    assert world.outbound(reply).send_state == "queued"
    assert _cancel(panel, reply)

    # As in the panel, the permission of now counts. Without it even an author takes nothing back.
    reply = world.reply()
    role = "(SELECT id FROM tenant_roles WHERE tenant_id = :t AND template = 'agent')"
    held = f"tenant_role_capabilities WHERE role_id = {role} AND capability_key = 'inbox.reply'"
    world.rows(f"DELETE FROM {held}", t=world.tenant)
    try:
        with pytest.raises(DBAPIError, match="not_allowed"):
            _cancel(panel, reply)
    finally:
        world.rows(
            "INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)"
            f" VALUES (:t, {role}, 'inbox.reply')",
            t=world.tenant,
        )
    assert world.outbound(reply).send_state == "queued"


def test_only_what_a_person_wrote_here(world: World, second: World, panel: World) -> None:
    """C4: the question that the system asks is the worker's. And nobody reaches another
    organisation's."""
    world.write()
    second.write()
    ours, theirs = world.reply(origin="system"), second.reply()
    for reply in (ours, theirs, 0):
        assert not _cancel(panel, reply)
    assert {world.outbound(reply).send_state for reply in (ours, theirs)} == {"queued"}
    stranger = add_agent(world.migrator, world.tenant, member=False)
    with pytest.raises(DBAPIError, match="not_a_member"):
        _cancel(panel, world.reply(), stranger)


def test_the_next_one_is_due_at_once(world: World, panel: World) -> None:
    """C3."""
    world.write()
    first, following = world.reply("a mistake"), world.reply("the right one")
    world.rows(
        "UPDATE outbound_messages SET not_before = now() + interval '1 hour' WHERE id = :o",
        o=first,
    )
    assert world.dispatch()[1] == []
    assert _cancel(panel, first)
    assert world.dispatch()[1] == [(world.tenant, following)]


def test_cancelling_against_sending(world: World, panel: World) -> None:
    """C2, 50 times: it left or it was cancelled, and the panel knows which. The panel holds the
    conversation, as every act of the inbox does, and that must not stop the two for ever."""
    world.write()
    outcomes = set()

    def cancel(reply: int, pause: float) -> bool:
        time.sleep(pause)
        with panel.app.begin() as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', '1', true)"))
            conn.execute(
                text("SELECT id FROM conversations WHERE id = :c FOR UPDATE"),
                {"c": panel.conversation},
            )
            return bool(
                conn.scalar(
                    text("SELECT cancel_outbound(1, :o, :u)"), {"o": reply, "u": panel.agent}
                )
            )

    for number in range(ROUNDS):
        reply = world.reply(str(number))
        calls = len(world.channel.calls)
        # Opening the sender's connection takes a while, so some rounds begin with a pause.
        cancelled, sent = _together(
            lambda r=reply, n=number: cancel(r, n % 10 / 200),
            lambda r=reply: asyncio.run(world.send_async(r)),
        )
        assert isinstance(cancelled, bool), cancelled
        assert isinstance(sent, list), sent
        state = world.outbound(reply).send_state
        assert state == ("cancelled" if cancelled else "accepted")
        assert len(world.channel.calls) - calls == (0 if cancelled else 1)
        outcomes.add(state)
        world.rows(
            "UPDATE outbound_messages SET claimed_at = claimed_at - interval '5 minutes'"
            " WHERE id = :o",
            o=reply,
        )  # So that no rule of WhatsApp holds the next one back.
    assert world.one(
        "SELECT count(*) FROM conversation_events WHERE kind = 'reply_cancelled'"
    ) == world.one("SELECT count(*) FROM outbound_messages WHERE send_state = 'cancelled'")
    assert outcomes == {"cancelled", "accepted"}
