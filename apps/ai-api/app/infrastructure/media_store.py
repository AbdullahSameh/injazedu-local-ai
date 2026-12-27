"""The media store on a local volume (PF-M4a, PF-M4-E6; specs/021 contracts/media-store.md K, P)."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import os
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import BinaryIO

from app.domain.platform.media import MediaTooLarge, StoredMedia, media_key
from app.domain.platform.tenancy import TenantId

# K2: the volume `media-data`, writable in `ai-worker` alone (infra/docker-compose.yml).
MEDIA_ROOT = Path("/media")


class LocalMediaStore:
    def __init__(self, root: Path = MEDIA_ROOT) -> None:
        self._root = root

    async def put(
        self, tenant_id: TenantId, chunks: AsyncIterator[bytes], *, max_bytes: int
    ) -> StoredMedia:
        handle, name = tempfile.mkstemp(prefix=".incoming-", dir=self._root)
        incoming = Path(name)
        try:
            digest, size = hashlib.sha256(), 0
            with os.fdopen(handle, "wb") as file:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > max_bytes:
                        raise MediaTooLarge
                    digest.update(chunk)
                    file.write(chunk)
                file.flush()
                # Off the event loop: other downloads go on while the disk works.
                await asyncio.to_thread(os.fsync, file.fileno())
            key = media_key(tenant_id, digest.hexdigest())
            self._keep(incoming, self._root / key)
            return StoredMedia(key, digest.hexdigest(), size)
        finally:
            incoming.unlink(missing_ok=True)

    def open(self, tenant_id: TenantId, storage_key: str) -> BinaryIO:
        # Rebuilt from its hash, so nothing else that the key says can matter.
        if storage_key != media_key(tenant_id, storage_key.rpartition("/")[2]):
            raise ValueError("Not a media key of this organisation")
        return (self._root / storage_key).open("rb")

    def _keep(self, incoming: Path, target: Path) -> None:
        if target.exists():
            return
        # K3: the panel reads as another user, whatever this process's umask is.
        folder = self._root
        for part in target.parent.relative_to(self._root).parts:
            folder /= part
            with contextlib.suppress(FileExistsError):
                folder.mkdir()
                folder.chmod(0o755)
        incoming.chmod(0o644)
        # Two writers of the same content may both come here: the second replaces equal bytes.
        os.rename(incoming, target)
