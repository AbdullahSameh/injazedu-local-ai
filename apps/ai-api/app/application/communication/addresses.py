"""The webhook addresses that are open now, with their opened secrets, kept for a few seconds
(PF-M4b; specs/022 contracts/webhook-addresses.md V).

A secret is opened in the public service's memory only. `repr` shows none.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import Connection, text

from app.infrastructure.vault import CannotOpen, KeyRing

# V2, V3. Our choice: a change counts within 10 seconds while the database answers, and nothing
# older than 30 decides about a secret (N7).
FRESH_S = 10
USABLE_S = 30
# Strangers' calls cause no more than one try a second while the database fails.
PAUSE_S = 1

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OpenAddress:
    id: int
    app_id: int
    receives: bool
    over_limit: bool
    """Its app has sent too much in 24 hours (CM-M2, 023 receiving.md X1)."""
    party: int
    """Who shares the places for large deliveries: the own apps of one organisation (X3)."""
    # The current one, and the former one while it is still valid (FR-1417).
    app_secrets: tuple[bytes, ...] = field(repr=False)
    verify_token: str = field(repr=False)


@dataclass(frozen=True)
class Listing:
    by_path: dict[str, OpenAddress] = field(repr=False)
    ids: tuple[int, ...]
    """Every address the database counts as open, also one whose secrets could not be opened."""
    opens: dict[int, bool]
    """Per secret: could this service open it (contracts/vault.md C2)."""


def read_addresses(conn: Connection, keys: KeyRing) -> Listing:
    rows = conn.execute(
        text("SELECT * FROM open_webhook_addresses ORDER BY address_id, secret_id")
    ).all()
    values: dict[int, bytes | None] = {}
    secrets: dict[int, dict[str, list[bytes]]] = {}
    places = {}
    for row in rows:
        if row.secret_id not in values:  # An app's secret is there once per address.
            values[row.secret_id] = _open(keys, row.key_name, bytes(row.sealed))
        places[row.address_id] = row
        kinds = secrets.setdefault(row.address_id, {"app_secret": [], "verify_token": []})
        if value := values[row.secret_id]:
            kinds[row.kind].append(value)
    open_now = {}
    for address_id, row in places.items():
        kinds = secrets[address_id]
        if all(kinds.values()):  # V1, V6
            token = kinds["verify_token"][-1].decode(errors="replace")
            open_now[row.path_key] = OpenAddress(
                address_id, row.app_id, row.receiving, row.over_limit, row.party,
                tuple(kinds["app_secret"]), token,
            )  # fmt: skip
    return Listing(
        by_path=open_now,
        ids=tuple(places),
        opens={secret_id: value is not None for secret_id, value in values.items()},
    )


def _open(keys: KeyRing, name: str, box: bytes) -> bytes | None:
    try:
        return keys.open(name, box)
    except CannotOpen:
        return None


class AddressList:
    """`read` asks the database, and gives up by itself."""

    def __init__(self, read: Callable[[], Coroutine[Any, Any, Listing]]) -> None:
        self._read = read
        self._listing: Listing | None = None
        self._read_at = 0.0
        self._reading: asyncio.Task[None] | None = None
        self._again_at = 0.0

    async def current(self, wait_s: float) -> Listing | None:
        """V2–V4. One reads at a time and the others wait for it, up to `wait_s` seconds. None when
        there is no list young enough to decide by."""
        if not self._younger_than(FRESH_S):
            if self._reading is None and time.monotonic() >= self._again_at:
                self._reading = asyncio.create_task(self._refresh())
            if self._reading is not None:
                await asyncio.wait({self._reading}, timeout=wait_s)
        return self._listing if self._younger_than(USABLE_S) else None

    def _younger_than(self, seconds: float) -> bool:
        return self._listing is not None and time.monotonic() - self._read_at < seconds

    async def _refresh(self) -> None:
        asked_at = time.monotonic()
        try:
            self._listing = await self._read()
            self._read_at = asked_at
        except Exception as exc:
            logger.error("the open addresses could not be read (%s)", type(exc).__name__)
            self._again_at = time.monotonic() + PAUSE_S
        finally:
            self._reading = None
