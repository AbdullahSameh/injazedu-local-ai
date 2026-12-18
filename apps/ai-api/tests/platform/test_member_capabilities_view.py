"""The one definition of a member's capabilities (D-PF-44)."""

from hashlib import sha256

from sqlalchemy import Connection, text

from tests.platform.conftest import add_user

VIEW_SHA256 = "50fc5f4807210c17f67676df27c8be64e4699e53a3abcfe1242cd6a363a10b24"


def test_view_definition(migrator: Connection) -> None:
    definition, options = migrator.execute(
        text("""
        SELECT pg_get_viewdef(oid, true), reloptions FROM pg_class
        WHERE oid = 'tenant_member_capabilities'::regclass
    """)
    ).one()
    assert "security_invoker=true" in options
    assert sha256(definition.encode()).hexdigest() == VIEW_SHA256


def test_active_members_and_grants(without_php_tenant: None, migrator: Connection) -> None:
    users = {role: add_user(migrator, role) for role in ("owner", "admin", "agent")}
    for role, user in users.items():
        migrator.execute(
            text("""
            INSERT INTO tenant_memberships (tenant_id, user_id, role) VALUES (1, :user, :role)
        """),
            {"role": role, "user": user},
        )

    def keys(role: str) -> set[str]:
        return set(
            migrator.scalars(
                text("""
            SELECT capability_key FROM tenant_member_capabilities
            WHERE tenant_id = 1 AND user_id = :user
        """),
                {"user": users[role]},
            )
        )

    catalogue = set(migrator.scalars(text("SELECT key FROM capabilities")))
    assert keys("owner") == keys("admin") == catalogue
    assert keys("agent") == set()
    migrator.execute(
        text("""
        UPDATE tenant_role_permissions SET granted = false
        WHERE tenant_id = 1 AND role = 'admin' AND capability_key = 'members.manage'
    """)
    )
    assert keys("admin") == catalogue - {"members.manage"}
    assert keys("owner") == catalogue
    migrator.execute(
        text("""
        UPDATE tenant_memberships SET status = 'ended', ended_at = now()
        WHERE tenant_id = 1 AND user_id = :user
    """),
        {"user": users["admin"]},
    )
    assert not keys("admin")
    migrator.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = 1"))
    assert not keys("owner")
