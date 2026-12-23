"""D-PF-68, FR-915, N2: every row of the privilege table, through each runtime login."""

import pytest
from psycopg.errors import InsufficientPrivilege
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

# table -> (privileges `ai_app` holds, privileges `ai_control` holds). TRUNCATE is held by nobody.
TABLES = {
    "tenant_roles": ("S", "SIU"),
    "tenant_role_capabilities": ("S", "SID"),
    "features": ("S", "SU"),
    "platform_security_settings": ("S", "SU"),
    "tenant_features": ("S", "SIU"),
    "tenant_security_settings": ("S", "SIU"),
    "tenant_member_capabilities": ("S", "S"),
}
PRIVILEGES = {"S": "SELECT", "I": "INSERT", "U": "UPDATE", "D": "DELETE"}
INSERTABLE = {"slug", "name", "default_locale", "timezone", "is_synthetic"}
UPDATABLE = {"name", "status", "default_locale", "timezone"}


@pytest.fixture(params=["app_conn", "control_conn"])
def runtime(request: pytest.FixtureRequest) -> Connection:
    return request.getfixturevalue(request.param)


def _has(conn: Connection, table: str, privilege: str) -> bool:
    return bool(
        conn.scalar(
            text("SELECT has_table_privilege(current_user, :t, :p)"), {"t": table, "p": privilege}
        )
    )


def _column(conn: Connection, column: str, privilege: str) -> bool:
    return bool(
        conn.scalar(
            text("SELECT has_column_privilege(current_user, 'tenants', :c, :p)"),
            {"c": column, "p": privilege},
        )
    )


def test_the_privilege_table(runtime: Connection) -> None:
    index = 1 if runtime.scalar(text("SELECT current_user = 'ai_control'")) else 0
    for table, held in TABLES.items():
        for letter, privilege in PRIVILEGES.items():
            assert _has(runtime, table, privilege) == (letter in held[index]), (table, privilege)
        assert not _has(runtime, table, "TRUNCATE"), table


def test_tenants_rights_follow_the_columns(runtime: Connection) -> None:
    control = runtime.scalar(text("SELECT current_user = 'ai_control'"))
    columns = runtime.scalars(
        text("""
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'tenants'
    """)
    ).all()
    assert _has(runtime, "tenants", "SELECT")
    for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        assert not _has(runtime, "tenants", privilege)
    for column in columns:
        assert _column(runtime, column, "INSERT") == (control and column in INSERTABLE), column
        assert _column(runtime, column, "UPDATE") == (control and column in UPDATABLE), column


def test_tenants_statements_as_ai_control(control_conn: Connection) -> None:
    def refused(sql: str) -> None:
        with pytest.raises(DBAPIError) as error, control_conn.begin_nested():
            control_conn.execute(text(sql))
        assert isinstance(error.value.orig, InsufficientPrivilege)

    tenant = control_conn.scalar(
        text("""
        INSERT INTO tenants (slug, name, default_locale, timezone, is_synthetic)
        VALUES ('privilege-probe', 'Privilege probe', 'en', 'UTC', true) RETURNING id
    """)
    )
    assert (
        control_conn.execute(
            text("UPDATE tenants SET status = 'suspended', name = 'Renamed' WHERE id = :id"),
            {"id": tenant},
        ).rowcount
        == 1
    )
    refused("UPDATE tenants SET slug = 'other-name' WHERE false")
    refused("UPDATE tenants SET is_synthetic = false WHERE false")
    refused("DELETE FROM tenants WHERE false")
    refused("INSERT INTO tenants (slug, name, status) VALUES ('status-probe', 'x', 'suspended')")


def test_the_view_cannot_be_written(runtime: Connection) -> None:
    runtime.execute(text("SELECT * FROM tenant_member_capabilities LIMIT 1"))
    for privilege in ("INSERT", "UPDATE", "DELETE"):
        assert not _has(runtime, "tenant_member_capabilities", privilege)


def test_purge_content_stays_the_only_definer_function(migrator: Connection) -> None:
    assert migrator.scalars(
        text("""
        SELECT proname FROM pg_proc WHERE pronamespace = 'public'::regnamespace AND prosecdef
    """)
    ).all() == ["purge_content"]
