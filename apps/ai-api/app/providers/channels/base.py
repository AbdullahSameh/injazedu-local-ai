"""The one contract every channel fulfils (CM-M1-E3; specs/020 contracts/messaging-core.md A).

`tests/communication/test_channel_contract.py` holds the checks. CM-M2's channel runs them too.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.communication.events import (
    JsonObject,
    ParsedBody,
    Place,
    Provider,
    SendOutcome,
    SendRequest,
)


class Secret:
    """A8: a credential that no `repr`, `str`, format or error can show."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def reveal(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Secret(***)"

    __str__ = __repr__

    def __format__(self, spec: str) -> str:
        return repr(self)

    def __reduce__(self) -> str:
        raise TypeError("a Secret cannot be pickled")


@dataclass(frozen=True)
class AccountRef:
    id: int
    external_id: str


@dataclass(frozen=True)
class MediaRef:
    provider_media_id: str = field(repr=False)


@dataclass(frozen=True)
class MediaStream:
    mime_type: str
    size_bytes: int | None
    chunks: AsyncIterator[bytes] = field(repr=False)


@dataclass(frozen=True)
class Capabilities:
    max_text_chars: int
    templates: bool
    media_types: frozenset[str]


class ChannelAdapter(Protocol):
    @property
    def provider(self) -> Provider: ...

    def verify_handshake(self, query: Mapping[str, str], verify_token: str) -> str | None: ...

    def verify_signature(
        self, raw_body: bytes, headers: Mapping[str, str], app_secret: bytes
    ) -> bool: ...

    def places(self, body: JsonObject) -> frozenset[Place]:
        """Every place a delivery names, with an event or not (022 contracts/deliveries.md P3).
        Raises only `UnreadableBody` (A1)."""
        ...

    def parse(self, body: JsonObject) -> ParsedBody:
        """Pure. Raises only `UnreadableBody` (A1)."""
        ...

    async def send(
        self, account: AccountRef, secret: Secret, request: SendRequest
    ) -> SendOutcome: ...

    async def fetch_media(
        self, account: AccountRef, secret: Secret, ref: MediaRef
    ) -> MediaStream: ...

    def capabilities(self) -> Capabilities: ...
