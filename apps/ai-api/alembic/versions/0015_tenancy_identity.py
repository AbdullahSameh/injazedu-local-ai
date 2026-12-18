"""PF-M3 tenancy and identity foundation (PF-M3-E1, E6).

MTD-01/02/04/18, D-PF-41…D-PF-46. Tenant 1 is the only real tenant before RLS.
Existing operators become admins. Naming an owner is a separate operator action.
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("app_authentication_secret", sa.Text()))
    op.add_column("users", sa.Column("app_authentication_recovery_codes", sa.Text()))
    op.alter_column("users", "is_panel_operator", server_default=sa.false())
    _tenants_and_memberships()
    _catalogue_and_permissions()
    _audit_events()
    _member_capabilities()
    _create_tenant_function()
    _privileges()


def _tenants_and_memberships() -> None:
    op.execute("""
        CREATE TABLE tenants (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            slug text NOT NULL UNIQUE
                CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' AND length(slug) BETWEEN 3 AND 40),
            name text NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120),
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
            default_locale text NOT NULL DEFAULT 'ar' CHECK (default_locale IN ('ar', 'en')),
            timezone text NOT NULL DEFAULT 'Asia/Riyadh',
            is_synthetic boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        INSERT INTO tenants (id, slug, name) OVERRIDING SYSTEM VALUE
        VALUES (1, 'injazedu', 'InjazEdu')
    """)
    op.execute("SELECT now() AT TIME ZONE timezone FROM tenants WHERE id = 1")
    op.execute("SELECT setval(pg_get_serial_sequence('tenants', 'id'), 1)")
    op.execute("""
        CREATE TABLE tenant_memberships (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            user_id bigint NOT NULL REFERENCES users(id),
            role text NOT NULL CHECK (role IN ('owner', 'admin', 'agent')),
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended')),
            created_by_user_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            ended_by_user_id bigint REFERENCES users(id),
            ended_at timestamptz,
            UNIQUE (tenant_id, id),
            CONSTRAINT ck_membership_end CHECK ((status = 'ended') = (ended_at IS NOT NULL))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_membership_one_active
        ON tenant_memberships (tenant_id, user_id) WHERE status = 'active'
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_membership_one_owner
        ON tenant_memberships (tenant_id) WHERE status = 'active' AND role = 'owner'
    """)
    op.create_index(
        "ix_memberships_tenant_status", "tenant_memberships", ["tenant_id", "status", "role"]
    )
    op.execute("""
        INSERT INTO tenant_memberships (tenant_id, user_id, role)
        SELECT 1, id, 'admin' FROM users WHERE is_panel_operator
    """)


def _catalogue_and_permissions() -> None:
    op.execute(r"""
        CREATE TABLE capabilities (
            key text PRIMARY KEY CHECK (key ~ '^[a-z_]+\.[a-z_]+$'),
            label text NOT NULL,
            is_governance boolean NOT NULL,
            registered_by text NOT NULL,
            sort_order integer NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE capability_roles (
            capability_key text NOT NULL REFERENCES capabilities(key),
            role text NOT NULL CHECK (role IN ('admin', 'agent')),
            default_granted boolean NOT NULL,
            PRIMARY KEY (capability_key, role)
        )
    """)
    op.execute("""
        CREATE TABLE tenant_role_permissions (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            capability_key text NOT NULL,
            role text NOT NULL,
            granted boolean NOT NULL,
            updated_by_user_id bigint REFERENCES users(id),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_role_permission UNIQUE (tenant_id, capability_key, role),
            FOREIGN KEY (capability_key, role) REFERENCES capability_roles(capability_key, role)
        )
    """)
    op.execute("""
        INSERT INTO capabilities (key, label, is_governance, registered_by, sort_order) VALUES
            ('members.manage', 'Manage members and roles', true, 'PF-M3', 10),
            ('role_permissions.manage', 'Manage role permissions', true, 'PF-M3', 20)
    """)
    op.execute("""
        INSERT INTO capability_roles (capability_key, role, default_granted)
        SELECT key, 'admin', true FROM capabilities
    """)
    op.execute("""
        INSERT INTO tenant_role_permissions (tenant_id, capability_key, role, granted)
        SELECT 1, capability_key, role, default_granted FROM capability_roles
    """)


def _audit_events() -> None:
    op.execute(r"""
        CREATE TABLE audit_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint REFERENCES tenants(id),
            actor_user_id bigint REFERENCES users(id),
            actor_kind text NOT NULL CHECK (actor_kind IN ('user', 'system', 'ai')),
            action text NOT NULL CHECK (action ~ '^[a-z_]+\.[a-z_]+$'),
            subject_type text,
            subject_id bigint,
            metadata jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(metadata) = 'object'),
            occurred_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id)
        )
    """)
    op.execute("CREATE INDEX ix_audit_tenant_time ON audit_events (tenant_id, occurred_at DESC)")
    op.create_index("ix_audit_subject", "audit_events", ["tenant_id", "subject_type", "subject_id"])


def _member_capabilities() -> None:
    op.execute("""
        CREATE VIEW tenant_member_capabilities WITH (security_invoker = true) AS
        SELECT m.tenant_id, m.user_id, c.key AS capability_key
        FROM tenant_memberships m
        JOIN tenants t ON t.id = m.tenant_id AND t.status = 'active'
        JOIN capabilities c ON m.role = 'owner'
        WHERE m.status = 'active'
        UNION ALL
        SELECT m.tenant_id, m.user_id, p.capability_key
        FROM tenant_memberships m
        JOIN tenants t ON t.id = m.tenant_id AND t.status = 'active'
        JOIN tenant_role_permissions p
          ON p.tenant_id = m.tenant_id AND p.role = m.role AND p.granted
        WHERE m.status = 'active' AND m.role IN ('admin', 'agent')
    """)


def _create_tenant_function() -> None:
    op.execute("""
        CREATE FUNCTION create_tenant(
            p_slug text, p_name text, p_locale text DEFAULT 'ar',
            p_timezone text DEFAULT 'Asia/Riyadh', p_synthetic boolean DEFAULT false
        ) RETURNS bigint LANGUAGE plpgsql SECURITY INVOKER AS $$
        DECLARE
            missing text;
            new_id bigint;
        BEGIN
            IF p_synthetic IS NOT TRUE THEN
                SELECT string_agg(c.relname, ', ' ORDER BY c.relname) INTO missing
                FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
                WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
                  AND a.attname = 'tenant_id' AND NOT a.attisdropped
                  AND c.relname NOT IN (
                      'tenants', 'users', 'model_profiles', 'model_runs', 'retention_classes',
                      'purge_events', 'capabilities', 'capability_roles', 'alembic_version'
                  )
                  AND (NOT c.relrowsecurity OR NOT EXISTS (
                      SELECT FROM pg_policy WHERE polrelid = c.oid
                  ));
                IF missing IS NOT NULL THEN
                    RAISE EXCEPTION 'tenant_rls_missing: %', missing;
                END IF;
            END IF;

            PERFORM now() AT TIME ZONE p_timezone;
            INSERT INTO tenants (slug, name, default_locale, timezone, is_synthetic)
            VALUES (p_slug, p_name, p_locale, p_timezone, p_synthetic) RETURNING id INTO new_id;

            INSERT INTO tenant_role_permissions (tenant_id, capability_key, role, granted)
            SELECT new_id, capability_key, role, default_granted FROM capability_roles;

            INSERT INTO audit_events
                (tenant_id, actor_kind, action, subject_type, subject_id, metadata)
            VALUES (new_id, 'system', 'tenant.created', 'tenant', new_id,
                    jsonb_build_object('synthetic', p_synthetic));
            RETURN new_id;
        END
        $$
    """)


def _privileges() -> None:
    op.execute("""
        REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenants, capabilities, capability_roles
        FROM ai_app, ai_control
    """)
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenant_memberships FROM ai_app")
    op.execute("REVOKE DELETE, TRUNCATE ON tenant_memberships FROM ai_control")
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenant_role_permissions FROM ai_app")
    op.execute("REVOKE INSERT, DELETE, TRUNCATE ON tenant_role_permissions FROM ai_control")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM ai_app, ai_control")
    # The default table ACL also applies to views. D-PF-45 specifies SELECT only.
    op.execute(
        "REVOKE INSERT, UPDATE, DELETE ON tenant_member_capabilities FROM ai_app, ai_control"
    )
    op.execute("REVOKE ALL ON FUNCTION create_tenant(text, text, text, text, boolean) FROM PUBLIC")


def downgrade() -> None:
    count = op.get_bind().scalar(sa.text("SELECT count(*) FROM tenants WHERE id <> 1"))
    if count:
        raise RuntimeError(f"tenancy_downgrade_refused: {count} tenants besides tenant 1")

    op.execute("DROP FUNCTION create_tenant(text, text, text, text, boolean)")
    op.execute("DROP VIEW tenant_member_capabilities")
    op.drop_table("audit_events")
    op.drop_table("tenant_role_permissions")
    op.drop_table("capability_roles")
    op.drop_table("capabilities")
    op.drop_table("tenant_memberships")
    op.drop_table("tenants")
    op.drop_column("users", "app_authentication_secret")
    op.drop_column("users", "app_authentication_recovery_codes")
    op.alter_column("users", "is_panel_operator", server_default=sa.true())
