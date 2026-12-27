"""PF-M4-E6: a file is stored whole, once per organisation, and read only by its own organisation
(FR-1317…FR-1319; specs/021 contracts/media-store.md K, P)."""

from __future__ import annotations

import asyncio
import errno
import os
import stat
from collections.abc import AsyncIterator
from hashlib import sha256
from pathlib import Path

import pytest
from app.domain.platform.media import MediaTooLarge, media_key
from app.domain.platform.tenancy import TenantId
from app.infrastructure.media_store import LocalMediaStore

ONE, TWO = TenantId(1), TenantId(2)
CONTENT = b"a photo of a document" * 5_000
HASH = sha256(CONTENT).hexdigest()


async def _chunks(content: bytes, size: int = 1000) -> AsyncIterator[bytes]:
    for start in range(0, len(content), size):
        yield content[start : start + size]


@pytest.fixture
def store(tmp_path: Path) -> LocalMediaStore:
    return LocalMediaStore(tmp_path)


def _files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


async def test_a_file_lies_under_its_organisation_by_its_content(
    store: LocalMediaStore, tmp_path: Path
) -> None:
    stored = await store.put(ONE, _chunks(CONTENT), max_bytes=len(CONTENT))
    assert stored.storage_key == f"tenants/1/media/{HASH[:2]}/{HASH}"
    assert (stored.sha256, stored.size_bytes) == (HASH, len(CONTENT))
    with store.open(ONE, stored.storage_key) as file:
        assert file.read() == CONTENT
    assert _files(tmp_path) == [stored.storage_key]


async def test_twice_is_one_file_and_two_organisations_are_two(
    store: LocalMediaStore, tmp_path: Path
) -> None:
    first = await store.put(ONE, _chunks(CONTENT), max_bytes=10**6)
    before = (tmp_path / first.storage_key).stat()
    assert await store.put(ONE, _chunks(CONTENT, 7), max_bytes=10**6) == first
    after = (tmp_path / first.storage_key).stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    other = await store.put(TWO, _chunks(CONTENT), max_bytes=10**6)
    assert _files(tmp_path) == sorted([first.storage_key, other.storage_key])
    assert (tmp_path / other.storage_key).stat().st_ino != before.st_ino


async def test_the_limit_counts_while_the_file_comes_in(
    store: LocalMediaStore, tmp_path: Path
) -> None:
    taken = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal taken
        while True:
            taken += 1000
            yield b"x" * 1000

    with pytest.raises(MediaTooLarge):
        await store.put(ONE, endless(), max_bytes=10_000)
    assert taken == 11_000
    with pytest.raises(MediaTooLarge):
        await store.put(ONE, _chunks(CONTENT), max_bytes=len(CONTENT) - 1)
    assert _files(tmp_path) == []


async def test_an_empty_file_is_stored(store: LocalMediaStore) -> None:
    stored = await store.put(ONE, _chunks(b""), max_bytes=1)
    assert stored.size_bytes == 0
    assert store.open(ONE, stored.storage_key).read() == b""


async def test_a_connection_that_breaks_leaves_nothing(
    store: LocalMediaStore, tmp_path: Path
) -> None:
    async def breaks() -> AsyncIterator[bytes]:
        yield CONTENT
        # Until the end, nothing has the name of a stored file.
        assert [name for name in _files(tmp_path) if HASH in name] == []
        raise ConnectionError

    with pytest.raises(ConnectionError):
        await store.put(ONE, breaks(), max_bytes=10**6)

    async def hangs() -> AsyncIterator[bytes]:
        yield CONTENT
        await asyncio.sleep(60)

    with pytest.raises(TimeoutError):
        await asyncio.wait_for(store.put(ONE, hangs(), max_bytes=10**6), 0.1)
    assert _files(tmp_path) == []


@pytest.mark.parametrize("call", ["fsync", "rename"])
async def test_a_full_disk_leaves_nothing(
    store: LocalMediaStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: str
) -> None:
    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "full")

    monkeypatch.setattr(os, call, full)
    with pytest.raises(OSError, match="full"):
        await store.put(ONE, _chunks(CONTENT), max_bytes=10**6)
    monkeypatch.undo()
    assert _files(tmp_path) == []


async def test_the_same_file_many_times_at_once(store: LocalMediaStore, tmp_path: Path) -> None:
    async def slow() -> AsyncIterator[bytes]:
        async for chunk in _chunks(CONTENT, 20_000):
            await asyncio.sleep(0)
            yield chunk

    stored = await asyncio.gather(*(store.put(ONE, slow(), max_bytes=10**6) for _ in range(10)))
    assert len(set(stored)) == 1
    assert _files(tmp_path) == [stored[0].storage_key]


async def test_the_panel_may_read_and_not_write(store: LocalMediaStore, tmp_path: Path) -> None:
    """K3: it runs as another user."""
    old = os.umask(0o077)
    try:
        stored = await store.put(ONE, _chunks(CONTENT), max_bytes=10**6)
    finally:
        os.umask(old)
    path = tmp_path / stored.storage_key
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    for folder in list(path.parents)[:4]:
        assert stat.S_IMODE(folder.stat().st_mode) == 0o755, folder


KEY = media_key(ONE, HASH)


@pytest.mark.parametrize(
    "key",
    [
        media_key(TWO, HASH), f"/{KEY}", f"tenants/1/../2/media/{HASH[:2]}/{HASH}", f"{KEY}/",
        f"{KEY}\n", KEY.upper(), KEY[:-1], f"{KEY}0", f"tenants/01/media/{HASH[:2]}/{HASH}",
        f"tenants/1/media/ff/{HASH}", f"tenants/1/other/{HASH[:2]}/{HASH}", "", "..",
        f"tenants/1/media/../../../tenants/1/media/{HASH[:2]}/{HASH}", "/etc/passwd",
    ],
)  # fmt: skip
async def test_only_a_key_of_the_organisation_opens(store: LocalMediaStore, key: str) -> None:
    for tenant in (ONE, TWO):
        await store.put(tenant, _chunks(CONTENT), max_bytes=10**6)
    assert store.open(ONE, KEY).read() == CONTENT
    with pytest.raises(ValueError) as error:
        store.open(ONE, key)
    assert not key or key not in str(error.value)


async def test_a_file_that_is_gone(store: LocalMediaStore) -> None:
    with pytest.raises(FileNotFoundError):
        store.open(ONE, KEY)


@pytest.mark.parametrize("bad", ["", "xyz", HASH.upper(), HASH + "0", "../" + HASH])
def test_a_key_needs_a_hash(bad: str) -> None:
    with pytest.raises(ValueError):
        media_key(ONE, bad)
