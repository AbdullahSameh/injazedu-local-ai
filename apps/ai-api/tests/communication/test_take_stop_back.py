"""A stop that is taken back: the customer asked for messages again, or a colleague had misread them
(FR-1643…FR-1645, EC-13; specs/024 contracts/working-together.md O, D-CM-104, D-CM-115)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from app.domain.communication.keywords import STOP_QUESTION
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World, add_agent
from tests.communication.test_stop_and_start import Two, _leaves
from tests.communication.test_stop_and_start import two as two
from tests.support.fake_channel import message, offers, reaction

EVERYTHING = ("service", "utility", "marketing")
OFFERS = ("marketing",)


def _write(world: World, words: str = "hello", *, ago: float) -> int:
    """Minutes. Gives our own number of the message."""
    number = world.write(words, ago=timedelta(minutes=ago))
    return int(world.one("SELECT id FROM messages WHERE provider_message_id = :p", p=number))


def _record(panel: World, said: int, purposes: tuple[str, ...], by: int | None = None) -> None:
    """O2: what the page will do for a colleague."""
    row = panel.rows(
        "SELECT m.conversation_id, m.provider_ts, m.channel_account_id, i.contact_id"
        " FROM messages m JOIN conversations c ON c.id = m.conversation_id"
        " JOIN channel_threads t ON t.id = c.thread_id"
        " JOIN contact_identities i ON i.id = t.contact_identity_id WHERE m.id = :m",
        m=said,
    )[0]
    for purpose in purposes:
        panel.call(
            "record_consent(:t, :k, :a, :p, 'opt_out', 'agent', :e, :at, :u, :c)",
            k=row.contact_id, a=row.channel_account_id, p=purpose, e=f"message:{said}",
            at=row.provider_ts, u=by or panel.agent, c=row.conversation_id,
        )  # fmt: skip


def _back(panel: World, said: int, by: int | None = None, conversation: int | None = None) -> str:
    conversation = conversation or panel.one(
        "SELECT conversation_id FROM messages WHERE id = :m", m=said
    )
    ((how,),) = panel.call(
        "take_stop_back(:t, :c, :m, :u)", c=conversation, m=said, u=by or panel.agent
    )
    return str(how)


def _state(world: World, conversation: int | None = None) -> dict[str, str]:
    contact, account = world.one(
        "SELECT i.contact_id, t.channel_account_id FROM conversations c"
        " JOIN channel_threads t ON t.id = c.thread_id"
        " JOIN contact_identities i ON i.id = t.contact_identity_id WHERE c.id = :c",
        c=conversation or world.conversation,
    )
    rows = world.call("contact_consent_state(:t, :c, :a)", c=contact, a=account)
    return {row.purpose: row.action for row in rows}


def _refused(world: World, panel: World, said: int, code: str) -> None:
    """And nothing is written."""
    before = world.count("contact_consents"), world.count("conversation_events")
    with pytest.raises(DBAPIError, match=code):
        _back(panel, said)
    assert (world.count("contact_consents"), world.count("conversation_events")) == before


# --- They asked for messages again ---


def test_a_later_message_opens_all_but_offers(world: World, panel: World) -> None:
    """O4, first row; 020 EC-4. It counts from the message, and names it and the person."""
    _write(world, "stop all", ago=9)
    asked = _write(world, "please write to me again", ago=5)
    assert _back(panel, asked) == "asked"
    assert _state(world) == {"service": "opt_in", "utility": "opt_in", "marketing": "opt_out"}
    written = world.rows("SELECT * FROM contact_consents WHERE action = 'opt_in'")
    at = world.one("SELECT provider_ts FROM messages WHERE id = :m", m=asked)
    assert {(c.source, c.evidence_ref, c.occurred_at, c.recorded_by_user_id) for c in written} == {
        ("agent", f"message:{asked}", at, panel.agent)
    }
    events = world.rows(
        "SELECT * FROM conversation_events WHERE kind = 'consent_recorded' AND actor_kind = 'user'"
    )
    assert [(e.actor_user_id, e.payload["action"]) for e in events] == [(panel.agent, "opt_in")] * 2
    assert _leaves(world, kind="template")
    assert not _leaves(world, kind="template", purpose="marketing")


def test_a_message_from_before_the_stop_is_no_reason(world: World, panel: World) -> None:
    before = _write(world, "I like your messages", ago=9)
    stop = _write(world, "stop all", ago=5)
    # The stop is the customer's own, so not even its own message ends it.
    for said in (before, stop):
        _refused(world, panel, said, "not_after_the_stop")
    assert _state(world) == dict.fromkeys(EVERYTHING, "opt_out")


def test_there_is_no_stop_to_take_back(world: World, panel: World) -> None:
    """Offers alone need an agreement (O5), and "asked" would change nothing for them."""
    first = _write(world, ago=9)
    _refused(world, panel, first, "no_stop")
    _write(world, "stop offers", ago=5)
    later = _write(world, ago=3)
    _refused(world, panel, later, "no_stop")
    _write(world, "stop all", ago=2)
    assert _back(panel, _write(world, ago=1)) == "asked"
    _refused(world, panel, later, "no_stop")


def test_only_a_message_of_the_customer_in_this_conversation(
    world: World, second: World, panel: World
) -> None:
    number = world.write("stop all", ago=timedelta(minutes=9))
    here = world.conversation
    world.receive(reaction(number, "👍"))
    a_reaction = world.one("SELECT id FROM messages WHERE kind = 'reaction'")
    reply = world.reply(origin="system")
    world.send(reply)
    ours = world.one("SELECT id FROM messages WHERE outbound_message_id = :o", o=reply)
    world.person = {"wa_bsuid": "SA.other"}
    elsewhere, theirs = _write(world, ago=5), _write(second, ago=5)
    for wrong in (a_reaction, ours, elsewhere, theirs, 0):
        with pytest.raises(DBAPIError, match="message_not_here"):
            _back(panel, wrong, conversation=here)
    stranger = add_agent(world.migrator, world.tenant, member=False)
    with pytest.raises(DBAPIError, match="not_a_member"):
        _back(panel, elsewhere, stranger)


# --- A colleague had misread them ---


@pytest.mark.parametrize("purposes", [OFFERS, EVERYTHING], ids=["offers", "everything"])
def test_a_mistake_is_as_if_nothing_was_said(
    world: World, panel: World, purposes: tuple[str, ...]
) -> None:
    """O4, second row, D-CM-104. Only what was stopped with this message. No agreement to offers is
    invented (F187)."""
    misread = _write(world, "don't stop, please", ago=5)
    _record(panel, misread, purposes)
    boss = add_agent(world.migrator, world.tenant)
    assert _back(panel, misread, boss) == "mistake"
    assert _state(world) == dict.fromkeys(purposes, "cleared")
    # US5, scenario 3: both, with their names.
    told = world.rows(
        "SELECT * FROM conversation_events WHERE kind = 'consent_recorded' ORDER BY id"
    )
    assert [(e.actor_user_id, e.payload["action"]) for e in told] == [
        *[(panel.agent, "opt_out")] * len(purposes), *[(boss, "cleared")] * len(purposes),
    ]  # fmt: skip
    # O6: a reply is free, and an offer needs an agreement.
    assert _leaves(world)
    assert _leaves(world, kind="template")
    assert not _leaves(world, kind="template", purpose="marketing")
    assert world.rows("SELECT rule_codes FROM policy_decisions ORDER BY id DESC LIMIT 1") == [
        (["OPT_IN"],)
    ]
    _refused(world, panel, misread, "no_stop")


def test_an_agreement_of_before_does_not_come_back(world: World, panel: World) -> None:
    """The page says so: "Offers need a new agreement." """
    misread = _write(world, ago=5)
    contact = world.one("SELECT id FROM contacts")
    world.call(
        "record_consent(:t, :c, :a, 'marketing', 'opt_in', 'form', 'form:1',"
        " now() - interval '9 minutes')",
        c=contact, a=world.account,
    )  # fmt: skip
    assert _leaves(world, kind="template", purpose="marketing")
    _record(panel, misread, OFFERS)
    assert _back(panel, misread) == "mistake"
    assert not _leaves(world, kind="template", purpose="marketing")


def test_a_new_stop_stops_and_is_asked_about_again(world: World, panel: World) -> None:
    """T1712: after a stop that was taken back, nothing had been said."""
    _write(world, "STOP", ago=30)
    questions = "SELECT * FROM outbound_messages WHERE origin = 'system' ORDER BY id"
    assert [row.body for row in world.rows(questions)] == [STOP_QUESTION]
    world.send(world.rows(questions)[0].id)
    # They answer that all is well, a colleague reads a stop into it, and another one sees it.
    _write(world, "start offers", ago=25)
    misread = _write(world, "no don't stop", ago=20)
    _record(panel, misread, EVERYTHING)
    assert _back(panel, misread) == "mistake"
    _write(world, "STOP", ago=5)
    assert _state(world) == {
        "service": "cleared", "utility": "cleared", "marketing": "opt_out",
    }  # fmt: skip
    assert len(world.rows(questions)) == 2


# --- What the customer stopped is theirs (D-CM-115) ---


def test_their_own_stop_stands_beside_a_mistake(world: World, panel: World) -> None:
    """They stopped everything, wrote again, and a colleague recorded the same once more. Taking the
    colleague's back must not end theirs."""
    _write(world, "stop all", ago=9)
    misread = _write(world, "when does it begin?", ago=5)
    _record(panel, misread, EVERYTHING)
    _refused(world, panel, misread, "not_after_the_stop")
    assert _state(world) == dict.fromkeys(EVERYTHING, "opt_out")
    # What they write afterwards ends it.
    assert _back(panel, _write(world, "write to me again", ago=1)) == "asked"


def test_their_own_stop_of_offers_stays(world: World, panel: World) -> None:
    """The same with a part of it: they stopped offers, and the colleague everything."""
    _write(world, "stop offers", ago=9)
    misread = _write(world, "when does it begin?", ago=5)
    _record(panel, misread, EVERYTHING)
    assert _back(panel, misread) == "mistake"
    assert _state(world) == {
        "service": "cleared", "utility": "cleared", "marketing": "opt_out",
    }  # fmt: skip


@pytest.mark.parametrize("by", ["a word", "the setting in WhatsApp"])
def test_a_stop_that_arrives_late_still_holds(world: World, panel: World, by: str) -> None:
    """Written after the misread message and before it was taken back, and delivered after that."""
    misread = _write(world, "hello", ago=9)
    _record(panel, misread, OFFERS)
    at = world.one("SELECT now()") - timedelta(minutes=5)
    assert _back(panel, misread) == "mistake"
    world.receive(
        message(world.person, "stop offers", when=at) if by == "a word"
        else offers(world.person, stopped=True, when=at)
    )  # fmt: skip
    assert _state(world) == {"marketing": "opt_out"}


# --- One person on two numbers ---


@pytest.mark.parametrize("first", [0, 1])
def test_a_mistake_is_gone_on_every_number(two: Two, panel: World, first: int) -> None:
    """D-CM-104: a stop holds for the person, and so does the word that it was none."""
    other = 1 - first
    two.writes(other, ago=9)
    two.writes(first, ago=5)
    misread = two.world.one("SELECT max(id) FROM messages")
    _record(panel, misread, EVERYTHING)
    for which in (0, 1):
        assert not two.leaves(which, kind="template")
    assert _back(panel, misread) == "mistake"
    for which in (0, 1):
        assert _state(two.world, two.conversation(which)) == dict.fromkeys(EVERYTHING, "cleared")
        assert two.leaves(which)
        assert two.leaves(which, kind="template")
        assert not two.leaves(which, kind="template", purpose="marketing")


def test_it_may_be_taken_back_from_the_other_number(two: Two, panel: World) -> None:
    """They stopped on one number and asked again on the other one."""
    two.writes(0, "stop all", ago=9)
    two.writes(1, "write to me again", ago=5)
    assert _back(panel, two.world.one("SELECT max(id) FROM messages")) == "asked"
    for which in (0, 1):
        assert two.leaves(which, kind="template")


def test_the_history_says_how_it_came_about(world: World, panel: World) -> None:
    """FR-1643: what the page will read, with the panel's login."""
    _write(world, "stop offers", ago=9)
    recorded = _write(world, "and nothing else either", ago=5)
    _record(panel, recorded, ("service",))
    contact = world.one("SELECT id FROM contacts")
    rows: list[Any] = panel.call(
        "contact_consent_history(:t, :c, :a) ORDER BY id", c=contact, a=panel.account
    )
    assert [(r.purpose, r.action, r.source, r.recorded_by_user_id) for r in rows] == [
        ("marketing", "opt_out", "keyword", None), ("service", "opt_out", "agent", panel.agent),
    ]  # fmt: skip
