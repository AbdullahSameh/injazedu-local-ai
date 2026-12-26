"""The shared functions as the panel's login, `ai_control`, so that CM-M3 can rely on them (FR-1210,
FR-1211; specs/020 data-model.md §5, §7)."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World, add_agent


@pytest.fixture
def panel(world: World, control_engine: Engine) -> World:
    """A customer wrote, and the worker stored it. From here on the panel acts."""
    world.write("a question")
    world.app = control_engine
    return world


def _events(panel: World, *kinds: str) -> list[Any]:
    return panel.rows(
        "SELECT * FROM conversation_events WHERE kind = ANY (:k) ORDER BY id", k=list(kinds)
    )


def test_a_conversation_from_take_to_resolve(panel: World) -> None:
    scope = {"c": panel.conversation, "u": panel.agent}
    seen = panel.one("SELECT max(id) FROM messages")
    assert panel.call("take_conversation(:t, :c, :u)", **scope) == [(True,)]
    assert panel.call("set_conversation_status(:t, :c, 'pending', :u)", **scope) == [(True,)]
    assert panel.call("set_conversation_status(:t, :c, 'resolved', :u, :m)", m=seen, **scope) == [
        (True,)
    ]
    assert panel.call("set_conversation_status(:t, :c, 'open', :u)", **scope) == [(True,)]
    row = panel.rows("SELECT * FROM conversations")[0]
    assert (row.status, row.assignee_user_id, row.reopened_count) == ("open", panel.agent, 1)
    assert row.resolved_at is None
    assert [e.payload for e in _events(panel, "status_changed")] == [
        {"from": "open", "to": "pending"},
        {"from": "pending", "to": "resolved"},
        {"from": "resolved", "to": "open"},
    ]


def test_a_reply_is_requested_and_not_sent(panel: World) -> None:
    request = str(uuid.uuid4())
    reply = panel.reply("اليوم", request=request)
    assert panel.reply("اليوم", request=request) == reply
    row = panel.outbound(reply)
    assert (row.send_state, row.body, row.author_user_id) == ("queued", "اليوم", panel.agent)
    # The panel has no way to say that it left.
    with pytest.raises(DBAPIError, match="permission denied"):
        panel.call("accept_outbound(:t, :o, 'x', now())", o=reply)
    with pytest.raises(DBAPIError, match="permission denied"):
        panel.call("apply_status(:t, :a, 'x', 'sent', now())", a=panel.account)


def test_a_note_leaves_an_event_without_its_words(panel: World) -> None:
    ((note,),) = panel.call(
        "add_note(:t, :c, 'they sound upset', :u)", c=panel.conversation, u=panel.agent
    )
    (event,) = _events(panel, "note_added")
    assert (event.payload, event.actor_user_id) == ({"note_id": note}, panel.agent)
    assert panel.count("outbound_messages") == 0


def test_a_label_is_applied_once_and_removed_once(panel: World) -> None:
    label, archived = (
        panel.one(
            "INSERT INTO labels (tenant_id, name, color, archived_at)"
            " VALUES (1, :n, 'red', CASE WHEN :a THEN now() END) RETURNING id",
            n=name, a=name == "old",
        )
        for name in ("login", "old")
    )  # fmt: skip
    scope = {"c": panel.conversation, "u": panel.agent}
    for function, results in (("apply_label", [True, False]), ("remove_label", [True, False])):
        for expected in results:
            assert panel.call(f"{function}(:t, :c, :l, :u)", l=label, **scope) == [(expected,)]
    assert [e.kind for e in _events(panel, "label_applied", "label_removed")] == [
        "label_applied", "label_removed",
    ]  # fmt: skip
    for wrong in (archived, 0):
        with pytest.raises(DBAPIError, match="label_not_found"):
            panel.call("apply_label(:t, :c, :l, :u)", l=wrong, **scope)


def test_a_stop_that_an_agent_heard(panel: World) -> None:
    """Policy K7."""
    contact = panel.one("SELECT id FROM contacts")
    for purpose in ("service", "utility", "marketing"):
        panel.call(
            "record_consent(:t, :k, :a, :p, 'opt_out', 'agent', :e, now(), :u, :c)",
            k=contact, a=panel.account, p=purpose, e=f"user:{panel.agent}", u=panel.agent,
            c=panel.conversation,
        )  # fmt: skip
    assert {e.actor_user_id for e in _events(panel, "consent_recorded")} == {panel.agent}
    actions = panel.rows("SELECT DISTINCT action FROM contact_consent_current")
    assert [row.action for row in actions] == ["opt_out"]


def test_the_refusals_the_panel_must_show(panel: World) -> None:
    colleague = add_agent(panel.migrator, panel.tenant)
    stranger = add_agent(panel.migrator, panel.tenant, member=False)
    scope = {"c": panel.conversation, "u": panel.agent}
    panel.call("take_conversation(:t, :c, :u)", **scope)
    for sql, params, error in (
        ("take_conversation(:t, :c, :u)", {**scope, "u": colleague}, "already_assigned"),
        ("assign_conversation(:t, :c, :a, :u)", {**scope, "a": stranger}, "not_a_member"),
        ("add_note(:t, :c, 'x', :u)", {**scope, "u": stranger}, "not_a_member"),
        ("set_conversation_status(:t, :c, 'resolved', :u)", scope, "newer_message"),
        ("add_note(:t, :c, 'x', :u)", {**scope, "c": 0}, "conversation_not_found"),
    ):
        with pytest.raises(DBAPIError, match=error):
            panel.call(sql, **params)
