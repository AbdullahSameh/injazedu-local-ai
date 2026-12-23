"""Membership history and audit invariants of 0015.

Amended by PF-M3.1 (2026-12-20), FR-953 and B1: a membership carries role_id, and the stored role
column follows it. The assertions are unchanged.
"""

import pytest
from sqlalchemy import Connection, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.platform.conftest import add_user


@pytest.mark.parametrize(
    ("role", "constraint"),
    [("agent", "uq_membership_one_active"), ("owner", "uq_membership_one_owner")],
)
def test_unique_active_membership(migrator: Connection, role: str, constraint: str) -> None:
    first = add_user(migrator, "first")
    second = add_user(migrator, "second") if role == "owner" else first
    insert = text("""
        INSERT INTO tenant_memberships (tenant_id, user_id, role_id)
        SELECT 1, :user, id FROM tenant_roles WHERE tenant_id = 1 AND template = :role
    """)
    migrator.execute(insert, {"user": first, "role": "owner"})
    with pytest.raises(IntegrityError, match=constraint):
        migrator.execute(insert, {"user": second, "role": role})


@pytest.mark.parametrize(("status", "ended_at"), [("active", "now()"), ("ended", "NULL")])
def test_end_time_required_iff_ended(migrator: Connection, status: str, ended_at: str) -> None:
    user = add_user(migrator, "agent")
    with pytest.raises(IntegrityError, match="ck_membership_end"):
        migrator.execute(
            text(f"""
            INSERT INTO tenant_memberships (tenant_id, user_id, role_id, status, ended_at)
            SELECT 1, :user, id, :status, {ended_at}
            FROM tenant_roles WHERE tenant_id = 1 AND template = 'agent'
        """),
            {"user": user, "status": status},
        )


@pytest.mark.parametrize(
    ("action", "metadata"), [("Bad Action", "{}"), ("x", "{}"), ("tenant.created", "[]")]
)
def test_audit_shape(migrator: Connection, action: str, metadata: str) -> None:
    with pytest.raises(IntegrityError):
        migrator.execute(
            text("""
            INSERT INTO audit_events (actor_kind, action, metadata)
            VALUES ('system', :action, CAST(:metadata AS jsonb))
        """),
            {"action": action, "metadata": metadata},
        )


def test_tenant_keys(migrator: Connection) -> None:
    for table in ("tenant_memberships", "tenant_role_permissions", "audit_events"):
        assert ["tenant_id", "id"] in [
            c["column_names"] for c in inspect(migrator).get_unique_constraints(table)
        ]
