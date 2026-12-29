"""The contract of a channel (CM-M1-E3; FR-1229, FR-1230; specs/020 contracts/messaging-core.md A).
CM-M2's WhatsApp channel joins `CHANNELS_UNDER_TEST` and passes the same checks.

Amended by PF-M4b (2026-12-28), 022 contracts/deliveries.md P1–P4: places instead of accounts."""

from __future__ import annotations

import json
import pickle
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.domain.communication.events import (
    Accepted,
    InboundMessage,
    OtherEvent,
    Place,
    Reaction,
    Rejected,
    SendRequest,
    StatusUpdate,
    Unknown,
    UnreadableBody,
)
from app.providers.channels.base import AccountRef, ChannelAdapter, MediaRef, Secret
from app.providers.channels.registry import CHANNELS

from tests.support.fake_channel import (
    SIGNATURE_HEADER,
    FakeChannel,
    business_of,
    deliveries,
    delivery,
    message,
    reaction,
    status,
)

APP = Path(__file__).resolve().parents[2] / "app"
ACCOUNT = AccountRef(1, "100")
SECRET = Secret("very-secret")
PERSON = {"wa_bsuid": "SA.1", "phone": "+966500000000"}


@pytest.fixture
def channel() -> FakeChannel:
    return FakeChannel()


def test_the_fake_channel_is_a_channel(channel: FakeChannel) -> None:
    adapter: ChannelAdapter = channel
    assert adapter.provider in ("whatsapp_cloud", "messenger", "instagram", "telegram_bot")
    assert adapter.capabilities().max_text_chars == 4096


def test_the_handshake_answers_only_the_right_token(channel: FakeChannel) -> None:
    assert channel.verify_handshake({"token": "t", "challenge": "42"}, "t") == "42"
    assert channel.verify_handshake({"token": "x", "challenge": "42"}, "t") is None
    assert channel.verify_handshake({}, "t") is None


def test_the_signature_is_of_the_exact_bytes(channel: FakeChannel) -> None:
    raw = b'{"entries": []}'
    headers = {SIGNATURE_HEADER: channel.sign(raw, b"key")}
    assert channel.verify_signature(raw, headers, b"key")
    assert not channel.verify_signature(raw + b" ", headers, b"key")
    assert not channel.verify_signature(raw, headers, b"other")
    assert not channel.verify_signature(raw, {}, b"key")


def test_parse_reads_every_kind_and_changes_nothing(channel: FakeChannel) -> None:
    body = deliveries(
        delivery("100", message(PERSON), reaction("m", "👍"), status("m", "read", reference=7)),
        delivery("200", {"type": "template_status"}),
    )
    before = json.dumps(body)
    parsed = channel.parse(body)

    assert [type(event) for event in parsed.events] == [
        InboundMessage, Reaction, StatusUpdate, OtherEvent,
    ]  # fmt: skip
    first = parsed.events[0]
    assert isinstance(first, InboundMessage)
    assert {address.kind for address in first.addresses} == {"wa_bsuid", "phone"}
    assert first.occurred_at.tzinfo is not None
    assert parsed.complete
    assert channel.places(body) == {Place(business_of(n), n) for n in ("100", "200")}
    assert {event.place for event in parsed.events} == channel.places(body)
    assert channel.parse(body) == parsed
    assert json.dumps(body) == before


def test_an_unknown_kind_is_kept_and_the_body_is_not_complete(channel: FakeChannel) -> None:
    parsed = channel.parse(delivery("100", message(PERSON, kind="hologram", text="x")))
    (event,) = parsed.events
    assert isinstance(event, InboundMessage)
    assert (event.kind, event.text) == ("unsupported", None)
    assert not parsed.complete
    assert not channel.parse(delivery("100", {"type": "hologram"})).complete


@pytest.mark.parametrize("body", [{}, {"entries": 1}, {"entries": [{}]}, {"entries": [None]}])
def test_a_foreign_body_is_unreadable_and_says_nothing(channel: FakeChannel, body: dict) -> None:
    for read in (channel.parse, channel.places):
        with pytest.raises(UnreadableBody) as error:
            read(body)
        assert str(error.value) == ""


def test_a_place_is_named_also_without_an_event_or_a_number(channel: FakeChannel) -> None:
    """022 P2, P3."""
    body = deliveries(
        delivery("100", business="1"),
        delivery("100", message(PERSON), business="2"),
        delivery(None, {"type": "account_update"}, business="3"),
    )
    assert channel.places(body) == {Place("1", "100"), Place("2", "100"), Place("3", None)}
    news = channel.parse(body).events[-1]
    assert isinstance(news, OtherEvent) and news.account is None
    assert "100" not in repr(Place("1", "100")) and "1" not in repr(Place("1", None))


async def test_every_scripted_outcome_and_the_count_of_calls() -> None:
    scripted = (Rejected("busy", True, True), Unknown("timeout"), Accepted("id"))
    channel = FakeChannel("whatsapp_cloud", *scripted, RuntimeError("boom"))
    request = SendRequest(7, (), "hello")
    assert [await channel.send(ACCOUNT, SECRET, request) for _ in scripted] == list(scripted)
    with pytest.raises(RuntimeError):
        await channel.send(ACCOUNT, SECRET, request)
    assert isinstance(await channel.send(ACCOUNT, SECRET, request), Accepted)
    assert len(channel.calls) == 5


async def test_a_file_comes_in_chunks(channel: FakeChannel) -> None:
    stream = await channel.fetch_media(ACCOUNT, SECRET, MediaRef("m"))
    assert b"".join([chunk async for chunk in stream.chunks]) == b"fake"


def test_a_secret_never_shows_its_value() -> None:
    assert SECRET.reveal() == "very-secret"
    shown = [repr(SECRET), str(SECRET), f"{SECRET}", f"{SECRET!r:>20}", f"{SECRET:>20}"]
    shown.append(repr([SECRET]))
    assert not any("very-secret" in text for text in shown)
    with pytest.raises(TypeError):
        pickle.dumps(SECRET)


def test_the_application_has_no_channel_and_does_not_know_the_fake_one() -> None:
    """EC-15, Core N4."""
    assert dict(CHANNELS) == {}
    for path in APP.rglob("*.py"):
        assert not re.search(r"fake_channel|FakeChannel", path.read_text()), path


def test_a_time_is_never_naive(channel: FakeChannel) -> None:
    moment = datetime(2026, 12, 26, 10, tzinfo=UTC)
    (event,) = channel.parse(delivery("1", message(PERSON, when=moment))).events
    assert isinstance(event, InboundMessage) and event.occurred_at == moment
