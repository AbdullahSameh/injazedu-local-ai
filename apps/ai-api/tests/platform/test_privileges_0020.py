"""PF-M4-A4: the login of the public webhook service may add a delivery and nothing else (FR-1310,
SC-1306; specs/021 contracts/ingress.md D1, D5). Asked of every relation, through the login.

Amended by PF-M4b (2026-12-28), 022 data-model §6 and D-PF-140: it also names the app and the
address of a delivery, and reads one view, `open_webhook_addresses`, and no table behind it.

Amended by CM-M2 (2026-12-30), 023 data-model §7: it also writes how large a delivery is.
"""

from __future__ import annotations

import pytest
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

COLUMNS = (
    "provider", "body_sha256", "body", "signature_ok", "app_id", "address_id", "body_bytes",
)  # fmt: skip
VIEW = "open_webhook_addresses"
ADD = """
    INSERT INTO inbound_events (provider, body_sha256, body, signature_ok)
    VALUES ('whatsapp_cloud', repeat('b', 64), '{}', true) ON CONFLICT DO NOTHING
"""


def _refused(conn: Connection, sql: str) -> None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql))
    assert isinstance(error.value.orig, InsufficientPrivilege), sql


def test_it_adds_a_delivery_once(ingress_conn: Connection) -> None:
    assert [ingress_conn.execute(text(ADD)).rowcount for _ in range(2)] == [1, 0]


def test_no_other_right_on_any_relation(ingress_conn: Connection) -> None:
    held = ingress_conn.execute(
        text("""
        SELECT c.relname, p.name FROM pg_class c
        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES',
                                'TRIGGER']) AS p(name)
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
          AND has_table_privilege(c.oid, p.name)
        """)
    ).all()
    assert [tuple(row) for row in held] == [(VIEW, "SELECT")]
    columns = ingress_conn.execute(
        text("""
        SELECT c.relname, a.attname, p.name FROM pg_class c
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
        CROSS JOIN unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'REFERENCES']) AS p(name)
        WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'v', 'm', 'p', 'f')
          AND has_column_privilege(c.oid, a.attnum, p.name)
        """)
    ).all()
    assert {tuple(row) for row in columns if row.relname != VIEW} == {
        ("inbound_events", c, "INSERT") for c in COLUMNS
    }
    assert {row.name for row in columns if row.relname == VIEW} == {"SELECT"}
    sequences = ingress_conn.scalars(
        text("""
        SELECT c.relname FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace
          AND CASE c.relkind WHEN 'S'
              THEN has_sequence_privilege(c.oid, 'USAGE, SELECT, UPDATE') ELSE false END
        """)
    ).all()
    assert sequences == []


def test_a_real_statement_of_each_kind_is_refused(ingress_conn: Connection) -> None:
    rows = ingress_conn.execute(
        text("""
        SELECT quote_ident(relname), relkind::text FROM pg_class
        WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'v')
        """)
    )
    relations = {relation: kind for relation, kind in rows if relation != VIEW}
    assert {"inbound_events", "users", "telegram_messages", "messages"} < set(relations)
    for relation, kind in relations.items():
        _refused(ingress_conn, f"SELECT count(*) FROM {relation}")
        if kind == "r":  # Most views cannot be written at all, which is refused before the right.
            _refused(ingress_conn, f"DELETE FROM {relation}")
    for sql in (
        "UPDATE inbound_events SET body = NULL",
        "TRUNCATE inbound_events",
        "SELECT body FROM inbound_events",
        ADD.replace("DO NOTHING", "DO NOTHING RETURNING id"),
        ADD.replace("ON CONFLICT DO NOTHING", "RETURNING id"),
        "CREATE TABLE public.mine (id int)",
        "SELECT purge_content('inbound_event_bodies', 1)",
        "SELECT create_tenant('x', 'X')",
    ):
        _refused(ingress_conn, sql)


@pytest.mark.parametrize(
    ("column", "value"),
    [("state", "'processed'"), ("received_at", "now()"), ("attempts", "9"), ("id", "1")],
)
def test_it_cannot_set_what_happens_to_a_row(
    ingress_conn: Connection, column: str, value: str
) -> None:
    sql = ADD.replace("signature_ok)", f"signature_ok, {column}) OVERRIDING SYSTEM VALUE")
    _refused(ingress_conn, sql.replace("true)", f"true, {value})"))


def test_no_function_of_ours_lends_it_a_right(ingress_conn: Connection) -> None:
    """A function that runs as its owner would. Those it may call run with its own rights."""
    lending = ingress_conn.scalars(
        text("""
        SELECT p.oid::regprocedure::text FROM pg_proc p
        WHERE p.pronamespace = 'public'::regnamespace AND p.prosecdef
          AND has_function_privilege(p.oid, 'EXECUTE')
        """)
    ).all()
    assert lending == []


def test_it_owns_nothing_and_belongs_to_nothing(ingress_conn: Connection) -> None:
    counts = ingress_conn.execute(
        text("""
        SELECT (SELECT count(*) FROM pg_class WHERE relowner = 'ai_ingress'::regrole),
               (SELECT count(*) FROM pg_auth_members WHERE member = 'ai_ingress'::regrole
                                                        OR roleid = 'ai_ingress'::regrole)
        """)
    ).one()
    assert tuple(counts) == (0, 0)


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("log_error_verbosity", "terse"),
        ("log_parameter_max_length", "0"),
        ("log_parameter_max_length_on_error", "0"),
    ],
)
def test_postgres_logs_no_row_of_it(ingress_conn: Connection, setting: str, value: str) -> None:
    """D5: the DETAIL of a refused row repeats a customer's words."""
    assert ingress_conn.scalar(text(f"SHOW {setting}")) == value


def test_it_cannot_make_postgres_say_more(ingress_conn: Connection) -> None:
    """`terse` leaves out the CONTEXT as well, where parameters would stand."""
    _refused(ingress_conn, "SET log_error_verbosity = DEFAULT")
    _refused(ingress_conn, "SET log_parameter_max_length = DEFAULT")
