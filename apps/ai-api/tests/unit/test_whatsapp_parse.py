"""What a delivery of WhatsApp says (CM-M2-E1; FR-1520, FR-1524, FR-1525, FR-1528, FR-1529, SC-1501;
specs/023 contracts/receiving.md P, W1). The bodies are Meta's own examples (P8), and what Meta does
not show is made out of them."""

from __future__ import annotations

import copy
import json
import random
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from app.domain.communication.events import (
    AccountNews,
    Address,
    IdentityChange,
    InboundMessage,
    IncomingFile,
    OffersChoice,
    OtherEvent,
    Place,
    Reaction,
    StatusUpdate,
    UnreadableBody,
    UnreadableMessage,
)
from app.providers.channels.whatsapp_cloud.parse import MOST_TEXT, parse, places, reference

META = Path(__file__).resolve().parents[1] / "fixtures" / "meta"
MESSAGES: dict[str, Any] = json.loads((META / "messages.json").read_text())
STATUSES: dict[str, Any] = json.loads((META / "statuses.json").read_text())
NEWS: dict[str, Any] = json.loads((META / "news.json").read_text())
PREFERENCES: dict[str, Any] = json.loads((META / "preferences.json").read_text())

BUSINESS, NUMBER = "102290129340398", "106540352242922"
WRITER = (Address("wa_bsuid", "US.13491208655302741918"), Address("wa_id", "16505551234"))
LOST = UnreadableMessage(NUMBER, BUSINESS)
# What a body may not hold in the wrong form without somebody noticing: nothing, and everything.
WRONG: tuple[Any, ...] = (
    None,
    7,
    True,
    "",
    "?" * 5000,
    [],
    [None, 3],
    {},
    {"a": {"b": [1]}},
    1e300,
)


def _value(body: dict[str, Any]) -> dict[str, Any]:
    return body["entry"][0]["changes"][0]["value"]  # type: ignore[no-any-return]


def _message(name: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Meta's example and the message in it, to be changed."""
    body = copy.deepcopy(MESSAGES[name])
    return body, _value(body)["messages"][0]


def _read(body: dict[str, Any]) -> InboundMessage:
    (event,) = parse(body).events
    assert isinstance(event, InboundMessage)
    return event


# --- Messages (FR-1524, P3) ---


@pytest.mark.parametrize(
    ("example", "kind", "text"),
    [
        ("text", "text", "Does it come in another color?"),
        ("image", "image", "Taj Mahal"),
        ("video", "video", "Timelapse of growth"),
        ("document", "document", "my receipt"),
        ("audio", "audio", None),
        ("sticker", "sticker", None),
        ("contacts", "contacts", "Barbara J. Johnson: +1 (415) 555-0829"),
        ("button", "button", "Unsubscribe"),
        ("interactive_button_reply", "button", "Cancel"),
        ("interactive_list_reply", "button", "Priority Mail Express"),
        (
            "location",
            "location",
            "Philz Coffee\n101 Forest Ave, Palo Alto, CA 94301\n37.44221496582, -122.16165924072",
        ),
    ],
)
def test_every_kind_of_message(example: str, kind: str, text: str | None) -> None:
    body, item = _message(example)
    message = _read(body)
    assert (message.kind, message.text, message.unsupported_type) == (kind, text, None)
    assert message.place == Place(body["entry"][0]["id"], NUMBER)
    assert message.provider_message_id == item["id"]
    assert message.occurred_at == datetime.fromtimestamp(int(item["timestamp"]), UTC)
    assert message.addresses == WRITER
    assert message.profile_name == "Sheena Nelson"
    assert message.reply_to == item.get("context", {}).get("id")
    assert len(message.files) == (kind in ("image", "video", "document", "audio", "sticker"))
    assert parse(body).complete


def test_a_file_has_its_id_type_hash_and_name() -> None:
    (file,) = _read(MESSAGES["document"]).files
    assert file == IncomingFile(
        provider_media_id="622684793477189",
        mime_type="application/pdf",
        sha256="57938fa4b0ff8041ba5e383431b9900cb16070ab0bfa3e4b7d8e27cbfa59e0c6",
        name="receipt.pdf",
    )
    assert _read(MESSAGES["audio"]).files[0].mime_type == "audio/ogg; codecs=opus"


@pytest.mark.parametrize(
    ("given", "read"),
    [("AB" * 32, "ab" * 32), ("ab" * 32, "ab" * 32), ("q6ur" * 10 + "q6s=", "ab" * 32),
     ("q6ur", None), ("not a hash", None), ("ab" * 31, None), (7, None)],
)  # fmt: skip
def test_a_hash_comes_in_two_forms(given: Any, read: str | None) -> None:
    """F1."""
    body, item = _message("image")
    item["image"]["sha256"] = given
    assert _read(body).files[0].sha256 == read


@pytest.mark.parametrize(
    ("example", "word"),
    [("edit", "edit"), ("order", "order"), ("revoke", "revoke"), ("unsupported", "edit"),
     ("interactive_product", "product")],
)  # fmt: skip
def test_what_we_cannot_show_is_still_a_message(example: str, word: str) -> None:
    """FR-1525: with Meta's word for it, and its delivery is not fully read."""
    message = _read(MESSAGES[example])
    assert (message.kind, message.text, message.files) == ("unsupported", None, ())
    assert message.unsupported_type == word
    assert not parse(MESSAGES[example]).complete


def test_a_kind_that_nobody_knows_yet() -> None:
    body, item = _message("text")
    for kind, word in (
        ("hologram", "hologram"),
        ("a sentence!", "other"),
        (None, "other"),
        (4, "other"),
    ):
        item["type"] = kind
        assert (_read(body).kind, _read(body).unsupported_type) == ("unsupported", word)


def test_a_message_without_a_number_or_without_an_id() -> None:
    """FR-1526: one of the two is enough."""
    assert _read(MESSAGES["text_without_number"]).addresses == WRITER[:1]
    assert _read(MESSAGES["text_without_number"]).profile_name == "Sheena Nelson"
    body, item = _message("text")
    del item["from_user_id"]
    assert _read(body).addresses == WRITER[1:]
    del item["from"]
    assert parse(body).events == (LOST,) and not parse(body).complete


@pytest.mark.parametrize(
    ("example", "change"),
    [
        ("text", {"id": None}),
        ("text", {"timestamp": "soon"}),
        ("text", {"from": "?", "from_user_id": 7}),
        ("reaction", {"reaction": {"emoji": "x"}}),
    ],
)
def test_a_message_that_is_lost_is_counted(example: str, change: dict[str, Any]) -> None:
    """P9: somebody wrote it, and nobody here will see it."""
    body, item = _message(example)
    _value(body)["messages"] = [{**item, **change}, 7, copy.deepcopy(MESSAGES["text"])]
    assert parse(body).events == (LOST, LOST, LOST) and not parse(body).complete
    _value(body)["messages"] = {"a": 1}
    assert parse(body).events == (LOST,)


def test_a_status_that_we_cannot_read_is_no_lost_message() -> None:
    """Meta may add a word at any time, and it would come with every reply."""
    body = copy.deepcopy(STATUSES["sent"])
    _value(body)["statuses"][0]["status"] = "warned"
    assert parse(body).events == () and not parse(body).complete


def test_a_name_belongs_to_the_person_it_was_given_for() -> None:
    body, item = _message("text")
    other = {**item, "id": "wamid.other", "from": "16505550000", "from_user_id": "US.2"}
    _value(body)["messages"].append(other)
    _value(body)["contacts"].append({"profile": {"name": "Somebody\nElse"}, "wa_id": "16505550000"})
    first, second = parse(body).events
    assert isinstance(first, InboundMessage) and isinstance(second, InboundMessage)
    assert (first.profile_name, second.profile_name) == ("Sheena Nelson", "Somebody Else")


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("Sara\u202e gnp", "Sara gnp"),  # It would turn the letters around.
        ("\u200bSa\u00adra\u2060", "Sara"),
        ("\u3164", None), ("\u200e\u200f", None), ("\u200d", None),
        ("می\u200cخواهم", "می\u200cخواهم"), ("👩\u200d🏫", "👩\u200d🏫"),
    ],
)  # fmt: skip
def test_a_name_shows_all_that_it_holds(given: str, shown: str | None) -> None:
    body, _ = _message("text")
    _value(body)["contacts"][0]["profile"]["name"] = given
    (event,) = parse(body).events
    assert isinstance(event, InboundMessage) and event.profile_name == shown


def test_a_message_of_a_group_is_none() -> None:
    """EC-13."""
    parsed = parse(MESSAGES["text_group"])
    assert parsed.events == (OtherEvent(NUMBER, "unsupported", BUSINESS),)
    assert not parsed.complete


def test_a_message_from_an_advertisement_is_kept_and_not_fully_read() -> None:
    """P4."""
    assert _read(MESSAGES["text_from_ad"]).text == "Can I get more info about this?"
    assert not parse(MESSAGES["text_from_ad"]).complete


def test_a_text_keeps_its_lines_and_has_an_end() -> None:
    body, item = _message("text")
    item["text"]["body"] = "  one\n\ntwo\x00 \ud800three  "
    assert _read(body).text == "  one\n\ntwo three  "
    item["text"]["body"] = "ا" * (MOST_TEXT + 1)
    assert _read(body).text == "ا" * MOST_TEXT
    assert not parse(body).complete


def test_a_reaction_and_one_that_was_taken_back() -> None:
    target = "wamid.HBgLMTQxMjU1NTA4MjkVAgASGBQzQUNCNjk5RDUwNUZGMUZEM0VBRAA="
    for example, emoji in (("reaction", "👍"), ("reaction_taken_back", None)):
        (event,) = parse(MESSAGES[example]).events
        assert isinstance(event, Reaction)
        assert (event.target, event.emoji) == (target, emoji)
        assert parse(MESSAGES[example]).complete
    body, item = _message("reaction")
    item["reaction"]["emoji"] = ""
    (event,) = parse(body).events
    assert isinstance(event, Reaction) and event.emoji is None


# --- A new address (FR-1527, I4) ---


def test_an_announced_change_names_both_ids() -> None:
    (number,) = parse(MESSAGES["system_user_changed_number"]).events
    assert isinstance(number, IdentityChange)
    assert number.former == (
        Address("wa_bsuid", "US.10230984751029384756"),
        Address("wa_id", "16505551234"),
    )
    assert number.current == (WRITER[0], Address("wa_id", "12195555358"))
    (user,) = parse(MESSAGES["system_user_changed_user_id"]).events
    assert isinstance(user, IdentityChange)
    assert (len(user.former), user.current) == (1, WRITER[:1])
    assert parse(MESSAGES["system_user_changed_number"]).complete


def test_another_notice_of_the_system_is_nobodys_message() -> None:
    body, item = _message("system_user_changed_number")
    del item["system"]["previous_user_id"]
    assert parse(body).events == (OtherEvent(NUMBER, "unsupported", BUSINESS),)
    assert not parse(body).complete


# --- Statuses (FR-1528, P5) ---


@pytest.mark.parametrize("example", sorted(STATUSES))
def test_every_status(example: str) -> None:
    item = _value(STATUSES[example])["statuses"][0]
    (event,) = parse(STATUSES[example]).events
    assert isinstance(event, StatusUpdate)
    assert event.status == item["status"] and event.provider_message_id == item["id"]
    assert event.occurred_at == datetime.fromtimestamp(int(item["timestamp"]), UTC)
    assert event.error_code == ("131049" if item["status"] == "failed" else None)
    assert event.pricing == item.get("pricing")
    assert event.reference is None
    assert parse(STATUSES[example]).complete


def test_our_reference_only_in_the_form_that_we_write() -> None:
    body = copy.deepcopy(STATUSES["sent"])
    item = _value(body)["statuses"][0]
    for given, read in (
        (reference(4711), 4711), ("injaz:", None), ("4711", None), ("injaz:4711 ", None),
        ("injaz:-1", None), ("injaz:" + "9" * 40, None), (4711, None),
    ):  # fmt: skip
        item["biz_opaque_callback_data"] = given
        (event,) = parse(body).events
        assert isinstance(event, StatusUpdate) and event.reference == read, given


def test_played_is_read_and_a_new_word_is_nothing() -> None:
    body = copy.deepcopy(STATUSES["sent"])
    item = _value(body)["statuses"][0]
    item["status"] = "played"
    (event,) = parse(body).events
    assert isinstance(event, StatusUpdate) and event.status == "read"
    item["status"] = "wondered"
    assert parse(body).events == () and not parse(body).complete


# --- News (FR-1529, W) ---


@pytest.mark.parametrize("example", sorted(set(NEWS) - {"security"}))
def test_news_is_a_reason_to_ask(example: str) -> None:
    body = NEWS[example]
    business = body["entry"][0]["id"]
    about = "templates" if "template" in body["entry"][0]["changes"][0]["field"] else "connection"
    assert parse(body).events == (AccountNews(business, about),)  # type: ignore[arg-type]
    assert places(body) == {Place(business, None)}
    assert parse(body).complete


@pytest.mark.parametrize("field", ["security", "flows", "calls", "history", None, 7])
def test_a_field_that_nobody_knows_changes_nothing(field: Any) -> None:
    """W4."""
    body = copy.deepcopy(NEWS["security"])
    body["entry"][0]["changes"][0]["field"] = field
    assert parse(body).events == (OtherEvent(None, "unsupported", BUSINESS),)
    assert not parse(body).complete


def _choice(**change: Any) -> dict[str, Any]:
    body = copy.deepcopy(PREFERENCES["resume"])
    chosen = _value(body)["user_preferences"][0]
    chosen.update(change)
    for name in [name for name, value in change.items() if value is None]:
        del chosen[name]
    return body


@pytest.mark.parametrize(("said", "stopped"), [("stop", True), ("resume", False)])
def test_offers_switched_off_or_on_in_whatsapp(said: str, stopped: bool) -> None:
    """P10."""
    parsed = parse(_choice(value=said))
    at = datetime.fromtimestamp(1731705721, UTC)
    assert parsed.complete
    assert parsed.events == (OffersChoice(NUMBER, at, WRITER, stopped, BUSINESS),)


@pytest.mark.parametrize(
    ("change", "who"),
    [({"wa_id": None}, WRITER[:1]), ({"user_id": None}, WRITER[1:])],
)
def test_a_choice_needs_one_of_the_two_addresses(
    change: dict[str, Any], who: tuple[Address, ...]
) -> None:
    (event,) = parse(_choice(**change)).events
    assert isinstance(event, OffersChoice)
    assert event.addresses == who


@pytest.mark.parametrize(
    "change",
    [
        {"wa_id": None, "user_id": None}, {"category": "utility_messages"}, {"category": None},
        {"value": "pause"}, {"value": None}, {"timestamp": None}, {"timestamp": "soon"},
    ],
)  # fmt: skip
def test_a_choice_that_we_cannot_read_is_none_and_is_noticed(change: dict[str, Any]) -> None:
    parsed = parse(_choice(**change))
    assert (parsed.events, parsed.complete) == ((), False)


@pytest.mark.parametrize("value", [None, 7, [], {}, {"metadata": {"phone_number_id": NUMBER}}])
def test_a_delivery_of_choices_without_one(value: Any) -> None:
    body = copy.deepcopy(PREFERENCES["resume"])
    body["entry"][0]["changes"][0]["value"] = value
    parsed = parse(body)
    assert not parsed.complete
    assert not [e for e in parsed.events if not isinstance(e, OtherEvent)]


def test_metas_own_error_names_no_message() -> None:
    assert parse(MESSAGES["errors"]).events == (OtherEvent(NUMBER, "unsupported", BUSINESS),)
    assert not parse(MESSAGES["errors"]).complete


# --- Places (P1) ---


def test_every_place_is_named_once() -> None:
    body = copy.deepcopy(MESSAGES["text"])
    other = copy.deepcopy(STATUSES["sent"]["entry"][0])
    other["changes"][0]["value"]["metadata"]["phone_number_id"] = "200000000"
    body["entry"] += [other, body["entry"][0], NEWS["security"]["entry"][0], {"id": "300000000"}]
    assert places(body) == {
        Place(BUSINESS, NUMBER), Place(BUSINESS, "200000000"), Place(BUSINESS, None),
        Place("300000000", None),
    }  # fmt: skip


@pytest.mark.parametrize(
    "example",
    [*MESSAGES.values(), *STATUSES.values(), *NEWS.values(), *PREFERENCES.values()],
)
def test_an_event_is_at_a_place_that_was_named(example: dict[str, Any]) -> None:
    before = json.dumps(example)
    assert {event.place for event in parse(example).events} <= places(example)
    assert parse(example) == parse(example)
    assert json.dumps(example) == before


# --- Whatever somebody signs (FR-1520, P2) ---


@pytest.mark.parametrize(
    "body",
    [{}, [], None, "x", 7, {"object": "page", "entry": []}, {"object": "whatsapp_business_account"},
     {"object": "whatsapp_business_account", "entry": {}}, {"entry": []}],
)  # fmt: skip
def test_a_foreign_body_is_unreadable_and_says_nothing(body: Any) -> None:
    for read in (parse, places):
        with pytest.raises(UnreadableBody) as error:
            read(body)
        assert str(error.value) == ""


def _paths(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    found = [path] if path else []
    if isinstance(value, dict | list):
        for key in value if isinstance(value, dict) else range(len(value)):
            found += _paths(value[key], (*path, key))
    return found


def _changed(body: dict[str, Any], path: tuple[Any, ...], new: Any) -> dict[str, Any]:
    changed = copy.deepcopy(body)
    place = changed
    for key in path[:-1]:
        place = place[key]
    if new is KeyError:
        del place[path[-1]]
    else:
        place[path[-1]] = new
    return changed


@pytest.mark.parametrize(
    "example",
    [*MESSAGES.items(), *STATUSES.items(), *PREFERENCES.items()],
    ids=lambda e: e[0],
)
def test_each_field_missing_or_of_the_wrong_form(example: tuple[str, dict[str, Any]]) -> None:
    """Nothing is raised but `UnreadableBody`, and what comes out fits the database."""
    _, body = example
    for path in _paths(body):
        for new in (KeyError, *WRONG):
            try:
                changed = _changed(body, path, new)
                parsed = parse(changed)
                named = places(changed)
            except UnreadableBody:
                assert path[0] in ("object", "entry") and len(path) == 1
                continue
            assert {event.place for event in parsed.events} <= named
            for event in parsed.events:
                _fits(event)


def _fits(event: Any) -> None:
    assert event.account is None or event.account.isdigit()
    if isinstance(event, InboundMessage):
        assert event.addresses and 0 < len(event.provider_message_id) <= 512
        assert (event.kind == "unsupported") == (event.unsupported_type is not None)
        assert event.occurred_at.tzinfo is UTC
        assert event.text is None or 0 < len(event.text) <= MOST_TEXT
        assert event.profile_name is None or 0 < len(event.profile_name) <= 200
        for file in event.files:
            assert file.provider_media_id.isdigit()
            assert file.name is None or len(file.name) <= 240
            assert file.sha256 is None or len(file.sha256) == 64
    if isinstance(event, StatusUpdate):
        assert event.error_code is None or event.error_code.isdigit()
    if isinstance(event, OffersChoice):
        assert event.addresses and event.occurred_at.tzinfo is UTC


def test_one_bad_part_does_not_take_the_good_ones_with_it() -> None:
    body = copy.deepcopy(MESSAGES["text"])
    good = body["entry"][0]
    body["entry"] = [None, {"id": BUSINESS}, {"id": BUSINESS, "changes": [7, *good["changes"]]}]
    parsed = parse(body)
    assert [type(event) for event in parsed.events] == [InboundMessage]
    assert not parsed.complete


def test_random_content_never_raises_anything_else() -> None:
    chance = random.Random(23)
    examples = [
        *MESSAGES.values(), *STATUSES.values(), *NEWS.values(), *PREFERENCES.values(),
    ]  # fmt: skip
    pieces = [piece for body in examples for piece in _pieces(body)]
    for _ in range(3000):
        body = copy.deepcopy(chance.choice(examples))
        for _ in range(chance.randint(1, 6)):
            path = chance.choice(_paths(body))
            body = _changed(body, path, copy.deepcopy(chance.choice([*WRONG, *pieces])))
        try:
            for event in parse(body).events:
                _fits(event)
            places(body)
        except UnreadableBody:
            pass


def _pieces(value: Any) -> list[Any]:
    inner = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [value, *(piece for each in inner for piece in _pieces(each))]


def test_a_thousand_changes_in_under_half_a_second() -> None:
    """FR-1520. Meta puts at most that many into one delivery."""
    entries = []
    for number in range(1000):
        example = copy.deepcopy(list(MESSAGES.values())[number % len(MESSAGES)]["entry"][0])
        example["id"] = str(10**9 + number)
        entries.append(example)
    body = {"object": "whatsapp_business_account", "entry": entries}
    started = time.perf_counter()
    assert len(places(body)) == 1000 and len(parse(body).events) == 1000
    assert time.perf_counter() - started < 0.5


def test_nothing_of_a_person_is_in_a_repr() -> None:
    bodies = [*MESSAGES.values(), *PREFERENCES.values()]
    shown = " ".join(repr(event) for body in bodies for event in parse(body).events)
    for private in ("Sheena", "16505551234", "US.1349", "another color", "wamid", "receipt.pdf"):
        assert private not in shown
