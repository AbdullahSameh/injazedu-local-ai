"""FR-1025, SC-1011, data-model §1 and §3: who may do what with `system_health`, through each real
login, with a statement for every refusal. The audit log keeps its own refusals."""

import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

HELD = {
    "ai_app": {"SELECT", "INSERT", "UPDATE"},
    "ai_control": {"SELECT"},
}
STATEMENTS = {
    "SELECT": "SELECT count(*) FROM system_health",
    "INSERT": """
        INSERT INTO system_health (part, state, since, checked_at, fresh_until)
        VALUES ('probe', 'working', now(), now(), now() + interval '90 seconds')
    """,
    "UPDATE": "UPDATE system_health SET notes = '[]' WHERE part = 'probe'",
    "DELETE": "DELETE FROM system_health WHERE part = 'probe'",
    "TRUNCATE": "TRUNCATE system_health",
}


def _refused(conn: Connection, sql: str) -> DBAPIError:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql))
    return error.value


@pytest.fixture(params=["app_conn", "control_conn"])
def runtime(request: pytest.FixtureRequest) -> Connection:
    return request.getfixturevalue(request.param)


def test_each_login_may_do_exactly_its_row_of_the_table(runtime: Connection) -> None:
    held = HELD[str(runtime.scalar(text("SELECT current_user")))]
    for privilege, sql in STATEMENTS.items():
        assert (
            runtime.scalar(
                text("SELECT has_table_privilege(current_user, 'system_health', :p)"),
                {"p": privilege},
            )
            == (privilege in held)
        ), privilege
        if privilege in held:
            runtime.execute(text(sql))
        else:
            assert isinstance(_refused(runtime, sql).orig, InsufficientPrivilege), privilege


def test_audit_rows_still_cannot_be_changed_or_deleted(runtime: Connection) -> None:
    for sql in (
        "UPDATE audit_events SET action = 'made.up' WHERE false",
        "DELETE FROM audit_events WHERE false",
        "TRUNCATE audit_events",
    ):
        assert isinstance(_refused(runtime, sql).orig, InsufficientPrivilege), sql


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("state", "'degraded'"),
        ("state", "'Stopped'"),
        ("notes", """'{"code": "no_answer"}'"""),
        ("part", "'AI model'"),
        ("since", "now() + interval '1 second'"),
        ("fresh_until", "now()"),
    ],
)
def test_the_checks_refuse_a_row_the_panel_could_not_read(
    app_conn: Connection, column: str, value: str
) -> None:
    row = {
        "part": "'probe'",
        "state": "'working'",
        "notes": "'[]'",
        "since": "now()",
        "checked_at": "now()",
        "fresh_until": "now() + interval '90 seconds'",
    }
    good = f"INSERT INTO system_health ({', '.join(row)}) VALUES "
    with app_conn.begin_nested() as savepoint:
        app_conn.execute(text(f"{good} ({', '.join(row.values())})"))
        savepoint.rollback()

    bad = {**row, column: value}
    error = _refused(app_conn, f"{good} ({', '.join(bad.values())})")
    assert isinstance(error.orig, CheckViolation)
