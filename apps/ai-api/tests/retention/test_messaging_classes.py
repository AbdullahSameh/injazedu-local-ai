"""CM-M1's six retention classes count correctly and remove nothing (CM-M1-A9; FR-1233, SC-1209;
specs/020 data-model.md §6)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.engine import create_engine
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import role_url
from tests.platform.conftest import add_user
from tests.platform.messaging_rows import Rows, one_of_each

ARCHIVES = {
    "channel_message_text": ("messages", "received_at", 365),
    "channel_reply_text": ("outbound_messages", "created_at", 365),
    "conversation_note_text": ("conversation_notes", "created_at", 365),
    "contact_profiles": ("contacts", "created_at", 730),
    "contact_addresses": ("contact_identities", "first_seen_at", 730),
}


@pytest.fixture
def conn(migrator_engine: Engine) -> Iterator[Connection]:
    with migrator_engine.connect() as connection:
        yield connection
        connection.rollback()


@pytest.fixture
def rows(conn: Connection) -> Rows:
    return one_of_each(conn, add_user(conn, "retention-agent"))


def _counts(conn: Connection, key: str) -> dict[str, int]:
    """`test_run.py` runs the daily job over the same classes as `ai_app`."""
    counted = conn.execute(text("SELECT * FROM retention_dry_run(:k)"), {"k": key})
    return dict(counted.tuples().all())


def _age(conn: Connection, table: str, column: str, days: float) -> None:
    conn.execute(
        text(f"UPDATE {table} SET {column} = now() - make_interval(secs => :s)"),
        {"s": days * 86_400},
    )


@pytest.mark.parametrize("key", [k for k, (_, _, days) in ARCHIVES.items() if days == 365])
def test_a_text_is_archived_a_year_after_the_end(conn: Connection, rows: Rows, key: str) -> None:
    table, clock, days = ARCHIVES[key]
    recent, archived = {"archived": 0, "within_period": 1}, {"archived": 1, "within_period": 0}
    assert _counts(conn, key) == recent
    _age(conn, table, clock, days + 100)
    assert _counts(conn, key) == recent  # An open conversation has no end.
    conn.execute(text("UPDATE conversations SET status = 'resolved', resolved_at = now()"))
    for since, expected in ((days - 0.01, recent), (days + 0.01, archived)):
        _age(conn, "conversations", "resolved_at", since)
        assert _counts(conn, key) == expected


@pytest.mark.parametrize("key", [k for k, (_, _, days) in ARCHIVES.items() if days == 730])
def test_a_person_is_archived_two_years_after_the_last_message(
    conn: Connection, rows: Rows, key: str
) -> None:
    table, clock, days = ARCHIVES[key]
    recent, archived = {"archived": 0, "within_period": 1}, {"archived": 1, "within_period": 0}
    assert _counts(conn, key) == recent
    _age(conn, table, clock, days + 1)
    assert _counts(conn, key) == archived  # Never a message in either direction.
    for column in ("last_inbound_at", "last_outbound_at"):
        _age(conn, "channel_threads", column, days - 0.01)
        assert _counts(conn, key) == recent
        _age(conn, "channel_threads", column, days + 0.01)
        assert _counts(conn, key) == archived


VERDICTS = (
    "purged",
    "within_period",
    "unprocessed",
    "failed",
    "unroutable",
    "not_fully_read",
    "due",
)


@pytest.mark.parametrize(
    ("change", "days", "verdict"),
    [
        (
            "state = 'processed', processed_at = now(), parse_complete = true",
            29.99,
            "within_period",
        ),
        ("state = 'processed', processed_at = now(), parse_complete = true", 30.01, "due"),
        ("state = 'processed', processed_at = now(), parse_complete = false", 99, "not_fully_read"),
        ("state = 'pending'", 99, "unprocessed"),
        ("state = 'failed', process_error = 'error'", 99, "failed"),
        ("state = 'unroutable', process_error = 'unknown_account'", 99, "unroutable"),
        ("body = NULL, body_purged_at = now()", 99, "purged"),
    ],
)
def test_the_verdict_of_a_body(
    conn: Connection, rows: Rows, change: str, days: float, verdict: str
) -> None:
    conn.execute(text(f"UPDATE inbound_events SET {change}"))
    _age(conn, "inbound_events", "received_at", days)
    assert _counts(conn, "inbound_event_bodies") == {v: int(v == verdict) for v in VERDICTS}


def test_nothing_can_be_purged(conn: Connection, rows: Rows) -> None:
    conn.execute(
        text("""
        UPDATE inbound_events
        SET state = 'processed', processed_at = now(), parse_complete = true
        """)
    )
    _age(conn, "inbound_events", "received_at", 400)
    for key, reason in (
        ("inbound_event_bodies", "not_enabled"),
        ("channel_message_text", "not_purge_class"),
    ):
        outcome = conn.execute(text("SELECT * FROM purge_content(:k, 10)"), {"k": key}).one()
        assert tuple(outcome) == ("refused", reason, 0)
    assert conn.scalar(text("SELECT body IS NOT NULL FROM inbound_events"))


def test_a_changed_scope_is_refused_and_not_miscounted(conn: Connection) -> None:
    for change in ("precondition_version = 2", "clock_column = 'provider_ts'"):
        with (
            pytest.raises(DBAPIError, match="Unsupported precondition or scope"),
            conn.begin_nested(),
        ):
            conn.execute(
                text(f"UPDATE retention_classes SET {change} WHERE key = 'channel_message_text'")
            )
            _counts(conn, "channel_message_text")


def test_the_panel_may_count_the_archives() -> None:
    """Not the bodies: they are out of its reach, and the panel shows no counts today."""
    engine = create_engine(role_url("ai_control"))
    try:
        for key in ARCHIVES:
            with engine.connect() as conn:
                assert conn.execute(text("SELECT * FROM retention_dry_run(:k)"), {"k": key}).all()
    finally:
        engine.dispose()
