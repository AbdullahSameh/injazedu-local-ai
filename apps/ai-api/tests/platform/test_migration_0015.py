"""PF-M3 operator mapping, guarded rollback and exact restoration of 0014.

Amended by PF-M3.1 (2026-12-20), FR-953: it upgrades to `0015`, not to head, because it asserts
0015's own objects. Revision 0016 has its own test.
"""

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url


def _user_columns(engine: Engine) -> dict[str, tuple[str, bool, str | None]]:
    return {
        c["name"]: (str(c["type"]), c["nullable"], c["default"])
        for c in inspect(engine).get_columns("users")
    }


def test_upgrade_refusal_and_round_trip(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0014")
        original = _user_columns(engine)
        assert original["is_panel_operator"][2] == "true"
        with engine.begin() as conn:
            conn.execute(
                text("""
                INSERT INTO users (name, email, password, is_panel_operator) VALUES
                    ('one', 'one@example.test', 'x', true),
                    ('two', 'two@example.test', 'x', true),
                    ('three', 'three@example.test', 'x', false)
            """)
            )

        command.upgrade(migration_config, "0015")
        columns = _user_columns(engine)
        assert columns["is_panel_operator"][2] == "false"
        for suffix in ("secret", "recovery_codes"):
            assert columns[f"app_authentication_{suffix}"] == ("TEXT", True, None)
        with engine.begin() as conn:
            assert conn.execute(
                text("""
                SELECT id, slug, name, status, default_locale, timezone, is_synthetic FROM tenants
            """)
            ).one() == (1, "injazedu", "InjazEdu", "active", "ar", "Asia/Riyadh", False)
            assert conn.execute(
                text("""
                SELECT u.name, m.tenant_id, m.role, m.status, m.created_by_user_id
                FROM tenant_memberships m JOIN users u ON u.id = m.user_id ORDER BY u.name
            """)
            ).all() == [("one", 1, "admin", "active", None), ("two", 1, "admin", "active", None)]
            assert (
                conn.scalar(
                    text("""
                SELECT create_tenant('second', 'Second', p_synthetic => true)
            """)
                )
                == 2
            )

        with pytest.raises(RuntimeError, match="tenancy_downgrade_refused: 1 tenants besides"):
            command.downgrade(migration_config, "0014")
        with engine.begin() as conn:
            assert conn.scalar(text("SELECT count(*) FROM tenants")) == 2
            conn.execute(text("DELETE FROM audit_events WHERE tenant_id = 2"))
            conn.execute(text("DELETE FROM tenant_role_permissions WHERE tenant_id = 2"))
            conn.execute(text("DELETE FROM tenants WHERE id = 2"))

        command.downgrade(migration_config, "0014")
        assert _user_columns(engine) == original
        with engine.connect() as conn:
            for name in (
                "tenants",
                "tenant_memberships",
                "capabilities",
                "capability_roles",
                "tenant_role_permissions",
                "audit_events",
                "tenant_member_capabilities",
            ):
                assert conn.scalar(text("SELECT to_regclass(:name)"), {"name": name}) is None
            assert conn.scalar(text("SELECT to_regproc('public.create_tenant')")) is None

        command.upgrade(migration_config, "0015")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM tenant_memberships")) == 2
    finally:
        engine.dispose()
