"""D-PF-60, D-PF-81: a test-only permission for PHP, held by every Admin role. And the public halves
of the two test keys (PF-M4b), because the panel's login may read keys and not add one.

CM-M2 (T1511): PHP's tests need rows that only the worker or the public service may write, such as
Meta's answers, and in the test's own transaction. So the test database, and no other, has two
functions of the migrator that write a row of any table."""

import os

from app.infrastructure.test_safety import check_test_database_url
from sqlalchemy import create_engine, text

from tests.support.channel_rows import TEST_READERS, TestKey, add_key

# The migrator may not make a schema of its own here, so they stand in `public`, and every run of
# pytest begins without them (`tests/conftest.py`): its tests list the functions of that schema.
TOOLS = (
    """
    CREATE OR REPLACE FUNCTION test_put(p_table regclass, p_row jsonb, p_key text)
    RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE
        v_names text;
        v_changes text;
        v_done jsonb;
    BEGIN
        SELECT string_agg(format('%I', k), ', '),
               string_agg(format('%1$I = excluded.%1$I', k), ', ')
        INTO v_names, v_changes FROM jsonb_object_keys(p_row) k;
        EXECUTE format(
            'INSERT INTO %1$s AS t (%2$s) SELECT %2$s FROM jsonb_populate_record(NULL::%1$s, $1)'
            ' %3$s RETURNING to_jsonb(t)', p_table, v_names,
            CASE WHEN p_key IS NOT NULL
                 THEN format('ON CONFLICT (%s) DO UPDATE SET %s', p_key, v_changes) END)
        INTO v_done USING p_row;
        RETURN v_done;
    END $$
    """,
    """
    CREATE OR REPLACE FUNCTION test_change(p_table regclass, p_id bigint, p_row jsonb)
    RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE
        v_names text;
    BEGIN
        SELECT string_agg(format('%I', k), ', ') INTO v_names FROM jsonb_object_keys(p_row) k;
        EXECUTE format(
            'UPDATE %1$s SET (%2$s) = (SELECT %2$s FROM jsonb_populate_record(NULL::%1$s, $1))'
            ' WHERE id = $2', p_table, v_names) USING p_row, p_id;
    END $$
    """,
    # The PHP tests roll everything back, so Postgres may have counted a table as empty while a test
    # has a thousand rows in it, and then plans for none (CM-M3 F197).
    """
    CREATE OR REPLACE FUNCTION test_count(VARIADIC p_tables regclass[])
    RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE
        v_table regclass;
    BEGIN
        FOREACH v_table IN ARRAY p_tables LOOP
            EXECUTE format('ANALYZE %s', v_table);
        END LOOP;
    END $$
    """,
    "REVOKE ALL ON FUNCTION test_put, test_change, test_count FROM PUBLIC, ai_app",
    "GRANT EXECUTE ON FUNCTION test_put, test_change, test_count TO ai_control",
)
DROP_TOOLS = "DROP FUNCTION IF EXISTS test_put, test_change, test_count"


def main() -> None:
    url = os.environ.get("MIGRATOR_DATABASE_URL")
    if not url or check_test_database_url(url, os.environ.get("DATABASE_URL")) is not None:
        raise SystemExit("Refusing PHP seed: expected a local _test MIGRATOR_DATABASE_URL.")

    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("""
                INSERT INTO capabilities (key, label, is_governance, registered_by, sort_order)
                VALUES ('test_probe.use', 'Test probe', false, 'test-seed', 999)
                ON CONFLICT (key) DO NOTHING
            """)
            )
            conn.execute(
                text("""
                INSERT INTO capability_roles (capability_key, role, default_granted)
                VALUES ('test_probe.use', 'admin', true), ('test_probe.use', 'agent', false)
                ON CONFLICT (capability_key, role) DO NOTHING
            """)
            )
            conn.execute(
                text("""
                INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
                SELECT r.tenant_id, r.id, 'test_probe.use'
                FROM tenant_roles r WHERE r.template = 'admin'
                ON CONFLICT (tenant_id, role_id, capability_key) DO NOTHING
            """)
            )
            for reader in TEST_READERS:
                add_key(conn, TestKey(reader))
            for statement in TOOLS:
                conn.execute(text(statement))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
