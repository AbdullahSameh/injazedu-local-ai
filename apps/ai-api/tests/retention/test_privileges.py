"""Check the catalogue and exercise those rights on the same real connections (A1–A6)."""

import os
from collections.abc import Callable, Iterator

import pytest
from psycopg import errors
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from tests.retention.conftest import SeedUpdate

VIEW = "retention_telegram_update_verdicts"
READS = {"retention_classes", "telegram_updates", "telegram_messages", "moderation_actions", VIEW}
PROTECTED = {"payload", "payload_purged_at"}
PURGE = "SELECT * FROM public.purge_content('telegram_update_payloads', 1)"


@pytest.fixture(params=["ai_app", "ai_control"])
def runtime(
    request: pytest.FixtureRequest, role_engine: Callable[[str], Engine]
) -> Iterator[Connection]:
    role = request.param
    password = f"{role.upper()}_PASSWORD"
    if not os.getenv(password):
        pytest.fail(f"A6 requires {password} to test the real {role} login")
    with role_engine(role).connect() as conn:
        assert conn.execute(text("SELECT session_user, current_user")).one() == (role, role)
        yield conn
        conn.rollback()


@pytest.fixture
def retention(migrator_engine: Engine) -> Iterator[Connection]:
    with migrator_engine.connect() as conn:
        conn.execute(text("SET ROLE ai_retention"))
        assert conn.execute(text("SELECT session_user, current_user")).one() == (
            "ai_migrator",
            "ai_retention",
        )
        yield conn
        conn.rollback()


def _denied(conn: Connection, sql: str, *, view: bool = False) -> None:
    # A savepoint keeps the enclosing transaction usable after each rejected statement.
    with pytest.raises(DBAPIError) as exc, conn.begin_nested():
        conn.execute(text(sql))
    if view:
        # PostgreSQL can reject DML during rewrite, or TRUNCATE on object type, before
        # checking privileges. The independent ACL assertion below is essential here.
        structural = (
            errors.WrongObjectType
            if sql.startswith("TRUNCATE")
            else errors.ObjectNotInPrerequisiteState
        )
        assert isinstance(exc.value.orig, (errors.InsufficientPrivilege, structural))
    else:
        assert isinstance(exc.value.orig, errors.InsufficientPrivilege)


def _read_only(conn: Connection, table: str, column: str) -> None:
    assert conn.scalar(text(f"SELECT has_table_privilege('{table}', 'SELECT')"))
    assert not conn.scalar(
        text(f"""
            SELECT has_table_privilege(
                '{table}', 'INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER'
            )
                OR has_any_column_privilege('{table}', 'INSERT, UPDATE, REFERENCES')
        """)
    )
    conn.execute(text(f"SELECT * FROM {table} LIMIT 1")).one_or_none()
    for statement in (
        f"INSERT INTO {table} DEFAULT VALUES",
        f"UPDATE {table} SET {column} = {column} WHERE false",
        f"DELETE FROM {table} WHERE false",
        f"TRUNCATE {table}",
    ):
        _denied(conn, statement, view=table == VIEW)


async def test_runtime_update_columns(seed_update: SeedUpdate, runtime: Connection) -> None:
    update_id = await seed_update("message_reaction", processed=False)
    columns = set(
        runtime.scalars(
            text("""
                SELECT column_name FROM information_schema.columns
                WHERE table_schema = 'public' AND table_name = 'telegram_updates'
            """)
        )
    )
    granted = set(
        runtime.scalars(
            text("""
                SELECT column_name FROM information_schema.column_privileges
                WHERE table_schema = 'public' AND table_name = 'telegram_updates'
                  AND grantee = current_user AND privilege_type = 'UPDATE'
            """)
        )
    )
    assert PROTECTED <= columns
    assert granted == columns - PROTECTED
    assert runtime.scalar(
        text("""
            SELECT has_table_privilege('telegram_updates', 'SELECT')
               AND has_table_privilege('telegram_updates', 'INSERT')
               AND has_table_privilege('telegram_updates', 'DELETE')
        """)
    )
    for column in PROTECTED:
        _denied(runtime, f"UPDATE telegram_updates SET {column} = {column} WHERE id = {update_id}")
    for assignment in ("processed_at = now()", "process_error = 'fixture'"):
        assert (
            runtime.execute(
                text(f"UPDATE telegram_updates SET {assignment} WHERE id = :id"), {"id": update_id}
            ).rowcount
            == 1
        )


@pytest.mark.parametrize(
    "table, column", [("retention_classes", "key"), ("purge_events", "reason"), (VIEW, "id")]
)
def test_runtime_retention_reads_only(runtime: Connection, table: str, column: str) -> None:
    _read_only(runtime, table, column)


def test_runtime_cannot_assume_owner_or_create_objects(runtime: Connection) -> None:
    assert not runtime.scalar(text("SELECT pg_has_role('ai_retention', 'MEMBER')"))
    assert not runtime.scalar(text("SELECT has_schema_privilege('public', 'CREATE')"))
    _denied(runtime, "SET ROLE ai_retention")
    _denied(runtime, "CREATE TABLE public.retention_acl_probe (id integer)")


def test_only_app_can_call_the_only_definer(runtime: Connection) -> None:
    definers = runtime.execute(
        text("""
            SELECT p.oid = 'public.purge_content(text,integer)'::regprocedure, r.rolname,
                   r.rolcanlogin, 'search_path=pg_catalog, public' = ANY(p.proconfig)
            FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner
            WHERE p.pronamespace = 'public'::regnamespace AND p.prosecdef
        """)
    ).all()
    assert [tuple(row) for row in definers] == [(True, "ai_retention", False, True)]
    grantees = set(
        runtime.scalars(
            text("""
                SELECT a.grantee::regrole::text FROM pg_proc p
                CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a
                WHERE p.oid = 'public.purge_content(text,integer)'::regprocedure
                  AND a.privilege_type = 'EXECUTE'
            """)
        )
    )
    assert grantees == {"ai_retention", "ai_app"}
    if runtime.scalar(text("SELECT current_user")) == "ai_app":
        assert runtime.execute(text(PURGE)).one() == ("refused", "not_enabled", 0)
    else:
        _denied(runtime, PURGE)


def test_retention_role_and_exact_grants(retention: Connection) -> None:
    assert (
        retention.scalar(text("SELECT rolcanlogin FROM pg_roles WHERE rolname = current_user"))
        is False
    )
    members = retention.scalars(
        text("""
            SELECT member::regrole::text FROM pg_auth_members WHERE roleid = current_user::regrole
        """)
    ).all()
    assert members == ["ai_migrator"]
    assert not retention.scalar(
        text("""
            SELECT EXISTS (SELECT FROM pg_auth_members WHERE member = current_user::regrole)
        """)
    )
    # Read the underlying ACLs: information_schema expands table grants to every column.
    grants = retention.execute(
        text("""
            WITH rights AS (
                SELECT c.relnamespace AS schema_id, c.relname, NULL::name AS col, a.*
                FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) a
                UNION ALL
                SELECT c.relnamespace, c.relname, att.attname, a.*
                FROM pg_attribute att JOIN pg_class c ON c.oid = att.attrelid
                CROSS JOIN LATERAL aclexplode(att.attacl) a
                UNION ALL
                SELECT n.oid, NULL::name, NULL::name, a.*
                FROM pg_namespace n CROSS JOIN LATERAL aclexplode(n.nspacl) a
            )
            SELECT schema_id::regnamespace::text, relname, col, privilege_type, is_grantable
            FROM rights WHERE grantee = current_user::regrole
        """)
    )
    expected = (
        {(table, None, "SELECT") for table in READS}
        | {("telegram_updates", col, "UPDATE") for col in PROTECTED}
        | {("purge_events", None, "INSERT"), (None, None, "USAGE"), (None, None, "CREATE")}
    )
    assert set(grants) == {("public", *grant, False) for grant in expected}
    assert retention.scalar(
        text("""
            SELECT 'security_invoker=true' = ANY(reloptions)
            FROM pg_class WHERE oid = 'retention_telegram_update_verdicts'::regclass
        """)
    )
    for table in READS:
        retention.execute(text(f"SELECT * FROM {table} LIMIT 1")).one_or_none()
    retention.execute(text("CREATE TABLE public.retention_acl_probe (id integer)"))


async def test_retention_only_updates_payload_pair(
    seed_update: SeedUpdate, retention: Connection
) -> None:
    update_id = await seed_update("message_reaction", cited_by="moderation_actions")
    assert retention.execute(
        text("""
            UPDATE telegram_updates SET payload = NULL, payload_purged_at = now()
            WHERE id = :id RETURNING payload IS NULL AND payload_purged_at IS NOT NULL
        """),
        {"id": update_id},
    ).scalar_one()
    _denied(retention, "UPDATE telegram_updates SET processed_at = now() WHERE false")
    _denied(retention, "UPDATE telegram_messages SET original_text = NULL WHERE false")
    _denied(retention, "UPDATE telegram_users SET username = NULL WHERE false")
    _denied(retention, "DELETE FROM telegram_updates WHERE false")


def test_retention_registry_read_only_and_audit_insert_only(retention: Connection) -> None:
    _read_only(retention, "retention_classes", "key")
    assert (
        retention.execute(
            text("""
                INSERT INTO purge_events
                    (class_key, table_name, columns, scope_sha256, outcome, batch_limit, row_count)
                SELECT key, table_name, columns, scope_sha256, 'purged', 1, 0
                FROM retention_classes WHERE key = 'telegram_update_payloads'
            """)
        ).rowcount
        == 1
    )
    _denied(retention, "SELECT * FROM purge_events")
    _denied(retention, "UPDATE purge_events SET row_count = 0 WHERE false")
    _denied(retention, "DELETE FROM purge_events WHERE false")
    _denied(retention, "TRUNCATE purge_events")
