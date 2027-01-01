"""Taking a conversation and replying in it is one step (FR-1617, FR-1618, FR-1620, FR-1622,
FR-1624, FR-1631, SC-1602; specs/024 contracts/working-together.md T, data-model.md §4)."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
from app.domain.platform.media import media_key
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World, add_agent
from tests.communication.test_contact_races import _together


def _reply(
    panel: World, by: int, content: str | None = "an answer", *, others: bool | None = False,
    request: str | None = None, conversation: int | None = None, answers: int | None = None,
) -> int:  # fmt: skip
    ((reply,),) = panel.call(
        "reply_to_conversation(:t, :c, :u, :others, CAST(:r AS uuid), 'service', 'text', :body,"
        " p_reply_to_message_id => :answers)",
        c=conversation or panel.conversation, u=by, others=others, r=request or str(uuid.uuid4()),
        body=content, answers=answers,
    )  # fmt: skip
    return int(reply)


def _holder(world: World, conversation: int | None = None) -> int | None:
    holder: int | None = world.one(
        "SELECT holder_user_id FROM conversation_holder WHERE conversation_id = :c",
        c=conversation or world.conversation,
    )
    return holder


def _everything(world: World) -> list[Any]:
    """What a refused reply must leave as it was."""
    return [
        world.rows(f"SELECT * FROM {table} ORDER BY id")
        for table in ("conversations", "outbound_messages", "conversation_events")
    ]


def _events(world: World, *kinds: str) -> list[tuple[Any, ...]]:
    return [
        (row.kind, row.actor_user_id, row.payload)
        for row in world.rows(
            "SELECT * FROM conversation_events WHERE kind = ANY (:k) ORDER BY id", k=list(kinds)
        )
    ]


def _resolve(panel: World, by: int) -> None:
    seen = panel.one(
        "SELECT max(id) FROM messages WHERE conversation_id = :c", c=panel.conversation
    )
    panel.call(
        "set_conversation_status(:t, :c, 'resolved', :u, :m)", c=panel.conversation, u=by, m=seen
    )


@pytest.fixture
def colleague(world: World) -> int:
    return add_agent(world.migrator, world.tenant)


# --- Whose it becomes ---


def test_a_first_reply_takes_a_free_conversation(world: World, panel: World) -> None:
    """FR-1617, EC-2: with the reply, and not before or after it."""
    world.write()
    assert _holder(world) is None
    reply = world.outbound(_reply(panel, world.agent, "اليوم"))
    assert (reply.send_state, reply.origin, reply.author_user_id, reply.body) == (
        "queued", "agent", world.agent, "اليوم",
    )  # fmt: skip
    assert _holder(world) == world.agent
    _reply(panel, world.agent)
    assert _events(world, "assigned", "status_changed") == [
        ("assigned", world.agent, {"from": None, "to": world.agent})
    ]
    assert world.count("outbound_messages") == 2


@pytest.mark.parametrize("others", [False, None])
def test_somebody_else_has_it(
    world: World, panel: World, colleague: int, others: bool | None
) -> None:
    """FR-1618. Whoever does not say that they may is not allowed to."""
    world.write()
    _reply(panel, colleague)
    before = _everything(world)
    with pytest.raises(DBAPIError, match="already_assigned"):
        _reply(panel, world.agent, others=others)
    assert _everything(world) == before


def test_who_may_assign_replies_and_does_not_move_it(
    world: World, panel: World, colleague: int
) -> None:
    """T3."""
    world.write()
    _reply(panel, colleague)
    reply = _reply(panel, world.agent, others=True)
    assert world.outbound(reply).author_user_id == world.agent
    assert _holder(world) == colleague
    # A free one is theirs like anybody's.
    world.person = {"wa_bsuid": "SA.free"}
    world.write()
    _reply(panel, world.agent, others=True)
    assert _holder(world) == world.agent


@pytest.mark.parametrize(
    "what",
    [
        "UPDATE tenant_memberships SET status = 'ended', ended_at = now() WHERE user_id = :u",
        "UPDATE tenant_memberships SET role_id = (SELECT id FROM tenant_roles WHERE tenant_id = 1"
        " AND template = 'telegram_moderator') WHERE user_id = :u",
    ],
    ids=["left", "may no longer reply"],
)
def test_what_somebody_left_behind_is_free(
    world: World, panel: World, colleague: int, what: str
) -> None:
    """FR-1620: for a reply and for Take alike. The history still says whose it was."""
    take = "take_conversation(:t, :c, :u)"
    for act in (_reply, lambda p, u: p.call(take, c=p.conversation, u=u)):
        world.person = {"wa_bsuid": f"SA.{act}"}
        world.write()
        before = colleague if act is _reply else add_agent(world.migrator, world.tenant)
        panel.call(take, c=world.conversation, u=before)
        with pytest.raises(DBAPIError, match="already_assigned"):
            act(panel, world.agent)
        world.rows(what, u=before)
        act(panel, world.agent)
        assert _holder(world) == world.agent
        assert _events(world, "assigned")[-1][2] == {"from": before, "to": world.agent}


# --- A resolved one ---


def test_writing_opens_it_in_the_name_of_who_writes(
    world: World, panel: World, colleague: int
) -> None:
    """FR-1622, D-CM-100: nobody has a resolved one, although the row still says whose it was."""
    world.write()
    _reply(panel, colleague)
    _resolve(panel, colleague)
    reply = _reply(panel, world.agent)
    row = world.rows("SELECT * FROM conversations")[0]
    assert (row.status, row.resolved_at, row.assignee_user_id) == ("open", None, world.agent)
    assert _events(world, "assigned", "status_changed")[-2:] == [
        ("status_changed", world.agent, {"from": "resolved", "to": "open"}),
        ("assigned", world.agent, {"from": colleague, "to": world.agent}),
    ]
    assert world.outbound(reply).send_state == "queued"


def test_the_customer_has_a_newer_one(world: World, panel: World) -> None:
    """T5: the page goes there with the text. Nothing is stored in the old one."""
    world.rows("UPDATE channel_accounts SET reopen_window_hours = 0")
    world.write(ago=timedelta(hours=2))
    old = world.conversation
    _resolve(panel, world.agent)
    world.rows("UPDATE conversations SET resolved_at = now() - interval '1 hour'")
    world.write()
    assert world.conversation != old
    before = _everything(world)
    with pytest.raises(DBAPIError, match="another_conversation_open"):
        _reply(panel, world.agent, conversation=old)
    assert _everything(world) == before


# --- The message that is answered ---


def test_it_answers_a_message_of_this_conversation_only(world: World, panel: World) -> None:
    """FR-1631."""
    world.write()
    here, conversation = world.one("SELECT max(id) FROM messages"), world.conversation
    world.person = {"wa_bsuid": "SA.other"}
    world.write()
    elsewhere = world.one("SELECT max(id) FROM messages")
    before = _everything(world)
    for wrong in (elsewhere, 0):
        with pytest.raises(DBAPIError, match="message_not_here"):
            _reply(panel, world.agent, conversation=conversation, answers=wrong)
    assert _everything(world) == before
    reply = _reply(panel, world.agent, conversation=conversation, answers=here)
    assert world.outbound(reply).reply_to_message_id == here


# --- The same request ---


def test_the_same_request_again_changes_nothing(
    world: World, panel: World, colleague: int
) -> None:
    """FR-1624, T2 step 2: asked before anything else, so a late answer is no error. Meanwhile a
    colleague took it, or it was resolved."""
    world.write()
    request = str(uuid.uuid4())
    reply = _reply(panel, world.agent, request=request)
    scope = {"c": world.conversation, "a": colleague, "u": colleague}
    panel.call("assign_conversation(:t, :c, :a, :u)", **scope)
    before = _everything(world)
    assert _reply(panel, world.agent, "another text", request=request) == reply
    assert _everything(world) == before
    _resolve(panel, colleague)
    before = _everything(world)
    assert _reply(panel, world.agent, request=request) == reply
    assert _everything(world) == before


def test_the_request_of_something_else(world: World, panel: World, colleague: int) -> None:
    world.write()
    request, first = str(uuid.uuid4()), world.conversation
    _reply(panel, world.agent, request=request)
    world.person = {"wa_bsuid": "SA.other"}
    world.write()
    before = _everything(world)
    for by, conversation in ((world.agent, world.conversation), (colleague, first)):
        with pytest.raises(DBAPIError, match="client_request_reused"):
            _reply(panel, by, request=request, conversation=conversation, others=True)
    assert _everything(world) == before


def test_the_same_request_from_two_connections(world: World, panel: World) -> None:
    for number in range(50):
        world.person = {"wa_bsuid": f"SA.d{number}"}
        world.write()
        press = str(uuid.uuid4())
        first, second = _together(*[lambda r=press: _reply(panel, world.agent, request=r)] * 2)
        assert isinstance(first, int)
        assert first == second
        assert world.count("outbound_messages") == number + 1
    assert len(_events(world, "assigned")) == 50


# --- Two people at once ---


def test_two_people_at_once(world: World, panel: World, colleague: int) -> None:
    """SC-1602: 100 times, exactly one is stored, and it is theirs who has the conversation."""
    for number in range(100):
        world.person = {"wa_bsuid": f"SA.p{number}"}
        world.write()
        people = (world.agent, colleague)
        results = _together(*(lambda u=user: _reply(panel, u) for user in people))
        ((reply, author),) = world.rows(
            "SELECT id, author_user_id FROM outbound_messages WHERE conversation_id = :c",
            c=world.conversation,
        )
        assert _holder(world) == author
        won = people.index(author)
        assert results[won] == reply
        assert "already_assigned" in str(results[1 - won])
    assert len(_events(world, "assigned")) == world.count("outbound_messages") == 100


# --- Refusals, and what else a reply can be ---


def test_who_and_where(world: World, second: World, panel: World) -> None:
    world.write()
    second.write()
    stranger = add_agent(world.migrator, world.tenant, member=False)
    before = _everything(world)
    for by, conversation, error in (
        (world.agent, -1, "conversation_not_found"),
        (world.agent, second.conversation, "conversation_not_found"),
        (stranger, world.conversation, "not_a_member"),
        (second.agent, world.conversation, "not_a_member"),
    ):
        with pytest.raises(DBAPIError, match=error):
            _reply(panel, by, conversation=conversation)
    panel.tenant = second.tenant
    with pytest.raises(DBAPIError, match="tenant_context_mismatch"):
        panel.call(
            "reply_to_conversation(1, :c, :u, false, gen_random_uuid(), 'service', 'text', 'x')",
            c=world.conversation, u=world.agent,
        )  # fmt: skip
    assert _everything(world) == before


def test_an_error_at_the_very_end_leaves_nothing(
    world: World, panel: World, colleague: int
) -> None:
    """The reply has no text, which only its own row refuses: after the opening and the taking."""
    world.write()
    panel.call("take_conversation(:t, :c, :u)", c=world.conversation, u=colleague)
    _resolve(panel, colleague)
    before = _everything(world)
    with pytest.raises(DBAPIError, match="ck_outbound_content"):
        _reply(panel, world.agent, None)
    assert _everything(world) == before


def test_a_file_and_a_template(world: World, panel: World) -> None:
    """Every value lands in its own column: the signature has fifteen of them."""
    world.write()
    where = media_key(world.tenant, "a" * 64)
    ((file,),) = panel.call(
        "reply_to_conversation(:t, :c, :u, false, gen_random_uuid(), 'service', 'media', 'caption',"
        " NULL, NULL, :key, 'image/png', NULL, 'picture.png', 7)",
        c=world.conversation, u=world.agent, key=where,
    )  # fmt: skip
    row = world.outbound(file)
    assert (row.kind, row.body, row.media_storage_key, row.media_mime_type) == (
        "media", "caption", where, "image/png",
    )  # fmt: skip
    assert (row.media_file_name, row.media_size_bytes) == ("picture.png", 7)

    template, values = world.template(), {"body": {"1": "Sara"}}
    ((filled,),) = panel.call(
        "reply_to_conversation(:t, :c, :u, false, gen_random_uuid(), 'utility', 'template', NULL,"
        " :template, CAST(:params AS jsonb))",
        c=world.conversation, u=world.agent, template=template, params=json.dumps(values),
    )  # fmt: skip
    row = world.outbound(filled)
    assert (row.kind, row.purpose, row.message_template_id, row.template_params) == (
        "template", "utility", template, values,
    )  # fmt: skip


def test_it_really_leaves(world: World, panel: World) -> None:
    """What the panel stores is what the worker sends."""
    world.write("متى تبدأ؟")
    question = world.rows("SELECT * FROM messages")[0]
    reply = _reply(panel, world.agent, "غداً", answers=question.id)
    world.send(reply)
    assert world.outbound(reply).send_state == "accepted"
    (request,) = world.channel.calls
    assert (request.text, request.reply_to) == ("غداً", question.provider_message_id)
