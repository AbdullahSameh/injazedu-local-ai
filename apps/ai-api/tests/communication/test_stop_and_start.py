"""Stop means stop (CM-M1-A8; FR-1226…FR-1228; specs/020 spec US4, contracts/messaging-policy.md R2,
K3–K6)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from tests.communication.conftest import World
from tests.support.fake_channel import delivery, message, reaction


def _current(world: World) -> dict[str, str]:
    return {row.purpose: row.action for row in world.rows("SELECT * FROM contact_consent_current")}


def _leaves(world: World, **kwargs: Any) -> bool:
    if kwargs.get("kind") == "template":
        kwargs["template"] = world.template()
    reply = world.reply(**kwargs)
    world.send(reply)
    return world.outbound(reply).send_state == "accepted"


STOPPED = {"service": "opt_out", "utility": "opt_out", "marketing": "opt_out"}


@pytest.mark.parametrize("word", ["STOP", "إيقاف"])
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
    world.write("STOP", ago=timedelta(days=7))
    assert not _leaves(world)
    world.write("متى تبدأ الدورة؟")
    assert _leaves(world)
    assert not _leaves(world, kind="template")
    assert not _leaves(world, origin="ai_auto")
    # A second stop closes it again.
    world.write("STOP")
    assert not _leaves(world)


def test_a_reaction_is_not_writing_again(world: World) -> None:
    number = world.write(ago=timedelta(minutes=9))
    world.write("STOP", ago=timedelta(minutes=5))
    world.receive(reaction(number, "👍"))
    assert not _leaves(world)


@pytest.mark.parametrize("word", ["START", "استئناف"])
def test_a_start_gives_back_all_but_marketing(world: World, word: str) -> None:
    """US4, scenario 4; EC-4."""
    world.write("STOP", ago=timedelta(minutes=5))
    world.write(word)
    assert _current(world) == {
        "service": "opt_in", "utility": "opt_in", "marketing": "opt_out",
    }  # fmt: skip
    assert _leaves(world, kind="template", purpose="utility")
    assert not _leaves(world, kind="template", purpose="marketing")


def test_never_is_not_a_start(world: World) -> None:
    world.write("STOP", ago=timedelta(minutes=5))
    world.write("أبدًا")
    assert _current(world) == STOPPED


def test_a_start_without_a_stop_says_nothing(world: World) -> None:
    world.write("START")
    assert world.count("contact_consents") == 0


def test_a_start_that_is_older_than_the_stop(world: World) -> None:
    """US4, scenario 5: it was written before the stop, and arrives after it."""
    world.write("STOP", ago=timedelta(minutes=5))
    world.write("START", ago=timedelta(minutes=10))
    assert _current(world) == STOPPED


def test_a_stop_as_the_first_message(world: World) -> None:
    world.write("stop", ago=timedelta(minutes=5))
    assert (world.count("contacts"), world.count("conversations")) == (1, 1)
    assert _current(world) == STOPPED
    assert not _leaves(world)


def test_the_same_stop_three_times_is_one(world: World) -> None:
    item = message(world.person, "STOP")
    for _ in range(3):
        world.receive(item, message(world.person, "something else"))
    assert world.count("contact_consents") == 3  # One for each purpose.


def test_a_stop_and_its_message_are_stored_together_or_not_at_all(world: World) -> None:
    event = world.record(
        delivery(world.external_id, message(world.person, "STOP"), message({"martian": "x"}))
    )
    world.process(event)
    assert (world.count("messages"), world.count("contact_consents")) == (0, 0)


@pytest.mark.parametrize("kind", ["image", "button", "document"])
def test_only_a_written_text_counts(world: World, kind: str) -> None:
    """K3."""
    world.write("STOP", kind=kind)
    assert world.count("contact_consents") == 0


def test_a_stop_is_only_for_the_person_who_wrote_it(world: World, second: World) -> None:
    world.write("STOP")
    second.write()
    assert _leaves(second)
    world.person = {"wa_bsuid": "SA.neighbour"}
    world.write()
    assert _leaves(world)


def test_one_confirmation_and_no_second(world: World) -> None:
    """EC-2. No milestone before CM-M4 sends one."""
    world.write("STOP", ago=timedelta(minutes=1))
    assert _leaves(world, origin="system")
    assert not _leaves(world, origin="system")
    world.write("STOP")  # Another stop may be confirmed too.
    assert _leaves(world, origin="system")
