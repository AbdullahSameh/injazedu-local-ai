"""What every channel is reduced to (CM-M1, specs/020 contracts/messaging-core.md A): the events of
a delivery, a message to send, and the three outcomes of sending it.

Everything that holds a person's words, name or address, or a provider's message number, is left
out of `repr()`, so that no traceback or log line can show it (Core N2, research F71).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

Provider = Literal["whatsapp_cloud", "messenger", "instagram", "telegram_bot"]
Status = Literal["sent", "delivered", "read", "failed"]
JsonObject = Mapping[str, Any]

_CODE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def clean_code(value: str | None) -> str | None:
    """A provider's error code as it may be stored. Anything that could be a sentence is `other`."""
    if value is None:
        return None
    return value if _CODE.fullmatch(value) else "other"


@dataclass(frozen=True)
class Address:
    """One address of a person on one account. `kind` is a `contact_identities.kind`."""

    kind: str
    value: str = field(repr=False)


@dataclass(frozen=True)
class Place:
    """Where a part of a delivery belongs (022 contracts/deliveries.md P1). For WhatsApp: the id of
    the WhatsApp account, and the phone number id. One of the two may be missing."""

    business_account: str | None = field(repr=False)
    account: str | None = field(repr=False)


class _Placed:
    """An event's own place. `account` is a field of each event."""

    account: str | None
    business_account: str | None

    @property
    def place(self) -> Place:
        return Place(self.business_account, self.account)


@dataclass(frozen=True)
class IncomingFile:
    provider_media_id: str = field(repr=False)
    mime_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None


@dataclass(frozen=True)
class InboundMessage(_Placed):
    """A4. `kind` is a `messages.kind`, and `unsupported` for a type the adapter does not know."""

    account: str
    provider_message_id: str = field(repr=False)
    occurred_at: datetime
    addresses: tuple[Address, ...]
    kind: str
    text: str | None = field(default=None, repr=False)
    profile_name: str | None = field(default=None, repr=False)
    files: tuple[IncomingFile, ...] = ()
    reply_to: str | None = field(default=None, repr=False)
    business_account: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Reaction(_Placed):
    """`emoji` is None when the person took the reaction back."""

    account: str
    provider_message_id: str = field(repr=False)
    occurred_at: datetime
    target: str = field(repr=False)
    emoji: str | None = field(default=None, repr=False)
    business_account: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class StatusUpdate(_Placed):
    """`reference` is our own id of the reply, which the provider gives back (A6)."""

    account: str
    provider_message_id: str = field(repr=False)
    status: Status
    occurred_at: datetime
    reference: int | None = None
    error_code: str | None = None
    pricing: JsonObject | None = None
    business_account: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class OtherEvent(_Placed):
    """A3: recognised, and applied by a later milestone. It keeps its delivery from being purged.
    News about a template or an account names no number (022 P2)."""

    account: str | None
    kind: Literal[
        "template_status", "account_update", "quality_update", "echo", "postback", "unsupported"
    ]
    business_account: str | None = field(default=None, repr=False)


ChannelEvent = InboundMessage | Reaction | StatusUpdate | OtherEvent


@dataclass(frozen=True)
class ParsedBody:
    """A2. `complete` is False when any part of the body was of a kind the adapter does not know."""

    events: tuple[ChannelEvent, ...]
    complete: bool


class UnreadableBody(Exception):
    """A1: the body is not one of this provider's. It carries nothing of the body."""


@dataclass(frozen=True)
class TemplateContent:
    name: str
    language: str
    params: JsonObject = field(default_factory=dict, repr=False)


@dataclass(frozen=True)
class OutgoingFile:
    storage_key: str
    mime_type: str


@dataclass(frozen=True)
class SendRequest:
    """One reply, as a channel gets it. `reference` is our id of it, which comes back with its
    statuses. `to` holds the address the person wrote from first."""

    reference: int
    to: tuple[Address, ...]
    text: str | None = field(default=None, repr=False)
    template: TemplateContent | None = None
    file: OutgoingFile | None = None
    reply_to: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class Accepted:
    provider_message_id: str = field(repr=False)


@dataclass(frozen=True)
class Rejected:
    """A6, A7. Both flags are needed for another try: the provider allows one, and nothing can have
    been sent."""

    code: str
    retryable: bool = False
    provably_not_sent: bool = False
    retry_after_s: int | None = None


@dataclass(frozen=True)
class Unknown:
    reason: str


SendOutcome = Accepted | Rejected | Unknown
