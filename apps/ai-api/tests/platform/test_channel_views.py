"""The two views that CM-M2 extends (FR-1512…FR-1514, FR-1521; specs/023 data-model.md §5):
`channel_readiness`, for the steps on the page and for sending, and `open_webhook_addresses`, for
the public service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import Connection, Row, text

from tests.support import channel_rows as rows
from tests.support.channel_rows import Connected


@dataclass(frozen=True)
class Number:
    conn: Connection
    of: Connected
    number: int
    address: int
    app_secret: int

    def set(self, sql: str, **values: Any) -> None:
        self.conn.execute(text(f"UPDATE {sql}"), values)

    @property
    def ready(self) -> Row[Any]:
        return self.conn.execute(text("SELECT * FROM channel_readiness")).one()


@pytest.fixture
def one(migrator: Connection) -> Number:
    """A number as it is after the last step."""
    of = rows.connected(migrator, 1)
    address, _ = rows.add_address(migrator, of.app)
    of_app = rows.add_secret(migrator, "app_secret", "s", app=of.app, tenant=1)
    rows.answer(migrator, of)
    rows.confirm(migrator, of.account)
    return Number(migrator, of, rows.add_number(migrator, 1, of.account), address, of_app)


def test_everything_is_ready(one: Number) -> None:
    ready = one.ready
    assert ready.account_confirmed and ready.number_confirmed and ready.registered
    assert ready.receiving and ready.sending_enabled
    assert (ready.account_blocked, ready.number_blocked) == (False, False)
    assert ready.app_secret_id == one.app_secret
    assert ready.token_secret_id == one.of.secret
    assert ready.token_expires_at is None


@pytest.mark.parametrize(
    ("change", "column", "value"),
    [
        ("meta_numbers SET registered = false", "registered", False),
        ("meta_numbers SET listed = false", "registered", False),
        ("meta_numbers SET listed = false", "number_blocked", True),
        (
            "meta_numbers SET blocked_reason = 'restricted', blocked_since = now()",
            "number_blocked",
            True,
        ),
        (
            "meta_connection_state SET blocked_reason = 'disabled', blocked_since = now()",
            "account_blocked",
            True,
        ),
        ("channel_accounts SET sending_enabled = false", "sending_enabled", False),
        ("webhook_addresses SET receiving = false", "receiving", False),
        ("webhook_addresses SET enabled = false", "receiving", False),
        ("whatsapp_connections SET ended_at = now()", "receiving", False),
        ("vault_secrets SET ended_at = now(), end_reason = 'leaked'", "app_secret_id", None),
        ("vault_secrets SET ended_at = now(), end_reason = 'leaked'", "token_secret_id", None),
    ],
)
def test_each_column(one: Number, change: str, column: str, value: object) -> None:
    one.set(change)
    assert getattr(one.ready, column) == value


def test_a_block_of_the_one_leaves_the_other_alone(one: Number) -> None:
    """asking-meta.md B: "blocked" is Meta's, "paused" a person's."""
    one.set("meta_numbers SET blocked_reason = 'restricted', blocked_since = now()")
    assert (one.ready.account_blocked, one.ready.number_blocked) == (False, True)
    status = one.conn.scalar(text("SELECT status FROM channel_accounts"))
    assert status == "active"


def test_receiving_counts_on_any_connected_app(one: Number) -> None:
    """During a move the old app may still deliver."""
    one.set("webhook_addresses SET receiving = false")
    other = rows.add_app(one.conn, 1)
    rows.add_address(one.conn, other)
    assert not one.ready.receiving
    rows.connect(one.conn, 1, one.of.account, other, for_sending=False)
    assert one.ready.receiving


def test_the_end_of_a_token_counts_for_its_current_value(one: Number) -> None:
    one.set(
        "channel_tokens SET checked_secret_id = :s, checked_at = now(),"
        " expires_at = '2027-02-28 12:00+00'",
        s=one.of.secret,
    )
    assert one.ready.token_expires_at is not None
    rows.end_secret(one.conn, one.of.secret, "replaced")
    rows.add_secret(one.conn, "access_token", "new", token=one.of.token, tenant=1)
    assert one.ready.token_expires_at is None


def test_an_account_that_nobody_confirmed(migrator: Connection) -> None:
    """With a number of before `0022`: since then such an account takes none (D-CM-79)."""
    of = rows.connected(migrator, 1)
    with rows.set_aside(migrator, "channel_accounts", "channel_number_rules"):
        rows.add_number(migrator, 1, of.account)
    ready = migrator.execute(text("SELECT * FROM channel_readiness")).one()
    assert (ready.account_confirmed, ready.number_confirmed) == (False, False)
    assert not ready.sending_enabled and not ready.receiving


@pytest.mark.parametrize(
    ("over", "minutes_ago", "limited"),
    [(None, None, False), (False, 0, False), (True, 0, True), (True, 4, True), (True, 6, False)],
)
def test_an_app_over_its_limit(
    one: Number, over: bool | None, minutes_ago: int | None, limited: bool
) -> None:
    """Receiving X2: a count that is too old limits nobody."""
    if over is not None:
        one.conn.execute(
            text("""
            INSERT INTO meta_app_load (app_id, over_since, checked_at)
            VALUES (:a, CASE WHEN :over THEN now() - interval '1 hour' END,
                    now() - make_interval(mins => :m))
            """),
            {"a": one.of.app, "over": over, "m": minutes_ago},
        )
    found = one.conn.scalars(
        text("SELECT over_limit FROM open_webhook_addresses WHERE address_id = :a"),
        {"a": one.address},
    ).all()
    assert found == [limited]
