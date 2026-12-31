"""Stop means stop (CM-M1-A8; FR-1226…FR-1228; specs/020 spec US4, contracts/messaging-policy.md R2,
K3–K6).

Amended by CM-M2 (2026-12-30), FR-1530, 023 contracts/receiving.md S: a stop holds on every number
of the organisation.
Amended by CM-M2 (2026-12-31), FR-1563…FR-1566, K8…K12: what a stop stops. A bare "STOP" stops the
offers and is asked about; the tests of a stop of everything say "stop all"."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.domain.communication.keywords import STOP_QUESTION

from tests.communication.conftest import World, add_account
from tests.support.fake_channel import (
    delivery,
    identity_change,
    message,
    offers,
    reaction,
)


def _current(world: World) -> dict[str, str]:
    return {row.purpose: row.action for row in world.rows("SELECT * FROM contact_consent_current")}


def _leaves(world: World, **kwargs: Any) -> bool:
    if kwargs.get("kind") == "template":
        # Of the kind that fits the purpose, so that only a stop or a missing permission says no.
        marketing = kwargs.get("purpose") == "marketing"
        kwargs["template"] = world.template("marketing" if marketing else "utility")
    reply = world.reply(**kwargs)
    world.send(reply)
    return world.outbound(reply).send_state == "accepted"


STOPPED = {"service": "opt_out", "utility": "opt_out", "marketing": "opt_out"}


@pytest.mark.parametrize("word", ["STOP ALL", "إيقاف الكل", "إيقاف الرسائل"])
def test_a_stop_is_stored_with_its_message_and_holds_at_once(world: World, word: str) -> None:
    """A8, FR-1227."""
    world.write(ago=timedelta(minutes=1))
    assert _leaves(world, kind="template")
    event = world.receive(message(world.person, word))

    stop = world.rows("SELECT * FROM messages WHERE text = :w", w=word)[0]
    consents = world.rows("SELECT * FROM contact_consents ORDER BY id")
    assert _current(world) == STOPPED
    assert {(c.source, c.evidence_ref, c.occurred_at) for c in consents} == {
        ("keyword", f"message:{stop.id}", stop.provider_ts)
    }
    assert world.event(event).state == "processed"
    recorded = world.rows("SELECT * FROM conversation_events WHERE kind = 'consent_recorded'")
    assert [row.payload["action"] for row in recorded] == ["opt_out"] * 3
    # K6: a person still sees it.
    assert world.one("SELECT status FROM conversations") == "open"

    assert not _leaves(world, kind="template")
    assert not _leaves(world)


def test_a_sentence_with_the_word_is_no_stop(world: World) -> None:
    world.write("أريد إيقاف الاشتراك في الدورة")
    assert world.count("contact_consents") == 0
    assert _leaves(world)


def test_after_a_stop_a_new_message_lets_a_person_answer(world: World) -> None:
    """US4, scenario 3; EC-2."""
    world.write("stop all", ago=timedelta(days=7))
    assert not _leaves(world)
    world.write("متى تبدأ الدورة؟")
    assert _leaves(world)
    assert not _leaves(world, kind="template")
    assert not _leaves(world, origin="ai_auto")
    # A second stop closes it again.
    world.write("stop all")
    assert not _leaves(world)


def test_a_reaction_is_not_writing_again(world: World) -> None:
    number = world.write(ago=timedelta(minutes=9))
    world.write("stop all", ago=timedelta(minutes=5))
    world.receive(reaction(number, "👍"))
    assert not _leaves(world)


@pytest.mark.parametrize("word", ["START", "استئناف"])
def test_a_start_gives_back_all_but_marketing(world: World, word: str) -> None:
    """US4, scenario 4; EC-4."""
    world.write("stop all", ago=timedelta(minutes=5))
    world.write(word)
    assert _current(world) == {
        "service": "opt_in", "utility": "opt_in", "marketing": "opt_out",
    }  # fmt: skip
    assert _leaves(world, kind="template", purpose="utility")
    assert not _leaves(world, kind="template", purpose="marketing")


def test_never_is_not_a_start(world: World) -> None:
    world.write("stop all", ago=timedelta(minutes=5))
    world.write("أبدًا")
    assert _current(world) == STOPPED


def test_a_start_without_a_stop_says_nothing(world: World) -> None:
    world.write("START")
    assert world.count("contact_consents") == 0


def test_a_start_that_is_older_than_the_stop(world: World) -> None:
    """US4, scenario 5: it was written before the stop, and arrives after it."""
    world.write("stop all", ago=timedelta(minutes=5))
    world.write("START", ago=timedelta(minutes=10))
    assert _current(world) == STOPPED


def test_a_stop_as_the_first_message(world: World) -> None:
    world.write("stop all", ago=timedelta(minutes=5))
    assert (world.count("contacts"), world.count("conversations")) == (1, 1)
    assert _current(world) == STOPPED
    assert not _leaves(world)


def test_the_same_stop_three_times_is_one(world: World) -> None:
    item = message(world.person, "stop all")
    for _ in range(3):
        world.receive(item, message(world.person, "something else"))
    assert world.count("contact_consents") == 3  # One for each purpose.


def test_a_stop_and_its_message_are_stored_together_or_not_at_all(world: World) -> None:
    event = world.record(
        delivery(world.external_id, message(world.person, "stop all"), message({"martian": "x"}))
    )
    world.process(event)
    assert (world.count("messages"), world.count("contact_consents")) == (0, 0)


@pytest.mark.parametrize("kind", ["image", "document"])
def test_a_caption_is_no_word(world: World, kind: str) -> None:
    """K3."""
    world.write("stop all", kind=kind)
    world.write("STOP", kind=kind)
    assert world.count("contact_consents") == world.count("outbound_messages") == 0


def test_a_stop_is_only_for_the_person_who_wrote_it(world: World, second: World) -> None:
    world.write("stop all")
    second.write()
    assert _leaves(second)
    world.person = {"wa_bsuid": "SA.neighbour"}
    world.write()
    assert _leaves(world)


def test_one_confirmation_and_no_second(world: World) -> None:
    """EC-2. No milestone before CM-M4 sends one."""
    world.write("stop all", ago=timedelta(minutes=1))
    assert _leaves(world, origin="system")
    assert not _leaves(world, origin="system")
    world.write("stop all")  # Another stop may be confirmed too.
    assert _leaves(world, origin="system")


# --- One person on two numbers of the organisation (CM-M2, SC-1513) ---


@dataclass
class Two:
    """The same person writes to both numbers, so there are two contacts."""

    world: World
    here: tuple[int, str]
    there: tuple[int, str]
    persons: tuple[dict[str, str], dict[str, str]]

    def on(self, number: tuple[int, str], person: dict[str, str]) -> World:
        self.world.account, self.world.external_id = number
        self.world.person = person
        return self.world

    def writes(self, which: int, words: str = "hello", *, ago: int = 0) -> None:
        number = (self.here, self.there)[which]
        self.on(number, self.persons[which]).write(words, ago=timedelta(minutes=ago))

    def conversation(self, which: int) -> int:
        return int(
            self.world.one(
                """
                SELECT max(c.id) FROM conversations c JOIN channel_threads t ON t.id = c.thread_id
                WHERE t.channel_account_id = :a
                """,
                a=(self.here, self.there)[which][0],
            )
        )

    def leaves(self, which: int, **kwargs: Any) -> bool:
        self.on((self.here, self.there)[which], self.persons[which])
        return _leaves(self.world, conversation=self.conversation(which), **kwargs)


SAME = {
    "by their id": ({"wa_bsuid": "SA.1", "wa_id": "9665001"}, {"wa_bsuid": "SA.1"}),
    "by their number": ({"wa_bsuid": "SA.1", "wa_id": "9665001"}, {"wa_id": "9665001"}),
}


@pytest.fixture(params=SAME.values(), ids=SAME)
def two(world: World, request: pytest.FixtureRequest) -> Two:
    here = (world.account, world.external_id)
    return Two(world, here, add_account(world.migrator, world.tenant), request.param)


def test_a_stop_on_one_number_holds_on_the_other(two: Two) -> None:
    for which in (0, 1):
        two.writes(which, ago=9)
        assert two.leaves(which, kind="template")
    two.writes(0, "stop all", ago=5)
    assert two.world.count("contacts") == 2
    for which in (0, 1):
        assert not two.leaves(which, kind="template")
        assert not two.leaves(which)
    # EC-2, for the number they wrote to since.
    two.writes(1, ago=3)
    assert two.leaves(1)
    assert not two.leaves(0)


def test_a_start_on_the_other_number_gives_it_back(two: Two) -> None:
    two.writes(0, "stop all", ago=9)
    two.writes(1, "START", ago=5)
    for which in (0, 1):
        assert two.leaves(which, kind="template", purpose="utility")
        assert not two.leaves(which, kind="template", purpose="marketing")


def test_the_stop_is_confirmed_once_and_where_it_came(two: Two) -> None:
    """S6."""
    two.writes(1, ago=9)
    two.writes(0, "stop all", ago=5)
    assert not two.leaves(1, origin="system")
    assert two.leaves(0, origin="system")
    assert not two.leaves(0, origin="system")
    assert not two.leaves(1, origin="system")


def test_a_consent_to_marketing_is_for_one_number(two: Two) -> None:
    """S3: a permission is for the number that got it. A stop is for all."""
    for which in (0, 1):
        two.writes(which, ago=9)
    contact = two.world.one(
        "SELECT i.contact_id FROM contact_identities i WHERE i.channel_account_id = :a LIMIT 1",
        a=two.here[0],
    )
    two.world.call(
        "record_consent(:t, :c, :a, 'marketing', 'opt_in', 'agent', 'form:1',"
        " now() - interval '8 minutes', :u, NULL)",
        c=contact, a=two.here[0], u=two.world.agent,
    )  # fmt: skip
    assert two.leaves(0, kind="template", purpose="marketing")
    assert not two.leaves(1, kind="template", purpose="marketing")
    two.writes(1, "stop all", ago=5)
    assert not two.leaves(0, kind="template", purpose="marketing")


def test_a_number_that_went_to_somebody_else_joins_nobody(world: World) -> None:
    """S2: the new holder of a number is not stopped by the former one."""
    world.person = {"wa_bsuid": "SA.1", "wa_id": "9665001"}
    world.write("stop all", ago=timedelta(minutes=9))
    world.person = {"wa_bsuid": "SA.2", "wa_id": "9665001"}
    world.write(ago=timedelta(minutes=5))
    assert _leaves(world, kind="template")


def test_a_stop_follows_a_person_to_their_new_number(world: World) -> None:
    world.person = {"wa_bsuid": "SA.1", "wa_id": "9665001"}
    world.write("stop all", ago=timedelta(minutes=9))
    new = {"wa_bsuid": "SA.2", "wa_id": "9665002"}
    world.receive(identity_change(world.person, new))
    assert not _leaves(world, kind="template")


def test_another_organisation_is_not_stopped(world: World, second: World) -> None:
    person = {"wa_bsuid": "SA.1", "wa_id": "9665001"}
    world.person, second.person = person, person
    second.write(ago=timedelta(minutes=9))
    world.write("stop all")
    assert _leaves(second, kind="template")


# --- What a stop stops (CM-M2, SC-1517) ---

OFFERS_ONLY = {"marketing": "opt_out"}


def _agree(world: World, purpose: str = "marketing") -> None:
    """The customer wrote before, and agreed to offers."""
    world.write(ago=timedelta(minutes=20))
    world.call(
        "record_consent(:t, :c, :a, :purpose, 'opt_in', 'form', 'form:1',"
        " now() - interval '19 minutes')",
        c=world.one("SELECT max(id) FROM contacts"), a=world.account, purpose=purpose,
    )  # fmt: skip


def _questions(world: World) -> list[Any]:
    return world.rows("SELECT * FROM outbound_messages WHERE origin = 'system' ORDER BY id")


def _all_but_offers_leave(world: World) -> None:
    assert _leaves(world, kind="template", purpose="utility")
    assert _leaves(world)
    assert not _leaves(world, kind="template", purpose="marketing")


@pytest.mark.parametrize("word", ["Stop offers", "إيقاف العروض", "Stop promotions"])
def test_a_stop_of_offers_stops_nothing_else(world: World, word: str) -> None:
    """K8, FR-1563."""
    _agree(world)
    assert _leaves(world, kind="template", purpose="marketing")
    world.write(word)
    assert _current(world) == OFFERS_ONLY
    stop = world.rows("SELECT * FROM contact_consents ORDER BY id")[-1]
    written = world.one("SELECT id FROM messages WHERE text = :w", w=word)
    assert (stop.source, stop.evidence_ref) == ("keyword", f"message:{written}")
    assert not _questions(world)
    _all_but_offers_leave(world)


@pytest.mark.parametrize("word", ["STOP", "إيقاف", "unsubscribe", "Opt-out"])
def test_an_unclear_stop_stops_offers_and_asks(world: World, word: str) -> None:
    """K9, FR-1564."""
    _agree(world)
    world.write(word)
    assert _current(world) == OFFERS_ONLY
    (question,) = _questions(world)
    assert (question.kind, question.purpose, question.body) == ("text", "service", STOP_QUESTION)
    assert question.author_user_id is None
    # It leaves by itself, like any reply.
    assert world.dispatch()[1] == [(world.tenant, question.id)]
    world.send(question.id)
    assert world.outbound(question.id).send_state == "accepted"
    assert world.channel.calls[-1].text == STOP_QUESTION
    # No answer: that is how it stays.
    _all_but_offers_leave(world)


@pytest.mark.parametrize("answer", ["STOP", "إيقاف", "stop all", "إيقاف الكل"])
def test_the_answer_to_the_question_stops_everything(world: World, answer: str) -> None:
    world.write("STOP")
    world.send(_questions(world)[0].id)
    world.write(answer)
    assert _current(world) == STOPPED
    assert len(_questions(world)) == 1
    assert not _leaves(world)
    assert not _leaves(world, kind="template")


def test_another_answer_changes_nothing(world: World) -> None:
    world.write("STOP")
    world.send(_questions(world)[0].id)
    world.write("شكرًا")
    assert _current(world) == OFFERS_ONLY


def test_two_stops_before_the_question_leaves_are_one(world: World) -> None:
    """K10: nobody can answer what they have not seen."""
    world.receive(message(world.person, "STOP"), message(world.person, "STOP"))
    world.write("إيقاف")
    assert _current(world) == OFFERS_ONLY
    assert len(_questions(world)) == 1


def test_a_question_that_never_left_does_not_hold_a_stop_back(world: World) -> None:
    """K10: whoever says it twice and could not be asked, means it."""
    world.write("STOP")
    world.rows("UPDATE channel_accounts SET sending_enabled = false")
    world.send(_questions(world)[0].id)
    assert _questions(world)[0].send_state == "blocked"
    world.write("STOP")
    assert _current(world) == STOPPED


def test_a_clear_stop_takes_the_waiting_question_back(world: World) -> None:
    """K11: it says that some messages go on, which is not so any more."""
    world.write("STOP")
    world.write("stop all")
    (question,) = _questions(world)
    assert (question.send_state, question.finished_at is None) == ("cancelled", False)
    world.send(question.id)
    assert (world.dispatch()[1], world.channel.calls) == ([], [])


def test_a_question_that_is_being_sent_is_not_taken_back(world: World) -> None:
    """Between our look and our change, the sender may have taken it."""
    world.write("STOP")
    world.rows("UPDATE outbound_messages SET send_state = 'sending', claimed_at = now()")
    world.write("stop all")
    assert _questions(world)[0].send_state == "sending"
    assert _current(world) == STOPPED


def test_a_clear_stop_leaves_an_agents_reply_to_the_rules(world: World) -> None:
    world.write()
    reply = world.reply()
    world.write("stop all")
    assert world.outbound(reply).send_state == "queued"


def test_only_our_question_counts_as_one(world: World) -> None:
    """Something else that the system said is no question."""
    world.write()
    world.send(world.reply("Welcome", origin="system"))
    world.write("STOP")
    assert _current(world) == OFFERS_ONLY
    assert [row.body for row in _questions(world)] == ["Welcome", STOP_QUESTION]


def test_a_repeated_delivery_asks_once(world: World) -> None:
    item = message(world.person, "STOP")
    for _ in range(3):
        world.receive(item)
        world.send(_questions(world)[0].id)
        world.receive(item, message(world.person, "something else"))
    assert len(_questions(world)) == 1
    assert _current(world) == OFFERS_ONLY


@pytest.mark.parametrize("back", ["start offers", "START"])
def test_who_came_back_is_asked_again(world: World, back: str) -> None:
    """K10: an old question does not turn a new, unclear stop into a stop of everything."""
    world.write("STOP")
    world.send(_questions(world)[0].id)
    if back == "START":
        world.write("STOP")
        assert _current(world) == STOPPED
    world.write(back)
    world.write("STOP")
    assert len(_questions(world)) == 2
    assert _current(world)["marketing"] == "opt_out"
    assert _current(world).get("service", "opt_in") == "opt_in"
    world.send(_questions(world)[1].id)
    world.write("STOP")
    assert _current(world) == STOPPED


def test_a_stop_by_somebody_who_stopped_everything(world: World) -> None:
    """Nobody is asked whether offers alone are meant, who stopped all."""
    world.write("stop all", ago=timedelta(minutes=5))
    world.write("متى تبدأ الدورة؟", ago=timedelta(minutes=4))
    assert _leaves(world)
    world.write("STOP")
    assert not _questions(world)
    assert not _leaves(world)


def test_the_question_and_its_stop_are_stored_together_or_not_at_all(world: World) -> None:
    event = world.record(
        delivery(world.external_id, message(world.person, "STOP"), message({"martian": "x"}))
    )
    world.process(event)
    for table in ("messages", "contact_consents", "outbound_messages"):
        assert world.count(table) == 0


@pytest.mark.parametrize("word", ["start offers", "استئناف العروض"])
def test_offers_come_back_only_when_they_are_asked_for(world: World, word: str) -> None:
    """K12."""
    world.write(word)
    assert world.count("contact_consents") == 0
    world.write("stop offers")
    world.write("START")  # Only offers were stopped, and this does not ask for them.
    assert _current(world) == OFFERS_ONLY
    world.write(word)
    assert _current(world) == {"marketing": "opt_in"}
    assert _leaves(world, kind="template", purpose="marketing")


def test_who_stopped_everything_and_wants_offers_gets_all_back(world: World) -> None:
    world.write("stop all")
    world.write("start offers")
    assert set(_current(world).values()) == {"opt_in"}


# --- A pressed button ---


def _press(world: World, label: str, *, on: str | None) -> None:
    """`on`: the purpose of the template with the button. None: a message that we do not know."""
    quoted: str | None = "wamid.unknown"
    if on is not None:
        reply = world.reply(kind="template", purpose=on, template=world.template(on))
        world.send(reply)
        quoted = world.outbound(reply).provider_message_id
    assert quoted is not None
    world.write(label, kind="button", reply_to=quoted)


@pytest.mark.parametrize("on", ["marketing", "utility", None])
@pytest.mark.parametrize("label", ["Stop promotions", "إيقاف العروض"])
def test_a_button_that_stops_offers(world: World, label: str, on: str | None) -> None:
    """FR-1565: whatever message it is on."""
    _agree(world)
    _press(world, label, on=on)
    assert _current(world) == OFFERS_ONLY
    assert not _questions(world)
    stop = world.rows("SELECT * FROM contact_consents ORDER BY id")[-1]
    assert (stop.source, stop.evidence_ref.split(":")[0]) == ("template_button", "message")
    _all_but_offers_leave(world)


@pytest.mark.parametrize("label", ["Stop", "إيقاف", "Unsubscribe"])
def test_a_bare_stop_on_an_offer_means_offers(world: World, label: str) -> None:
    """However often it is pressed. The template says what is meant."""
    _agree(world)
    for _ in range(2):
        _press(world, label, on="marketing")
        world.write("start offers")
        _press(world, label, on="marketing")
        assert _current(world) == OFFERS_ONLY
        world.write("start offers")
    assert not _questions(world)


@pytest.mark.parametrize("on", ["utility", None])
def test_a_bare_stop_on_another_message_is_asked_about(world: World, on: str | None) -> None:
    _agree(world)
    _press(world, "Stop", on=on)
    assert _current(world) == OFFERS_ONLY
    assert len(_questions(world)) == 1


def test_a_button_that_says_everything_is_obeyed(world: World) -> None:
    _agree(world)
    _press(world, "Stop all messages", on="marketing")
    assert _current(world) == STOPPED


def test_a_start_button_gives_nothing_back(world: World) -> None:
    """A button with this word can begin anything."""
    world.write("stop all")
    world.write("Start", kind="button")
    assert _current(world) == STOPPED


# --- Offers switched off in WhatsApp itself ---


def test_offers_switched_off_in_the_app(world: World) -> None:
    """FR-1566, P10."""
    _agree(world)
    event = world.receive(offers(world.person, stopped=True))
    assert _current(world) == OFFERS_ONLY
    stop = world.rows("SELECT * FROM contact_consents ORDER BY id")[-1]
    assert (stop.source, stop.evidence_ref) == ("channel_setting", f"delivery:{event}")
    assert (world.event(event).state, world.event(event).parse_complete) == ("processed", True)
    # Nobody wrote, so nothing is opened, answered or moved.
    assert not _questions(world)
    assert world.count("messages") == 1
    _all_but_offers_leave(world)

    world.receive(offers(world.person, stopped=False))
    assert _current(world) == {"marketing": "opt_in"}
    assert _leaves(world, kind="template", purpose="marketing")


def test_the_same_choice_again_adds_nothing(world: World) -> None:
    _agree(world)
    item = offers(world.person, stopped=True)
    for _ in range(3):
        world.receive(item, {"type": "echo"})
    assert world.count("contact_consents") == 2  # With the consent before it.


def test_an_older_choice_that_arrives_late(world: World) -> None:
    _agree(world)
    world.receive(offers(world.person, stopped=True, when=_ago(5)))
    world.receive(offers(world.person, stopped=False, when=_ago(9)))
    assert _current(world) == OFFERS_ONLY


def test_offers_switched_on_do_not_undo_a_stop_of_everything(world: World) -> None:
    world.write("stop all")
    world.receive(offers(world.person, stopped=False))
    assert _current(world) == {**STOPPED, "marketing": "opt_in"}
    assert not _leaves(world, kind="template", purpose="marketing")


def test_offers_switched_on_by_somebody_who_never_stopped_them(world: World) -> None:
    world.write()
    world.receive(offers(world.person, stopped=False))
    assert world.count("contact_consents") == 0


def test_a_choice_of_somebody_who_never_wrote(world: World) -> None:
    """A stop is kept for the day we would write to them. There is nothing else to keep."""
    world.receive(offers({"wa_bsuid": "SA.new"}, stopped=False))
    assert world.count("contacts") == 0
    world.receive(offers(world.person, stopped=True))
    assert (world.count("contacts"), world.count("conversations")) == (1, 0)
    assert _current(world) == OFFERS_ONLY
    world.write()
    assert world.count("contacts") == 1
    _all_but_offers_leave(world)


def _ago(minutes: int) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


def test_offers_that_were_stopped_on_one_number_are_stopped_on_the_other(two: Two) -> None:
    for which in (0, 1):
        two.writes(which, ago=9)
    two.writes(0, "stop offers", ago=5)
    contact = two.world.one(
        "SELECT i.contact_id FROM contact_identities i WHERE i.channel_account_id = :a LIMIT 1",
        a=two.there[0],
    )
    two.world.call(
        "record_consent(:t, :c, :a, 'marketing', 'opt_in', 'form', 'form:1',"
        " now() - interval '8 minutes')",
        c=contact, a=two.there[0],
    )  # fmt: skip
    for which in (0, 1):
        assert not two.leaves(which, kind="template", purpose="marketing")
        assert two.leaves(which, kind="template", purpose="utility")
