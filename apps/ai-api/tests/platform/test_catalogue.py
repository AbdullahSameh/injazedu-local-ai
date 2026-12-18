"""The catalogue, grantable pairs and default permissions (D-PF-43)."""

import pytest
from psycopg.errors import ForeignKeyViolation
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError


def test_governance_catalogue(without_php_tenant: None, migrator: Connection) -> None:
    assert migrator.execute(
        text("""
        SELECT key, label, is_governance, registered_by FROM capabilities ORDER BY sort_order
    """)
    ).all() == [
        ("members.manage", "Manage members and roles", True, "PF-M3"),
        ("role_permissions.manage", "Manage role permissions", True, "PF-M3"),
    ]
    assert migrator.execute(
        text("""
        SELECT capability_key, role, default_granted FROM capability_roles ORDER BY capability_key
    """)
    ).all() == [("members.manage", "admin", True), ("role_permissions.manage", "admin", True)]
    assert not migrator.scalar(
        text("""
        SELECT count(*) FROM capability_roles r JOIN capabilities c ON c.key = r.capability_key
        WHERE c.is_governance AND r.role = 'agent'
    """)
    )
    assert not migrator.scalar(
        text("""
        SELECT count(*) FROM capability_roles r
        LEFT JOIN tenant_role_permissions p
          ON (p.capability_key, p.role) = (r.capability_key, r.role) AND p.tenant_id = 1
        WHERE p.granted IS DISTINCT FROM r.default_granted OR p.updated_by_user_id IS NOT NULL
    """)
    )


@pytest.mark.parametrize("role", ["agent", "owner"])
def test_no_governance_pair(migrator: Connection, role: str) -> None:
    with pytest.raises(IntegrityError) as error:
        migrator.execute(
            text("""
            INSERT INTO tenant_role_permissions (tenant_id, capability_key, role, granted)
            VALUES (1, 'members.manage', :role, true)
        """),
            {"role": role},
        )
    assert isinstance(error.value.orig, ForeignKeyViolation)
