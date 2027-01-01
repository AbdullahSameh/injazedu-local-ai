"""The one definition of a member's capabilities (D-PF-44)."""

from hashlib import sha256

from sqlalchemy import Connection, text

from tests.platform.conftest import add_user

# Amended by PF-M3.1 (2026-12-20), FR-953: the pin is revision 0016's definition (data-model §11).
VIEW_SHA256 = "9cb404b8e3d05bb9d497c114d4810ec93de3bf7445c1c08a416c2063b7fb2222"


def test_view_definition(migrator: Connection) -> None:
    definition, options = migrator.execute(
        text("""
        SELECT pg_get_viewdef(oid, true), reloptions FROM pg_class
        WHERE oid = 'tenant_member_capabilities'::regclass
    """)
    ).one()
    assert "security_invoker=true" in options
    assert sha256(definition.encode()).hexdigest() == VIEW_SHA256


def _role(conn: Connection, template: str, tenant: int = 1) -> int:
    return conn.scalar(
        text("SELECT id FROM tenant_roles WHERE tenant_id = :t AND template = :template"),
        {"t": tenant, "template": template},
    )


def _member(conn: Connection, user: int, role_id: int, tenant: int = 1) -> None:
    conn.execute(
        text("""
        INSERT INTO tenant_memberships (tenant_id, user_id, role_id) VALUES (:t, :u, :role)
    """),
        {"t": tenant, "u": user, "role": role_id},
    )


def _keys(conn: Connection, user: int, tenant: int = 1) -> set[str]:
    return set(
        conn.scalars(
            text("""
        SELECT capability_key FROM tenant_member_capabilities
        WHERE tenant_id = :t AND user_id = :user
    """),
            {"t": tenant, "user": user},
        )
    )


def test_active_members_and_grants(without_php_tenant: None, migrator: Connection) -> None:
    """Amended by PF-M3.1 (2026-12-20), FR-953, data-model §11: roles are rows, no row means no.
    Amended by CM-M3 (2027-01-01), FR-1650: the Agent role starts with two permissions."""
    users = {role: add_user(migrator, role) for role in ("owner", "admin", "agent")}
    for role, user in users.items():
        _member(migrator, user, _role(migrator, role))

    catalogue = set(migrator.scalars(text("SELECT key FROM capabilities")))
    assert _keys(migrator, users["owner"]) == _keys(migrator, users["admin"]) == catalogue
    assert _keys(migrator, users["agent"]) == {"inbox.view", "inbox.reply"}
    migrator.execute(
        text("""
        DELETE FROM tenant_role_capabilities
        WHERE tenant_id = 1 AND capability_key = 'members.manage' AND role_id = :role
    """),
        {"role": _role(migrator, "admin")},
    )
    assert _keys(migrator, users["admin"]) == catalogue - {"members.manage"}
    assert _keys(migrator, users["owner"]) == catalogue
    migrator.execute(
        text("""
        UPDATE tenant_memberships SET status = 'ended', ended_at = now()
        WHERE tenant_id = 1 AND user_id = :user
    """),
        {"user": users["admin"]},
    )
    assert not _keys(migrator, users["admin"])
    migrator.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = 1"))
    assert not _keys(migrator, users["owner"])


def test_a_custom_role_holds_exactly_its_rows(
    without_php_tenant: None, migrator: Connection
) -> None:
    custom = migrator.scalar(
        text("INSERT INTO tenant_roles (tenant_id, name) VALUES (1, 'Reviewer') RETURNING id")
    )
    user = add_user(migrator, "custom")
    _member(migrator, user, custom)
    assert _keys(migrator, user) == set()
    for key in ("incidents.view", "alerts.view"):
        migrator.execute(
            text("""
            INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
            VALUES (1, :role, :key)
        """),
            {"role": custom, "key": key},
        )
    assert _keys(migrator, user) == {"incidents.view", "alerts.view"}


def test_a_super_admin_holds_everything_everywhere(
    without_php_tenant: None, migrator: Connection
) -> None:
    tenant = migrator.scalar(
        text("""
        INSERT INTO tenants (slug, name, is_synthetic) VALUES ('view-two', 'Two', true) RETURNING id
    """)
    )
    migrator.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = :t"), {"t": tenant})
    user = add_user(migrator, "super")
    catalogue = set(migrator.scalars(text("SELECT key FROM capabilities")))
    assert _keys(migrator, user, 1) == set() == _keys(migrator, user, tenant)
    migrator.execute(text("UPDATE users SET is_super_admin = true WHERE id = :u"), {"u": user})
    assert _keys(migrator, user, 1) == catalogue == _keys(migrator, user, tenant)
