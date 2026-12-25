"""PF-M3.2 the permission `audit.view` and the table `system_health` (PF-M3.2-E1).

D-PF-83, D-PF-87 and D-PF-88; `specs/018-pf-m3-2-audit-and-health/data-model.md` §1–§3 and §6.
It only adds: one table, one permission, no function, no trigger and no GRANT.

The migrator's default ACL gives both runtime roles every right on a new table, so the two REVOKEs
take back what the design does not give (research F46): the API records, the panel reads, and
neither deletes.
"""

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE system_health (
            part text PRIMARY KEY CHECK (part ~ '^[a-z_]+$'),
            state text NOT NULL CHECK (state IN ('working', 'unknown', 'attention', 'stopped')),
            notes jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(notes) = 'array'),
            since timestamptz NOT NULL,
            checked_at timestamptz NOT NULL,
            fresh_until timestamptz NOT NULL,
            CONSTRAINT ck_health_times CHECK (since <= checked_at AND checked_at < fresh_until)
        )
    """)
    op.execute("REVOKE DELETE, TRUNCATE ON system_health FROM ai_app")
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON system_health FROM ai_control")

    # 017 data-model §4's rule for a later permission: its row, its starting role, and one row for
    # each organisation's own copy of that role. New organisations get it from `tenant_started()`.
    op.execute("""
        INSERT INTO capabilities
            (key, label, is_governance, registered_by, sort_order, group_label, feature_key)
        VALUES ('audit.view', 'See the audit history', true, 'PF-M3.2', 220, 'Management', NULL)
    """)
    op.execute("""
        INSERT INTO capability_roles (capability_key, role, default_granted)
        VALUES ('audit.view', 'admin', true)
    """)
    op.execute("""
        INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
        SELECT tenant_id, id, 'audit.view' FROM tenant_roles WHERE template = 'admin'
    """)


def downgrade() -> None:
    # Custom roles lose it too. Audit events written meanwhile stay.
    op.execute("DELETE FROM tenant_role_capabilities WHERE capability_key = 'audit.view'")
    op.execute("DELETE FROM capability_roles WHERE capability_key = 'audit.view'")
    op.execute("DELETE FROM capabilities WHERE key = 'audit.view'")
    op.execute("DROP TABLE system_health")
