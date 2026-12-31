"""PF-M6b operator commands and database enforcement of R2, R5 and O2."""

import json
import os
from collections.abc import Callable, Iterator

import pytest
from app.application.retention import operator
from app.scripts import retention
from psycopg import errors
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from tests.retention.conftest import SeedUpdate
from tests.retention.test_migration_0014 import CLASSES

PAYLOADS = "telegram_update_payloads"
ARCHIVE = "telegram_message_text"


@pytest.fixture
def conn(migrator_engine: Engine) -> Iterator[Connection]:
    # Every direct operator test runs inside an outer transaction which rolls back on close.
    with migrator_engine.connect() as connection:
        yield connection


def _payload(conn: Connection) -> dict[str, object]:
    return next(row for row in operator.status(conn) if row["key"] == PAYLOADS)


def test_status_and_dry_run_are_read_only(conn: Connection) -> None:
    conn.execute(text("SET TRANSACTION READ ONLY"))
    rows = operator.status(conn)
    # Amended by CM-M1 (2026-12-26), 020 FR-1233: six more classes, and one of them purges.
    assert [r["key"] for r in rows] == sorted(CLASSES)
    assert not any(r["runnable"] for r in rows)
    assert {r["key"] for r in rows if not r["enabled"]} == {"inbound_event_bodies", PAYLOADS}
    assert all(r["approval"] == r["confirmation"] == "none" for r in rows)
    row = rows[-1]
    assert row["action"] == "purge" and row["table_name"] == "telegram_updates"
    assert row["columns"] == ["payload"] and row["clock_column"] == "received_at"
    assert row["period_days"] == 90
    assert (row["precondition"], row["precondition_version"]) == ("telegram_update_preserved", 1)
    report = operator.dry_run(conn, PAYLOADS)
    assert report["key"] == PAYLOADS and report["scope_sha256"] == row["scope_sha256"]
    assert sum(report["counts"].values()) == conn.scalar(
        text("SELECT count(*) FROM telegram_updates")
    )


async def test_confirmation_recounts_and_records_the_current_scope(
    conn: Connection, seed_update: SeedUpdate
) -> None:
    original = _payload(conn)
    scope = original["scope_sha256"]
    approval = operator.approve(conn, PAYLOADS, by="reviewer")
    assert approval == {"key": PAYLOADS, "scope_sha256": scope, "runnable": False}
    approved = _payload(conn)
    assert approved["scope_approved_sha256"] == scope
    assert approved["scope_approved_by"] == "reviewer" and approved["scope_approved_at"]
    assert approved["approval"] == "current"
    first = operator.dry_run(conn, PAYLOADS)["counts"]["due"]
    await seed_update("message_reaction", cited_by="moderation_actions")
    with pytest.raises(operator.Refusal, match="expected"):
        operator.confirm(conn, PAYLOADS, by="operator", expect=first)
    assert _payload(conn) == approved

    transaction = conn.get_transaction()
    confirmed = operator.confirm(conn, PAYLOADS, by="operator", expect=first + 1)
    assert transaction is not None and conn.get_transaction() is transaction
    assert confirmed == approval
    row = _payload(conn)
    assert row["first_run_confirmed_sha256"] == scope
    assert row["first_run_confirmed_by"] == "operator" and row["first_run_confirmed_at"]
    assert row["first_run_confirmed_count"] == first + 1
    assert row["confirmation"] == "current"
    assert operator.enable(conn, PAYLOADS)["runnable"] is True
    assert operator.pause(conn, PAYLOADS)["runnable"] is False
    assert _payload(conn) == row
    assert operator.enable(conn, PAYLOADS)["runnable"] is True


def test_unapproved_and_archive_confirmation_are_refused(conn: Connection) -> None:
    with pytest.raises(operator.Refusal, match="approval"):
        operator.confirm(conn, PAYLOADS, by="operator", expect=0)
    operator.approve(conn, ARCHIVE, by="reviewer")
    with pytest.raises(operator.Refusal, match="purge"):
        operator.confirm(conn, ARCHIVE, by="operator", expect=0)
    assert all(row["confirmation"] == "none" for row in operator.status(conn))


def test_status_marks_superseded_scope_and_confirmation_refuses_it(conn: Connection) -> None:
    old = operator.approve(conn, PAYLOADS, by="reviewer")["scope_sha256"]
    count = operator.dry_run(conn, PAYLOADS)["counts"]["due"]
    operator.confirm(conn, PAYLOADS, by="operator", expect=count)
    operator.enable(conn, PAYLOADS)
    conn.execute(
        text("UPDATE retention_classes SET period_days = 91 WHERE key = :key"), {"key": PAYLOADS}
    )
    row = _payload(conn)
    assert row["scope_sha256"] != old
    assert row["approval"] == row["confirmation"] == "superseded"
    assert not row["runnable"]
    with pytest.raises(operator.Refusal, match="approval"):
        operator.confirm(conn, PAYLOADS, by="operator", expect=count)
    assert _payload(conn) == row


def test_cli_writes_report_committed_state_without_logging_names(
    migrator_engine: Engine,
    restore: Callable[[str], None],
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    with migrator_engine.connect() as conn:
        original = operator.status(conn)
        scope = _payload(conn)["scope_sha256"]
        count = operator.dry_run(conn, PAYLOADS)["counts"]["due"]
    try:
        for command, args, runnable in [
            ("approve", ["--by", "Test Reviewer"], False),
            ("confirm", ["--by", "Test Reviewer", "--expect", str(count)], False),
            ("enable", [], True),
            ("pause", [], False),
        ]:
            assert retention.main([command, PAYLOADS, *args]) == 0
            out, err = capsys.readouterr()
            assert json.loads(out) == {"key": PAYLOADS, "scope_sha256": scope, "runnable": runnable}
            log = json.loads(err)
            assert set(log) == {
                "timestamp",
                "level",
                "logger",
                "message",
                "retention_class",
                "verdict",
            }
            assert log["retention_class"] == PAYLOADS
            assert log["verdict"] == ("runnable" if runnable else "not_runnable")
            assert command in log["message"] and scope in log["message"]
            assert "Test Reviewer" not in err
            with migrator_engine.connect() as conn:
                assert _payload(conn)["runnable"] is runnable
    finally:
        restore(PAYLOADS)
    with migrator_engine.connect() as conn:
        assert operator.status(conn) == original


@pytest.mark.parametrize("role", ["ai_app", "ai_control"])
@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO retention_classes (key) VALUES ('forbidden')",
        "DELETE FROM retention_classes WHERE key = :key",
        "UPDATE retention_classes SET period_days = 1 WHERE key = :key",
        "UPDATE retention_classes SET scope_approved_sha256 = scope_sha256 WHERE key = :key",
        "UPDATE retention_classes SET first_run_confirmed_sha256 = scope_sha256 WHERE key = :key",
        "UPDATE retention_classes SET enabled_at = now() WHERE key = :key",
    ],
)
def test_runtime_roles_only_read_the_registry(
    role_engine: Callable[[str], Engine], role: str, statement: str
) -> None:
    with role_engine(role).connect() as conn:
        # Amended by CM-M1 (2026-12-26), 020 FR-1233: six more classes.
        assert len(operator.status(conn)) == len(CLASSES)
        with pytest.raises(DBAPIError) as exc:
            conn.execute(text(statement), {"key": PAYLOADS})
        assert isinstance(exc.value.orig, errors.InsufficientPrivilege)


def test_migrator_cannot_set_generated_hash(conn: Connection) -> None:
    with pytest.raises(DBAPIError) as exc:
        conn.execute(
            text("UPDATE retention_classes SET scope_sha256 = 'forged' WHERE key = :key"),
            {"key": PAYLOADS},
        )
    assert isinstance(exc.value.orig, errors.GeneratedAlways)
