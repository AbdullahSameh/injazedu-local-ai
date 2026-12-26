"""The shared functions of `0019`, as the worker's login (FR-1209…FR-1213, FR-1219, FR-1220;
specs/020 data-model.md §5). `test_panel_functions.py` does the panel's side."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World, add_agent
from tests.support.fake_channel import reaction


@pytest.fixture
def talk(world: World) -> World:
    """A customer has written."""
    world.write()
    return world


def _thread(world: World) -> int:
    return int(world.one("SELECT max(id) FROM channel_threads"))


def _open(world: World, at: datetime) -> tuple[int, str]:
    ((conversation, outcome),) = world.call(
        "ensure_open_conversation(:t, :th, :at)", th=_thread(world), at=at
    )
    return conversation, outcome


def _resolve(world: World, ago: timedelta = timedelta(0)) -> datetime:
    seen = world.one("SELECT max(id) FROM messages")
    world.call(
        "set_conversation_status(:t, :c, 'resolved', :u, :m)", c=world.conversation, u=world.agent,
        m=seen,
    )  # fmt: skip
    return world.one(
        "UPDATE conversations SET resolved_at = now() - CAST(:ago AS interval) WHERE id = :c"
        " RETURNING resolved_at",
        ago=ago, c=world.conversation,
    )  # fmt: skip


def _kinds(world: World) -> list[str]:
    return [row.kind for row in world.rows("SELECT kind FROM conversation_events ORDER BY id")]


# --- ensure_open_conversation ---


def test_an_open_conversation_is_found_again(talk: World) -> None:
    conversation, outcome = _open(talk, datetime.now(UTC))
    assert (conversation, outcome) == (talk.conversation, "existing")
    assert _kinds(talk) == ["opened", "message_received"]


def test_a_message_opens_a_pending_conversation(talk: World) -> None:
    talk.call("set_conversation_status(:t, :c, 'pending', :u)", c=talk.conversation, u=talk.agent)
    assert _open(talk, datetime.now(UTC))[1] == "existing"
    assert talk.one("SELECT status FROM conversations") == "open"
    last = talk.rows("SELECT * FROM conversation_events ORDER BY id DESC LIMIT 1")[0]
    assert (last.kind, last.actor_kind) == ("status_changed", "customer")
    assert last.payload == {"from": "pending", "to": "open"}


@pytest.mark.parametrize(
    ("hours", "after", "outcome"),
    [
        (72, timedelta(hours=71, minutes=59), "reopened"),
        (72, timedelta(hours=72, minutes=1), "opened"),
        (24, timedelta(hours=25), "opened"),
        (0, timedelta(minutes=1), "opened"),
        # Written before the end and delivered after it: it belongs to the old conversation.
        (0, timedelta(minutes=-1), "reopened"),
    ],
)
def test_the_reopening_time(talk: World, hours: int, after: timedelta, outcome: str) -> None:
    talk.rows("UPDATE channel_accounts SET reopen_window_hours = :h", h=hours)
    before = talk.conversation
    resolved_at = _resolve(talk)
    conversation, found = _open(talk, resolved_at + after)
    assert found == outcome
    assert (conversation == before) == (outcome == "reopened")
    row = talk.rows("SELECT * FROM conversations WHERE id = :c", c=conversation)[0]
    assert (row.status, row.resolved_at) == ("open", None)
    assert row.reopened_count == (1 if outcome == "reopened" else 0)
    assert _kinds(talk)[-1] == outcome


def test_a_reopened_conversation_keeps_an_assignee_who_is_still_there(talk: World) -> None:
    talk.call("take_conversation(:t, :c, :u)", c=talk.conversation, u=talk.agent)
    _resolve(talk)
    _open(talk, datetime.now(UTC))
    assert talk.one("SELECT assignee_user_id FROM conversations") == talk.agent

    _resolve(talk)
    talk.rows(
        "UPDATE tenant_memberships SET status = 'ended', ended_at = now() WHERE user_id = :u",
        u=talk.agent,
    )
    _open(talk, datetime.now(UTC))
    assert talk.one("SELECT assignee_user_id FROM conversations") is None


# --- Assigning, taking, the status ---


def test_assigning_and_clearing(talk: World) -> None:
    scope = {"c": talk.conversation, "u": talk.agent}
    colleague = add_agent(talk.migrator, talk.tenant)
    assign = "assign_conversation(:t, :c, :a, :u)"
    assert talk.call(assign, a=colleague, **scope) == [(True,)]
    assert talk.call(assign, a=colleague, **scope) == [(False,)]
    assert talk.call(assign, a=None, **scope) == [(True,)]
    events = talk.rows("SELECT * FROM conversation_events WHERE kind = 'assigned' ORDER BY id")
    assert [event.payload for event in events] == [
        {"from": None, "to": colleague},
        {"from": colleague, "to": None},
    ]
    assert {event.actor_user_id for event in events} == {talk.agent}


def test_taking_a_conversation_somebody_holds_is_refused(talk: World) -> None:
    colleague = add_agent(talk.migrator, talk.tenant)
    take = "take_conversation(:t, :c, :u)"
    assert talk.call(take, c=talk.conversation, u=talk.agent) == [(True,)]
    assert talk.call(take, c=talk.conversation, u=talk.agent) == [(False,)]
    with pytest.raises(DBAPIError, match="already_assigned"):
        talk.call(take, c=talk.conversation, u=colleague)


def test_nobody_resolves_a_message_they_have_not_seen(talk: World) -> None:
    status = "set_conversation_status(:t, :c, 'resolved', :u, :m)"
    scope = {"c": talk.conversation, "u": talk.agent}
    first = talk.one("SELECT max(id) FROM messages")
    number = talk.write("one more thing")
    for seen in (None, first):
        with pytest.raises(DBAPIError, match="newer_message"):
            talk.call(status, m=seen, **scope)
    last = talk.one("SELECT max(id) FROM messages")
    # A reaction asks for nothing.
    talk.receive(reaction(number, "👍"))
    assert talk.call(status, m=last, **scope) == [(True,)]
    assert talk.call(status, m=last, **scope) == [(False,)]


def test_an_old_conversation_cannot_be_opened_beside_a_new_one(talk: World) -> None:
    old = talk.conversation
    _resolve(talk, timedelta(hours=100))
    talk.write("a new question")
    assert talk.conversation != old
    with pytest.raises(DBAPIError, match="another_conversation_open"):
        talk.call("set_conversation_status(:t, :c, 'open', :u)", c=old, u=talk.agent)


# --- Notes, labels, consents ---


def test_the_worker_applies_no_label(talk: World) -> None:
    """Only the panel does (data-model §7)."""
    label = talk.one(
        "INSERT INTO labels (tenant_id, name, color) VALUES (1, 'x', 'red') RETURNING id"
    )
    with pytest.raises(DBAPIError, match="permission denied"):
        talk.call("apply_label(:t, :c, :l, :u)", c=talk.conversation, l=label, u=talk.agent)


def test_a_consent_by_a_person_names_them(talk: World) -> None:
    contact = talk.one("SELECT id FROM contacts")
    record = "record_consent(:t, :k, :a, 'marketing', 'opt_in', 'agent', :e, now(), :u, :c)"
    scope = {"k": contact, "a": talk.account, "u": talk.agent, "c": talk.conversation}
    talk.call(record, e="user:1", **scope)
    event = talk.rows("SELECT * FROM conversation_events ORDER BY id DESC LIMIT 1")[0]
    assert (event.kind, event.actor_user_id) == ("consent_recorded", talk.agent)
    consent = talk.one("SELECT max(id) FROM contact_consents")
    assert event.payload == {"consent_id": consent, "purpose": "marketing", "action": "opt_in"}
    # The proof is an id. A sentence is refused.
    with pytest.raises(DBAPIError, match="evidence_ref"):
        talk.call(record, e="they said yes on the phone", **scope)


# --- Requesting a reply ---


def test_one_reply_per_request_number(talk: World) -> None:
    request = str(uuid.uuid4())
    first = talk.reply("hello", request=request)
    assert talk.reply("hello", request=request) == first
    assert talk.reply("something else", request=request) == first
    assert talk.count("outbound_messages") == 1
    assert talk.outbound(first).body == "hello"
    # Even after the end of the conversation, the same request gets the same reply.
    _resolve(talk)
    assert talk.reply("hello", request=request) == first


def test_a_request_number_belongs_to_one_conversation(talk: World) -> None:
    request = str(uuid.uuid4())
    talk.reply(request=request)
    talk.person = {"wa_bsuid": "SA.other"}
    talk.write()
    with pytest.raises(DBAPIError, match="client_request_reused"):
        talk.reply(request=request)


def test_a_resolved_conversation_takes_no_reply(talk: World) -> None:
    _resolve(talk)
    with pytest.raises(DBAPIError, match="conversation_resolved"):
        talk.reply()


# --- Every function, against another organisation ---


def test_every_function_refuses_another_organisations_context(talk: World, second: World) -> None:
    """SC-1211. The context is organisation 1's, and organisation 2 is named."""
    now = datetime.now(UTC)
    outbound = talk.reply()
    calls = {
        "ensure_open_conversation(:other, :id, :now)": _thread(talk),
        "enqueue_outbound(:other, :id, gen_random_uuid(), 'agent', :u, 'service', 'text', 'x')":
            talk.conversation,
        "accept_outbound(:other, :id, 'x', :now)": outbound,
        "apply_status(:other, :id, 'x', 'sent', :now)": talk.account,
        "assign_conversation(:other, :id, :u, :u)": talk.conversation,
        "take_conversation(:other, :id, :u)": talk.conversation,
        "set_conversation_status(:other, :id, 'pending', :u)": talk.conversation,
        "add_note(:other, :id, 'x', :u)": talk.conversation,
        "apply_label(:other, :id, 1, :u)": talk.conversation,
        "remove_label(:other, :id, 1, :u)": talk.conversation,
        "record_consent(:other, :id, 1, 'service', 'opt_in', 'form', 'form:1', :now)": 1,
    }  # fmt: skip
    for sql, id_ in calls.items():
        used = {k: v for k, v in {"now": now, "u": talk.agent}.items() if f":{k}" in sql}
        with pytest.raises(DBAPIError, match="tenant_context_mismatch"):
            talk.call(sql, other=second.tenant, id=id_, **used)


def test_no_function_reaches_another_organisations_rows(talk: World, second: World) -> None:
    """The context and the argument agree, and the row is somebody else's."""
    second.write()
    theirs = second.conversation
    mine = {"c": theirs, "u": talk.agent}
    for sql, error in (
        ("assign_conversation(:t, :c, :u, :u)", "conversation_not_found"),
        ("take_conversation(:t, :c, :u)", "conversation_not_found"),
        ("set_conversation_status(:t, :c, 'pending', :u)", "conversation_not_found"),
        ("add_note(:t, :c, 'x', :u)", "conversation_not_found"),
        ("apply_label(:t, :c, 1, :u)", "conversation_not_found"),
        (
            "enqueue_outbound(:t, :c, gen_random_uuid(), 'agent', :u, 'service', 'text', 'x')",
            "conversation_not_found",
        ),
    ):
        with pytest.raises(DBAPIError, match=error):
            talk.call(sql, **mine)
    thread = second.one("SELECT max(id) FROM channel_threads")
    with pytest.raises(DBAPIError, match="thread_not_found"):
        talk.call("ensure_open_conversation(:t, :th, now())", th=thread)
    contact = second.one("SELECT max(id) FROM contacts")
    with pytest.raises(DBAPIError, match="contact_consents_tenant_id_contact_id_fkey"):
        talk.call(
            "record_consent(:t, :k, :a, 'service', 'opt_out', 'form', 'form:1', now())",
            k=contact, a=talk.account,
        )  # fmt: skip
    outbound = second.reply()
    assert talk.call("accept_outbound(:t, :o, 'x', now())", o=outbound) == [(False,)]
    assert second.outbound(outbound).send_state == "queued"


def test_only_a_member_or_a_super_admin_acts(talk: World, second: World) -> None:
    stranger = second.agent
    for sql in (
        "assign_conversation(:t, :c, :u, :u)",
        "take_conversation(:t, :c, :u)",
        "set_conversation_status(:t, :c, 'pending', :u)",
        "add_note(:t, :c, 'x', :u)",
        "enqueue_outbound(:t, :c, gen_random_uuid(), 'agent', :u, 'service', 'text', 'x')",
    ):
        with pytest.raises(DBAPIError, match="not_a_member"):
            talk.call(sql, c=talk.conversation, u=stranger)
    with pytest.raises(DBAPIError, match="not_a_member"):
        talk.call(
            "assign_conversation(:t, :c, :a, :u)", c=talk.conversation, a=stranger, u=talk.agent
        )
    with talk.migrator.begin() as conn:
        conn.execute(text("UPDATE users SET is_super_admin = true WHERE id = :u"), {"u": stranger})
    assert talk.call("take_conversation(:t, :c, :u)", c=talk.conversation, u=stranger) == [(True,)]


def test_an_account_is_found_by_its_provider_and_number(talk: World, second: World) -> None:
    find = "resolve_channel_account(:p, :e)"
    with talk.app.begin() as conn:  # Without any organisation: the dispatcher has none yet.
        for world in (talk, second):
            row = conn.execute(
                text(f"SELECT * FROM {find}"), {"p": "whatsapp_cloud", "e": world.external_id}
            ).one()
            assert tuple(row) == (world.tenant, world.account)
        for provider, external_id in (("messenger", talk.external_id), ("whatsapp_cloud", "0")):
            assert not conn.execute(
                text(f"SELECT * FROM {find}"), {"p": provider, "e": external_id}
            ).all()
