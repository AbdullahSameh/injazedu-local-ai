"""Where files are kept, one organisation apart from another (PF-M4a, PF-M4-E6; specs/021
contracts/media-store.md).

`app/infrastructure/media_store.py` keeps them on a volume. An S3-compatible store later (PD-14) has
the same two methods and the same keys.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import BinaryIO, Protocol

from app.domain.platform.tenancy import TenantId, tenant_path

_HASH = re.compile(r"[0-9a-f]{64}")


class MediaTooLarge(Exception):
    """The file is larger than the caller allows. Nothing was stored."""


@dataclass(frozen=True)
class StoredMedia:
    storage_key: str
    sha256: str
    size_bytes: int


class MediaStore(Protocol):
    async def put(
        self, tenant_id: TenantId, chunks: AsyncIterator[bytes], *, max_bytes: int
    ) -> StoredMedia:
        """P1, P2: whole or not at all. The same content in one organisation is one file."""
        ...

    def open(self, tenant_id: TenantId, storage_key: str) -> BinaryIO:
        """P3: `ValueError` for any key that is not this organisation's."""
        ...


def media_key(tenant_id: TenantId, sha256: str) -> str:
    """K1. `App\\Http\\Controllers\\DownloadAttachment` expects the same form."""
    if not _HASH.fullmatch(sha256):
        raise ValueError("Expected a SHA-256 in lower-case hex")
    return tenant_path(tenant_id, "media", sha256[:2], sha256)
