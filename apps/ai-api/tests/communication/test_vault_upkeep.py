"""PF-M4b T1424: the look after the secrets, every 30 seconds (FR-1419, FR-1435; specs/022
contracts/vault.md C1, E5, E6, O2). Through the worker's login, with a planted value everywhere."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from pathlib import Path

import dramatiq
import pytest
from app.application.communication.upkeep import look_after_secrets
from app.infrastructure.vault import KeyRing
from app.workers.tasks import channels
from dramatiq.brokers.redis import RedisBroker
from sqlalchemy import Connection, text

from tests.communication.conftest import ONE, World, role_url
from tests.communication.test_no_text_in_logs import lines as lines
from tests.scheduling.conftest import redis_url
from tests.support import channel_rows
from tests.support.channel_rows import TestKey

VALUE = "planted-value"
WORKER = TestKey("worker")

Look = Callable[[], None]


@pytest.fixture
def look(world: World, tmp_path: Path) -> Look:
    WORKER.write(tmp_path)

    def run() -> None:
        with world.app.connect() as conn:
            look_after_secrets(conn, KeyRing(tmp_path))

    return run


def _app_secret(conn: Connection, value: str = VALUE) -> tuple[int, int]:
    app = channel_rows.add_app(conn, ONE)
    return app, channel_rows.add_secret(conn, "app_secret", value, app=app, tenant=ONE)


def _until(conn: Connection, secret: int, when: str) -> None:
    conn.execute(
        text(f"UPDATE vault_secrets SET valid_until = {when} WHERE id = :s"), {"s": secret}
    )


def _sealed(world: World) -> set[int]:
    return {row.secret_id for row in world.rows("SELECT secret_id FROM vault_sealed")}


def _checks(world: World) -> dict[tuple[int, str], bool]:
    return {
        (row.secret_id, row.reader): row.opens for row in world.rows("SELECT * FROM vault_checks")
    }


def test_what_is_over_loses_its_value_and_keeps_its_row(world: World, look: Look) -> None:
    with world.migrator.begin() as conn:
        app, over = _app_secret(conn)
        _until(conn, over, "now() - interval '1 second'")
        current = channel_rows.add_secret(conn, "app_secret", VALUE + "2", app=app, tenant=ONE)
        other, former = _app_secret(conn)
        _until(conn, former, "now() + interval '6 days'")
        channel_rows.add_secret(conn, "app_secret", VALUE + "3", app=other, tenant=ONE)
        _, revoked = _app_secret(conn)
        channel_rows.end_secret(conn, revoked)
        _platform_app, platform = _platform_secret(conn)
    before = world.rows("SELECT * FROM vault_secrets ORDER BY id")
    look()
    after = {row.id: row for row in world.rows("SELECT * FROM vault_secrets")}
    assert {over, revoked} & _sealed(world) == set()
    assert {current, former, platform} <= _sealed(world)
    assert (after[over].end_reason, after[revoked].end_reason) == ("expired", "revoked")
    assert after[over].ended_at is not None and after[former].ended_at is None
    unchanged = [row for row in before if row.id != over]
    assert [after[row.id] for row in unchanged] == unchanged
    assert after[over].fingerprint == next(r for r in before if r.id == over).fingerprint


def _platform_secret(conn: Connection) -> tuple[int, int]:
    app = channel_rows.add_app(conn)
    return app, channel_rows.add_secret(conn, "app_secret", VALUE, app=app)


def test_it_says_what_it_can_open(world: World, look: Look) -> None:
    """Its own values only: the public service reports on those of its own (C2)."""
    with world.migrator.begin() as conn:
        app, good = _app_secret(conn)
        token = channel_rows.add_token(conn, ONE, app)
        access = channel_rows.add_secret(conn, "access_token", VALUE, token=token, tenant=ONE)
        address, _ = channel_rows.add_address(conn, app)
        channel_rows.add_secret(conn, "verify_token", VALUE, address=address, tenant=ONE)
        _, damaged = _app_secret(conn)
        conn.execute(
            text("UPDATE vault_sealed SET sealed = sealed || '\\x00' WHERE secret_id = :s"),
            {"s": damaged},
        )
    look()
    assert _checks(world) == {
        (good, "worker"): True, (access, "worker"): True, (damaged, "worker"): False,
    }  # fmt: skip
    world.rows("UPDATE vault_checks SET checked_at = now() - interval '1 hour', opens = false")
    look()
    assert _checks(world)[(good, "worker")] is True
    assert world.one("SELECT min(checked_at) > now() - interval '1 minute' FROM vault_checks")


def test_a_new_key_counts_without_a_restart(world: World, tmp_path: Path) -> None:
    keys = KeyRing(tmp_path)
    with world.migrator.begin() as conn:
        _, secret = _app_secret(conn)
    for expected in (False, True):
        with world.app.connect() as conn:
            look_after_secrets(conn, keys)
        assert _checks(world) == {(secret, "worker"): expected}
        WORKER.write(tmp_path)


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch) -> Iterator[RedisBroker]:
    before, own = dramatiq.get_broker(), RedisBroker(url=redis_url(), namespace="pf-m4b-upkeep")
    dramatiq.set_broker(own)
    own.declare_actor(channels.vault_upkeep)
    monkeypatch.setattr(channels.vault_upkeep, "broker", own)
    monkeypatch.setattr(channels, "UPKEEP_MARK", "pf-m4b-upkeep:waiting")

    def clear() -> None:
        for key in own.client.scan_iter("pf-m4b-upkeep*"):
            own.client.delete(key)

    clear()
    yield own
    clear()
    own.close()
    dramatiq.set_broker(before)


def test_one_look_waits_at_a_time(broker: RedisBroker) -> None:
    """A worker that stands still finds one a minute, and not one every 30 seconds."""
    for _ in range(3):
        channels.request_upkeep()
    assert broker.do_qsize("default") == 1
    assert 0 < broker.client.ttl(channels.UPKEEP_MARK) <= channels.WAITING_S
    broker.client.delete(channels.UPKEEP_MARK)
    channels.request_upkeep()
    assert broker.do_qsize("default") == 2


def test_no_line_names_a_value(
    world: World, broker: RedisBroker, lines: list[str], monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:  # fmt: skip
    """A3. Also when the database refuses, and its error repeats the row."""
    WORKER.write(tmp_path)
    url = role_url("ai_app").render_as_string(hide_password=False)
    settings = channels.load_settings().model_copy(update={"database_url": url})
    monkeypatch.setattr(channels, "load_settings", lambda: settings)
    monkeypatch.setattr(channels, "KeyRing", lambda: KeyRing(tmp_path))
    with world.migrator.begin() as conn:
        _, good = _app_secret(conn)
        _, damaged = _app_secret(conn)
        conn.execute(
            text("UPDATE vault_sealed SET sealed = '\\x00' || sealed WHERE secret_id = :s"),
            {"s": damaged},
        )
    boxes = [row.sealed.hex() for row in world.rows("SELECT sealed FROM vault_sealed")]
    channels.vault_upkeep()
    assert _checks(world) == {(good, "worker"): True, (damaged, "worker"): False}
    world.rows("REVOKE INSERT, UPDATE ON vault_checks FROM ai_app")
    try:
        channels.vault_upkeep()
    finally:
        world.rows("GRANT INSERT, UPDATE ON vault_checks TO ai_app")
    said = [json.loads(line)["message"] for line in lines]
    assert "vault upkeep failed (ProgrammingError)" in said
    for line in lines:
        assert not [
            word for word in (VALUE, bytes(WORKER.private).hex(), *boxes) if word in line
        ], line
    assert logging.getLogger("app.workers.tasks.channels").name  # The logger under test.
