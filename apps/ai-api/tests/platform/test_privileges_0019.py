"""Who may do what with the messaging tables, through each real login, with a statement for every
refusal (FR-1221, FR-1232; specs/020 data-model.md §7).

Amended by PF-M4b (2026-12-28), 022 data-model §6: the panel changes a number column by column, and
the worker writes how a delivery was split. `test_privileges_0021.py` asks for every column.

Amended by CM-M2 (2026-12-30), 023 data-model §7: the worker adds no number and changes a template
and a reply column by column. `test_privileges_0022.py` asks for the rest.

Amended by CM-M3 (2027-01-01), 024 data-model §8: the panel may take back a waiting reply, whose
rule is a trigger; the worker adds and changes a file column by column, all but the mark.
`test_privileges_0023.py` asks for both.
"""

from __future__ import annotations

import pytest
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.platform.messaging_rows import TABLES

READ, ADD = {"SELECT"}, {"SELECT", "INSERT"}
CHANGE = {"SELECT", "INSERT", "UPDATE"}
HELD = {
    "ai_app": {
        "inbound_events": ADD, "outbound_messages": ADD,  # And some columns: below.
        "conversation_events": ADD, "contact_consents": ADD, "messages": ADD,
        "message_status_events": ADD, "policy_decisions": ADD,
        "message_attachments": CHANGE,  # But for the mark: `test_privileges_0023.py`.
        "message_templates": ADD, "channel_accounts": READ,  # And some columns.
        "contacts": CHANGE, "conversations": CHANGE, "contact_identities": CHANGE,
        "channel_threads": CHANGE,
        "conversation_notes": READ, "labels": READ, "quick_replies": READ,
        "conversation_labels": READ,
    },
    "ai_control": {
        "inbound_events": set(),
        "conversation_events": ADD, "contact_consents": ADD, "outbound_messages": ADD,
        "conversation_notes": ADD,
        "messages": READ, "message_status_events": READ, "policy_decisions": READ,
        "message_attachments": READ, "message_templates": READ, "contact_identities": READ,
        "channel_threads": READ,
        "channel_accounts": ADD,  # And some columns.
        "contacts": CHANGE, "conversations": CHANGE, "labels": CHANGE, "quick_replies": CHANGE,
        "conversation_labels": {"SELECT", "INSERT", "DELETE"},
    },
}  # fmt: skip
# D-CM-20: what happened to a row may change, and what was said may not.
COLUMNS = {
    "inbound_events": {
        "state", "dispatched_at", "processed_at", "attempts", "process_error", "parse_complete",
        "parts_expected", "unowned_reasons",
    },
    "outbound_messages": {
        "send_state", "delivery_state", "provider_message_id", "error_code", "attempts",
        "not_before", "dispatched_at", "claimed_at", "finished_at", "provider_media_id",
        "upload_claimed_at", "waiting_rule", "waiting_since", "outside_window",
    },
}  # fmt: skip
VIEWS = ("channel_thread_window", "contact_consent_current", "conversation_timing")


@pytest.fixture(params=["app_conn", "control_conn"])
def runtime(request: pytest.FixtureRequest) -> Connection:
    return request.getfixturevalue(request.param)


def _login(conn: Connection) -> str:
    return str(conn.scalar(text("SELECT current_user")))


def _refused(conn: Connection, sql: str) -> None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql))
    assert isinstance(error.value.orig, InsufficientPrivilege), sql


def test_every_table_is_listed() -> None:
    assert all(set(tables) == set(TABLES) for tables in HELD.values())


@pytest.mark.parametrize("table", TABLES)
def test_each_login_may_do_exactly_its_row_of_the_table(runtime: Connection, table: str) -> None:
    held = HELD[_login(runtime)][table]
    column = "provider" if table == "inbound_events" else "tenant_id"
    # Statements that touch no row: a permission is checked before the first row is looked for.
    empty = {
        "SELECT": f"SELECT count(*) FROM {table}",
        "INSERT": f"INSERT INTO {table} ({column}) SELECT {column} FROM {table} WHERE false",
        "UPDATE": f"UPDATE {table} SET {column} = NULL WHERE false",
        "DELETE": f"DELETE FROM {table}",
        "TRUNCATE": f"TRUNCATE {table} CASCADE",
    }
    for privilege, sql in empty.items():
        if privilege in held:
            with runtime.begin_nested() as savepoint:
                runtime.execute(text(sql))
                savepoint.rollback()
        else:
            _refused(runtime, sql)


@pytest.mark.parametrize("table", COLUMNS)
def test_the_worker_changes_only_what_happened(app_conn: Connection, table: str) -> None:
    columns = app_conn.scalars(
        text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"),
        {"t": table},
    ).all()
    assert COLUMNS[table] < set(columns)
    for column in columns:
        sql = f"UPDATE {table} SET {column} = {column} WHERE false"
        if column in COLUMNS[table]:
            app_conn.execute(text(sql))
        elif column == "id":
            continue  # Generated always.
        else:
            _refused(app_conn, sql)


def test_the_panel_changes_no_reply(control_conn: Connection) -> None:
    """Amended by CM-M3 (2027-01-01), 024 FR-1630: not `send_state`, which it changes in one way."""
    for column in ("body", "delivery_state", "author_user_id", "purpose"):
        _refused(control_conn, f"UPDATE outbound_messages SET {column} = NULL WHERE false")


@pytest.mark.parametrize("view", VIEWS)
def test_nobody_writes_through_a_view(runtime: Connection, view: str) -> None:
    runtime.execute(text(f"SELECT count(*) FROM {view}"))
    for sql in (f"DELETE FROM {view}", f"UPDATE {view} SET tenant_id = 1"):
        with pytest.raises(DBAPIError), runtime.begin_nested():
            runtime.execute(text(sql))


def test_the_new_functions_run_with_their_callers_rights(migrator: Connection) -> None:
    """F26: `purge_content` stays the only definer. PF-M5 adds the routing one (D-CM-17)."""
    definers = migrator.scalars(
        text("""
        SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace AND prosecdef
        """)
    ).all()
    assert definers == ["purge_content"]
