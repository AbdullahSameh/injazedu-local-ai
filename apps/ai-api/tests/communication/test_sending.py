"""One reply, from the request to its outcome (CM-M1-A3; FR-1213…FR-1218, FR-1221, SC-1203;
specs/020 contracts/messaging-core.md O)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest
from app.application.communication import sending
from app.domain.communication.events import Accepted, Address, Rejected, SendRequest, Unknown
from app.providers.channels.base import Credentials

from tests.communication.conftest import World
from tests.support.fake_channel import status

AGAIN = Rejected("busy", retryable=True, provably_not_sent=True)


@pytest.fixture
def talk(world: World) -> World:
    world.write("a question")
    return world


def test_an_accepted_reply(talk: World) -> None:
    talk.channel.outcomes = [Accepted("wamid.1")]
    reply = talk.reply("اليوم")
    talk.send(reply)

    (request,) = talk.channel.calls
    assert (request.reference, request.text) == (reply, "اليوم")
    assert {(a.kind, a.value) for a in request.to} == set(talk.person.items())
    row = talk.outbound(reply)
    assert (row.send_state, row.delivery_state, row.attempts) == ("accepted", "none", 1)
    assert (row.provider_message_id, row.error_code) == ("wamid.1", None)
    assert row.claimed_at is not None and row.finished_at is not None
    sent = talk.rows("SELECT * FROM messages WHERE direction = 'out'")[0]
    assert (sent.outbound_message_id, sent.origin, sent.kind) == (reply, "agent", "text")
    assert sent.text is None  # EC-8: one copy.
    event = talk.rows("SELECT * FROM conversation_events WHERE kind = 'message_sent'")[0]
    assert event.payload == {"outbound_id": reply, "origin": "agent"}
    assert event.actor_user_id == talk.agent
    assert talk.one("SELECT last_outbound_at FROM channel_threads") == sent.provider_ts


def test_the_address_they_wrote_from_comes_first(talk: World) -> None:
    """Amended by CM-M2 (2026-12-30), 023 Send M2: the latest one, whichever began the thread, and
    the phone number when a message named both."""
    phone, own = (Address(kind, talk.person[kind]) for kind in ("phone", "wa_bsuid"))
    talk.send(talk.reply())
    talk.person = {"wa_bsuid": own.value}
    talk.write()
    talk.send(talk.reply())
    assert [call.to for call in talk.channel.calls] == [(phone, own), (own, phone)]


def test_a_template_and_an_answer_to_a_message(talk: World) -> None:
    """Amended by CM-M2 (2026-12-30), 023 Send M4, M5: the values name their part, and the channel
    gets the parts too."""
    question = talk.one("SELECT provider_message_id FROM messages")
    parts = [{"type": "BODY", "text": "Hello {{1}}"}]
    params = {"body": ["Sara"]}
    reply = talk.reply(kind="template", template=talk.template(components=parts), params=params)
    talk.rows(
        "UPDATE outbound_messages SET reply_to_message_id = (SELECT max(id) FROM messages)"
        " WHERE id = :o",
        o=reply,
    )
    talk.send(reply)
    (request,) = talk.channel.calls
    assert request.text is None and request.template is not None
    assert (request.template.language, request.template.params) == ("ar", params)
    assert request.template.components == tuple(parts)
    assert request.reply_to == question


@pytest.mark.parametrize(
    "outcome", [Rejected("131047"), Rejected("x", True, False), Rejected("x", False, True)]
)
def test_a_refusal_is_final(talk: World, outcome: Rejected) -> None:
    talk.channel.outcomes = [outcome]
    reply = talk.reply()
    talk.send(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code) == ("rejected", outcome.code)
    assert talk.dispatch()[1] == []
    assert talk.one("SELECT count(*) FROM messages WHERE direction = 'out'") == 0


@pytest.mark.parametrize(
    ("outcome", "code"),
    [
        (Unknown("timeout"), "timeout"),
        (RuntimeError("the connection of +966500000000 broke"), "error"),
        (Unknown("a sentence with a name in it"), "other"),
    ],
)
def test_an_unknown_outcome_is_never_sent_again(
    talk: World, outcome: Unknown | Exception, code: str
) -> None:
    """A3: the dispatcher runs for an hour."""
    talk.channel.outcomes = [outcome]
    reply = talk.reply()
    talk.send(reply)
    for _ in range(60):
        assert talk.dispatch()[1] == []
        talk.send(reply)
        talk.age("outbound_messages", reply, dispatched_at=61, not_before=61, finished_at=61)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code, row.attempts) == ("unknown", code, 1)
    assert len(talk.channel.calls) == 1


def test_a_channel_that_never_answers(talk: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sending, "SEND_TIMEOUT_S", 0.05)
    talk.channel.delay_s = 5
    reply = talk.reply()
    talk.send(reply)
    assert (talk.outbound(reply).send_state, talk.outbound(reply).error_code) == (
        "unknown", "timeout",
    )  # fmt: skip


def test_a_late_status_settles_an_unknown_outcome(talk: World) -> None:
    """A3."""
    talk.channel.outcomes = [Unknown("timeout")]
    reply = talk.reply()
    talk.send(reply)
    talk.receive(status("wamid.late", "delivered", reference=reply))
    row = talk.outbound(reply)
    assert (row.send_state, row.delivery_state) == ("accepted", "delivered")
    assert (row.provider_message_id, row.error_code) == ("wamid.late", None)
    assert talk.one("SELECT count(*) FROM messages WHERE direction = 'out'") == 1
    assert len(talk.channel.calls) == 1


def test_a_proven_failure_is_tried_five_times(talk: World) -> None:
    """FR-1216."""
    talk.channel.outcomes = [AGAIN] * 9
    reply = talk.reply()
    pauses = []
    for attempt in range(1, 6):
        talk.send(reply)
        row = talk.outbound(reply)
        assert row.attempts == attempt
        if attempt < 5:
            assert (row.send_state, row.error_code) == ("queued", "busy")
            pauses.append(
                talk.one(
                    "SELECT round(extract(epoch FROM not_before - now())) FROM outbound_messages"
                )
            )
            talk.send(reply)  # Not yet due: nothing happens.
            assert talk.dispatch()[1] == []
            assert len(talk.channel.calls) == attempt
            talk.age("outbound_messages", reply, not_before=300)
            assert talk.dispatch()[1] == [(1, reply)]
    assert [int(p) for p in pauses] == [10, 30, 60, 120]
    assert (talk.outbound(reply).send_state, talk.outbound(reply).error_code) == (
        "rejected", "busy",
    )  # fmt: skip
    # O5: each try asked the rules again.
    assert talk.count("policy_decisions") == 5


def test_a_second_attempt_can_succeed(talk: World) -> None:
    talk.channel.outcomes = [AGAIN, Accepted("wamid.2")]
    reply = talk.reply()
    talk.send(reply)
    talk.age("outbound_messages", reply, not_before=60)
    talk.send(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.attempts, row.error_code) == ("accepted", 2, None)


# --- EC-10: one after another ---


def test_replies_leave_in_the_order_they_were_written(talk: World) -> None:
    first, second_, third = (talk.reply(str(n)) for n in range(3))
    assert talk.dispatch()[1] == [(1, first)]
    talk.send(third)
    talk.send(second_)
    assert talk.channel.calls == []
    # O8: each one hands out the next at once.
    assert talk.send(first) == second_
    assert talk.send(second_) == third
    assert talk.send(third) is None
    assert [call.text for call in talk.channel.calls] == ["0", "1", "2"]


def test_an_unknown_reply_lets_the_next_one_go(talk: World) -> None:
    talk.channel.outcomes = [Unknown("timeout")]
    first, second_ = talk.reply("1"), talk.reply("2")
    assert talk.send(first) == second_


def test_a_reply_that_waits_for_another_try_holds_the_next_one(talk: World) -> None:
    talk.channel.outcomes = [AGAIN]
    first, second_ = talk.reply("1"), talk.reply("2")
    assert talk.send(first) is None
    talk.send(second_)
    assert len(talk.channel.calls) == 1


def test_a_blocked_reply_lets_the_next_one_go(talk: World) -> None:
    first, second_ = talk.reply(origin="ai_auto"), talk.reply()
    assert talk.send(first) == second_
    assert talk.outbound(first).send_state == "blocked"


def test_conversations_do_not_wait_for_each_other(talk: World) -> None:
    mine = talk.reply()
    talk.person = {"wa_bsuid": "SA.somebody"}
    talk.write()
    theirs = talk.reply()
    assert talk.dispatch()[1] == [(1, mine), (1, theirs)]


# --- Failures around the call ---


def test_a_provider_without_a_channel(talk: World) -> None:
    """O6."""
    reply = talk.reply()

    async def without_channels() -> None:
        real, talk.channel = talk.channel, type(talk.channel)("messenger")
        await talk.send_async(reply)
        talk.channel = real

    asyncio.run(without_channels())
    assert (talk.outbound(reply).send_state, talk.outbound(reply).error_code) == (
        "rejected", "no_adapter",
    )  # fmt: skip
    assert talk.count("policy_decisions") == 0


def test_without_a_secret_nothing_was_sent(talk: World) -> None:
    def missing(*_: object) -> Credentials:
        raise OSError("/secrets/whatsapp-token: no such file")

    talk.credentials_for = missing
    reply = talk.reply()
    talk.send(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code) == ("queued", "no_secret")
    assert talk.channel.calls == []


def test_a_reply_of_another_organisation_is_refused(talk: World, second: World) -> None:
    from app.application.platform.tenancy import TenantSubjectMismatch

    second.write()
    theirs = second.reply()
    with pytest.raises(TenantSubjectMismatch):
        talk.send(theirs)
    assert second.outbound(theirs).send_state == "queued"
    assert talk.channel.calls == []


def test_the_text_of_a_reply_cannot_change(talk: World) -> None:
    """FR-1221, for both logins; `test_privileges_0019.py` has every column."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    talk.reply()
    with pytest.raises(DBAPIError, match="permission denied"), talk.app.begin() as conn:
        conn.execute(text("UPDATE outbound_messages SET body = 'changed'"))


def test_a_worker_that_dies_while_sending(talk: World) -> None:
    """FR-1217, D4: the reply stays `sending`, and after two minutes its outcome is unknown."""

    def die(request: SendRequest) -> None:
        raise KeyboardInterrupt

    talk.channel.outcomes = [die]  # type: ignore[list-item]
    reply = talk.reply()
    with pytest.raises(KeyboardInterrupt):
        talk.send(reply)
    assert talk.outbound(reply).send_state == "sending"
    assert talk.dispatch()[1] == []
    assert talk.outbound(reply).send_state == "sending"
    talk.age("outbound_messages", reply, claimed_at=121)
    assert talk.dispatch()[1] == []
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code) == ("unknown", "interrupted")
    assert isinstance(row.finished_at, datetime)
    assert len(talk.channel.calls) == 1


def test_a_reply_to_come_later(talk: World) -> None:
    reply = talk.reply()
    talk.age("outbound_messages", reply, not_before=-timedelta(minutes=5).total_seconds())
    assert talk.dispatch()[1] == []
    talk.send(reply)
    assert talk.outbound(reply).send_state == "queued"
