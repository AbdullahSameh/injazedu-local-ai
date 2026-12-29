"""PF-M4b T1412 (FR-1413; specs/022 contracts/vault.md K2, O1–O3): opening a sealed value."""

from __future__ import annotations

import traceback
from pathlib import Path

import pytest
from app.infrastructure.vault import CannotOpen, KeyRing, name_of, read_key
from nacl.public import SealedBox

from tests.support.channel_rows import TestKey

KEY = TestKey("ingress")
# Made by PHP 8.4 with sodium_crypto_box_seal for the public half of KEY.
FROM_PHP = bytes.fromhex(
    "96503b074d1ca6c1a7e9332cebca445a1242be70a2654943838c78c459bafa2b75f6a0b0dbcc69d8704b20da1a46"
    "e033471626536175cd156f0bc0bdc6a97188af12e79b5b0a"
)
VALUE = "planted-value-4711"


def _sealed(key: TestKey = KEY, value: str = VALUE) -> bytes:
    return SealedBox(key.private.public_key).encrypt(value.encode())


def _refused(ring: KeyRing, name: str, sealed: bytes) -> CannotOpen:
    with pytest.raises(CannotOpen) as caught:
        ring.open(name, sealed)
    return caught.value


def test_it_opens_what_php_sealed(tmp_path: Path) -> None:
    KEY.write(tmp_path)
    assert KeyRing(tmp_path).open(KEY.name, FROM_PHP) == b"sealed by PHP: ingress"
    assert name_of(KEY.public) == KEY.name


def test_a_new_key_counts_without_a_restart(tmp_path: Path) -> None:
    ring = KeyRing(tmp_path)
    _refused(ring, KEY.name, _sealed())
    KEY.write(tmp_path)
    assert ring.open(KEY.name, _sealed()) == VALUE.encode()
    # During a rotation both are there, and an open value needs no file again.
    other = TestKey("ingress", "another")
    path = other.write(tmp_path)
    assert ring.open(other.name, _sealed(other)) == VALUE.encode()
    path.unlink()
    assert ring.open(other.name, _sealed(other)) == VALUE.encode()


@pytest.mark.parametrize(
    "spoil",
    [
        lambda path: path.unlink(),
        lambda path: path.chmod(0o640),
        lambda path: path.chmod(0o604),
        lambda path: path.write_text("ab" * 31),
        lambda path: path.write_text("not hex at all" * 5),
        lambda path: path.write_bytes(b"\xff" * 64),
        lambda path: path.write_text(bytes(TestKey("ingress", "another").private).hex()),
        lambda path: (path.unlink(), path.mkdir()),
    ],
    ids=["gone", "the group", "everybody", "short", "text", "bytes", "another pair", "a folder"],
)
def test_a_file_that_is_not_the_key_is_not_used(tmp_path: Path, spoil: object) -> None:
    path = KEY.write(tmp_path)
    spoil(path)  # type: ignore[operator]
    assert read_key(path) is None
    _refused(KeyRing(tmp_path), KEY.name, _sealed())


def test_a_name_is_never_a_path(tmp_path: Path) -> None:
    KEY.write(tmp_path / "other")
    ring = KeyRing(tmp_path)
    for name in (f"other/{KEY.name}", f"../{tmp_path.name}/other/{KEY.name}", "", "*"):
        _refused(ring, name, _sealed())


def test_the_error_says_nothing(tmp_path: Path) -> None:
    KEY.write(tmp_path)
    ring = KeyRing(tmp_path)
    damaged = bytearray(_sealed())
    damaged[60] ^= 1
    for sealed in (bytes(damaged), _sealed(TestKey("worker")), b"", b"short"):
        error = _refused(ring, KEY.name, sealed)
        told = "".join(traceback.format_exception(error)) + repr(error) + repr(ring)
        assert error.__cause__ is None and error.__context__ is None
        for private in (VALUE, bytes(KEY.private).hex(), KEY.name, sealed.hex() or "~", "nacl"):
            assert private not in told
