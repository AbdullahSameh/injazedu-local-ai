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
    """`sha256` is hex, whatever form the provider uses. `name` is the sender's own."""

    provider_media_id: str = field(repr=False)
    mime_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    name: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class InboundMessage(_Placed):
    """A4. `kind` is a `messages.kind`, and `unsupported` for a type the adapter does not know.
    Then `unsupported_type` is the provider's word for it, as a code."""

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
    unsupported_type: str | None = None


@dataclass(frozen=True)
class IdentityChange(_Placed):
    """The provider says that a person has another address now (023 receiving.md I4). `former` and
    `current` are the same kinds of address, before and after."""

    account: str
    occurred_at: datetime
    former: tuple[Address, ...]
    current: tuple[Address, ...]
    business_account: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class OffersChoice(_Placed):
    """The person switched this business's offers off or on in the provider's own app (023
    receiving.md P10)."""

    account: str
    occurred_at: datetime
    addresses: tuple[Address, ...]
    stopped: bool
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
class AccountNews(_Placed):
    """Something changed at the provider: a reason to ask, and nothing more (023 receiving.md W).
    `about` is what is asked. It names no number (022 P2)."""

    business_account: str | None = field(repr=False)
    about: Literal["connection", "templates"]
    account: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class OtherEvent(_Placed):
    """A3: recognised, and applied by a later milestone. It keeps its delivery from being purged."""

    account: str | None
    kind: Literal["echo", "postback", "unsupported"]
    business_account: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class UnreadableMessage(_Placed):
    """Somebody wrote something, and what came of it cannot be stored (023 receiving.md P9). A
    message of a kind that the adapter does not know is not one of these: it has its row."""

    account: str | None
    business_account: str | None = field(default=None, repr=False)


ChannelEvent = (
    InboundMessage | IdentityChange | OffersChoice | Reaction | StatusUpdate | AccountNews
    | OtherEvent | UnreadableMessage
)  # fmt: skip


@dataclass(frozen=True)
class ParsedBody:
    """A2. `complete` is False when any part of the body was of a kind the adapter does not know."""

    events: tuple[ChannelEvent, ...]
    complete: bool


class UnreadableBody(Exception):
    """A1: the body is not one of this provider's. It carries nothing of the body."""


@dataclass(frozen=True)
class TemplateContent:
    """`components` as the provider gave them: they say where each value of `params` belongs."""

    name: str
    language: str
    params: JsonObject = field(default_factory=dict, repr=False)
    components: tuple[Any, ...] = field(default=(), repr=False)


@dataclass(frozen=True)
class OutgoingFile:
    """`provider_media_id` is there once the file was uploaded, which comes first (023 O1)."""

    storage_key: str
    mime_type: str
    name: str | None = field(default=None, repr=False)
    provider_media_id: str | None = field(default=None, repr=False)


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
    been sent. `waits` names the provider's limit that was reached. Then nothing was sent and the
    reply is not at fault, so it is no try at all (023 sending.md D1)."""

    code: str
    retryable: bool = False
    provably_not_sent: bool = False
    retry_after_s: int | None = None
    waits: Literal["PAIR_RATE", "THROUGHPUT"] | None = None


@dataclass(frozen=True)
class Unknown:
    reason: str


SendOutcome = Accepted | Rejected | Unknown


@dataclass(frozen=True)
class Uploaded:
    provider_media_id: str = field(repr=False)


# 023 sending.md U5: a failed upload proves that nothing was sent, so there is no `Unknown`.
UploadOutcome = Uploaded | Rejected

# 023 sending.md E: what a refusal is a reason for, besides. The same code says the same, whether it
# is an answer or comes later as a status.
Follow = Literal["ask_connection", "ask_templates", "payment"]
