"""A customer's file, by its ID (CM-M2-E3, FR-1531, FR-1534; specs/023 contracts/receiving.md F3…F5,
D-CM-32, D-CM-58)."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

from app.providers.channels.base import (
    NOT_FOUND,
    UNKNOWN_SERVER,
    MediaFailed,
    MediaStream,
)
from app.providers.channels.whatsapp_cloud.errors import means
from app.providers.channels.whatsapp_cloud.graph import Graph, MetaError, Refused
from app.providers.channels.whatsapp_cloud.values import file_hash, words

logger = logging.getLogger(__name__)

# F4: who else gets the token. Meta does not name its servers, so the list is tried (T1543).
SERVERS = frozenset({"lookaside.fbsbx.com"})
# Meta's word for "there is no such thing, or not for you".
_NO_SUCH = 100
_SERVER = re.compile(r"[a-z0-9.-]{1,100}")


@asynccontextmanager
async def download(graph: Graph, number: str, media_id: str) -> AsyncIterator[MediaStream]:
    """Only by its ID: whoever has an app can sign a delivery with any address in it. With the
    number, Meta gives it only if it was sent there."""
    try:
        about = await graph.get(media_id, {"phone_number_id": number})
        size = _size(about.get("file_size"))
        async with graph.file(_checked(about.get("url"))) as (status, pieces):
            if status in (404, 410):
                raise MediaFailed(NOT_FOUND)
            if status != 200:
                raise MediaFailed(f"http_{status}", access=status in (401, 403))
            yield MediaStream(
                mime_type=words(about.get("mime_type"), 100),
                size_bytes=size,
                chunks=_whole(pieces, size),
                sha256=file_hash(about.get("sha256")),
            )
    except MetaError as error:
        raise _failed(error) from None


def _checked(address: Any) -> str:
    """D-CM-58: the server is Meta's, and nothing in the address says otherwise. The file waits:
    Meta may have a new one, which the next version of the list knows."""
    if not isinstance(address, str):
        raise MediaFailed("no_answer")
    server = ""
    try:
        parts = urlsplit(address)
        server = parts.netloc.lower()
        if parts.scheme == "https" and server in SERVERS:
            return address
    except ValueError:
        pass
    # The operator has to compare it with Meta's own. The rest of the address stays unsaid.
    logger.error(
        "a file's server is not known (%s)", server if _SERVER.fullmatch(server) else "unreadable"
    )
    raise MediaFailed(UNKNOWN_SERVER)


def _size(value: Any) -> int | None:
    """Meta writes it as a number or as text."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 15:
        return int(value)
    return value if type(value) is int and value >= 0 else None


async def _whole(pieces: AsyncIterator[bytes], size: int | None) -> AsyncIterator[bytes]:
    """A file that ends too early did not come, whatever the line says."""
    came = 0
    try:
        async for piece in pieces:
            came += len(piece)
            yield piece
    except MetaError as error:
        raise _failed(error) from None
    if size is not None and came < size:
        raise MediaFailed("no_answer")


def _failed(error: MetaError) -> MediaFailed:
    if not isinstance(error, Refused):
        return MediaFailed("no_answer")
    if error.code == _NO_SUCH:
        return MediaFailed(NOT_FOUND, access=True)
    return MediaFailed(str(error.code), access=means(error.code) in ("access", "restricted"))
