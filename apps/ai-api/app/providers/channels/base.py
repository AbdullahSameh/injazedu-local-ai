"""The one contract every channel fulfils (CM-M1-E3; specs/020 contracts/messaging-core.md A).

`tests/communication/test_channel_contract.py` holds the checks. CM-M2's channel runs them too, and
brought the credentials of a call, the upload and the business account (specs/023 sending.md O4, U).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Mapping
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.communication.events import (
    Follow,
    JsonObject,
    ParsedBody,
    Place,
    Provider,
    SendOutcome,
    SendRequest,
    UploadOutcome,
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
class Credentials:
    """What one call needs, opened for it and kept nowhere. `app_id` is the provider's public number
    of the app, and no secret."""

    app_id: str
    app_secret: Secret
    token: Secret


@dataclass(frozen=True)
class AccountRef:
    """`business_account` is the provider's account that the number stands under."""

    id: int
    external_id: str
    business_account: str | None = None


@dataclass(frozen=True)
class MediaRef:
    provider_media_id: str = field(repr=False)


@dataclass(frozen=True)
class MediaStream:
    """A file on its way in, with what the provider says about it. `sha256` is hex."""

    mime_type: str | None
    size_bytes: int | None
    chunks: AsyncIterator[bytes] = field(repr=False)
    sha256: str | None = None


class MediaFailed(Exception):
    """Why a file did not come, as a code (023 receiving.md F5). `rejected`: another try can only
    end the same way. `access`: the provider did not let us, so our access is asked about."""

    def __init__(self, code: str, *, rejected: bool = False, access: bool = False) -> None:
        super().__init__(code)
        self.code = code
        self.rejected = rejected
        self.access = access


# The provider does not know the file, or not with this access. Which of the two, it does not say.
NOT_FOUND = "not_found"
# The file is at a server that the adapter does not know, so it was given nothing.
UNKNOWN_SERVER = "unknown_server"


@dataclass(frozen=True)
class OutgoingStream:
    """A file on its way out. The caller has checked it and knows its size."""

    mime_type: str
    size_bytes: int
    chunks: AsyncIterator[bytes] = field(repr=False)
    name: str | None = field(default=None, repr=False)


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
        self, account: AccountRef, credentials: Credentials, request: SendRequest
    ) -> SendOutcome: ...

    async def upload_media(
        self, account: AccountRef, credentials: Credentials, file: OutgoingStream
    ) -> UploadOutcome:
        """Before the message that shows the file. It reaches nobody by itself."""
        ...

    def follows(self, code: str) -> Follow | None:
        """What a refusal with this code is a reason for (023 sending.md E)."""
        ...

    def fetch_media(
        self, account: AccountRef, credentials: Credentials, ref: MediaRef
    ) -> AbstractAsyncContextManager[MediaStream]:
        """Open while its pieces are read. Raises only `MediaFailed`, also in between."""
        ...

    def capabilities(self) -> Capabilities: ...
