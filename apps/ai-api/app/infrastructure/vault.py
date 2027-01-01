"""The one place that opens a secret (PF-M4b; specs/022 contracts/vault.md K2, O).

The panel seals a value for the public half of a key; only the service that holds the private half
can open it. Only the public webhook service, the worker's tasks and the key script may import this
(check 6, B9). It loads PyNaCl and nothing else of ours.

Since CM-M2 the worker seals too, for itself: a token that Meta has renewed (D-CM-40).
"""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path

from nacl.exceptions import CryptoError
from nacl.public import PrivateKey, PublicKey, SealedBox

FOLDER = Path("/run/secrets/vault")
_NAME = re.compile(r"[0-9a-f]{16}")
_HALF = re.compile(r"[0-9a-f]{64}")


class CannotOpen(Exception):
    """O3: one error for a missing key, a wrong key and a damaged value. It says nothing else."""

    def __init__(self) -> None:
        super().__init__("the value could not be opened")


def name_of(public_half: bytes) -> str:
    """K2: a key is known by this, in the database and as its file's name."""
    return sha256(public_half).hexdigest()[:16]


def fingerprint(value: bytes) -> str:
    """Vault S5, as the panel makes it: enough to tell two values apart, and nothing to open."""
    return sha256(value).hexdigest()[:8]


def seal(public_half: bytes, value: bytes) -> bytes:
    """As the panel's `Vault` does it. Whoever seals cannot open it with this."""
    return SealedBox(PublicKey(public_half)).encrypt(value)


def read_key(path: Path) -> PrivateKey | None:
    """The private half in a file. None for anything that is not a key under its own name, or that
    other users of the machine may read."""
    try:
        if path.stat().st_mode & 0o077:
            return None
        written = path.read_text().strip()
    except (OSError, ValueError):
        return None
    if not _HALF.fullmatch(written):
        return None
    key = PrivateKey(bytes.fromhex(written))
    return key if name_of(bytes(key.public_key)) == path.stem else None


class KeyRing:
    """The keys of one folder. A name that is not known yet is looked up there, so a new key counts
    without a restart (O2)."""

    def __init__(self, folder: Path = FOLDER) -> None:
        self._folder = folder
        self._keys: dict[str, PrivateKey] = {}

    def __repr__(self) -> str:
        return "KeyRing()"

    def open(self, key_name: str, sealed: bytes) -> bytes:
        key = self._keys.get(key_name)
        if key is None and _NAME.fullmatch(key_name):
            key = read_key(self._folder / f"{key_name}.key")
        if key is None:
            raise CannotOpen
        self._keys[key_name] = key
        try:
            return SealedBox(key).decrypt(sealed)
        except (CryptoError, ValueError, TypeError):
            pass
        # Outside the handler, so that the library's error is not chained to this one.
        raise CannotOpen
