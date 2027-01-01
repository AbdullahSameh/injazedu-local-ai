""""Anything new?" (FR-1607, FR-1608, SC-1604; specs/024 contracts/news-and-load.md Q3,
contracts/working-together.md R): what changes the two marks, and what one person was shown."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World, add_account, add_agent
from tests.support import channel_rows
from tests.support.fake_channel import delivery, message, new_id, offers, reaction, status


def _pulse(panel: World, by: int | None = None, conversation: int | None = None) -> Any:
    (row,) = panel.call(
        "inbox_pulse(:t, :u, CAST(:c AS bigint))", u=by or panel.agent, c=conversation
    )
    return row


def _new(panel: World, by: int) -> list[int]:
    rows = panel.call("conversations_new_for(:t, :u) ORDER BY 1", u=by)
    return [row.conversation_id for row in rows]


def _show(panel: World, by: int, message: int, conversation: int) -> None:
    panel.call("mark_conversation_read(:t, :c, :u, :m)", c=conversation, u=by, m=message)


def _last(world: World, conversation: int | None = None) -> int:
    return int(
        world.one(
            "SELECT max(id) FROM messages WHERE conversation_id = :c AND direction = 'in'",
            c=conversation or world.conversation,
        )
    )


# --- What changes a mark ---


class Scene:
    """A conversation that is open on the page, with a reply that left, one that waits its turn and
    a file. Beside it another customer's."""

    def __init__(self, world: World, panel: World) -> None:
        self.world, self.panel = world, panel
        self.elsewhere = replace(world, person={"wa_bsuid": "SA.elsewhere"})
        self.elsewhere.write()
        self.other = world.conversation
        world.write(kind="image", files=[{"provider_media_id": "1", "mime_type": "image/png"}])
        self.here = world.conversation
        self.sent = world.reply("one", conversation=self.here)
        world.send(self.sent)
        self.queued = world.reply("two", conversation=self.here)
        self.file = int(world.one("SELECT max(id) FROM message_attachments"))
        self.colleague = add_agent(world.migrator, world.tenant)

    def change(self, table: str, row: int, values: str) -> None:
        self.world.rows(f"UPDATE {table} SET {values} WHERE id = :id", id=row)

    def act(self, sql: str, **params: Any) -> None:
        self.panel.call(sql, u=self.world.agent, **{"c": self.here, **params})

    def deliver(self, state: str) -> None:
        number = self.world.outbound(self.sent).provider_message_id
        self.world.receive(status(number, state))


@pytest.fixture
def scene(world: World, panel: World) -> Scene:
    return Scene(world, panel)


def _label(s: Scene) -> None:
    label = s.world.one(
        "INSERT INTO labels (tenant_id, name, color) VALUES (1, 'planted', 'red') RETURNING id"
    )
    s.act("apply_label(:t, :c, :l, :u)", l=label)


def _blocked_by_meta(s: Scene) -> None:
    with s.world.migrator.begin() as conn:
        account = s.world.one(
            "SELECT whatsapp_account_id FROM channel_accounts WHERE id = :a", a=s.world.account
        )
        channel_rows.list_number(
            conn, 1, account, s.world.external_id, blocked_reason="meta_blocked",
            blocked_since="now",
        )  # fmt: skip


def _wait(s: Scene) -> None:
    s.change("outbound_messages", s.queued, "waiting_rule = 'PACE', waiting_since = now()")


def _ends(state: str) -> Callable[[Scene], None]:
    return lambda s: s.change(
        "outbound_messages", s.queued, f"send_state = '{state}', finished_at = now()"
    )


BOTH, LIST, CONVERSATION, NEITHER = (True, True), (True, False), (False, True), (False, False)
CHANGES: dict[str, tuple[Callable[[Scene], object], tuple[bool, bool]]] = {
    "a new message": (lambda s: s.world.write(), BOTH),
    "one of another customer": (lambda s: s.elsewhere.write(), LIST),
    "a new reply": (lambda s: s.world.reply(conversation=s.here), BOTH),
    "a reply elsewhere": (lambda s: s.world.reply(conversation=s.other), LIST),
    "a note": (lambda s: s.act("add_note(:t, :c, 'planted', :u)"), BOTH),
    "a note elsewhere": (lambda s: s.act("add_note(:t, :c, 'planted', :u)", c=s.other), LIST),
    "a label": (_label, BOTH),
    "somebody took it": (lambda s: s.act("take_conversation(:t, :c, :u)"), BOTH),
    "its state": (lambda s: s.act("set_conversation_status(:t, :c, 'pending', :u)"), BOTH),
    # A reply on its way.
    "it is being sent": (
        lambda s: s.change("outbound_messages", s.queued, "send_state = 'sending'"), CONVERSATION,
    ),
    "it begins to wait": (_wait, BOTH),
    **{
        f"it has ended: {state}": (_ends(state), BOTH)
        for state in ("rejected", "blocked", "unknown")
    },
    "it was cancelled": (lambda s: s.act("cancel_outbound(:t, :o, :u)", o=s.queued), BOTH),
    "it was delivered": (lambda s: s.deliver("delivered"), CONVERSATION),
    "it was read": (lambda s: s.deliver("read"), CONVERSATION),
    "it was not delivered": (lambda s: s.deliver("failed"), BOTH),
    # A file.
    "a file is there": (
        lambda s: s.change("message_attachments", s.file, "download_state = 'expired'"),
        CONVERSATION,
    ),
    "a file is marked": (
        lambda s: s.act("mark_document(:t, :a, 'payment_receipt', :u)", a=s.file), BOTH,
    ),
    # What stands in place of the field.
    "sending is off": (
        lambda s: s.change("channel_accounts", s.world.account, "sending_enabled = false"),
        CONVERSATION,
    ),
    "Meta blocks the number": (_blocked_by_meta, CONVERSATION),
    "the customer stopped offers in WhatsApp": (
        lambda s: s.world.receive(offers(s.world.person, stopped=True)), CONVERSATION,
    ),
    # And what changes nothing that anybody sees.
    "nothing": (lambda s: None, NEITHER),
    "another try": (
        lambda s: s.change(
            "outbound_messages", s.queued,
            "attempts = attempts + 1, dispatched_at = now(), not_before = now()",
        ),
        NEITHER,
    ),
    "a colleague reads": (
        lambda s: _show(s.panel, s.colleague, _last(s.world, s.here), s.here), NEITHER,
    ),
    "a question to Meta": (
        lambda s: s.world.rows(
            "INSERT INTO meta_questions (tenant_id, kind, connection_id)"
            " SELECT 1, 'connection', id FROM whatsapp_connections"
        ),
        NEITHER,
    ),
    "the same delivery again": (
        lambda s: s.world.process(s.world.one("SELECT max(id) FROM inbound_events")), NEITHER,
    ),
}  # fmt: skip


@pytest.mark.parametrize("change", CHANGES)
def test_what_changes_a_mark(scene: Scene, change: str) -> None:
    """Q3, each row of it, and nothing else."""
    what, expected = CHANGES[change]
    before = _pulse(scene.panel, conversation=scene.here)
    what(scene)
    after = _pulse(scene.panel, conversation=scene.here)
    assert (
        after.list_mark != before.list_mark, after.conversation_mark != before.conversation_mark,
    ) == expected  # fmt: skip


def test_whose_it_is_is_part_of_it(scene: Scene) -> None:
    """D-CM-116: who left has nothing any more, and no event says so. The page then gives the field
    back to the others."""
    scene.panel.call("take_conversation(:t, :c, :u)", c=scene.here, u=scene.colleague)
    before = _pulse(scene.panel, conversation=scene.here)
    scene.world.rows(
        "UPDATE tenant_memberships SET status = 'ended', ended_at = now() WHERE user_id = :u",
        u=scene.colleague,
    )
    assert _pulse(scene.panel, conversation=scene.here).conversation_mark != (
        before.conversation_mark
    )


def test_what_was_begun_first_and_ends_last(world: World, panel: World) -> None:
    """Two workers at once: the later message is there first, and the earlier one is not missed."""
    add = text("""
        INSERT INTO messages (tenant_id, conversation_id, channel_account_id, direction,
                              provider_message_id, kind, text, provider_ts, origin)
        VALUES (1, :c, :a, 'in', :p, 'text', 'planted', now(), 'customer')
    """)
    world.write()
    first = world.conversation
    world.person = {"wa_bsuid": "SA.second"}
    world.write()
    with world.migrator.connect() as slow, world.migrator.connect() as fast:
        for conn, conversation in ((slow, first), (fast, world.conversation)):
            conn.execute(add, {"c": conversation, "a": world.account, "p": new_id("in")})
        fast.commit()
        before = _pulse(panel).list_mark
        slow.commit()
    assert _pulse(panel).list_mark != before


def test_another_organisation_has_no_mark(world: World, second: World, panel: World) -> None:
    """Q2. The same for one that does not exist, and without one."""
    world.write()
    second.write()
    for conversation in (second.conversation, 0, None):
        assert _pulse(panel, conversation=conversation).conversation_mark is None
    mark = _pulse(panel).list_mark
    second.write()
    assert _pulse(panel).list_mark == mark
    theirs = replace(panel, tenant=second.tenant)
    for wrong in (
        "inbox_pulse(1, :u, NULL)", "conversations_new_for(1, :u)",
        "mark_conversation_read(1, 1, :u, 1)",
    ):  # fmt: skip
        with pytest.raises(DBAPIError, match="tenant_context_mismatch"):
            theirs.call(wrong, u=world.agent)
    with pytest.raises(DBAPIError, match="not_a_member"):
        _pulse(panel, second.agent)


# --- What one person was shown ---


def test_new_for_one_person_and_not_for_another(world: World, panel: World) -> None:
    """FR-1607."""
    colleague = add_agent(world.migrator, world.tenant)
    world.write()
    here = world.conversation
    assert _new(panel, world.agent) == _new(panel, colleague) == [here]
    _show(panel, world.agent, _last(world), here)
    assert (_new(panel, world.agent), _new(panel, colleague)) == ([], [here])
    world.write()
    assert _new(panel, world.agent) == [here]


def test_what_carries_no_mark(world: World, panel: World) -> None:
    """A reaction, an answer of ours, and everything that is resolved."""
    number = world.write()
    here = world.conversation
    _show(panel, world.agent, _last(world), here)
    world.receive(reaction(number, "👍"))
    world.send(world.reply())
    assert _new(panel, world.agent) == []
    world.write()
    scope = {"c": here, "u": world.agent}
    panel.call("set_conversation_status(:t, :c, 'pending', :u)", **scope)
    assert _new(panel, world.agent) == [here]
    panel.call("set_conversation_status(:t, :c, 'resolved', :u, :m)", m=_last(world), **scope)
    assert _new(panel, world.agent) == []


def test_the_position_only_goes_up(world: World, panel: World) -> None:
    """Two tabs: the older one answers later, and takes nothing back."""
    world.write()
    first = _last(world)
    world.write()
    second, here = _last(world), world.conversation
    _show(panel, world.agent, second, here)
    row = "SELECT last_message_id, seen_at FROM conversation_reads"
    shown = world.one(row)
    assert shown.last_message_id == second
    for older in (first, second):
        _show(panel, world.agent, older, here)
        assert world.one(row) == shown


def test_a_message_of_another_conversation_records_nothing(
    world: World, second: World, panel: World
) -> None:
    world.write()
    here = world.conversation
    second.write()
    world.person = {"wa_bsuid": "SA.other"}
    world.write()
    for conversation, message_id in (
        (here, _last(world)),
        (here, _last(world, second.conversation)),
        (second.conversation, _last(world, second.conversation)),
        (here, 0),
    ):
        _show(panel, world.agent, message_id, conversation)
    assert world.count("conversation_reads") == 0


def test_the_number_is_theirs_and_nobodys(world: World, panel: World) -> None:
    """FR-1608. A colleague's is new for them all the same, and does not count."""
    colleague = add_agent(world.migrator, world.tenant)
    for number, holder in enumerate((None, world.agent, colleague)):
        world.person = {"wa_bsuid": f"SA.n{number}"}
        world.write()
        if holder is not None:
            panel.call("take_conversation(:t, :c, :u)", c=world.conversation, u=holder)
    assert len(_new(panel, world.agent)) == 3
    assert _pulse(panel).new_count == _pulse(panel, colleague).new_count == 2
    _show(panel, world.agent, _last(world), world.conversation)
    assert (_pulse(panel).new_count, _pulse(panel, colleague).new_count) == (2, 2)
    # Their colleague leaves: it is nobody's, and this person has seen it.
    world.rows(
        "UPDATE tenant_memberships SET status = 'ended', ended_at = now() WHERE user_id = :u",
        u=colleague,
    )
    world.write()
    assert _pulse(panel).new_count == 3


def test_looking_leaves_no_trace(world: World, panel: World) -> None:
    """R2, SC-1604: nothing leaves, nobody else sees it, and no question goes to Meta."""
    world.write()
    tables = ("conversation_events", "outbound_messages", "meta_questions", "audit_events")
    before = [world.count(table) for table in tables]
    _show(panel, world.agent, _last(world), world.conversation)
    _pulse(panel, conversation=world.conversation)
    assert [world.count(table) for table in tables] == before
    assert world.count("conversation_reads") == 1


def test_a_delivery_of_another_number_is_seen_in_the_list(world: World, panel: World) -> None:
    """Both numbers of the organisation are in one list."""
    _, other = add_account(world.migrator, world.tenant)
    before = _pulse(panel).list_mark
    world.process(
        world.record(delivery(other, message({"wa_bsuid": "SA.two"}, when=datetime.now(UTC))))
    )
    after = _pulse(panel)
    assert (after.list_mark != before, after.new_count) == (True, 1)
