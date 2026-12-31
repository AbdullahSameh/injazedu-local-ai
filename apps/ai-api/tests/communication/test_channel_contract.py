"""The contract of a channel (CM-M1-E3; FR-1229, FR-1230; specs/020 contracts/messaging-core.md A).
CM-M2's WhatsApp channel passes the same checks at the end, with Meta's own examples.

Amended by PF-M4b (2026-12-28), 022 contracts/deliveries.md P1–P4: places instead of accounts.
Amended by CM-M2 (2026-12-30), 023 receiving.md I4, W and sending.md O4, U: the credentials of a
call, uploads, news and a changed address."""

from __future__ import annotations

import hashlib
import hmac
import json
import pickle
import re
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from app.domain.communication.events import (
    Accepted,
    AccountNews,
    Address,
    IdentityChange,
    InboundMessage,
    OtherEvent,
    Place,
    Reaction,
    Rejected,
    SendRequest,
    StatusUpdate,
    Unknown,
    UnreadableBody,
    Uploaded,
)
from app.providers.channels import meta_webhook
from app.providers.channels.base import (
    AccountRef,
    ChannelAdapter,
    Credentials,
    MediaFailed,
    MediaRef,
    OutgoingStream,
    Secret,
)
from app.providers.channels.registry import CHANNELS
from app.providers.channels.whatsapp_cloud.channel import WhatsAppCloud

from tests.support.fake_channel import (
    SIGNATURE_HEADER,
    FakeChannel,
    business_of,
    deliveries,
    delivery,
    identity_change,
    message,
    reaction,
    status,
)
from tests.support.scripted_meta import FILES, Raw, ScriptedMeta, example

APP = Path(__file__).resolve().parents[2] / "app"
ACCOUNT = AccountRef(1, "100", "9100")
SECRET = Secret("very-secret")
CREDENTIALS = Credentials("7", Secret("very-secret too"), SECRET)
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
        delivery("200", {"type": "echo"}),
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
    assert isinstance(news, AccountNews) and news.account is None
    assert "100" not in repr(Place("1", "100")) and "1" not in repr(Place("1", None))


def test_news_says_what_to_ask_about(channel: FakeChannel) -> None:
    """023 W1. It is known, so its delivery is fully read."""
    kinds = {"template_status": "templates", "account_update": "connection",
             "quality_update": "connection"}  # fmt: skip
    for kind, about in kinds.items():
        parsed = channel.parse(delivery(None, {"type": kind}, business="3"))
        assert parsed.events == (AccountNews("3", about),) and parsed.complete  # type: ignore[arg-type]
    assert "3" not in repr(AccountNews("3", "templates"))


def test_a_changed_address_names_both(channel: FakeChannel) -> None:
    """023 I4."""
    new = {"wa_bsuid": "SA.2", "phone": "+966500000001"}
    (event,) = channel.parse(delivery("100", identity_change(PERSON, new))).events
    assert isinstance(event, IdentityChange)
    assert event.former == (Address("wa_bsuid", "SA.1"), Address("phone", "+966500000000"))
    assert event.current == (Address("wa_bsuid", "SA.2"), Address("phone", "+966500000001"))
    assert "SA." not in repr(event) and "9665" not in repr(event)


async def test_every_scripted_outcome_and_the_count_of_calls() -> None:
    scripted = (Rejected("busy", True, True), Unknown("timeout"), Accepted("id"))
    channel = FakeChannel("whatsapp_cloud", *scripted, RuntimeError("boom"))
    request = SendRequest(7, (), "hello")
    assert [await channel.send(ACCOUNT, CREDENTIALS, request) for _ in scripted] == list(scripted)
    with pytest.raises(RuntimeError):
        await channel.send(ACCOUNT, CREDENTIALS, request)
    assert isinstance(await channel.send(ACCOUNT, CREDENTIALS, request), Accepted)
    assert len(channel.calls) == 5


async def test_a_file_comes_in_chunks(channel: FakeChannel) -> None:
    async with channel.fetch_media(ACCOUNT, CREDENTIALS, MediaRef("m")) as stream:
        assert b"".join([chunk async for chunk in stream.chunks]) == b"fake"


async def test_a_file_goes_out_before_its_message(channel: FakeChannel) -> None:
    """023 U5: it is uploaded, or it is refused. There is nothing between the two."""

    async def chunks() -> AsyncIterator[bytes]:
        yield b"%PDF-"
        yield b"1.7"

    refused = Rejected("busy", True, True)
    channel.upload_outcomes = [refused]
    file = OutgoingStream("application/pdf", 8, chunks(), "a private name.pdf")
    assert await channel.upload_media(ACCOUNT, CREDENTIALS, file) == refused
    assert channel.uploads == [b"%PDF-1.7"] and channel.calls == []
    outcome = await channel.upload_media(ACCOUNT, CREDENTIALS, file)
    assert isinstance(outcome, Uploaded) and outcome.provider_media_id not in repr(outcome)
    assert "private" not in repr(file)


def test_a_secret_never_shows_its_value() -> None:
    assert SECRET.reveal() == "very-secret"
    shown = [repr(SECRET), str(SECRET), f"{SECRET}", f"{SECRET!r:>20}", f"{SECRET:>20}"]
    shown += [repr([SECRET]), repr(CREDENTIALS), str(CREDENTIALS)]
    assert not any("very-secret" in text for text in shown)
    with pytest.raises(TypeError):
        pickle.dumps(SECRET)


def test_the_application_has_one_channel_and_does_not_know_the_fake_one() -> None:
    """Core N4. Amended by CM-M2 (2026-12-30), 023 D-CM-44: WhatsApp is the first."""
    assert {name: type(channel) for name, channel in CHANNELS.items()} == {
        "whatsapp_cloud": WhatsAppCloud
    }
    for path in APP.rglob("*.py"):
        assert not re.search(r"fake_channel|FakeChannel", path.read_text()), path


def test_a_time_is_never_naive(channel: FakeChannel) -> None:
    moment = datetime(2026, 12, 26, 10, tzinfo=UTC)
    (event,) = channel.parse(delivery("1", message(PERSON, when=moment))).events
    assert isinstance(event, InboundMessage) and event.occurred_at == moment


# --- CM-M2: the real one ---


@pytest.fixture
def meta() -> Iterator[ScriptedMeta]:
    meta = ScriptedMeta()
    yield meta
    meta.the_end()


@pytest.fixture
def whatsapp(meta: ScriptedMeta) -> ChannelAdapter:
    return WhatsAppCloud(lambda: meta)


def test_whatsapp_answers_metas_handshake(whatsapp: ChannelAdapter) -> None:
    query = {"hub.mode": "subscribe", "hub.verify_token": "t", "hub.challenge": "42"}
    assert whatsapp.provider == "whatsapp_cloud"
    assert whatsapp.verify_handshake(query, "t") == "42"
    assert whatsapp.verify_handshake(query, "x") is None
    assert whatsapp.verify_handshake({}, "t") is None


def test_whatsapp_checks_the_exact_bytes(whatsapp: ChannelAdapter) -> None:
    raw = b'{"object": "whatsapp_business_account", "entry": []}'
    signed = hmac.new(b"key", raw, hashlib.sha256).hexdigest()
    headers = {meta_webhook.SIGNATURE_HEADER: f"sha256={signed}"}
    assert whatsapp.verify_signature(raw, headers, b"key")
    assert not whatsapp.verify_signature(raw + b" ", headers, b"key")
    assert not whatsapp.verify_signature(raw, headers, b"other")
    assert not whatsapp.verify_signature(raw, {}, b"key")


def test_whatsapp_reads_its_own_deliveries(whatsapp: ChannelAdapter) -> None:
    body = example("messages", "text")
    before = json.dumps(body)
    parsed = whatsapp.parse(body)
    assert [type(event) for event in parsed.events] == [InboundMessage] and parsed.complete
    assert {event.place for event in parsed.events} == whatsapp.places(body)
    assert whatsapp.parse(body) == parsed and json.dumps(body) == before
    for foreign in ({}, {"entry": 1}, delivery("100", message(PERSON))):
        for read in (whatsapp.parse, whatsapp.places):
            with pytest.raises(UnreadableBody) as error:
                read(foreign)
            assert str(error.value) == ""


async def test_whatsapp_opens_a_file_and_closes_its_line(
    whatsapp: ChannelAdapter, meta: ScriptedMeta
) -> None:
    meta.on("GET", "/55", {"url": f"https://{FILES}/a", "mime_type": "image/png", "file_size": 4})
    meta.on("GET", f"{FILES}/a", Raw(content=b"fake"))
    closed: list[bool] = []

    async def close() -> None:
        closed.append(True)

    meta.aclose = close  # type: ignore[method-assign]
    async with whatsapp.fetch_media(ACCOUNT, CREDENTIALS, MediaRef("55")) as stream:
        assert b"".join([chunk async for chunk in stream.chunks]) == b"fake"
        assert (stream.mime_type, stream.size_bytes, stream.sha256) == ("image/png", 4, None)
        assert closed == []
    assert closed == [True]
    meta.on("GET", "/55", {"url": "https://evil.example/a"})
    with pytest.raises(MediaFailed, match="unknown_server"):
        async with whatsapp.fetch_media(ACCOUNT, CREDENTIALS, MediaRef("55")):
            raise AssertionError("never opened")
    assert closed == [True, True]
