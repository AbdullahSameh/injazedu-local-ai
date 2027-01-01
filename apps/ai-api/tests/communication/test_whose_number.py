"""Who wrote (CM-M2-E1; FR-1526, FR-1527, SC-1504, SC-1512; specs/023 contracts/receiving.md I). A
WhatsApp ID is one person's for ever. A phone number can become somebody else's."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest

from tests.communication.conftest import World
from tests.support.fake_channel import at as seconds
from tests.support.fake_channel import delivery, identity_change, message

A, B = {"wa_bsuid": "SA.a"}, {"wa_bsuid": "SA.b"}
ONE, TWO = {"wa_id": "966500000001"}, {"wa_id": "966500000002"}


def _writes(world: World, person: dict[str, str], *, ago: int = 0, words: str = "hello") -> int:
    """Whose message it became."""
    world.person = person
    number = world.write(words, ago=timedelta(minutes=ago))
    return int(
        world.one(
            """
            SELECT i.contact_id FROM messages m
            JOIN conversations c ON c.id = m.conversation_id
            JOIN channel_threads t ON t.id = c.thread_id
            JOIN contact_identities i ON i.id = t.contact_identity_id
            WHERE m.provider_message_id = :p
            """,
            p=number,
        )
    )


def _addresses(world: World, contact: int) -> dict[str, str | None]:
    """Each address of a contact, with the reason why it is not theirs any more."""
    rows = world.rows(
        "SELECT value, retired_reason FROM contact_identities WHERE contact_id = :c", c=contact
    )
    return {row.value: row.retired_reason for row in rows}


def _goes_to(world: World, contact: int) -> list[str]:
    """Every address that a reply in this contact's conversation would be given, the first first."""
    conversation = world.one(
        """
        SELECT max(c.id) FROM conversations c JOIN channel_threads t ON t.id = c.thread_id
        JOIN contact_identities i ON i.id = t.contact_identity_id WHERE i.contact_id = :c
        """,
        c=contact,
    )
    world.send(world.reply(conversation=conversation))
    return [address.value for address in world.channel.calls[-1].to]


# --- Each row of the table ---


def test_a_known_id_without_a_number_or_with_a_new_one(world: World) -> None:
    """I1."""
    person = _writes(world, {**A, **ONE}, ago=9)
    assert _writes(world, A, ago=8) == person
    assert _writes(world, {**A, **TWO}, ago=7) == person
    assert _addresses(world, person) == {"SA.a": None, "966500000001": None, "966500000002": None}
    assert _goes_to(world, person) == ["966500000002", "SA.a", "966500000001"]


def test_a_known_id_with_the_number_of_another(world: World) -> None:
    """I2."""
    former, person = _writes(world, {**B, **ONE}, ago=9), _writes(world, A, ago=8)
    assert _writes(world, {**A, **ONE}, ago=7) == person
    assert _addresses(world, former) == {"SA.b": None, "966500000001": "taken"}
    assert _addresses(world, person) == {"SA.a": None, "966500000001": None}


def test_a_new_id_with_the_number_of_somebody_with_an_id(world: World) -> None:
    """I3, D-CM-29, SC-1504: another person has the number now, and sees nothing of the former."""
    former = _writes(world, {**A, **ONE}, ago=9, words="something private")
    person = _writes(world, {**B, **ONE}, ago=8)
    assert person != former
    assert _addresses(world, former) == {"SA.a": None, "966500000001": "taken"}
    assert _addresses(world, person) == {"SA.b": None, "966500000001": None}
    assert (world.count("channel_threads"), world.count("conversations")) == (2, 2)
    # A reply to the former holder goes to their ID, and never to the number.
    assert _goes_to(world, former) == ["SA.a"]
    assert _goes_to(world, person) == ["966500000001", "SA.b"]


def test_a_new_id_joins_a_number_without_one(world: World) -> None:
    """I3."""
    person = _writes(world, ONE, ago=9)
    assert _writes(world, {**A, **ONE}, ago=8) == person
    assert _addresses(world, person) == {"SA.a": None, "966500000001": None}


@pytest.mark.parametrize("known", [ONE, {**A, **ONE}])
def test_a_number_alone_is_whoever_has_it(world: World, known: dict[str, str]) -> None:
    person = _writes(world, known, ago=9)
    assert _writes(world, ONE, ago=8) == person
    assert _writes(world, TWO, ago=7) != person


def test_a_new_id_with_a_new_number_or_none(world: World) -> None:
    people = {_writes(world, each) for each in ({**A, **ONE}, {**B, **TWO}, {"wa_bsuid": "SA.c"})}
    assert len(people) == world.count("contacts") == 3


def test_a_late_message_takes_no_number_back(world: World) -> None:
    """The former holder wrote before the number was given away, and it arrives afterwards."""
    former, person = _writes(world, {**A, **ONE}, ago=60), _writes(world, {**B, **ONE}, ago=5)
    assert _writes(world, {**A, **ONE}, ago=30) == former
    assert _addresses(world, person)["966500000001"] is None
    assert _goes_to(world, former) == ["SA.a"]
    # And a stranger's old message does not get it either.
    stranger = _writes(world, {"wa_bsuid": "SA.c", **ONE}, ago=40)
    assert stranger not in (former, person)
    assert _addresses(world, stranger) == {"SA.c": None}


def test_a_number_that_comes_back_to_its_first_holder(world: World) -> None:
    first, second = _writes(world, {**A, **ONE}, ago=9), _writes(world, {**B, **ONE}, ago=8)
    assert _writes(world, {**A, **ONE}, ago=7) == first
    assert _goes_to(world, first)[0] == "966500000001"
    assert _goes_to(world, second) == ["SA.b"]
    rows = world.rows("SELECT retired_reason FROM contact_identities WHERE value = '966500000001'")
    assert sorted(row.retired_reason or "live" for row in rows) == ["live", "taken", "taken"]


# --- A change that WhatsApp announces (I4) ---


def _announce(world: World, former: dict[str, str], current: dict[str, str], ago: int = 0) -> Any:
    item = identity_change(former, current)
    item["ts"] = seconds(world.one("SELECT now()") - timedelta(minutes=ago))
    return world.event(world.receive(item))


def test_an_announced_change_stays_the_same_person(world: World) -> None:
    person = _writes(world, {**A, **ONE}, ago=9)
    thread = world.one("SELECT id FROM channel_threads")
    event = _announce(world, {**A, **ONE}, {**B, **TWO}, ago=8)
    assert event.parse_complete
    assert _addresses(world, person) == {
        "SA.a": "changed", "966500000001": "changed", "SA.b": None, "966500000002": None,
    }  # fmt: skip
    # I5: before their next message too, a reply already goes to the new address.
    assert _goes_to(world, person) == ["966500000002", "SA.b"]
    assert _writes(world, {**B, **TWO}, ago=7) == person
    assert world.one("SELECT id FROM channel_threads") == thread
    assert world.count("conversations") == 1
    # Somebody else gets the old number.
    assert _writes(world, {"wa_bsuid": "SA.c", **ONE}, ago=6) != person


def test_a_new_id_without_a_number_leaves_no_number_behind(world: World) -> None:
    person = _writes(world, {**A, **ONE}, ago=9)
    _announce(world, A, B, ago=8)
    assert _goes_to(world, person) == ["SA.b"]
    assert _addresses(world, person)["966500000001"] == "changed"


def test_an_id_that_changes_while_the_number_stays(world: World) -> None:
    person = _writes(world, {**A, **ONE}, ago=9)
    _announce(world, {**A, **ONE}, {**B, **ONE}, ago=8)
    assert _writes(world, {**B, **ONE}, ago=7) == person
    assert _goes_to(world, person) == ["966500000001", "SA.b"]


def test_the_announcement_comes_after_the_first_message(world: World) -> None:
    """L1: then there are two, and they stay two."""
    before, after = _writes(world, {**A, **ONE}, ago=9), _writes(world, {**B, **TWO}, ago=7)
    event = _announce(world, {**A, **ONE}, {**B, **TWO}, ago=8)
    assert before != after and not event.parse_complete
    assert _addresses(world, before) == {"SA.a": None, "966500000001": None}
    assert _addresses(world, after) == {"SA.b": None, "966500000002": None}


def test_an_announcement_takes_a_number_from_another(world: World) -> None:
    person, other = _writes(world, A, ago=9), _writes(world, {"wa_bsuid": "SA.c", **TWO}, ago=8)
    _announce(world, A, {**B, **TWO}, ago=7)
    assert _addresses(world, other) == {"SA.c": None, "966500000002": "taken"}
    assert _goes_to(world, person)[0] == "966500000002"


def test_the_same_announcement_again_and_one_about_a_stranger(world: World) -> None:
    person = _writes(world, {**A, **ONE}, ago=9)
    for _ in range(2):
        assert _announce(world, {**A, **ONE}, {**B, **TWO}, ago=8).parse_complete
    assert len(_addresses(world, person)) == world.count("contact_identities") == 4
    assert _announce(world, {"wa_bsuid": "SA.x"}, {"wa_bsuid": "SA.y"}).parse_complete
    assert world.count("contact_identities") == 4


# --- Two at once (I7, SC-1504) ---


def test_two_strangers_with_one_number_at_once(world: World) -> None:
    for number in range(30):
        phone = {"wa_id": f"96650001{number:04}"}
        both = [{"wa_bsuid": f"SA.x{number}", **phone}, {"wa_bsuid": f"SA.y{number}", **phone}]
        events = [world.record(delivery(world.external_id, message(p))) for p in both]
        world.split()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(world.process, events))
        live = world.rows(
            "SELECT kind FROM contact_identities WHERE value = :v AND retired_at IS NULL",
            v=phone["wa_id"],
        )
        assert len(live) == 1
    assert world.one("SELECT max(attempts) FROM inbound_event_parts") == 1
    assert world.count("contacts") == world.count("channel_threads") == 60


def test_a_message_and_an_announcement_at_once(world: World) -> None:
    for number in range(30):
        old = {"wa_bsuid": f"SA.old{number}", "wa_id": f"96650002{number:04}"}
        new = {"wa_bsuid": f"SA.new{number}", "wa_id": f"96650003{number:04}"}
        _writes(world, old, ago=9)
        events = [
            world.record(delivery(world.external_id, item))
            for item in (identity_change(old, new), message(new))
        ]
        world.split()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(world.process, events))
    assert world.one("SELECT max(attempts) FROM inbound_event_parts") == 1
    # Whichever was first, no ID and no number has two holders.
    live = "SELECT value FROM contact_identities WHERE retired_at IS NULL"
    assert world.rows(f"{live} GROUP BY value HAVING count(*) > 1") == []
    assert 30 <= world.count("contacts") <= 60
