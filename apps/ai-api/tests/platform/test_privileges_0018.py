"""FR-1117, FR-1130, SC-1105; data-model §1–§4 and §6: who may do what with the labelling tables,
through each real login, with a statement for every refusal, and what every CHECK refuses."""

import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege, UniqueViolation
from psycopg.errors import ForeignKeyViolation as ForeignKey
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.platform.conftest import add_user
from tests.platform.labelling_rows import (
    LABEL,
    READY,
    ROUND,
    SAMPLE,
    STRATUM,
    insert,
    ready_round,
    statement,
)

TABLES = ("label_rounds", "label_strata", "label_samples", "decision_labels")
HELD = {
    "ai_app": {
        "label_rounds": {"SELECT", "UPDATE"},
        "label_strata": {"SELECT", "INSERT"},
        "label_samples": {"SELECT", "INSERT"},
        "decision_labels": {"SELECT"},
    },
    "ai_control": {
        "label_rounds": {"SELECT", "INSERT", "UPDATE"},
        "label_strata": {"SELECT"},
        "label_samples": {"SELECT"},
        "decision_labels": {"SELECT", "INSERT"},
    },
}


def _refused(conn: Connection, sql: str) -> DBAPIError:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql))
    return error.value


@pytest.fixture(params=["app_conn", "control_conn"])
def runtime(request: pytest.FixtureRequest) -> Connection:
    return request.getfixturevalue(request.param)


@pytest.mark.parametrize("table", TABLES)
def test_each_login_may_do_exactly_its_row_of_the_table(runtime: Connection, table: str) -> None:
    held = HELD[str(runtime.scalar(text("SELECT current_user")))][table]
    # Statements that touch no row: a permission is checked before the first row is looked for.
    empty = {
        "SELECT": f"SELECT count(*) FROM {table}",
        "INSERT": f"INSERT INTO {table} (tenant_id) SELECT 1 WHERE false",
        "UPDATE": f"UPDATE {table} SET tenant_id = 1 WHERE false",
        "DELETE": f"DELETE FROM {table} WHERE false",
        "TRUNCATE": f"TRUNCATE {table} CASCADE",
    }
    for privilege, sql in empty.items():
        may = runtime.scalar(
            text("SELECT has_table_privilege(current_user, :t, :p)"), {"t": table, "p": privilege}
        )
        assert may == (privilege in held), privilege
        if privilege in held:
            runtime.execute(text(sql))
        else:
            assert isinstance(_refused(runtime, sql).orig, InsufficientPrivilege), privilege


def test_nobody_writes_through_the_result_view(runtime: Connection) -> None:
    runtime.execute(text("SELECT count(*) FROM decision_label_results"))
    for sql in (
        "INSERT INTO decision_label_results (tenant_id) VALUES (1)",
        "UPDATE decision_label_results SET state = 'agreed'",
        "DELETE FROM decision_label_results",
    ):
        _refused(runtime, sql)


@pytest.fixture
def user(migrator: Connection) -> int:
    return add_user(migrator, "round-manager")


@pytest.mark.parametrize(
    "changed",
    [
        {"last_day": "'2026-11-08'"},  # 8 days
        {"last_day": "'2026-10-31'"},
        {"last_day": "'2026-12-05'"},  # 5 weeks
        {"size_open": "49"},
        {"size_open": "201"},
        {"size_declined": "49"},
        {"size_declined": "201"},
        {"twice_each": "-1"},
        {"twice_each": "51"},
        {"number": "0"},
        {"policy": "'D'"},
        {"guide_version": "0"},
        {"status": "'drawn'"},
        {"status": "'failed'"},  # without a reason
        {"status": "'failed'", "failure": "'no idea'"},
        {"failure": "'error'"},  # a reason without a failure
        {"status": "'closed'"},  # without a time and a person
        {"status": "'closed'", "closed_at": "now()"},
        {"closed_at": "now()", "closed_by_user_id": "requested"},
        *({**READY, missing: "NULL"} for missing in READY if missing != "status"),
    ],
    ids=str,
)
def test_the_checks_of_a_round(migrator: Connection, user: int, changed: dict[str, str]) -> None:
    good = {**ROUND, "requested_by_user_id": str(user)}
    with migrator.begin_nested() as savepoint:
        migrator.execute(text(statement("label_rounds", good)))
        savepoint.rollback()
    bad = {key: str(user) if value == "requested" else value for key, value in changed.items()}
    error = _refused(migrator, statement("label_rounds", {**good, **bad}))
    assert isinstance(error.orig, CheckViolation)


def test_one_open_round_and_one_of_each_number(migrator: Connection, user: int) -> None:
    good = {**ROUND, "requested_by_user_id": str(user)}
    round_id = insert(migrator, "label_rounds", good)
    for status in ({}, READY):
        error = _refused(migrator, statement("label_rounds", {**good, **status, "number": "2"}))
        assert isinstance(error.orig, UniqueViolation)
        assert "uq_label_round_open" in str(error.orig)
    # A closed or failed round leaves room for the next, but keeps its number.
    migrator.execute(
        text("""
        UPDATE label_rounds SET status = 'closed', closed_at = now(), closed_by_user_id = :user
        WHERE id = :id
        """),
        {"user": user, "id": round_id},
    )
    assert "uq_label_round_number" in str(_refused(migrator, statement("label_rounds", good)).orig)
    insert(
        migrator, "label_rounds", good, number=2, status="'failed'", failure="'nothing_to_label'"
    )
    insert(migrator, "label_rounds", good, number=3)


@pytest.mark.parametrize(
    "changed",
    [
        {"sampled": "0"},  # a stratum with bursts must give one
        {"sampled": "10"},
        {"sampled": "-1", "population": "0"},
        {"population": "-1", "sampled": "-1"},
        {"week": "0"},
        {"week": "5"},
        {"stratum": "'open'"},
    ],
    ids=str,
)
def test_the_checks_of_a_stratum(migrator: Connection, user: int, changed: dict[str, str]) -> None:
    round_id, _ = ready_round(migrator, user)
    good = {**STRATUM, "week": "2", "round_id": str(round_id)}
    insert(migrator, "label_strata", good)
    insert(migrator, "label_strata", good, week=3, population=0, sampled=0)
    error = _refused(migrator, statement("label_strata", {**good, "week": "4", **changed}))
    assert isinstance(error.orig, CheckViolation)
    assert "uq_label_stratum" in str(_refused(migrator, statement("label_strata", good)).orig)


@pytest.mark.parametrize(
    "changed",
    [
        {"message_ids": "'{}'"},
        {"earlier_ids": "'{1,2,3,4,5,6}'"},
        {"labels_needed": "0"},
        {"labels_needed": "3"},
        {"subject_type": "'conversation'"},
    ],
    ids=str,
)
def test_the_checks_of_a_sampled_burst(
    migrator: Connection, user: int, changed: dict[str, str]
) -> None:
    round_id, stratum = ready_round(migrator, user)
    good = {**SAMPLE, "round_id": str(round_id), "stratum_id": str(stratum)}
    insert(migrator, "label_samples", good, earlier_ids="'{1,2,3,4,5}'")
    assert "uq_label_sample" in str(_refused(migrator, statement("label_samples", good)).orig)
    error = _refused(migrator, statement("label_samples", {**good, "subject_id": "2", **changed}))
    assert isinstance(error.orig, CheckViolation)


@pytest.mark.parametrize(
    ("changed", "accepted"),
    [
        ({"needs_team": "'yes'", "harm_if_missed": "true"}, True),
        ({"needs_team": "'yes'", "harm_if_missed": "false"}, True),
        ({"needs_team": "'unclear'"}, True),
        ({"kind": "'settlement'"}, True),
        ({"needs_team": "'yes'"}, False),
        ({"harm_if_missed": "false"}, False),
        ({"needs_team": "'unclear'", "harm_if_missed": "true"}, False),
        ({"needs_team": "'maybe'"}, False),
        ({"kind": "'note'"}, False),
        ({"function": "'question'"}, False),
        ({"addressee": "'nobody'"}, False),
    ],
    ids=str,
)
def test_the_checks_of_a_label(
    migrator: Connection, user: int, changed: dict[str, str], accepted: bool
) -> None:
    round_id, stratum = ready_round(migrator, user)
    sample = insert(migrator, "label_samples", SAMPLE, round_id=round_id, stratum_id=stratum)
    row = {**LABEL, "sample_id": str(sample), "labeller_user_id": str(user), **changed}
    if accepted:
        insert(migrator, "decision_labels", row)
    else:
        error = _refused(migrator, statement("decision_labels", row))
        assert isinstance(error.orig, CheckViolation)


def test_no_row_points_into_another_organisation(migrator: Connection, user: int) -> None:
    two = migrator.scalar(text("SELECT create_tenant('label-two', 'Two', 'ar', 'UTC', true)"))
    round_id, stratum = ready_round(migrator, user)
    other_round, other_stratum = ready_round(migrator, user, tenant=two)
    sample = insert(migrator, "label_samples", SAMPLE, round_id=round_id, stratum_id=stratum)
    for table, row in (
        ("label_strata", {**STRATUM, "week": "2", "round_id": str(other_round)}),
        (
            "label_samples",
            {
                **SAMPLE,
                "subject_id": "2",
                "round_id": str(round_id),
                "stratum_id": str(other_stratum),
            },
        ),
        (
            "decision_labels",
            {
                **LABEL,
                "tenant_id": str(two),
                "sample_id": str(sample),
                "labeller_user_id": str(user),
            },
        ),
    ):
        assert isinstance(_refused(migrator, statement(table, row)).orig, ForeignKey), table


def test_no_column_can_hold_a_text(migrator: Connection) -> None:
    """SC-1105, SC-1112: every text column of the four tables is held by a CHECK of closed words."""
    columns = migrator.execute(
        text("""
        SELECT c.table_name, c.column_name,
               EXISTS (SELECT FROM pg_constraint k
                       WHERE k.conrelid = c.table_name::regclass AND k.contype = 'c'
                         AND pg_get_constraintdef(k.oid) ~
                             ('^CHECK \\(\\(+' || c.column_name || ' = (''|ANY)')) AS closed
        FROM information_schema.columns c
        WHERE c.table_schema = 'public' AND c.table_name = ANY (:tables)
          AND c.data_type IN ('text', 'character varying', 'json', 'jsonb', 'bytea')
        """),
        {"tables": list(TABLES)},
    ).all()
    assert len(columns) == 9
    assert [f"{row.table_name}.{row.column_name}" for row in columns if not row.closed] == []
