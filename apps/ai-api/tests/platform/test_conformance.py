"""PF-M3 FR-828, SC-802, G1–G2. Each planted table lives in the migrator's open transaction and is
rolled back when the fixture closes the connection."""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text

from tests.support.conformance import (
    APPEND_ONLY_TABLES,
    KEPT_COLUMNS,
    LEGACY_TABLES,
    PLATFORM_TABLES,
    conformance_violations,
)

PROBE = "conformance_probe"

# A table that keeps every rule, including a composite foreign key to a tenant-owned parent.
_CONFORMING = f"""
    CREATE TABLE {PROBE} (
        id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        tenant_id bigint NOT NULL REFERENCES tenants(id),
        membership_id bigint NOT NULL,
        UNIQUE (tenant_id, id),
        FOREIGN KEY (tenant_id, membership_id) REFERENCES tenant_memberships (tenant_id, id)
    );
    CREATE INDEX ix_probe_membership ON {PROBE} (tenant_id, membership_id)
"""


def _plant(conn: Connection, ddl: str) -> None:
    for statement in ddl.split(";"):
        conn.execute(text(statement))


def test_head_conforms(migrator: Connection) -> None:
    assert conformance_violations(migrator) == []


def test_the_lists_are_disjoint_and_new_tables_are_checked() -> None:
    assert not PLATFORM_TABLES & LEGACY_TABLES
    assert PROBE not in PLATFORM_TABLES | LEGACY_TABLES
    assert APPEND_ONLY_TABLES.isdisjoint(PLATFORM_TABLES | LEGACY_TABLES)
    assert all(reason.strip() for reason in KEPT_COLUMNS.values())


def test_what_a_reason_calls_checked_is_checked(migrator: Connection) -> None:
    """CM-M2 (2026-12-30), 023 data-model §8: "a code (CHECK)" is only true with the CHECK."""
    checked = {
        (row.table, row.column)
        for row in migrator.execute(
            text("""
            SELECT c.conrelid::regclass::text AS table, a.attname AS column
            FROM pg_constraint c
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY (c.conkey)
            WHERE c.contype = 'c' AND c.connamespace = 'public'::regnamespace
            """)
        )
    }
    promised = {column for column, reason in KEPT_COLUMNS.items() if "(CHECK" in reason}
    assert promised - checked == set()


def test_a_customers_file_and_its_name_are_registered(migrator: Connection) -> None:
    """023 FR-1535: they are nobody's configuration, so no reason keeps them."""
    registered = {
        (row.table_name, column)
        for row in migrator.execute(text("SELECT table_name, columns FROM retention_classes"))
        for column in row.columns
    }
    files = {
        ("message_attachments", "storage_key"), ("message_attachments", "file_name"),
        ("outbound_messages", "media_storage_key"), ("outbound_messages", "media_file_name"),
    }  # fmt: skip
    assert files <= registered
    assert not files & KEPT_COLUMNS.keys()


def test_a_conforming_planted_table_passes(migrator: Connection) -> None:
    _plant(migrator, _CONFORMING)
    assert conformance_violations(migrator) == []


@pytest.mark.parametrize(
    ("ddl", "expected"),
    [
        pytest.param(
            f"CREATE TABLE {PROBE} (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY)",
            "rule 1: no tenant_id column",
            id="no-tenant-id",
        ),
        pytest.param(
            f"""CREATE TABLE {PROBE} (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                tenant_id bigint REFERENCES tenants(id),
                UNIQUE (tenant_id, id))""",
            "rule 1: tenant_id is nullable",
            id="nullable-tenant-id",
        ),
        pytest.param(
            f"""CREATE TABLE {PROBE} (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                tenant_id bigint NOT NULL,
                UNIQUE (tenant_id, id))""",
            "rule 1: tenant_id does not reference tenants",
            id="no-tenants-reference",
        ),
        pytest.param(
            f"""CREATE TABLE {PROBE} (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                tenant_id bigint NOT NULL REFERENCES tenants(id))""",
            "rule 1: no UNIQUE (tenant_id, id)",
            id="no-unique-tenant-id",
        ),
        pytest.param(
            f"""CREATE TABLE {PROBE} (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                tenant_id bigint NOT NULL REFERENCES tenants(id),
                membership_id bigint REFERENCES tenant_memberships(id),
                UNIQUE (tenant_id, id))""",
            f"rule 1: foreign key {PROBE}_membership_id_fkey to tenant_memberships is not "
            "composite with tenant_id first",
            id="single-column-fk-to-tenant-owned",
        ),
        pytest.param(
            # A legacy parent has no tenant_id until PF-M7, so a new table cannot point at it.
            f"""CREATE TABLE {PROBE} (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                tenant_id bigint NOT NULL REFERENCES tenants(id),
                incident_id bigint REFERENCES moderation_incidents(id),
                UNIQUE (tenant_id, id))""",
            f"rule 1: foreign key {PROBE}_incident_id_fkey to moderation_incidents is not "
            "composite with tenant_id first",
            id="single-column-fk-to-legacy",
        ),
        pytest.param(
            _CONFORMING + f"; CREATE INDEX ix_probe_lead ON {PROBE} (membership_id, tenant_id)",
            "rule 2: index ix_probe_lead does not lead with tenant_id",
            id="index-leads-with-another-column",
        ),
        pytest.param(
            _CONFORMING + f"; ALTER TABLE {PROBE} ADD COLUMN note text",
            "rule 8: column note is neither registered in retention_classes nor on the kept list",
            id="unregistered-text-column",
        ),
        pytest.param(
            _CONFORMING + f"; ALTER TABLE {PROBE} ADD COLUMN detail jsonb",
            "rule 8: column detail is neither registered in retention_classes nor on the kept list",
            id="unregistered-jsonb-column",
        ),
    ],
)
def test_each_planted_violation_names_its_table_and_rule(
    migrator: Connection, ddl: str, expected: str
) -> None:
    _plant(migrator, ddl)
    assert conformance_violations(migrator) == [f"{PROBE}: {expected}"]


@pytest.mark.parametrize(
    "leave",
    [
        pytest.param(f"REVOKE DELETE, TRUNCATE ON {PROBE} FROM ai_app", id="table-update"),
        pytest.param(
            f"REVOKE UPDATE, DELETE, TRUNCATE ON {PROBE} FROM ai_app; "
            f"GRANT UPDATE (membership_id) ON {PROBE} TO ai_app",
            id="column-update",
        ),
    ],
)
def test_append_only_table_with_update_left_to_ai_app(migrator: Connection, leave: str) -> None:
    _plant(migrator, _CONFORMING)
    _plant(migrator, f"REVOKE UPDATE, DELETE, TRUNCATE ON {PROBE} FROM ai_control; {leave}")
    append_only = APPEND_ONLY_TABLES | {PROBE}

    assert conformance_violations(migrator, append_only=append_only) == [
        f"{PROBE}: rule 3: ai_app may UPDATE an append-only table"
    ]

    _plant(migrator, f"REVOKE UPDATE ON {PROBE} FROM ai_app")
    assert conformance_violations(migrator, append_only=append_only) == []


def test_a_kept_column_passes_and_a_stale_entry_fails(migrator: Connection) -> None:
    _plant(migrator, _CONFORMING + f"; ALTER TABLE {PROBE} ADD COLUMN note text")
    kept = {**KEPT_COLUMNS, (PROBE, "note"): "Probe."}
    assert conformance_violations(migrator, kept=kept) == []

    stale = {**kept, (PROBE, "gone"): "Probe."}
    assert conformance_violations(migrator, kept=stale) == [
        f"{PROBE}: kept list names gone, not a checked column"
    ]


def test_a_registered_column_passes(migrator: Connection) -> None:
    _plant(
        migrator,
        _CONFORMING + f"; ALTER TABLE {PROBE} ADD note text, ADD created_at timestamptz",
    )
    migrator.execute(
        text("""
            INSERT INTO retention_classes
                (key, plan_row, category, action, table_name, columns, clock_column, period_days)
            VALUES ('conformance_probe_note', 'probe', 'technical_logs', 'archive', :table,
                    ARRAY['note'], 'created_at', 30)
        """),
        {"table": PROBE},
    )
    assert conformance_violations(migrator) == []


@pytest.mark.usefixtures("without_php_tenant")
def test_the_legacy_allowlist_is_0014s_tables(migration_config: Config) -> None:
    """G2: frozen at 0014. A table missing here would be checked; an extra one would be skipped."""
    command.upgrade(migration_config, "head")
    command.downgrade(migration_config, "0014")
    engine = create_engine(migration_config.get_main_option("sqlalchemy.url").replace("%%", "%"))
    try:
        with engine.connect() as conn:
            tables = set(
                conn.scalars(
                    text("""
                    SELECT relname FROM pg_class
                    WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p')
                    """)
                )
            )
        assert tables - PLATFORM_TABLES == LEGACY_TABLES
    finally:
        engine.dispose()
        command.upgrade(migration_config, "head")
