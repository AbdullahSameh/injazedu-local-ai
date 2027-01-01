"""One call to Meta (CM-M2, FR-1552; specs/023 contracts/asking-meta.md G, D-CM-57, D-CM-58).

Two calls carry a secret in their address, because Meta documents no other way. So nothing here logs
or keeps an address, a header, a body or an answer, and an error says what happened and never where:
the library's own errors know the request and are left behind. The calls go straight to the
transport, because `httpx`'s client writes the address of every call into its log.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
from app.providers.channels.base import Credentials, OutgoingStream, Secret

SERVER = "https://graph.facebook.com"
VERSION = "v27.0"

# G4. A call, and the longest that a connection may take of it.
CALL_S = 5.0
CONNECT_S = 5.0
# The longest silence between two pieces of a file. How long all of it may take, its caller knows.
SILENCE_S = 30.0
# An answer longer than this is none. A page of a hundred templates has a few hundred kilobytes.
MOST_BYTES = 4 * 1024 * 1024
PAGE = 100

Fields = dict[str, str]
Transport = Callable[[], httpx.AsyncBaseTransport]


class MetaError(Exception):
    """What became of a call. It never holds an address, a value or Meta's own words."""


class NoConnection(MetaError):
    """Meta was not reached at all, so nothing can have happened there."""


class NoAnswer(MetaError):
    """No answer, a broken one, or one that cannot be read. Meta may have done it all the same."""


class Refused(MetaError):
    """Meta says no. The code decides, and not the HTTP status or the text (sending.md E1)."""

    def __init__(self, code: int) -> None:
        super().__init__(f"refused ({code})")
        self.code = code


# What the library raises, by what it means.
_NEVER_THERE = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)
_BROKEN = (httpx.HTTPError, httpx.InvalidURL, httpx.StreamError, OSError, TimeoutError)


@dataclass(frozen=True)
class Listed:
    """`complete` is False when Meta had more than was asked for."""

    items: list[dict[str, Any]]
    complete: bool


def new_transport() -> httpx.AsyncBaseTransport:
    # No environment variable may send these calls through somebody else's server.
    return httpx.AsyncHTTPTransport(trust_env=False)


class Graph:
    """The calls of one task, with one organisation's credentials. It is closed after use."""

    def __init__(self, credentials: Credentials, transport: Transport = new_transport) -> None:
        self._credentials = credentials
        self._transport = transport()

    def __repr__(self) -> str:
        return "Graph()"

    async def __aenter__(self) -> Graph:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._transport.aclose()

    async def get(
        self, path: str, fields: Fields | None = None, *, seconds: float = CALL_S
    ) -> dict[str, Any]:
        return await self._call("GET", path, self._proven(fields), self._bearer(), seconds=seconds)

    async def post(
        self, path: str, body: dict[str, Any] | None = None, *, seconds: float = CALL_S
    ) -> dict[str, Any]:
        return await self._call(
            "POST", path, self._proven(), self._bearer(), json=body or {}, seconds=seconds
        )

    async def upload(
        self, path: str, fields: Fields, file: OutgoingStream, *, seconds: float
    ) -> dict[str, Any]:
        """A form with one file, whose pieces go out as they are read. Its name says nothing: the
        message that shows it has the real one."""
        edge = secrets.token_hex(16)
        lines = [
            f'--{edge}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
            for name, value in {**fields, "type": file.mime_type}.items()
        ]
        lines.append(
            f'--{edge}\r\nContent-Disposition: form-data; name="file"; filename="file"\r\n'
            f"Content-Type: {file.mime_type}\r\n\r\n"
        )
        head, tail = "".join(lines).encode(), f"\r\n--{edge}--\r\n".encode()
        headers = {
            "content-type": f"multipart/form-data; boundary={edge}",
            "content-length": str(len(head) + file.size_bytes + len(tail)),
        }
        return await self._call(
            "POST", path, self._proven(), {**self._bearer(), **headers},
            content=_form(head, file.chunks, tail), seconds=seconds,
        )  # fmt: skip

    async def listed(self, path: str, fields: Fields, most: int) -> Listed:
        """Page by page. The address that Meta gives for the next page holds the token, so only its
        cursor is used."""
        items: list[dict[str, Any]] = []
        after: str | None = None
        while True:
            page = {**fields, "limit": str(PAGE)} | ({"after": after} if after else {})
            answer = await self.get(path, page)
            found = answer.get("data")
            if not isinstance(found, list):
                raise NoAnswer
            items += [item for item in found if isinstance(item, dict)]
            paging = answer.get("paging")
            cursors = paging.get("cursors") if isinstance(paging, dict) else None
            following = cursors.get("after") if isinstance(cursors, dict) else None
            more = isinstance(paging, dict) and bool(paging.get("next"))
            if not more or not isinstance(following, str) or following == after:
                return Listed(items[:most], len(items) <= most and not more)
            if len(items) >= most:
                return Listed(items[:most], False)
            after = following

    async def about_token(self, token: Secret) -> dict[str, Any]:
        """G5. Asked with the app's own token, so the answer also proves the app secret."""
        own = f"{self._credentials.app_id}|{self._credentials.app_secret.reveal()}"
        proven = {"authorization": f"Bearer {own}"}
        return await self._call("GET", "debug_token", {"input_token": token.reveal()}, proven)

    async def exchanged(self, token: Secret, *, seconds: float) -> dict[str, Any]:
        """T2: the same token, valid for 60 days from now."""
        return await self._call(
            "GET",
            "oauth/access_token",
            {
                "grant_type": "fb_exchange_token",
                "client_id": self._credentials.app_id,
                "client_secret": self._credentials.app_secret.reveal(),
                "set_token_expires_in_60_days": "true",
                "fb_exchange_token": token.reveal(),
            },
            {},
            seconds=seconds,
        )

    @asynccontextmanager
    async def file(self, address: str) -> AsyncIterator[tuple[int, AsyncIterator[bytes]]]:
        """The status, and the bytes as they come. The caller has made sure whose server it is,
        because it gets the token (D-CM-58)."""
        response = await within(SILENCE_S, self._opened(address))
        try:
            yield response.status_code, _pieces(response)
        finally:
            await response.aclose()

    async def _opened(self, address: str) -> httpx.Response:
        request = httpx.Request(
            "GET",
            address,
            # As it is: what a server packs could be a thousand times larger here.
            headers={**self._bearer(), "accept-encoding": "identity"},
            extensions={"timeout": httpx.Timeout(SILENCE_S, connect=CONNECT_S).as_dict()},
        )
        return await self._transport.handle_async_request(request)

    def _bearer(self) -> Fields:
        return {"authorization": f"Bearer {self._credentials.token.reveal()}"}

    def _proven(self, fields: Fields | None = None) -> Fields:
        """G2: a token that was stolen alone is worth nothing."""
        proof = hmac.new(
            self._credentials.app_secret.reveal().encode(),
            self._credentials.token.reveal().encode(),
            hashlib.sha256,
        ).hexdigest()
        return {**(fields or {}), "appsecret_proof": proof}

    async def _call(
        self,
        method: str,
        path: str,
        fields: Fields,
        headers: Fields,
        *,
        json: dict[str, Any] | None = None,
        content: AsyncIterator[bytes] | None = None,
        seconds: float = CALL_S,
    ) -> dict[str, Any]:
        request = httpx.Request(
            method,
            f"{SERVER}/{VERSION}/{path}",
            params=fields,
            headers={"accept": "application/json", **headers},
            json=json,
            content=content,
            extensions={"timeout": httpx.Timeout(seconds, connect=CONNECT_S).as_dict()},
        )
        return _read(*await within(seconds, self._exchange(request)))

    async def _exchange(self, request: httpx.Request) -> tuple[int, bytes]:
        response = await self._transport.handle_async_request(request)
        try:
            content = bytearray()
            async for piece in response.aiter_bytes():
                content += piece
                if len(content) > MOST_BYTES:
                    raise NoAnswer
            return response.status_code, bytes(content)
        finally:
            await response.aclose()


async def within[Result](seconds: float, work: Awaitable[Result]) -> Result:
    """One call and its time. What the library raises is replaced by what it means (G3): its errors
    hold the request, and with it the address. So they are not chained either."""
    failed: type[MetaError]
    try:
        async with asyncio.timeout(seconds):
            return await work
    except MetaError:
        raise
    except _NEVER_THERE:
        failed = NoConnection
    except _BROKEN:
        failed = NoAnswer
    raise failed


async def _form(head: bytes, file: AsyncIterator[bytes], tail: bytes) -> AsyncIterator[bytes]:
    yield head
    async for piece in file:
        yield piece
    yield tail


async def _pieces(response: httpx.Response) -> AsyncIterator[bytes]:
    """G3 here too: the library's error is left behind."""
    try:
        async for piece in response.aiter_raw():
            yield piece
        return
    except _BROKEN:
        pass
    raise NoAnswer


def _read(status: int, content: bytes) -> dict[str, Any]:
    """A redirect is no answer: `httpx`'s transport follows none, and neither do we (G4)."""
    try:
        answer = json.loads(content)
    except (ValueError, RecursionError):
        answer = None
    if isinstance(answer, dict):
        error = answer.get("error")
        code = error.get("code") if isinstance(error, dict) else None
        if type(code) is int:
            raise Refused(code)
        if status == 200 and error is None:
            return answer
    raise NoAnswer
