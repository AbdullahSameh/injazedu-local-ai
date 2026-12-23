"""D-PF-45. Exercise the effective rights of each runtime login, including denied writes.

Amended by PF-M3.1 (2026-12-20), FR-953: `ai_control` may now insert and update some `tenants`
columns (D-PF-68). Those rows are tested in `test_privileges_0016.py`; here `ai_control` is still
refused `slug`, `DELETE` and `TRUNCATE`.
"""

import pytest
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.platform.conftest import add_user


@pytest.fixture(params=["app_conn", "control_conn"])
def runtime(request: pytest.FixtureRequest) -> Connection:
    return request.getfixturevalue(request.param)


def _denied(conn: Connection, sql: str) -> None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql))
    assert isinstance(error.value.orig, InsufficientPrivilege)


def test_runtime_rights(runtime: Connection) -> None:
    control = runtime.scalar(text("SELECT current_user = 'ai_control'"))
    assert not runtime.scalar(text("SELECT has_schema_privilege('public', 'CREATE')"))
    _denied(runtime, "SELECT create_tenant('blocked', 'Blocked', p_synthetic => true)")
    for table, column in (
        ("tenants", "slug"),
        ("capabilities", "label"),
        ("capability_roles", "role"),
        ("tenant_memberships", "status"),
        ("tenant_role_permissions", "granted"),
        ("audit_events", "action"),
    ):
        runtime.execute(text(f"SELECT * FROM {table} LIMIT 1"))
        _denied(runtime, f"DELETE FROM {table} WHERE false")
        _denied(runtime, f"TRUNCATE {table}")
        if table != "audit_events" and not (control and table in {"tenant_memberships", "tenants"}):
            _denied(runtime, f"INSERT INTO {table} DEFAULT VALUES")
        if not (control and table in {"tenant_memberships", "tenant_role_permissions"}):
            _denied(runtime, f"UPDATE {table} SET {column} = {column} WHERE false")

    runtime.execute(text("SELECT * FROM tenant_member_capabilities"))
    assert not runtime.scalar(
        text("""
        SELECT has_table_privilege('tenant_member_capabilities', 'INSERT,UPDATE,DELETE')
    """)
    )
    runtime.execute(text("INSERT INTO audit_events (actor_kind, action) VALUES ('system','x.y')"))
    if control:
        user = add_user(runtime, "panel")
        membership = runtime.scalar(
            text("""
            INSERT INTO tenant_memberships (tenant_id, user_id, role_id)
            SELECT 1, :user, id FROM tenant_roles WHERE tenant_id = 1 AND template = 'admin'
            RETURNING id
        """),
            {"user": user},
        )
        assert (
            runtime.execute(
                text("""
            UPDATE tenant_memberships SET status = 'ended', ended_at = now() WHERE id = :id
        """),
                {"id": membership},
            ).rowcount
            == 1
        )
        assert (
            runtime.execute(
                text("""
            UPDATE tenant_role_permissions SET granted = false WHERE tenant_id = 1
        """)
            ).rowcount
            == 2
        )


def test_only_owner_executes_create_tenant(migrator: Connection) -> None:
    assert migrator.execute(
        text("""
        SELECT p.prosecdef, p.proowner = current_user::regrole, a.grantee = p.proowner
        FROM pg_proc p, aclexplode(p.proacl) a
        WHERE p.oid = 'public.create_tenant(text,text,text,text,boolean)'::regprocedure
          AND a.privilege_type = 'EXECUTE'
    """)
    ).one() == (False, True, True)
