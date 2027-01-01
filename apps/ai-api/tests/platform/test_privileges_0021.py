"""Who may do what with PF-M4b's tables and views, through each real login, with a statement for
every cell (FR-1414, FR-1428, SC-1408; specs/022 data-model.md §6).

Amended by CM-M2 (2026-12-30), 023 data-model §7: the panel has the two switches, whose rules are
triggers (`test_whatsapp_constraints.py`); the worker writes what Meta says of a token and stores a
renewed one, and adds no number; the public service writes the size of a delivery.
"""

from __future__ import annotations

import pytest
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

ALL = "*"
# table: (read, add, change, delete). `add` and `change` name their columns, or ALL.
RIGHTS: dict[str, dict[str, tuple[bool, object, object, bool]]] = {
    "ai_control": {
        "meta_apps": (True, ALL, {"name", "enabled"}, False),
        "meta_app_access": (
            True, ALL, {"given_by_user_id", "given_at", "ended_at", "ended_by_user_id"}, False,
        ),
        "whatsapp_accounts": (
            True, ALL,
            {"name", "waba_id", "confirmed_at", "confirmed_by", "confirmed_by_user_id",
             "suspended_at"},
            False,
        ),
        "channel_tokens": (True, ALL, set(), False),
        "whatsapp_connections": (
            True, ALL, {"token_id", "for_sending", "ended_at", "ended_by_user_id"}, False,
        ),
        "channel_accounts": (
            True,
            {"tenant_id", "provider", "external_id", "display_name", "status", "timezone",
             "reopen_window_hours", "whatsapp_account_id", "account_in_use"},
            {"external_id", "display_name", "status", "timezone", "reopen_window_hours",
             "whatsapp_account_id", "account_in_use", "sending_enabled"},
            False,
        ),
        "webhook_addresses": (
            True, {"app_id", "tenant_id", "path_key", "enabled", "created_by_user_id"},
            {"enabled", "recheck_requested_at", "receiving"}, False,
        ),
        "webhook_address_status": (True, set(), set(), False),
        "vault_keys": (True, set(), set(), False),
        "vault_secrets": (
            True, ALL, {"valid_until", "ended_at", "end_reason", "ended_by_user_id"}, False,
        ),
        "vault_sealed": (False, ALL, set(), False),
        "vault_checks": (True, set(), set(), False),
        "inbound_events": (False, set(), set(), False),
        "inbound_event_parts": (False, set(), set(), False),
        "open_webhook_addresses": (False, set(), set(), False),
        "channel_readiness": (True, set(), set(), False),
    },
    "ai_app": {
        "meta_apps": (True, set(), set(), False),
        "meta_app_access": (True, set(), set(), False),
        "whatsapp_accounts": (True, set(), set(), False),
        "channel_tokens": (
            True, set(),
            {"checked_secret_id", "checked_at", "expires_at", "never_ends", "renewal_tried_at",
             "renewal_code"},
            False,
        ),
        "whatsapp_connections": (True, set(), set(), False),
        "channel_accounts": (True, set(), {"confirmed_at"}, False),
        "webhook_addresses": (True, set(), set(), False),
        "webhook_address_status": (True, ALL, ALL, False),
        "vault_keys": (True, set(), set(), False),
        "vault_secrets": (
            True, {"tenant_id", "kind", "token_id", "fingerprint"}, {"ended_at", "end_reason"},
            False,
        ),
        "vault_sealed": (True, ALL, set(), True),
        "vault_checks": (True, ALL, ALL, False),
        "inbound_events": (
            True, ALL,
            {"state", "dispatched_at", "processed_at", "attempts", "process_error",
             "parse_complete", "parts_expected", "unowned_reasons"},
            False,
        ),
        "inbound_event_parts": (
            True, ALL,
            {"state", "dispatched_at", "attempts", "processed_at", "process_error",
             "parse_complete", "unreadable_messages"},
            False,
        ),
        "open_webhook_addresses": (False, set(), set(), False),
        "channel_readiness": (True, set(), set(), False),
    },
    "ai_ingress": {
        "inbound_events": (
            False,
            {"provider", "body_sha256", "body", "signature_ok", "app_id", "address_id",
             "body_bytes"},
            set(), False,
        ),
        "open_webhook_addresses": (True, set(), set(), False),
    },
}  # fmt: skip
LOGINS = {"ai_control": "control_conn", "ai_app": "app_conn", "ai_ingress": "ingress_conn"}
# Amended by CM-M2 (2026-12-30): `0022` has one more.
VIEWS = {
    "open_webhook_addresses", "channel_readiness", "doubted_app_secrets",
    # Amended by CM-M3 (2027-01-01): 0023's.
    "conversation_holder", "conversation_waiting", "conversation_timeline",
}  # fmt: skip
NAMES = list(RIGHTS["ai_app"])
NOTHING = (False, set(), set(), False)


@pytest.fixture(params=LOGINS)
def login(request: pytest.FixtureRequest) -> tuple[str, Connection]:
    return request.param, request.getfixturevalue(LOGINS[request.param])


def _columns(conn: Connection, table: str) -> list[str]:
    return list(
        conn.scalars(
            text("""
            SELECT attname FROM pg_attribute
            WHERE attrelid = to_regclass(:t) AND attnum > 0 AND NOT attisdropped ORDER BY attnum
            """),
            {"t": table},
        )
    )


def _generated(conn: Connection, table: str) -> set[str]:
    return set(
        conn.scalars(
            text("""
            SELECT attname FROM pg_attribute WHERE attrelid = to_regclass(:t) AND attnum > 0
              AND (attidentity <> '' OR attgenerated <> '')
            """),
            {"t": table},
        )
    )


def _may(conn: Connection, sql: str, allowed: bool) -> None:
    """A statement that touches no row: a right is checked before the first row is looked for."""
    if allowed:
        with conn.begin_nested() as savepoint:
            conn.execute(text(sql))
            savepoint.rollback()
        return
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql))
    assert isinstance(error.value.orig, InsufficientPrivilege), (sql, error.value.orig)


@pytest.mark.parametrize("table", NAMES)
def test_each_cell(login: tuple[str, Connection], table: str) -> None:
    role, conn = login
    check_cells(conn, table, RIGHTS[role].get(table, NOTHING))


def check_cells(conn: Connection, table: str, rights: tuple[bool, object, object, bool]) -> None:
    read, add, change, delete = rights
    _may(conn, f"SELECT count(*) FROM {table}", read)
    if table in VIEWS:
        for kind in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            assert not conn.scalar(
                text("SELECT has_table_privilege(:t, :k)"), {"t": table, "k": kind}
            )
        return
    _may(conn, f"DELETE FROM {table}", delete)
    _may(conn, f"TRUNCATE {table} CASCADE", False)
    columns = _columns(conn, table)
    fixed = _generated(conn, table)
    for kind, held in (("INSERT", add), ("UPDATE", change)):
        assert held == ALL or held <= set(columns), "a column that does not exist"
        for column in columns:
            has = conn.scalar(
                text("SELECT has_column_privilege(CAST(:t AS text), CAST(:c AS text), :k)"),
                {"t": table, "c": column, "k": kind},
            )
            assert has == (held == ALL or column in held), (table, column, kind)
            if column in fixed:
                continue
            sql = (
                f"INSERT INTO {table} ({column}) SELECT NULL WHERE false"
                if kind == "INSERT"
                else f"UPDATE {table} SET {column} = NULL"
            )
            if kind == "UPDATE" and has:
                sql += " WHERE false"
            if kind == "INSERT" and column in ("body", "facts"):
                sql = sql.replace("NULL WHERE", "NULL::jsonb WHERE")
            _may(conn, _typed(conn, sql, table, column), bool(has))


def _typed(conn: Connection, sql: str, table: str, column: str) -> str:
    kind = conn.scalar(
        text("""
        SELECT format_type(atttypid, atttypmod) FROM pg_attribute
        WHERE attrelid = to_regclass(:t) AND attname = :c
        """),
        {"t": table, "c": column},
    )
    return sql.replace("SELECT NULL::jsonb", "SELECT NULL").replace(
        "SELECT NULL", f"SELECT CAST(NULL AS {kind})"
    )


def test_a_sealed_value_goes_one_way(control_conn: Connection) -> None:
    """FR-1414: the panel can add one, and can neither read it back nor learn it by another way."""
    add = (
        "INSERT INTO vault_sealed (secret_id, key_id, sealed) VALUES (1, 1, repeat('x', 60)::bytea)"
    )
    for sql in (
        f"{add} RETURNING sealed",
        f"{add} RETURNING secret_id",
        f"{add} ON CONFLICT (secret_id, key_id) DO UPDATE SET sealed = excluded.sealed",
        "SELECT sealed FROM vault_sealed",
        "SELECT sealed FROM open_webhook_addresses",
        "COPY vault_sealed TO STDOUT",
        "LOCK TABLE vault_sealed IN SHARE MODE",
    ):
        _may(control_conn, sql, False)


def test_nothing_starts_unlocked_and_the_worker_unlocks_nothing(
    app_conn: Connection, control_conn: Connection
) -> None:
    """D-PF-142, as CM-M2 changed it: a person switches receiving and sending, on a row that is
    there. The rules for it are triggers."""
    for sql in (
        "INSERT INTO webhook_addresses (app_id, path_key, receiving)"
        " VALUES (1, repeat('a', 32), true)",
        "INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name,"
        " sending_enabled) VALUES (1, 'whatsapp_cloud', '1', 'A', true)",
    ):
        _may(control_conn, sql, False)
    for sql in (
        "UPDATE webhook_addresses SET receiving = true",
        "UPDATE channel_accounts SET sending_enabled = true",
    ):
        _may(app_conn, sql, False)


def test_one_view_lends_its_owners_rights(migrator: Connection) -> None:
    """D-PF-140, F112: every other view asks for the rights of whoever reads it."""
    lending = migrator.execute(
        text("""
        SELECT c.relname, c.reloptions FROM pg_class c
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'v'
          AND NOT coalesce('security_invoker=true' = ANY (c.reloptions), false)
          AND has_table_privilege('ai_ingress', c.oid, 'SELECT')
        """)
    ).all()
    assert [tuple(row) for row in lending] == [
        ("open_webhook_addresses", ["security_barrier=true"])
    ]
    # And the runtime logins may read no view of PF-M4b that lends rights.
    for role in ("ai_app", "ai_control"):
        assert not migrator.scalar(
            text("SELECT has_table_privilege(:r, 'open_webhook_addresses', 'SELECT')"), {"r": role}
        )


def test_the_view_shows_a_stranger_only_what_is_open(
    migrator: Connection, ingress_conn: Connection
) -> None:
    """F112. A cheap function in the condition runs only on rows that the view gives out."""
    assert ingress_conn.execute(text("SELECT * FROM open_webhook_addresses")).keys() == [
        "address_id", "app_id", "path_key", "receiving", "secret_id", "kind", "key_name", "sealed",
        "over_limit", "party",
    ]  # fmt: skip
