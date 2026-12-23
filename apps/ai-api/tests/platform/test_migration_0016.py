"""PF-M3.1 revision 0016: the data step, then down to 0015 and up again (FR-952, FR-955, SC-915).

The downgrade must leave the schema equal to a fresh `0015`. The signature below reads the
catalogue, so a forgotten object, privilege or label shows up as a difference.
"""

from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform.conftest import add_user

# FR-920, in its order.
CATALOGUE = [
    "attention.view",
    "attention.manage",
    "incidents.view",
    "incidents.open",
    "incidents.acknowledge",
    "incidents.resolve",
    "incidents.close_false_positive",
    "possible_violations.view",
    "classification_accuracy.view",
    "alerts.view",
    "alert_rules.view",
    "alert_rules.manage",
    "alert_destination.manage",
    "telegram_groups.view",
    "telegram_groups.manage",
    "group_teams.manage",
    "moderators.view",
    "moderators.manage",
    "members.manage",
    "role_permissions.manage",
    "security.manage",
]
TELEGRAM_MODERATOR = {
    "attention.view",
    "attention.manage",
    "incidents.view",
    "incidents.open",
    "incidents.acknowledge",
    "incidents.resolve",
    "incidents.close_false_positive",
    "possible_violations.view",
    "alerts.view",
}

_SIGNATURE = {
    "columns": """
        SELECT table_name, column_name, data_type, is_nullable, column_default, is_identity
        FROM information_schema.columns WHERE table_schema = 'public' ORDER BY 1, 2
    """,
    "constraints": """
        SELECT c.conrelid::regclass::text, c.conname, pg_get_constraintdef(c.oid)
        FROM pg_constraint c WHERE c.connamespace = 'public'::regnamespace ORDER BY 1, 2
    """,
    "indexes": """
        SELECT tablename, indexname, indexdef FROM pg_indexes
        WHERE schemaname = 'public' ORDER BY 1, 2
    """,
    "relations": """
        SELECT c.relname, c.relkind, c.reloptions::text, c.relacl::text,
               CASE WHEN c.relkind = 'v' THEN pg_get_viewdef(c.oid, true) END
        FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace
          AND c.relkind IN ('r', 'v', 'p') ORDER BY 1
    """,
    "column_privileges": """
        SELECT c.relname, a.attname, a.attacl::text FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        WHERE c.relnamespace = 'public'::regnamespace AND a.attacl IS NOT NULL ORDER BY 1, 2
    """,
    "functions": """
        SELECT p.oid::regprocedure::text, pg_get_functiondef(p.oid), p.proacl::text
        FROM pg_proc p WHERE p.pronamespace = 'public'::regnamespace AND p.prokind = 'f'
          AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e')
        ORDER BY 1
    """,
    "triggers": """
        SELECT tgrelid::regclass::text, tgname, pg_get_triggerdef(oid)
        FROM pg_trigger WHERE NOT tgisinternal ORDER BY 1, 2
    """,
    "capabilities": "SELECT * FROM capabilities ORDER BY key",
    "capability_roles": "SELECT * FROM capability_roles ORDER BY 1, 2",
}


def _signature(conn: Connection) -> dict[str, list[Any]]:
    return {
        name: [tuple(row) for row in conn.execute(text(sql))] for name, sql in _SIGNATURE.items()
    }


def _held(conn: Connection, tenant: int, template: str) -> set[str]:
    return set(
        conn.scalars(
            text("""
        SELECT g.capability_key FROM tenant_role_capabilities g
        JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
        WHERE r.tenant_id = :tenant AND r.template = :template
    """),
            {"tenant": tenant, "template": template},
        )
    )


def test_data_step_round_trip_and_downgrade_equal_to_0015(
    test_url: str, migration_config: Config
) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0015")
        with engine.connect() as conn:
            fresh_0015 = _signature(conn)

        with engine.begin() as conn:
            names = ("owner", "admin", "agent", "ended", "op_none", "op_ended", "plain")
            user = {name: add_user(conn, name) for name in names}
            conn.execute(text("UPDATE users SET is_panel_operator = true WHERE name LIKE 'op\\_%'"))
            second = conn.scalar(
                text("SELECT create_tenant('second', 'Second', p_synthetic => true)")
            )
            assert second == 2
            insert = text("""
                INSERT INTO tenant_memberships (tenant_id, user_id, role, status, ended_at)
                VALUES (:tenant, :user, :role, :status, CASE WHEN :status = 'ended' THEN now() END)
            """)
            for tenant, name, role, status in (
                (1, "owner", "owner", "active"),
                (1, "admin", "admin", "active"),
                (1, "agent", "agent", "active"),
                (1, "ended", "agent", "ended"),
                (1, "op_ended", "admin", "ended"),
                (2, "admin", "admin", "active"),
            ):
                conn.execute(
                    insert, {"tenant": tenant, "user": user[name], "role": role, "status": status}
                )
            conn.execute(
                text("""
                UPDATE tenant_role_permissions SET granted = false
                WHERE tenant_id = 1 AND role = 'admin' AND capability_key = 'members.manage'
            """)
            )

        command.upgrade(migration_config, "0016")
        with engine.connect() as conn:
            assert (
                conn.scalars(text("SELECT key FROM capabilities ORDER BY sort_order")).all()
                == CATALOGUE
            )
            catalogue = set(CATALOGUE)
            assert conn.execute(
                text("""
                SELECT tenant_id, template, name, created_by_user_id, archived_at
                FROM tenant_roles ORDER BY tenant_id, template
            """)
            ).all() == [
                (tenant, template, name, None, None)
                for tenant in (1, 2)
                for template, name in (
                    ("admin", "Admin"),
                    ("agent", "Agent"),
                    ("owner", "Owner"),
                    ("telegram_moderator", "Telegram moderator"),
                )
            ]
            # The permission that was off stays off, and the 19 new ones have their defaults.
            assert _held(conn, 1, "admin") == catalogue - {"members.manage"}
            assert _held(conn, 2, "admin") == catalogue
            for tenant in (1, 2):
                assert _held(conn, tenant, "telegram_moderator") == TELEGRAM_MODERATOR
                assert _held(conn, tenant, "agent") == set()
                assert _held(conn, tenant, "owner") == set()
            assert (
                conn.scalar(
                    text(
                        "SELECT count(*) FROM tenant_role_capabilities "
                        "WHERE granted_by_user_id IS NOT NULL"
                    )
                )
                == 0
            )

            # Every membership points to the role of its old name.
            assert conn.execute(
                text("""
                SELECT m.tenant_id, u.name, m.status, r.template, m.role
                FROM tenant_memberships m JOIN users u ON u.id = m.user_id
                JOIN tenant_roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id
                ORDER BY m.tenant_id, u.name
            """)
            ).all() == [
                (1, "admin", "active", "admin", "admin"),
                (1, "agent", "active", "agent", "agent"),
                (1, "ended", "ended", "agent", "agent"),
                (1, "op_ended", "ended", "admin", "admin"),
                (1, "op_none", "active", "admin", "admin"),
                (1, "owner", "active", "owner", "owner"),
                (2, "admin", "active", "admin", "admin"),
            ]
            assert not conn.scalar(text("SELECT count(*) FROM users WHERE is_super_admin"))
            assert conn.execute(
                text(
                    "SELECT tenant_id, platform_min_level, own_min_level "
                    "FROM tenant_security_settings ORDER BY 1"
                )
            ).all() == [(1, 1, None), (2, 2, None)]
            assert conn.execute(
                text("""
                SELECT app_enabled, email_code_enabled, super_admin_min_level, mail_confirmed_at,
                       mail_settings_hmac FROM platform_security_settings
            """)
            ).one() == (True, False, 1, None, None)
            assert conn.execute(text("SELECT key, enabled FROM features")).all() == [
                ("telegram_moderation", True)
            ]
            assert conn.execute(
                text("SELECT tenant_id, feature_key, enabled FROM tenant_features")
            ).all() == [(1, "telegram_moderation", True)]

        # A custom role, a third organisation and a permission taken away, then down.
        with engine.begin() as conn:
            custom = conn.scalar(
                text(
                    "INSERT INTO tenant_roles (tenant_id, name) VALUES (1, 'Reviewer') RETURNING id"
                )
            )
            conn.execute(
                text("""
                UPDATE tenant_memberships SET role_id = :role
                WHERE tenant_id = 1 AND user_id = :user AND status = 'active'
            """),
                {"role": custom, "user": user["admin"]},
            )
            assert (
                conn.scalar(
                    text(
                        "SELECT role FROM tenant_memberships "
                        "WHERE tenant_id = 1 AND user_id = :user"
                    ),
                    {"user": user["admin"]},
                )
                == "agent"
            )
            third = conn.scalar(text("SELECT create_tenant('third', 'Third', p_synthetic => true)"))
            conn.execute(
                text("""
                DELETE FROM tenant_role_capabilities g USING tenant_roles r
                WHERE r.tenant_id = g.tenant_id AND r.id = g.role_id AND r.template = 'admin'
                  AND g.tenant_id = :tenant AND g.capability_key = 'role_permissions.manage'
            """),
                {"tenant": third},
            )

        command.downgrade(migration_config, "0015")
        with engine.connect() as conn:
            assert _signature(conn) == fresh_0015
            assert (
                conn.scalar(
                    text(
                        "SELECT role FROM tenant_memberships "
                        "WHERE tenant_id = 1 AND user_id = :user"
                    ),
                    {"user": user["admin"]},
                )
                == "agent"
            )
            assert conn.execute(
                text("""
                SELECT tenant_id, capability_key, role, granted FROM tenant_role_permissions
                WHERE tenant_id IN (1, :third) ORDER BY tenant_id, capability_key
            """),
                {"third": third},
            ).all() == [
                (1, "members.manage", "admin", False),
                (1, "role_permissions.manage", "admin", True),
                (third, "members.manage", "admin", True),
                (third, "role_permissions.manage", "admin", False),
            ]

        command.upgrade(migration_config, "0016")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT count(*) FROM tenant_roles")) == 12
            assert "role_permissions.manage" not in _held(conn, third, "admin")
            assert "members.manage" in _held(conn, third, "admin")
            assert (
                conn.scalar(
                    text("""
                SELECT r.template FROM tenant_memberships m
                JOIN tenant_roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id
                WHERE m.tenant_id = 1 AND m.user_id = :user AND m.status = 'active'
            """),
                    {"user": user["admin"]},
                )
                == "agent"
            )
    finally:
        engine.dispose()
