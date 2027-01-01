"""The media store on a local volume (PF-M4a, PF-M4-E6; specs/021 contracts/media-store.md K, P;
CM-M2, specs/023 contracts/receiving.md F3, F7, F9)."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import os
import shutil
import stat
import tempfile
import time
from collections.abc import AsyncIterator, Collection, Iterable, Iterator
from pathlib import Path
from typing import BinaryIO

from app.domain.platform.media import (
    MediaChanged,
    MediaTooLarge,
    StoredMedia,
    media_key,
    upload_key,
)
from app.domain.platform.tenancy import TenantId

# K2: the volume `media-data`, writable in `ai-media` alone (infra/docker-compose.yml; D-CM-54).
MEDIA_ROOT = Path("/media")
# Between the panel and `ai-media` (D-CM-53).
UPLOAD_ROOT = Path("/uploads")
# F7. The disk is also the database's, so files stop long before it is full.
MIN_FREE_BYTES = 5 * 1024**3
MIN_FREE_SHARE = 0.10
# F9. No file takes a day to come in.
LEFT_BEHIND_S = 86_400
# A reply waits at most a day (sending.md D3), and may do so before its file has left.
UPLOAD_LEFT_BEHIND_S = 2 * 86_400
_INCOMING = ".incoming-"
_LINKS = (errno.ELOOP, errno.ENOTDIR, errno.EMLINK)


class LocalMediaStore:
    def __init__(self, root: Path = MEDIA_ROOT) -> None:
        self._root = root

    async def put(
        self,
        tenant_id: TenantId,
        chunks: AsyncIterator[bytes],
        *,
        max_bytes: int,
        announced: Collection[str] = (),
    ) -> StoredMedia:
        handle, name = tempfile.mkstemp(prefix=_INCOMING, dir=self._root)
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
                if any(hash_ != digest.hexdigest() for hash_ in announced):
                    raise MediaChanged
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

    def has_room(self) -> bool:
        disk = shutil.disk_usage(self._root)
        return disk.free >= MIN_FREE_BYTES and disk.free >= disk.total * MIN_FREE_SHARE

    def tidy(self) -> int:
        """Removes what a stopped worker left in the middle of a file. How many there were."""
        return remove_old(self._root.glob(f"{_INCOMING}*"))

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


class LocalUploads:
    """023 sending.md U1, U2, receiving.md F9."""

    def __init__(self, root: Path = UPLOAD_ROOT) -> None:
        self._root = root

    def open(self, tenant_id: TenantId, sha256: str) -> BinaryIO:
        with self._folder(tenant_id, sha256) as (folder, name):
            # The panel writes here, so what stands in its place is a file or nothing.
            try:
                file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
            except OSError as exc:
                raise _nothing(exc) from None
        if not stat.S_ISREG(os.fstat(file).st_mode):
            os.close(file)
            raise FileNotFoundError(name)
        return os.fdopen(file, "rb")

    def remove(self, tenant_id: TenantId, sha256: str) -> None:
        with (
            contextlib.suppress(FileNotFoundError),
            self._folder(tenant_id, sha256) as (folder, name),
        ):
            os.unlink(name, dir_fd=folder)

    def tidy(self) -> int:
        """Files whose reply was never written, or ended before its file was needed."""
        folders = [each for each in self._root.glob("*") if not each.is_symlink()]
        files = (file for folder in folders for file in folder.glob("*"))
        return remove_old(files, UPLOAD_LEFT_BEHIND_S)

    @contextlib.contextmanager
    def _folder(self, tenant_id: TenantId, sha256: str) -> Iterator[tuple[int, str]]:
        """The organisation's own folder, which is no link either, and the file's name in it."""
        own, name = upload_key(tenant_id, sha256).split("/")
        try:
            folder = os.open(self._root / own, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as exc:
            raise _nothing(exc) from None
        try:
            yield folder, name
        finally:
            os.close(folder)


def _nothing(exc: OSError) -> OSError:
    """A link, or no folder where one should be: there is no such file. Any other error stays."""
    return FileNotFoundError(exc.errno, exc.strerror) if exc.errno in _LINKS else exc


def remove_old(files: Iterable[Path], seconds: int = LEFT_BEHIND_S) -> int:
    """Those that nobody has written to for so long. Another process may remove one meanwhile."""
    removed = 0
    before = time.time() - seconds
    for file in files:
        with contextlib.suppress(FileNotFoundError):
            if file.is_file() and not file.is_symlink() and file.stat().st_mtime < before:
                file.unlink()
                removed += 1
    return removed
