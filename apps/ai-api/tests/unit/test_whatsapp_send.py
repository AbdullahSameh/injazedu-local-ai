"""What WhatsApp gets, and what its answers mean (CM-M2 T1547; FR-1508, FR-1536, FR-1538…FR-1540;
specs/023 contracts/sending.md M, U4, U5, E3)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Any

import pytest
from app.domain.communication.events import (
    Accepted,
    Address,
    OutgoingFile,
    Rejected,
    SendRequest,
    TemplateContent,
    Unknown,
    Uploaded,
)
from app.providers.channels.base import AccountRef, Credentials, OutgoingStream, Secret
from app.providers.channels.whatsapp_cloud import graph
from app.providers.channels.whatsapp_cloud.channel import WhatsAppCloud

from tests.support.scripted_meta import (
    BreakOff,
    NoConnection,
    Raw,
    Refuse,
    ScriptedMeta,
    Silence,
    Slow,
    example,
)

NUMBER, WABA = "106540352242922", "102290129340398"
ACCOUNT = AccountRef(7, NUMBER, WABA)
CREDENTIALS = Credentials("7001", Secret("planted-app-secret"), Secret("planted-access-token"))
PHONE, USER_ID = Address("wa_id", "16505551234"), Address("wa_bsuid", "US.13491208655302741918")
MESSAGES = f"/{NUMBER}/messages"
TEXT = SendRequest(42, (PHONE, USER_ID), "Your order has shipped.")
PICTURE = OutgoingFile("1/aa/bb", "image/png", "shop.png", "900")
PLAN = OutgoingFile("1/aa/cc", "application/pdf", "خطة.pdf", "901")


@pytest.fixture
def meta() -> ScriptedMeta:
    return ScriptedMeta()


async def _sent(meta: ScriptedMeta, request: SendRequest) -> Any:
    """What WhatsApp got, without the parts that every message has."""
    meta.on("POST", MESSAGES, example("answers", "accepted"))
    outcome = await WhatsAppCloud(lambda: meta).send(ACCOUNT, CREDENTIALS, request)
    assert outcome == Accepted("wamid.HBgLMTY0NjcwNDM1OTUVAgARGBI1RjQyNUE3NEYxMzAzMzQ5MkEA")
    (call,) = meta.calls
    assert call.token == "planted-access-token" and set(call.query) == {"appsecret_proof"}
    body = call.json
    assert body.pop("messaging_product") == "whatsapp"
    assert body.pop("recipient_type") == "individual"
    assert body.pop("messaging_account_id") == WABA
    assert body.pop("biz_opaque_callback_data") == "injaz:42"
    return body


async def test_a_text(meta: ScriptedMeta) -> None:
    assert await _sent(meta, TEXT) == {
        "to": "16505551234", "type": "text",
        "text": {"body": "Your order has shipped.", "preview_url": False},
    }  # fmt: skip


@pytest.mark.parametrize(
    ("to", "field", "value"),
    [
        ((PHONE, USER_ID), "to", "16505551234"),
        ((USER_ID, PHONE), "recipient", USER_ID.value),
        ((USER_ID,), "recipient", USER_ID.value),
        ((Address("phone", "+16505551234"),), "to", "+16505551234"),
    ],
)
async def test_the_number_or_the_id_and_never_both(
    meta: ScriptedMeta, to: tuple[Address, ...], field: str, value: str
) -> None:
    """M2."""
    body = await _sent(meta, replace(TEXT, to=to))
    assert body[field] == value
    assert len({"to", "recipient"} & set(body)) == 1


async def test_an_answer_to_a_message(meta: ScriptedMeta) -> None:
    body = await _sent(meta, replace(TEXT, reply_to="wamid.before"))
    assert body["context"] == {"message_id": "wamid.before"}


async def test_a_picture_and_a_document(meta: ScriptedMeta) -> None:
    body = await _sent(meta, replace(TEXT, text="Our shop", file=PICTURE))
    assert (body["type"], body["image"]) == ("image", {"id": "900", "caption": "Our shop"})
    meta.calls.clear()
    body = await _sent(meta, replace(TEXT, text=None, file=PLAN))
    assert (body["type"], body["document"]) == ("document", {"id": "901", "filename": "خطة.pdf"})


def _template(params: dict[str, Any], *parts: dict[str, Any]) -> SendRequest:
    template = TemplateContent("reservation_confirmation", "en_US", params, parts)
    return replace(TEXT, text=None, template=template)


async def test_a_template_that_needs_nothing(meta: ScriptedMeta) -> None:
    body = await _sent(meta, _template({}, {"type": "BODY", "text": "Hello."}))
    assert (body["type"], body["template"]) == (
        "template", {"name": "reservation_confirmation", "language": {"code": "en_US"}},
    )  # fmt: skip


async def test_a_template_with_everything(meta: ScriptedMeta) -> None:
    """M4: a part only for what it needs, each value with its own name or in its order."""
    parts = (
        {"type": "HEADER", "format": "IMAGE"},
        {"type": "BODY", "text": "For {{number_of_guests}} on {{day}}."},
        {"type": "FOOTER", "text": "Lucky Shrub"},
        {"type": "BUTTONS", "buttons": [
            {"type": "QUICK_REPLY", "text": "Cancel"},
            {"type": "URL", "text": "Change", "url": "https://example.com/{{1}}"},
        ]},
    )  # fmt: skip
    params = {"body": {"day": "Saturday", "number_of_guests": "4"}, "buttons": {"1": "r/17"}}
    body = await _sent(meta, replace(_template(params, *parts), file=PICTURE))
    assert body["template"]["components"] == [
        {"type": "header", "parameters": [{"type": "image", "image": {"id": "900"}}]},
        {"type": "body", "parameters": [
            {"type": "text", "parameter_name": "number_of_guests", "text": "4"},
            {"type": "text", "parameter_name": "day", "text": "Saturday"},
        ]},
        {"type": "button", "sub_type": "url", "index": "1",
         "parameters": [{"type": "text", "text": "r/17"}]},
    ]  # fmt: skip


async def test_a_template_with_numbers_and_a_title(meta: ScriptedMeta) -> None:
    parts = (
        {"type": "HEADER", "format": "TEXT", "text": "Order {{1}}"},
        {"type": "BODY", "text": "{{2}} for {{1}}"},
    )
    body = await _sent(meta, _template({"header": ["17"], "body": ["Sara", "A book"]}, *parts))
    assert body["template"]["components"] == [
        {"type": "header", "parameters": [{"type": "text", "text": "17"}]},
        {"type": "body", "parameters": [
            {"type": "text", "text": "Sara"}, {"type": "text", "text": "A book"},
        ]},
    ]  # fmt: skip


async def test_a_template_with_a_document(meta: ScriptedMeta) -> None:
    request = _template({}, {"type": "HEADER", "format": "DOCUMENT"}, {"type": "BODY", "text": "x"})
    body = await _sent(meta, replace(request, file=PLAN))
    media = {"type": "document", "document": {"id": "901", "filename": "خطة.pdf"}}
    assert body["template"]["components"] == [{"type": "header", "parameters": [media]}]


@pytest.mark.parametrize(
    ("typed", "sent"),
    [
        ("course/7?a=1&b=2", "course/7?a=1&b=2"),
        ("دورة", "%D8%AF%D9%88%D8%B1%D8%A9"),
        ("two words", "two%20words"),
        ("already%20done", "already%20done"),
        ("100% sure", "100%25%20sure"),
        (" 17 ", "17"),
    ],
)
async def test_a_value_in_an_address(meta: ScriptedMeta, typed: str, sent: str) -> None:
    link = {"type": "URL", "text": "Open", "url": "https://example.com/{{1}}"}
    parts = ({"type": "BODY", "text": "Hello."}, {"type": "BUTTONS", "buttons": [link]})
    body = await _sent(meta, _template({"buttons": {"0": typed}}, *parts))
    (button,) = body["template"]["components"]
    assert button["parameters"] == [{"type": "text", "text": sent}]


# --- The answers ---


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        ({"messages": []}, Unknown("no_id")),
        ({"messages": [{"id": 5}]}, Unknown("no_id")),
        ({"messages": "x"}, Unknown("no_id")),
        ({}, Unknown("no_id")),
        (NoConnection, Rejected("no_connection", retryable=True, provably_not_sent=True)),
        (Silence, Unknown("no_answer")),
        (BreakOff(), Unknown("no_answer")),
        (Raw(200, b"<html>"), Unknown("no_answer")),
        (Raw(502, b"<html>"), Unknown("no_answer")),
        (Refuse(131047), Rejected("131047", provably_not_sent=True)),
        # E1: the code decides, and not the HTTP status.
        (Refuse(131000, 500), Unknown("131000")),
        (Refuse(131016, 500), Rejected("131016", retryable=True, provably_not_sent=True)),
        (Refuse(131047, 500), Rejected("131047", provably_not_sent=True)),
    ],
)
async def test_an_answer(meta: ScriptedMeta, answer: Any, outcome: Any) -> None:
    """M6, E1…E3."""
    meta.on("POST", MESSAGES, answer)
    assert await WhatsAppCloud(lambda: meta).send(ACCOUNT, CREDENTIALS, TEXT) == outcome
    assert len(meta.calls) == 1


async def test_nobody_to_write_to(meta: ScriptedMeta) -> None:
    request = replace(TEXT, to=())
    outcome = await WhatsAppCloud(lambda: meta).send(ACCOUNT, CREDENTIALS, request)
    assert outcome == Rejected("no_address") and meta.calls == []


async def test_metas_example_of_a_refusal(meta: ScriptedMeta) -> None:
    meta.on("POST", MESSAGES, Raw(429, json.dumps(example("answers", "refused")).encode()))
    outcome = await WhatsAppCloud(lambda: meta).send(ACCOUNT, CREDENTIALS, TEXT)
    assert isinstance(outcome, Rejected)
    assert (outcome.code, outcome.waits) == ("130429", "THROUGHPUT")


# --- The upload ---


async def _pieces(*pieces: bytes) -> AsyncIterator[bytes]:
    for piece in pieces:
        yield piece


def _file(size: int = 10) -> OutgoingStream:
    return OutgoingStream("application/pdf", size, _pieces(b"%PDF-", b"\r\n--x"), "secret name.pdf")


async def test_an_upload(meta: ScriptedMeta) -> None:
    """U4. A form as Meta asks for it. The name of the file says nothing."""
    meta.on("POST", f"/{NUMBER}/media", example("answers", "media") | {"id": "1037543291543636"})
    outcome = await WhatsAppCloud(lambda: meta).upload_media(ACCOUNT, CREDENTIALS, _file())
    assert outcome == Uploaded("1037543291543636")
    (call,) = meta.calls
    assert call.token == "planted-access-token" and set(call.query) == {"appsecret_proof"}
    assert int(call.headers["content-length"]) == len(call.body)
    assert "transfer-encoding" not in call.headers
    form = r"multipart/form-data; boundary=([0-9a-f]{32})"
    match = re.fullmatch(form, call.headers["content-type"])
    assert match is not None
    parts = call.body.split(f"--{match[1]}".encode())
    assert (parts[0], parts[-1]) == (b"", b"--\r\n")
    found = {}
    for part in parts[1:-1]:
        head, _, content = part.partition(b"\r\n\r\n")
        found[head.decode().strip()] = content.removesuffix(b"\r\n")
    assert found == {
        'Content-Disposition: form-data; name="messaging_product"': b"whatsapp",
        'Content-Disposition: form-data; name="type"': b"application/pdf",
        'Content-Disposition: form-data; name="file"; filename="file"\r\n'
        "Content-Type: application/pdf": b"%PDF-\r\n--x",
    }
    assert b"secret name" not in call.body


@pytest.mark.parametrize(
    ("answer", "code", "again"),
    [
        (NoConnection, "no_answer", True),
        (Silence, "no_answer", True),
        (BreakOff(), "no_answer", True),
        ({}, "no_id", True),
        # Even these prove it here: no message can have been sent.
        (Refuse(1), "1", True),
        (Refuse(131000, 500), "131000", True),
        (Refuse(131016, 500), "131016", True),
        (Refuse(130429, 429), "130429", True),
        (Refuse(131053), "131053", False),
        (Refuse(190, 401), "190", False),
    ],
)
async def test_a_failed_upload_proves_that_nothing_was_sent(
    meta: ScriptedMeta, answer: Any, code: str, again: bool
) -> None:
    """U5."""
    meta.on("POST", f"/{NUMBER}/media", answer)
    outcome = await WhatsAppCloud(lambda: meta).upload_media(ACCOUNT, CREDENTIALS, _file())
    assert isinstance(outcome, Rejected)
    assert (outcome.code, outcome.retryable, outcome.provably_not_sent) == (code, again, True)


async def test_an_upload_has_a_time(meta: ScriptedMeta, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.providers.channels.whatsapp_cloud import send

    given: list[float] = []
    real = graph.within

    async def within(seconds: float, work: Any) -> Any:
        given.append(seconds)
        return await real(min(seconds, 0.05), work)

    monkeypatch.setattr(graph, "within", within)
    meta.on("POST", f"/{NUMBER}/media", Slow(1.0))
    channel = WhatsAppCloud(lambda: meta)
    for size in (10, 40 * send.MB, 5000 * send.MB):
        outcome = await channel.upload_media(ACCOUNT, CREDENTIALS, _file(size))
        assert isinstance(outcome, Rejected) and outcome.code == "no_answer"
    assert [round(seconds) for seconds in given] == [60, 100, 600]


async def test_a_message_that_we_cannot_write_was_not_sent(
    meta: ScriptedMeta, caplog: pytest.LogCaptureFixture
) -> None:
    """E3: a fault of ours before the call. Nobody has to ask the customer whether it arrived."""
    broken = replace(TEXT, text=None, file=replace(PICTURE, mime_type="image/tiff"))
    outcome = await WhatsAppCloud(lambda: meta).send(ACCOUNT, CREDENTIALS, broken)
    assert outcome == Rejected("error", provably_not_sent=True) and meta.calls == []
    assert "shop.png" not in caplog.text


async def test_nothing_of_it_is_in_a_log(
    meta: ScriptedMeta, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    meta.on("POST", MESSAGES, Refuse(131047))
    meta.on("POST", f"/{NUMBER}/media", Refuse(131053))
    channel = WhatsAppCloud(lambda: meta)
    await channel.send(ACCOUNT, CREDENTIALS, TEXT)
    await channel.upload_media(ACCOUNT, CREDENTIALS, _file())
    logged = " ".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)
    for private in ("planted", "shipped", "16505551234", USER_ID.value, "secret name"):
        assert private not in logged
