"""PF-M3.2 revision 0017: up over real-shaped data, down to 0016, and up again (FR-1023, FR-1026,
SC-1012; data-model §2, §6). The signature is 0016's own, so a forgotten object, privilege or
catalogue row shows up as a difference."""

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform.conftest import add_user
from tests.platform.test_migration_0016 import _signature


def _roles_with_audit_view(conn: Connection) -> list[tuple[str, str]]:
    return [
        (row.slug, row.name)
        for row in conn.execute(
            text("""
            SELECT t.slug, r.name FROM tenant_role_capabilities g
            JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
            JOIN tenants t ON t.id = g.tenant_id
            WHERE g.capability_key = 'audit.view' ORDER BY t.id, r.name
            """)
        )
    ]


def _holds(conn: Connection, tenant: int, user: int) -> bool:
    return bool(
        conn.scalar(
            text("""
            SELECT EXISTS (SELECT FROM tenant_member_capabilities
                WHERE tenant_id = :tenant AND user_id = :user AND capability_key = 'audit.view')
            """),
            {"tenant": tenant, "user": user},
        )
    )


def test_up_down_and_up_again(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0016")
        with engine.connect() as conn:
            fresh_0016 = _signature(conn)

        with engine.begin() as conn:
            user = {name: add_user(conn, name) for name in ("owner", "admin", "agent", "super")}
            conn.execute(
                text("UPDATE users SET is_super_admin = true WHERE id = :id"), {"id": user["super"]}
            )
            conn.scalar(text("SELECT create_tenant('second', 'Second', p_synthetic => true)"))
            for template in ("owner", "admin", "agent"):
                conn.execute(
                    text("""
                    INSERT INTO tenant_memberships (tenant_id, user_id, role_id, status)
                    SELECT 1, :user, id, 'active' FROM tenant_roles
                    WHERE tenant_id = 1 AND template = :template
                    """),
                    {"user": user[template], "template": template},
                )
            custom = conn.scalar(
                text(
                    "INSERT INTO tenant_roles (tenant_id, name) VALUES (1, 'Reviewer') RETURNING id"
                )
            )
            # The organisation took a permission from its Admin role. 0017 must not give it back.
            conn.execute(
                text("""
                DELETE FROM tenant_role_capabilities g USING tenant_roles r
                WHERE r.tenant_id = g.tenant_id AND r.id = g.role_id AND r.template = 'admin'
                  AND g.tenant_id = 1 AND g.capability_key = 'alerts.view'
                """)
            )

        command.upgrade(migration_config, "0017")
        with engine.connect() as conn:
            assert _roles_with_audit_view(conn) == [("injazedu", "Admin"), ("second", "Admin")]
            assert not conn.scalar(
                text("""
                SELECT EXISTS (SELECT FROM tenant_role_capabilities g
                    JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
                    WHERE r.template = 'admin' AND g.tenant_id = 1
                      AND g.capability_key = 'alerts.view')
                """)
            )
            held = {name: _holds(conn, 1, id_) for name, id_ in user.items()}
            assert held == {"owner": True, "admin": True, "agent": False, "super": True}

        with engine.begin() as conn:
            conn.scalar(text("SELECT create_tenant('third', 'Third', p_synthetic => true)"))
            assert _roles_with_audit_view(conn)[-1] == ("third", "Admin")
            conn.execute(
                text("""
                INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
                VALUES (1, :role, 'audit.view')
                """),
                {"role": custom},
            )
            conn.execute(
                text("""
                INSERT INTO system_health (part, state, since, checked_at, fresh_until)
                VALUES ('redis', 'working', now(), now(), now() + interval '90 seconds')
                """)
            )
            event = conn.scalar(
                text("""
                INSERT INTO audit_events (actor_kind, action, subject_type, subject_id)
                VALUES ('system', 'user.created', 'user', :user) RETURNING id
                """),
                {"user": user["agent"]},
            )

        command.downgrade(migration_config, "0016")
        with engine.connect() as conn:
            assert _signature(conn) == fresh_0016
            assert _roles_with_audit_view(conn) == []
            assert (
                conn.scalar(text("SELECT action FROM audit_events WHERE id = :id"), {"id": event})
                == "user.created"
            )

        command.upgrade(migration_config, "0017")
        with engine.connect() as conn:
            assert _roles_with_audit_view(conn) == [
                ("injazedu", "Admin"),
                ("second", "Admin"),
                ("third", "Admin"),
            ]
            assert conn.scalar(text("SELECT count(*) FROM system_health")) == 0
    finally:
        engine.dispose()
