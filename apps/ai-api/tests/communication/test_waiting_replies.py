"""CM-M2 T1548 (FR-1544…FR-1546, FR-1549, SC-1505; specs/023 contracts/sending.md R1, D, E): the
facts as the database has them, and a reply that waits."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from app.domain.communication.events import Accepted, Rejected, Unknown
from app.domain.communication.policy import REPLACED
from sqlalchemy import Connection, text

from tests.communication.conftest import World
from tests.support import channel_rows
from tests.support.fake_channel import delivery, new_id, status

TOO_FAST = Rejected("131056", True, True, retry_after_s=64, waits="PAIR_RATE")
LIMIT = Rejected("131048", True, True, retry_after_s=3600, waits="THROUGHPUT")


def _decisions(world: World, reply: int) -> list[tuple[str, list[str]]]:
    rows = world.rows(
        "SELECT verdict, rule_codes FROM policy_decisions WHERE outbound_message_id = :o"
        " ORDER BY id", o=reply,
    )  # fmt: skip
    return [(row.verdict, list(row.rule_codes)) for row in rows]


def _waits_s(world: World, reply: int) -> float:
    return float(world.one(
        "SELECT extract(epoch FROM not_before - now()) FROM outbound_messages WHERE id = :o",
        o=reply,
    ))  # fmt: skip


def _asleep(world: World, reply: int) -> None:
    """Its pause is over."""
    world.rows("UPDATE outbound_messages SET not_before = now() WHERE id = :o", o=reply)


def _waba(world: World) -> int:
    return int(world.one(
        "SELECT whatsapp_account_id FROM channel_accounts WHERE id = :a", a=world.account
    ))  # fmt: skip


def _number(world: World, **values: Any) -> None:
    changes = ", ".join(f"{name} = :{name}" for name in values)
    world.rows(
        f"UPDATE meta_numbers SET {changes} WHERE external_id = :e", e=world.external_id, **values
    )


def _somebody(world: World) -> int:
    """Another customer, who wrote a week ago. Returns their conversation."""
    world.person = {"wa_bsuid": new_id("SA")}
    world.write(ago=timedelta(days=7))
    return world.conversation


# --- The facts ---


def _suspended(conn: Connection, waba: int) -> None:
    channel_rows.suspend(conn, waba)


def _account_blocked(conn: Connection, waba: int) -> None:
    conn.execute(
        text("""
        INSERT INTO meta_connection_state (tenant_id, connection_id, tried_code, blocked_reason,
                                           blocked_since)
        SELECT tenant_id, id, 'account_restricted', 'account_restricted', now()
        FROM whatsapp_connections WHERE whatsapp_account_id = :w
        """),
        {"w": waba},
    )


def _number_blocked(conn: Connection, waba: int) -> None:
    conn.execute(
        text("""
        UPDATE meta_numbers SET blocked_reason = 'number_blocked', blocked_since = now()
        WHERE whatsapp_account_id = :w
        """),
        {"w": waba},
    )


def _number_gone(conn: Connection, waba: int) -> None:
    conn.execute(
        text("UPDATE meta_numbers SET listed = false WHERE whatsapp_account_id = :w"), {"w": waba}
    )


@pytest.mark.parametrize(
    ("change", "rule"),
    [
        (_account_blocked, "META_BLOCKED"),
        (_number_blocked, "META_BLOCKED"),
        (_number_gone, "META_BLOCKED"),
    ],
)
def test_what_meta_blocks(
    world: World, change: Callable[[Connection, int], None], rule: str
) -> None:
    """A7: a person's switches stay as they are."""
    world.write()
    reply = world.reply()
    with world.migrator.begin() as conn:
        change(conn, _waba(world))
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.error_code, row.attempts) == ("blocked", rule, 0)
    account = world.one("SELECT status, sending_enabled FROM channel_accounts")
    assert tuple(account) == ("active", True)
    assert world.channel.calls == []


def test_an_account_that_was_suspended_here(world: World) -> None:
    world.write()
    reply = world.reply()
    with world.migrator.begin() as conn:
        _suspended(conn, _waba(world))
    world.send(reply)
    assert _decisions(world, reply) == [("deny", ["ACCOUNT"])]


def test_a_template_that_changed_meanwhile(world: World) -> None:
    """D-CM-33: the reply names the version that its author saw."""
    world.write(ago=timedelta(days=2))
    template = world.template()
    good, late = (world.reply(kind="template", template=template) for _ in range(2))
    world.send(good)
    assert world.outbound(good).send_state == "accepted"
    world.rows("UPDATE message_templates SET replaced_at = now() WHERE id = :i", i=template)
    world.send(late)
    assert world.outbound(late).error_code == "TEMPLATE_VALID"
    facts = world.one("SELECT facts FROM policy_decisions ORDER BY id DESC LIMIT 1")
    assert facts["template_status"] == REPLACED


def test_a_template_of_another_account(world: World) -> None:
    world.write(ago=timedelta(days=2))
    template = world.template()
    with world.migrator.begin() as conn:
        other = channel_rows.add_waba(conn, world.tenant)
        conn.execute(
            text("UPDATE message_templates SET whatsapp_account_id = :w WHERE id = :i"),
            {"w": other, "i": template},
        )
    reply = world.reply(kind="template", template=template)
    world.send(reply)
    assert _decisions(world, reply) == [("deny", ["TEMPLATE_VALID"])]


def test_a_template_without_its_values(world: World) -> None:
    """P2. No value is in the decision (F2)."""
    world.write(ago=timedelta(days=2))
    parts = [{"type": "BODY", "text": "Dear {{1}}, {{2}} starts."}]
    template = world.template(components=parts)
    bad = world.reply(kind="template", template=template, params={"body": ["Private-Sara"]})
    world.send(bad)
    assert world.outbound(bad).error_code == "TEMPLATE_VALID"
    params = {"body": ["Private-Sara", "Private-Course"]}
    good = world.reply(kind="template", template=template, params=params)
    world.send(good)
    assert world.outbound(good).send_state == "accepted"
    kept = world.one("SELECT string_agg(facts::text, ' ') FROM policy_decisions")
    assert "Private" not in kept


def test_marketing_from_a_number_of_low_quality(world: World) -> None:
    world.write()
    contact = world.one("SELECT max(id) FROM contacts")
    world.call(
        "record_consent(:t, :k, :a, 'marketing', 'opt_in', 'form', 'form:1', now())",
        k=contact, a=world.account,
    )  # fmt: skip
    _number(world, quality="RED")
    reply = world.reply(
        kind="template", template=world.template("marketing"), purpose="marketing"
    )
    world.send(reply)
    assert _decisions(world, reply) == [("deny", ["QUALITY"])]
    service = world.reply()
    world.send(service)
    assert world.outbound(service).send_state == "accepted"


# --- P6 ---


def test_the_forty_sixth_message_to_one_person(world: World) -> None:
    """D2: until the first of the 45 is 270 seconds old, and no longer."""
    world.write()
    sent = [world.reply(str(number)) for number in range(45)]
    for reply in sent:
        world.send(reply)
    assert len(world.channel.calls) == 45
    world.age("outbound_messages", sent[0], claimed_at=200)
    reply = world.reply("one more")
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.waiting_rule, row.attempts) == ("queued", "PAIR_RATE", 0)
    assert row.waiting_since is not None and row.dispatched_at is None
    assert 60 < _waits_s(world, reply) <= 71
    assert _decisions(world, reply) == [("defer", ["PAIR_RATE"])]

    # Not before, and D4: the same answer is written down once.
    assert world.dispatch()[1] == []
    _asleep(world, reply)
    assert world.dispatch()[1] == [(1, reply)]
    world.send(reply)
    assert _decisions(world, reply) == [("defer", ["PAIR_RATE"])]

    world.age("outbound_messages", sent[0], claimed_at=80)
    _asleep(world, reply)
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.waiting_rule, row.waiting_since) == ("accepted", None, None)
    assert row.attempts == 1
    assert _decisions(world, reply)[-1] == ("allow", [])


def test_another_person_does_not_wait_for_them(world: World) -> None:
    world.write()
    for number in range(45):
        world.send(world.reply(str(number)))
    first = world.conversation
    _somebody(world)
    world.write()
    assert world.conversation != first
    reply = world.reply()
    world.send(reply)
    assert world.outbound(reply).send_state == "accepted"


# --- P8 ---


def test_the_limit_of_people(world: World) -> None:
    """R6, P8: people, not messages, over 24 hours, and only outside the window."""
    _number(world, unlimited=False, people_limit=2)
    template = world.template()

    def write_to(conversation: int) -> int:
        reply = world.reply(kind="template", template=template, conversation=conversation)
        world.send(reply)
        return reply

    first, second, third = (_somebody(world) for _ in range(3))
    replies = [write_to(first), write_to(first), write_to(second)]
    assert {world.outbound(reply).send_state for reply in replies} == {"accepted"}
    assert {world.outbound(reply).outside_window for reply in replies} == {True}
    waiting = write_to(third)
    row = world.outbound(waiting)
    assert (row.send_state, row.waiting_rule) == ("queued", "PORTFOLIO_LIMIT")
    assert 590 < _waits_s(world, waiting) <= 600
    # Somebody who has a place today keeps it, and who writes to us needs none.
    assert world.outbound(write_to(first)).send_state == "accepted"
    world.write()
    _asleep(world, waiting)
    world.send(waiting)
    row = world.outbound(waiting)
    assert (row.send_state, row.outside_window) == ("accepted", False)


def test_a_place_is_free_after_a_day(world: World) -> None:
    _number(world, unlimited=False, people_limit=1)
    template = world.template()
    first, second = _somebody(world), _somebody(world)
    reply = world.reply(kind="template", template=template, conversation=first)
    world.send(reply)
    waiting = world.reply(kind="template", template=template, conversation=second)
    world.send(waiting)
    assert world.outbound(waiting).waiting_rule == "PORTFOLIO_LIMIT"
    world.age("outbound_messages", reply, claimed_at=86_401)
    _asleep(world, waiting)
    world.send(waiting)
    assert world.outbound(waiting).send_state == "accepted"


@pytest.mark.parametrize("unlimited", [True, False])
def test_no_limit_and_one_that_nobody_told_us(world: World, unlimited: bool) -> None:
    _number(world, unlimited=unlimited, people_limit=None)
    template = world.template()
    for _ in range(3):
        reply = world.reply(kind="template", template=template, conversation=_somebody(world))
        world.send(reply)
        assert world.outbound(reply).send_state == "accepted"


# --- What Meta says ---


@pytest.mark.parametrize(
    ("answer", "seconds"), [(TOO_FAST, 64), (LIMIT, 3600)], ids=["too fast", "limit"]
)
def test_meta_asks_us_to_wait(world: World, answer: Rejected, seconds: int) -> None:
    """D1: it is no try, however often it happens."""
    world.write()
    world.channel.outcomes = [answer] * 8
    reply = world.reply()
    since = None
    for _ in range(8):
        world.send(reply)
        row = world.outbound(reply)
        assert (row.send_state, row.attempts, row.error_code) == ("queued", 0, answer.code)
        assert row.waiting_rule == answer.waits and row.dispatched_at is None
        assert since in (None, row.waiting_since)  # From the first time on.
        since = row.waiting_since
        assert seconds - 5 < _waits_s(world, reply) <= seconds
        _asleep(world, reply)
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.attempts, row.waiting_rule) == ("accepted", 1, None)
    assert row.error_code is None


def test_who_waits_keeps_the_order(world: World) -> None:
    """D1, O3."""
    world.write()
    world.channel.outcomes = [TOO_FAST]
    first, second = world.reply("1"), world.reply("2")
    assert world.send(first) is None
    assert world.dispatch()[1] == []
    world.send(second)
    assert world.outbound(second).send_state == "queued"
    _asleep(world, first)
    assert world.send(first) == second
    world.send(second)
    assert [call.text for call in world.channel.calls] == ["1", "1", "2"]


def test_nobody_waits_longer_than_a_day(world: World) -> None:
    """D3, for Meta's answer and for a rule of ours."""
    world.write()
    world.channel.outcomes = [LIMIT, LIMIT]
    reply = world.reply()
    world.send(reply)
    world.age("outbound_messages", reply, waiting_since=86_401)
    _asleep(world, reply)
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.error_code) == ("blocked", "THROUGHPUT")
    assert row.finished_at is not None and row.waiting_rule is None

    _number(world, unlimited=False, people_limit=0)
    late = world.reply(kind="template", template=world.template(), conversation=_somebody(world))
    world.send(late)
    world.age("outbound_messages", late, waiting_since=86_401)
    _asleep(world, late)
    world.send(late)
    row = world.outbound(late)
    assert (row.send_state, row.error_code) == ("blocked", "PORTFOLIO_LIMIT")
    rule = ["PORTFOLIO_LIMIT"]
    assert _decisions(world, late) == [("defer", rule), ("deny", rule)]


def test_a_failure_after_the_wait_starts_a_new_one(world: World) -> None:
    """The day of waiting is not carried on by a try that failed for another reason."""
    world.write()
    world.channel.outcomes = [LIMIT, Rejected("131016", True, True)]
    reply = world.reply()
    world.send(reply)
    _asleep(world, reply)
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.attempts) == ("queued", 1)
    assert (row.waiting_rule, row.waiting_since) == (None, None)


def test_switching_off_stops_what_waits(world: World) -> None:
    """FR-1515."""
    world.write()
    world.channel.outcomes = [TOO_FAST]
    reply = world.reply()
    world.send(reply)
    world.rows("UPDATE channel_accounts SET sending_enabled = false")
    _asleep(world, reply)
    world.send(reply)
    row = world.outbound(reply)
    assert (row.send_state, row.error_code, row.waiting_rule) == ("blocked", "ACCOUNT", None)
    assert len(world.channel.calls) == 1


def test_a_worker_that_died_while_it_sent(world: World) -> None:
    """It waited before. Its outcome is unknown now, and nothing waits any more."""
    world.write()
    world.channel.outcomes = [TOO_FAST]
    reply = world.reply()
    world.send(reply)
    world.rows(
        "UPDATE outbound_messages SET send_state = 'sending', claimed_at = now(), attempts = 1"
    )
    world.age("outbound_messages", reply, claimed_at=121)
    world.dispatch()
    row = world.outbound(reply)
    assert (row.send_state, row.waiting_rule) == ("unknown", None)


# --- What a refusal is a reason for ---


@pytest.fixture
def ready(world: World) -> World:
    """With a token, so that somebody can ask Meta."""
    with world.migrator.begin() as conn:
        token = channel_rows.add_token(conn, world.tenant, world.meta_app)
        channel_rows.add_secret(conn, "access_token", "token", token=token, tenant=world.tenant)
        channel_rows.add_secret(conn, "app_secret", "secret", app=world.meta_app)
        conn.execute(text("UPDATE whatsapp_connections SET token_id = :k"), {"k": token})
    world.channel.reasons = {
        "190": "ask_connection", "132001": "ask_templates", "131042": "payment",
    }  # fmt: skip
    return world


def _asked(world: World) -> list[str]:
    return [row.kind for row in world.rows("SELECT kind FROM meta_questions ORDER BY id")]


@pytest.mark.parametrize("late", [False, True], ids=["in the answer", "in a late status"])
@pytest.mark.parametrize(
    ("code", "kinds"), [("190", ["connection"]), ("132001", ["templates"]), ("131026", [])]
)
def test_a_refusal_asks_meta(ready: World, code: str, kinds: list[str], late: bool) -> None:
    """E4: the same code, whenever it comes."""
    _refused(ready, code, late)
    assert _asked(ready) == kinds


@pytest.mark.parametrize("late", [False, True], ids=["in the answer", "in a late status"])
def test_nobody_pays(ready: World, late: bool) -> None:
    ready.rows(
        "INSERT INTO meta_connection_state (tenant_id, connection_id, tried_code, tried_at)"
        " SELECT tenant_id, id, 'ok', now() FROM whatsapp_connections"
    )
    _refused(ready, "131042", late)
    since = ready.one("SELECT payment_needed_since FROM meta_connection_state")
    assert since is not None and _asked(ready) == []
    _refused(ready, "131042", late)
    assert ready.one("SELECT payment_needed_since FROM meta_connection_state") == since


def _refused(world: World, code: str, late: bool) -> None:
    world.write()
    number = new_id("wamid")
    world.channel.outcomes = [Accepted(number) if late else Rejected(code, False, True)]
    reply = world.reply()
    world.send(reply)
    if late:
        assert world.outbound(reply).send_state == "accepted"
        failed = status(number, "failed", error=code)
        world.process(world.record(delivery(world.external_id, failed)))


def test_an_unknown_outcome_asks_nothing(ready: World) -> None:
    ready.write()
    ready.channel.outcomes = [Unknown("190")]
    ready.send(ready.reply())
    assert _asked(ready) == []


# --- O5: how much of one organisation leaves at a time ---


def test_two_replies_of_an_organisation_at_a_time(world: World, second: World) -> None:
    """A silent Meta holds each call for 30 seconds, and all organisations share the workers."""
    replies = []
    for _ in range(4):
        _somebody(world)
        world.write()
        replies.append(world.reply())
    second.write()
    theirs = second.reply()
    assert world.dispatch()[1] == [(1, replies[0]), (1, replies[1]), (second.tenant, theirs)]
    assert world.dispatch()[1] == []
    # Whoever is ready brings the next one at once.
    assert world.send(replies[0]) == replies[2]
    assert world.send(replies[1]) == replies[3]
    assert world.send(replies[2]) is None
