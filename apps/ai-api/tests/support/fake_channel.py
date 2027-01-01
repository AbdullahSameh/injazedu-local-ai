"""A channel that exists only in the tests (CM-M1-E3, EC-15, FR-1230): WhatsApp's shape, with
scripted outcomes and a counter of calls. Nothing under `app/` may import it (Core N4).

A delivery is a plain body: `{"entries": [{"business": "...", "account": "...", "items": [...]}]}`.
The builders below write its items.

Amended by PF-M4b (2026-12-28), 022 contracts/deliveries.md P: an entry names a business account
too, and may name no number.
Amended by CM-M2 (2026-12-30), 023 receiving.md I4, W and sending.md U: a changed address, news as
an event of its own, uploads, and the credentials of a call; (2026-12-31) P10: offers switched off.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import itertools
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any, Literal

from app.domain.communication.events import (
    Accepted,
    AccountNews,
    Address,
    ChannelEvent,
    Follow,
    IdentityChange,
    InboundMessage,
    IncomingFile,
    JsonObject,
    OffersChoice,
    OtherEvent,
    ParsedBody,
    Place,
    Provider,
    Reaction,
    SendOutcome,
    SendRequest,
    StatusUpdate,
    UnreadableBody,
    UnreadableMessage,
    Uploaded,
    UploadOutcome,
)
from app.providers.channels.base import (
    AccountRef,
    Capabilities,
    Credentials,
    MediaRef,
    MediaStream,
    OutgoingStream,
)

SIGNATURE_HEADER = "x-fake-signature"
_KINDS = ("text", "image", "audio", "video", "document", "sticker", "location", "button")
_LATER = ("echo", "postback")
# What Meta calls its news, and what each is a reason to ask about.
_NEWS: dict[str, Literal["connection", "templates"]] = {
    "template_status": "templates", "account_update": "connection", "quality_update": "connection",
}  # fmt: skip

Scripted = SendOutcome | Exception | Callable[[SendRequest], SendOutcome]
_numbers = itertools.count(1)


def new_id(prefix: str = "fake") -> str:
    """A provider's message number that no other test uses."""
    return f"{prefix}.{next(_numbers)}.{datetime.now(UTC).timestamp()}"


def at(moment: datetime) -> float:
    return moment.timestamp()


def message(
    person: Mapping[str, str],
    text: str | None = "hello",
    *,
    id: str | None = None,
    when: datetime | None = None,
    kind: str = "text",
    name: str | None = None,
    reply_to: str | None = None,
    files: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "type": "message", "id": id or new_id("in"), "ts": at(when or datetime.now(UTC)),
        "from": dict(person), "kind": kind, "text": text, "name": name, "reply_to": reply_to,
        "files": files or [],
    }  # fmt: skip


def identity_change(
    former: Mapping[str, str], current: Mapping[str, str], *, when: datetime | None = None
) -> dict[str, Any]:
    return {
        "type": "identity_change", "ts": at(when or datetime.now(UTC)), "former": dict(former),
        "current": dict(current),
    }  # fmt: skip


def offers(
    person: Mapping[str, str], *, stopped: bool, when: datetime | None = None
) -> dict[str, Any]:
    """The person switches this business's offers off or on in the app itself."""
    return {
        "type": "offers", "ts": at(when or datetime.now(UTC)), "from": dict(person),
        "stopped": stopped,
    }  # fmt: skip


def reaction(target: str, emoji: str | None, *, when: datetime | None = None) -> dict[str, Any]:
    return {
        "type": "reaction", "id": new_id("re"), "ts": at(when or datetime.now(UTC)),
        "target": target, "emoji": emoji,
    }  # fmt: skip


def status(
    provider_message_id: str,
    state: str,
    *,
    when: datetime | None = None,
    reference: int | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    return {
        "type": "status", "id": provider_message_id, "state": state,
        "ts": at(when or datetime.now(UTC)), "reference": reference, "error": error,
    }  # fmt: skip


def business_of(account: str) -> str:
    """The business account that a test's number stands under, unless the test says another."""
    return f"9{account}"


def delivery(
    account: str | None, *items: dict[str, Any], business: str | None = None
) -> dict[str, Any]:
    under = business or (business_of(account) if account else None)
    return {"entries": [{"business": under, "account": account, "items": list(items)}]}


def deliveries(*bodies: dict[str, Any]) -> dict[str, Any]:
    """Several accounts in one delivery."""
    return {"entries": [entry for body in bodies for entry in body["entries"]]}


class FakeChannel:
    """`outcomes` are used one after the other; afterwards every send is accepted. `calls` keeps
    every request, so a test can count them. `uploads` and `upload_outcomes` are the same for files,
    and `asked_with` keeps the credentials of every call."""

    def __init__(self, provider: Provider = "whatsapp_cloud", *outcomes: Scripted) -> None:
        self._provider = provider
        self.outcomes: list[Scripted] = list(outcomes)
        self.calls: list[SendRequest] = []
        self.uploads: list[bytes] = []
        self.upload_outcomes: list[UploadOutcome | Exception] = []
        self.asked_with: list[Credentials] = []
        self.reasons: dict[str, Follow] = {}
        """What a refusal with a code is a reason for."""
        self.delay_s = 0.0

    @property
    def provider(self) -> Provider:
        return self._provider

    def verify_handshake(self, query: Mapping[str, str], verify_token: str) -> str | None:
        if not hmac.compare_digest(query.get("token", ""), verify_token):
            return None
        return query.get("challenge")

    def sign(self, raw_body: bytes, app_secret: bytes) -> str:
        return hmac.new(app_secret, raw_body, hashlib.sha256).hexdigest()

    def verify_signature(
        self, raw_body: bytes, headers: Mapping[str, str], app_secret: bytes
    ) -> bool:
        given = headers.get(SIGNATURE_HEADER, "")
        return hmac.compare_digest(given, self.sign(raw_body, app_secret))

    def places(self, body: JsonObject) -> frozenset[Place]:
        return frozenset(event.place for event in self.parse(body).events) | frozenset(
            Place(entry["business"], entry["account"]) for entry in body["entries"]
        )

    def parse(self, body: JsonObject) -> ParsedBody:
        try:
            events = [
                self._event(entry["business"], entry["account"], item)
                for entry in body["entries"]
                for item in entry["items"]
            ]
        except (KeyError, TypeError, ValueError, AttributeError):
            raise UnreadableBody from None
        complete = not any(
            isinstance(event, UnreadableMessage)
            or isinstance(event, OtherEvent) and event.kind == "unsupported"
            or isinstance(event, InboundMessage) and event.kind == "unsupported"
            for event in events
        )  # fmt: skip
        return ParsedBody(tuple(events), complete)

    def _event(
        self, business: str | None, account: str | None, item: Mapping[str, Any]
    ) -> ChannelEvent:
        kind = item["type"]
        if kind in _LATER:
            return OtherEvent(account, kind, business)
        if kind in _NEWS:
            return AccountNews(business, _NEWS[kind], account)
        if kind == "lost":
            return UnreadableMessage(account, business)
        if kind not in ("message", "reaction", "status", "identity_change", "offers"):
            return OtherEvent(account, "unsupported", business)
        if account is None:
            raise ValueError
        when = datetime.fromtimestamp(item["ts"], UTC)
        if kind == "identity_change":
            former, current = (
                tuple(Address(k, v) for k, v in item[side].items())
                for side in ("former", "current")
            )
            return IdentityChange(account, when, former, current, business)
        if kind == "offers":
            who = tuple(Address(k, v) for k, v in item["from"].items())
            return OffersChoice(account, when, who, item["stopped"], business)
        if kind == "status":
            return StatusUpdate(
                account, item["id"], item["state"], when, item["reference"], item["error"],
                business_account=business,
            )  # fmt: skip
        if kind == "reaction":
            return Reaction(account, item["id"], when, item["target"], item["emoji"], business)
        known = item["kind"] in _KINDS
        return InboundMessage(
            account=account,
            provider_message_id=item["id"],
            occurred_at=when,
            addresses=tuple(Address(k, v) for k, v in item["from"].items()),
            kind=item["kind"] if known else "unsupported",
            text=item["text"] if known else None,
            profile_name=item["name"],
            files=tuple(IncomingFile(**file) for file in item["files"]),
            reply_to=item["reply_to"],
            business_account=business,
            unsupported_type=None if known else item["kind"],
        )

    async def send(
        self, account: AccountRef, credentials: Credentials, request: SendRequest
    ) -> SendOutcome:
        self.calls.append(request)
        self.asked_with.append(credentials)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        scripted: Scripted = self.outcomes.pop(0) if self.outcomes else Accepted(new_id("out"))
        if isinstance(scripted, Exception):
            raise scripted
        return scripted(request) if callable(scripted) else scripted

    async def upload_media(
        self, account: AccountRef, credentials: Credentials, file: OutgoingStream
    ) -> UploadOutcome:
        self.asked_with.append(credentials)
        self.uploads.append(b"".join([chunk async for chunk in file.chunks]))
        scripted = self.upload_outcomes.pop(0) if self.upload_outcomes else Uploaded(new_id("file"))
        if isinstance(scripted, Exception):
            raise scripted
        return scripted

    def follows(self, code: str) -> Follow | None:
        return self.reasons.get(code)

    @asynccontextmanager
    async def fetch_media(
        self, account: AccountRef, credentials: Credentials, ref: MediaRef
    ) -> AsyncIterator[MediaStream]:
        async def chunks() -> AsyncIterator[bytes]:
            yield b"fake"

        yield MediaStream("image/png", 4, chunks())

    def capabilities(self) -> Capabilities:
        return Capabilities(4096, True, frozenset({"image/png", "application/pdf"}))
