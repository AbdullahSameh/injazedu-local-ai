"""Storing a delivery (FR-1201; specs/020 contracts/messaging-core.md I).

Amended by PF-M4a (2026-12-27): every case runs as the public service's login too, which may only
add (FR-1305; specs/021 contracts/ingress.md D2).

Amended by PF-M4b (2026-12-28): a repeat is recognised within one app (FR-1429, F111; specs/022
contracts/webhook-addresses.md D2).
"""

from __future__ import annotations

import json
import threading
from hashlib import sha256

import pytest
from app.application.communication.inbox import record_inbound
from app.domain.communication.events import UnreadableBody
from sqlalchemy import Engine

from tests.communication.conftest import World
from tests.support import channel_rows

pytestmark = pytest.mark.usefixtures("storing")


@pytest.fixture(params=["app_engine", "ingress_engine"])
def storing(request: pytest.FixtureRequest, world: World) -> Engine:
    """The login that stores."""
    world.app = request.getfixturevalue(request.param)
    return world.app


def _record(
    world: World, raw: bytes, provider: str = "whatsapp_cloud", app: int | None = None
) -> bool:
    with world.app.begin() as conn:
        return record_inbound(conn, provider, raw, app)  # type: ignore[arg-type]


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


def test_two_copies_at_the_same_moment_give_one_row(world: World) -> None:
    """The second waits for the first one's end, whatever that is."""
    raw, answers = b'{"twice": 1}', []

    def second() -> None:
        answers.append(_record(world, raw))

    for kept in (False, True):
        with world.app.connect() as conn:
            assert record_inbound(conn, "whatsapp_cloud", raw)
            other = threading.Thread(target=second)
            other.start()
            other.join(0.3)
            assert other.is_alive()
            if kept:
                conn.commit()
            else:
                conn.rollback()
            other.join(10)
        assert world.count("inbound_events") == 1
        if not kept:
            assert answers == [True]
            world.rows("DELETE FROM inbound_events")
    assert answers == [True, False]


def test_a_repeat_is_recognised_within_one_app(world: World) -> None:
    """Whoever owns an app may sign anything. A copy through another app must not hide this one."""
    with world.migrator.begin() as conn:
        other = channel_rows.add_app(conn, 1)
        address, _ = channel_rows.add_address(conn, world.meta_app)
    apps = (None, world.meta_app, other)
    assert [_record(world, b"{}", app=app) for app in apps] == [True, True, True]
    assert [_record(world, b"{}", app=app) for app in apps] == [False, False, False]
    with world.app.begin() as conn:  # Another address of the same app is no other delivery.
        assert not record_inbound(conn, "whatsapp_cloud", b"{}", world.meta_app, address)
        assert record_inbound(conn, "whatsapp_cloud", b"[]", world.meta_app, address)
    row = world.rows("SELECT app_id, address_id FROM inbound_events ORDER BY id DESC LIMIT 1")[0]
    assert tuple(row) == (world.meta_app, address)
