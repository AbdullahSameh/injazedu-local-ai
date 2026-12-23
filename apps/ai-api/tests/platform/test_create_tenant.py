"""MTD-18. Real tenants require RLS. Synthetic tenants receive defaults and an audit event.

Amended by PF-M3.1 (2026-12-20), FR-953 and D-PF-67: the RLS check and the defaults moved into
triggers on `tenants`, so the defaults are the four starting roles and their permissions.
"""

import pytest
from psycopg.errors import CheckViolation, InvalidParameterValue
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError


def test_real_tenant_needs_rls(migrator: Connection) -> None:
    with pytest.raises(DBAPIError, match="tenant_rls_missing:") as error:
        migrator.execute(text("SELECT create_tenant('real', 'Real')"))
    for name in ("tenant_memberships", "tenant_role_permissions", "audit_events"):
        assert name in str(error.value.orig)


def test_synthetic_tenant(without_php_tenant: None, migrator: Connection) -> None:
    tenant = migrator.scalar(
        text("""
        SELECT create_tenant('synthetic', 'Fixture', 'en', 'UTC', true)
    """)
    )
    params = {"id": tenant}
    assert migrator.execute(
        text("""
        SELECT is_synthetic, default_locale, timezone FROM tenants WHERE id = :id
    """),
        params,
    ).one() == (True, "en", "UTC")
    assert (
        migrator.execute(
            text("""
        SELECT g.capability_key, r.template FROM tenant_role_capabilities g
        JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
        WHERE g.tenant_id = :id ORDER BY 1, 2
    """),
            params,
        ).all()
        == migrator.execute(
            text("""
        SELECT capability_key, role FROM capability_roles WHERE default_granted ORDER BY 1, 2
    """)
        ).all()
    )
    assert not migrator.scalar(
        text("SELECT count(*) FROM tenant_role_permissions WHERE tenant_id = :id"), params
    )
    assert migrator.execute(
        text("""
        SELECT actor_kind, actor_user_id, action, subject_type, subject_id, metadata
        FROM audit_events WHERE tenant_id = :id
    """),
        params,
    ).one() == ("system", None, "tenant.created", "tenant", tenant, {"synthetic": True})


@pytest.mark.parametrize(
    ("slug", "name", "zone", "reason"),
    [
        ("bad--slug", "Fixture", "UTC", CheckViolation),
        ("valid", "   ", "UTC", CheckViolation),
        ("valid", "Fixture", "Unknown/Timezone", InvalidParameterValue),
    ],
)
def test_invalid_inputs(
    migrator: Connection, slug: str, name: str, zone: str, reason: type[Exception]
) -> None:
    with pytest.raises(DBAPIError) as error:
        migrator.execute(
            text("SELECT create_tenant(:slug, :name, 'ar', :zone, true)"),
            {"slug": slug, "name": name, "zone": zone},
        )
    assert isinstance(error.value.orig, reason)
