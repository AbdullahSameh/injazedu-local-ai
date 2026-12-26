"""Storing a delivery (FR-1201; specs/020 contracts/messaging-core.md I)."""

from __future__ import annotations

import json
from hashlib import sha256

import pytest
from app.application.communication.inbox import record_inbound
from app.domain.communication.events import UnreadableBody

from tests.communication.conftest import World


def _record(world: World, raw: bytes, provider: str = "whatsapp_cloud") -> bool:
    with world.app.begin() as conn:
        return record_inbound(conn, provider, raw)  # type: ignore[arg-type]


def test_a_delivery_is_stored_once_as_it_arrived(world: World) -> None:
    raw = '{"entries": [], "note": "مرحبا"}'.encode()
    assert [_record(world, raw) for _ in range(3)] == [True, False, False]
    row = world.rows("SELECT * FROM inbound_events")[0]
    assert row.body == {"entries": [], "note": "مرحبا"}
    assert row.body_sha256 == sha256(raw).hexdigest()
    assert (row.state, row.attempts, row.signature_ok) == ("pending", 0, True)
    assert (row.dispatched_at, row.processed_at, row.parse_complete) == (None, None, None)


def test_two_providers_may_send_the_same_bytes(world: World) -> None:
    assert _record(world, b"{}") and _record(world, b"{}", "messenger")


def test_what_the_database_refuses_is_removed_and_the_hash_stays(world: World) -> None:
    """F72: any sender can put these into a message."""
    raw = b'{"a\\u0000b": ["x\\u0000y", {"z": "\\ud800!"}], "ok": "\\ud83d\\ude00", "n": 1.5}'
    assert _record(world, raw)
    assert not _record(world, raw)
    row = world.rows("SELECT * FROM inbound_events")[0]
    assert row.body == {"ab": ["xy", {"z": "!"}], "ok": "😀", "n": 1.5}
    assert row.body_sha256 == sha256(raw).hexdigest()


@pytest.mark.parametrize(
    "raw",
    [b"", b"not json", b"\xff\xfe\x00", b'{"a": NaN}', b'{"a": 1e999}', b"[" * 100_000],
    ids=["empty", "text", "bytes", "nan", "infinite", "deep"],
)
def test_bytes_that_are_not_json_are_refused_and_not_quoted(world: World, raw: bytes) -> None:
    with pytest.raises(UnreadableBody) as error:
        _record(world, raw)
    assert str(error.value) == ""
    assert world.count("inbound_events") == 0


def test_a_long_message_is_stored_whole(world: World) -> None:
    content = "س" * 60_000
    assert _record(world, json.dumps({"text": content}).encode())
    assert world.one("SELECT body ->> 'text' FROM inbound_events") == content
