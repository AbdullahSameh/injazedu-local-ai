"""PF-M3.1 roles, features and sign-in security (PF-M3.1-E1).

D-PF-63…D-PF-69 and D-PF-82; `specs/017-pf-m3-1-one-panel-roles/data-model.md` §1–§13 and §16.
It only adds. The old columns and tables stay (`users.is_panel_operator`,
`tenant_memberships.role`, `tenant_role_permissions`) so that a downgrade needs no data it lacks.

The draft DDL was probed on `injaz_ai_test` as each real role (research F39). Two triggers on
`tenants` hold the rules of every route (a real organisation is refused; a new one is complete),
one trigger on `tenant_memberships` keeps the old `role` column right, and the only GRANT is the
one the operator approved, on `tenants` (multi-tenant §5 rule 3).
"""

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

# (key, label, group, in the Telegram feature, starts with the Telegram moderator). FR-920, in its
# order. The Admin role starts with every one of them.
_CATALOGUE = (
    ("attention.view", "See the Live attention queue", "Attention", True, True),
    ("attention.manage", "Add or dismiss questions", "Attention", True, True),
    ("incidents.view", "See incidents", "Incidents", True, True),
    (
        "incidents.open",
        "Open one by hand, from a question or from a possible violation",
        "Incidents",
        True,
        True,
    ),
    ("incidents.acknowledge", "Acknowledge", "Incidents", True, True),
    ("incidents.resolve", "Resolve", "Incidents", True, True),
    ("incidents.close_false_positive", "Close as a false positive", "Incidents", True, True),
    ("possible_violations.view", "See possible violations", "Classification", True, True),
    ("classification_accuracy.view", "See classification accuracy", "Classification", True, False),
    ("alerts.view", "See alerts", "Alerts", True, True),
    ("alert_rules.view", "See alert rules", "Alerts", True, False),
    ("alert_rules.manage", "Create and edit alert rules", "Alerts", True, False),
    ("alert_destination.manage", "Choose or stop the alert group", "Alerts", True, False),
    ("telegram_groups.view", "See groups", "Groups", True, False),
    ("telegram_groups.manage", "Edit groups", "Groups", True, False),
    ("group_teams.manage", "Add, end or replace team members", "Groups", True, False),
    ("moderators.view", "See moderators", "Moderators", True, False),
    ("moderators.manage", "Create and edit moderators", "Moderators", True, False),
    ("security.manage", "Choose the organisation's minimum sign-in", "Management", False, False),
)

# PF-M3's two permissions keep their keys, move to the end of the order and change their label.
_PF_M3 = (
    ("members.manage", "Manage members", 190, "Manage members and roles", 10),
    ("role_permissions.manage", "Manage roles", 200, "Manage role permissions", 20),
)

_RESERVED = (
    # Used by the panel outside an organisation.
    "alert-rules",
    "alerts",
    "classification-accuracy",
    "incidents",
    "live-attention-queue",
    "locale",
    "login",
    "logout",
    "model-profiles",
    "moderators",
    "multi-factor-authentication",
    "my-sign-in-security",
    "possible-violations",
    "telegram-chats",
    "users",
    # Kept for later.
    "admin",
    "api",
    "audit",
    "channels",
    "features",
    "health",
    "home",
    "inbox",
    "knowledge",
    "labelling",
    "livewire",
    "members",
    "organisations",
    "permissions",
    "platform",
    "roles",
    "security",
    "settings",
    "system-security",
    "teams",
)

_PLATFORM_TABLES = (
    "tenants",
    "users",
    "model_profiles",
    "model_runs",
    "retention_classes",
    "purge_events",
    "capabilities",
    "capability_roles",
    "features",
    "platform_security_settings",
    "alembic_version",
)

_TENANT_COLUMNS_INSERT = "slug, name, default_locale, timezone, is_synthetic"
_TENANT_COLUMNS_UPDATE = "name, status, default_locale, timezone"


def _quoted(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN is_super_admin boolean NOT NULL DEFAULT false")
    _features()
    _catalogue()
    _roles()
    _security_settings()
    _data_step()
    _tenant_functions_and_triggers()
    _member_capabilities()
    _create_tenant_function()
    _privileges()


def _features() -> None:
    op.execute(r"""
        CREATE TABLE features (
            key text PRIMARY KEY CHECK (key ~ '^[a-z_]+$'),
            label text NOT NULL,
            enabled boolean NOT NULL DEFAULT true,
            registered_by text NOT NULL,
            sort_order integer NOT NULL,
            updated_by_user_id bigint REFERENCES users(id),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        INSERT INTO features (key, label, registered_by, sort_order)
        VALUES ('telegram_moderation', 'Telegram moderation screens', 'PF-M3.1', 10)
    """)
    op.execute("""
        CREATE TABLE tenant_features (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            feature_key text NOT NULL REFERENCES features(key),
            enabled boolean NOT NULL,
            updated_by_user_id bigint REFERENCES users(id),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_tenant_feature UNIQUE (tenant_id, feature_key)
        )
    """)
    op.execute("""
        INSERT INTO tenant_features (tenant_id, feature_key, enabled)
        VALUES (1, 'telegram_moderation', true)
    """)


def _catalogue() -> None:
    op.execute("ALTER TABLE capabilities ADD COLUMN group_label text NOT NULL DEFAULT 'Other'")
    op.execute("ALTER TABLE capabilities ADD COLUMN feature_key text REFERENCES features(key)")
    op.execute("ALTER TABLE capability_roles DROP CONSTRAINT capability_roles_role_check")
    op.execute("""
        ALTER TABLE capability_roles ADD CONSTRAINT capability_roles_role_check
        CHECK (role IN ('admin', 'agent', 'telegram_moderator'))
    """)
    for key, label, order, _, _ in _PF_M3:
        op.execute(f"""
            UPDATE capabilities SET label = '{label}', sort_order = {order},
                group_label = 'Management' WHERE key = '{key}'
        """)
    for position, (key, label, group, telegram, moderator) in enumerate(_CATALOGUE):
        order = 10 * (position + 1) if telegram else 210
        feature = "'telegram_moderation'" if telegram else "NULL"
        governance = "false" if telegram else "true"
        quoted_label = label.replace("'", "''")
        op.execute(f"""
            INSERT INTO capabilities
                (key, label, is_governance, registered_by, sort_order, group_label, feature_key)
            VALUES ('{key}', '{quoted_label}', {governance}, 'PF-M3.1', {order}, '{group}',
                {feature})
        """)
        op.execute(f"""
            INSERT INTO capability_roles (capability_key, role, default_granted)
            VALUES ('{key}', 'admin', true)
        """)
        if moderator:
            op.execute(f"""
                INSERT INTO capability_roles (capability_key, role, default_granted)
                VALUES ('{key}', 'telegram_moderator', true)
            """)


def _roles() -> None:
    op.execute(r"""
        CREATE TABLE tenant_roles (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            template text CHECK (template IN ('owner', 'admin', 'agent', 'telegram_moderator')),
            name text NOT NULL CHECK (name = btrim(name) AND length(name) BETWEEN 1 AND 60),
            created_by_user_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            archived_at timestamptz,
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_role_template UNIQUE (tenant_id, template),
            CONSTRAINT ck_starting_role_kept CHECK (template IS NULL OR archived_at IS NULL)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_role_name ON tenant_roles (tenant_id, lower(name))
        WHERE archived_at IS NULL
    """)
    op.execute("""
        CREATE TABLE tenant_role_capabilities (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            role_id bigint NOT NULL,
            capability_key text NOT NULL REFERENCES capabilities(key),
            granted_by_user_id bigint REFERENCES users(id),
            granted_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_role_capability UNIQUE (tenant_id, role_id, capability_key),
            FOREIGN KEY (tenant_id, role_id) REFERENCES tenant_roles (tenant_id, id)
        )
    """)
    op.execute("ALTER TABLE tenant_memberships ADD COLUMN role_id bigint")


def _security_settings() -> None:
    op.execute("""
        CREATE TABLE platform_security_settings (
            id smallint PRIMARY KEY CHECK (id = 1),
            app_enabled boolean NOT NULL DEFAULT true,
            email_code_enabled boolean NOT NULL DEFAULT false,
            super_admin_min_level smallint NOT NULL DEFAULT 1
                CHECK (super_admin_min_level BETWEEN 1 AND 3),
            mail_confirmed_at timestamptz,
            mail_settings_hmac text,
            updated_by_user_id bigint REFERENCES users(id),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_mail_confirmed
                CHECK ((mail_confirmed_at IS NULL) = (mail_settings_hmac IS NULL)),
            CONSTRAINT ck_email_code_tested
                CHECK (NOT email_code_enabled OR mail_confirmed_at IS NOT NULL)
        )
    """)
    op.execute("INSERT INTO platform_security_settings (id) VALUES (1)")
    op.execute("""
        CREATE TABLE tenant_security_settings (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            platform_min_level smallint NOT NULL DEFAULT 2
                CHECK (platform_min_level BETWEEN 1 AND 3),
            own_min_level smallint CHECK (own_min_level BETWEEN 1 AND 3),
            updated_by_user_id bigint REFERENCES users(id),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_tenant_security UNIQUE (tenant_id)
        )
    """)


def _data_step() -> None:
    # 1. The four starting roles of every existing organisation.
    op.execute("""
        INSERT INTO tenant_roles (tenant_id, template, name)
        SELECT t.id, r.template, r.name
        FROM tenants t CROSS JOIN (VALUES
            ('owner', 'Owner'), ('admin', 'Admin'), ('agent', 'Agent'),
            ('telegram_moderator', 'Telegram moderator')
        ) AS r(template, name)
    """)
    # 2. Their permissions. PF-M3's two follow tenant_role_permissions, so one switched off stays
    #    off. The others take the defaults of the catalogue.
    op.execute("""
        INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
        SELECT r.tenant_id, r.id, d.capability_key
        FROM tenant_roles r
        JOIN capability_roles d ON d.role = r.template AND d.default_granted
        WHERE d.capability_key NOT IN ('members.manage', 'role_permissions.manage')
    """)
    op.execute("""
        INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
        SELECT r.tenant_id, r.id, p.capability_key
        FROM tenant_roles r
        JOIN tenant_role_permissions p
          ON p.tenant_id = r.tenant_id AND p.role = r.template AND p.granted
    """)
    # 3. Every membership, ended ones included, takes the role of its old name.
    op.execute("""
        UPDATE tenant_memberships m SET role_id = r.id
        FROM tenant_roles r WHERE r.tenant_id = m.tenant_id AND r.template = m.role
    """)
    op.execute("ALTER TABLE tenant_memberships ALTER COLUMN role_id SET NOT NULL")
    op.execute("""
        ALTER TABLE tenant_memberships ADD CONSTRAINT fk_membership_role
        FOREIGN KEY (tenant_id, role_id) REFERENCES tenant_roles (tenant_id, id)
    """)
    op.create_index("ix_memberships_role", "tenant_memberships", ["tenant_id", "role_id", "status"])
    # 4. An operator account that never had a membership in InjazEdu becomes an admin there.
    op.execute("""
        INSERT INTO tenant_memberships (tenant_id, user_id, role, role_id)
        SELECT 1, u.id, 'admin', r.id
        FROM users u JOIN tenant_roles r ON r.tenant_id = 1 AND r.template = 'admin'
        WHERE u.is_panel_operator
          AND NOT EXISTS (
              SELECT FROM tenant_memberships m WHERE m.tenant_id = 1 AND m.user_id = u.id
          )
    """)
    # 5. The sign-in settings. InjazEdu keeps its password only; the others start at level 2.
    op.execute("""
        INSERT INTO tenant_security_settings (tenant_id, platform_min_level)
        SELECT id, CASE WHEN id = 1 THEN 1 ELSE 2 END FROM tenants
    """)


def _tenant_functions_and_triggers() -> None:
    op.execute(f"""
        CREATE FUNCTION tenant_checked() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public AS $$
        DECLARE
            missing text;
        BEGIN
            IF NOT NEW.is_synthetic
               AND (TG_OP = 'INSERT' OR NEW.is_synthetic IS DISTINCT FROM OLD.is_synthetic) THEN
                SELECT string_agg(c.relname, ', ' ORDER BY c.relname) INTO missing
                FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
                WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'p')
                  AND a.attname = 'tenant_id' AND NOT a.attisdropped
                  AND c.relname NOT IN ({_quoted(_PLATFORM_TABLES)})
                  AND (NOT c.relrowsecurity OR NOT EXISTS (
                      SELECT FROM pg_policy WHERE polrelid = c.oid
                  ));
                IF missing IS NOT NULL THEN
                    RAISE EXCEPTION 'tenant_rls_missing: %', missing;
                END IF;
            END IF;
            PERFORM now() AT TIME ZONE NEW.timezone;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER tenant_checked BEFORE INSERT OR UPDATE OF is_synthetic, timezone
        ON tenants FOR EACH ROW EXECUTE FUNCTION tenant_checked()
    """)
    op.execute("""
        CREATE FUNCTION tenant_started() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public AS $$
        BEGIN
            INSERT INTO tenant_roles (tenant_id, template, name) VALUES
                (NEW.id, 'owner', 'Owner'), (NEW.id, 'admin', 'Admin'),
                (NEW.id, 'agent', 'Agent'), (NEW.id, 'telegram_moderator', 'Telegram moderator');
            INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
            SELECT NEW.id, r.id, d.capability_key
            FROM tenant_roles r
            JOIN capability_roles d ON d.role = r.template AND d.default_granted
            WHERE r.tenant_id = NEW.id;
            INSERT INTO tenant_security_settings (tenant_id, platform_min_level)
            VALUES (NEW.id, 2);
            RETURN NULL;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER tenant_started AFTER INSERT ON tenants
        FOR EACH ROW EXECUTE FUNCTION tenant_started()
    """)
    op.execute("""
        CREATE FUNCTION tenant_membership_stored_role() RETURNS trigger
        LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public AS $$
        DECLARE
            stored text;
        BEGIN
            SELECT CASE WHEN r.template IN ('owner', 'admin') THEN r.template ELSE 'agent' END
            INTO stored FROM tenant_roles r
            WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.role_id;
            IF FOUND THEN
                NEW.role := stored;
            END IF;
            RETURN NEW;
        END
        $$
    """)
    op.execute("""
        CREATE TRIGGER tenant_membership_stored_role
        BEFORE INSERT OR UPDATE OF role, role_id ON tenant_memberships
        FOR EACH ROW EXECUTE FUNCTION tenant_membership_stored_role()
    """)
    op.execute(f"""
        ALTER TABLE tenants ADD CONSTRAINT ck_tenant_slug_reserved
        CHECK (slug NOT IN ({_quoted(_RESERVED)}))
    """)


_VIEW_0016 = """
    CREATE OR REPLACE VIEW tenant_member_capabilities WITH (security_invoker = true) AS
    SELECT m.tenant_id, m.user_id, c.key AS capability_key
    FROM tenant_memberships m
    JOIN tenants t      ON t.id = m.tenant_id AND t.status = 'active'
    JOIN tenant_roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id
    JOIN capabilities c ON r.template = 'owner'
                        OR EXISTS (SELECT FROM tenant_role_capabilities g
                                   WHERE g.tenant_id = m.tenant_id AND g.role_id = m.role_id
                                     AND g.capability_key = c.key)
    WHERE m.status = 'active'
    UNION
    SELECT t.id, u.id, c.key
    FROM users u CROSS JOIN tenants t CROSS JOIN capabilities c
    WHERE u.is_super_admin
"""

_VIEW_0015 = """
    CREATE OR REPLACE VIEW tenant_member_capabilities WITH (security_invoker = true) AS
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
"""


def _member_capabilities() -> None:
    op.execute(_VIEW_0016)


def _create_tenant_function() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION create_tenant(
            p_slug text, p_name text, p_locale text DEFAULT 'ar',
            p_timezone text DEFAULT 'Asia/Riyadh', p_synthetic boolean DEFAULT false
        ) RETURNS bigint LANGUAGE plpgsql SECURITY INVOKER AS $$
        DECLARE
            new_id bigint;
        BEGIN
            INSERT INTO tenants (slug, name, default_locale, timezone, is_synthetic)
            VALUES (p_slug, p_name, p_locale, p_timezone, p_synthetic) RETURNING id INTO new_id;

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
        REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenant_roles, tenant_role_capabilities,
            features, tenant_features, platform_security_settings, tenant_security_settings
        FROM ai_app
    """)
    op.execute("""
        REVOKE DELETE, TRUNCATE ON tenant_roles, tenant_features, tenant_security_settings
        FROM ai_control
    """)
    op.execute("REVOKE UPDATE, TRUNCATE ON tenant_role_capabilities FROM ai_control")
    op.execute("""
        REVOKE INSERT, DELETE, TRUNCATE ON features, platform_security_settings FROM ai_control
    """)
    # The one GRANT, approved by the operator (multi-tenant §5 rule 3, as amended).
    op.execute(f"""
        GRANT INSERT ({_TENANT_COLUMNS_INSERT}), UPDATE ({_TENANT_COLUMNS_UPDATE})
        ON tenants TO ai_control
    """)


def downgrade() -> None:
    # 1. A permission taken away under 0016 is not given back: write the Admin role's state of
    #    PF-M3's two permissions to the table 0015 reads, for every organisation.
    op.execute("""
        INSERT INTO tenant_role_permissions (tenant_id, capability_key, role, granted)
        SELECT r.tenant_id, k.key, 'admin', EXISTS (
            SELECT FROM tenant_role_capabilities g
            WHERE g.tenant_id = r.tenant_id AND g.role_id = r.id AND g.capability_key = k.key
        )
        FROM tenant_roles r
        CROSS JOIN (VALUES ('members.manage'), ('role_permissions.manage')) AS k(key)
        WHERE r.template = 'admin'
        ON CONFLICT (tenant_id, capability_key, role) DO UPDATE SET granted = EXCLUDED.granted
        WHERE tenant_role_permissions.granted IS DISTINCT FROM EXCLUDED.granted
    """)
    # 2. 0015's view and create_tenant().
    op.execute(_VIEW_0015)
    op.execute("""
        CREATE OR REPLACE FUNCTION create_tenant(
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
    # 3. The triggers and what they need, the new columns and tables.
    op.execute("DROP TRIGGER tenant_started ON tenants")
    op.execute("DROP TRIGGER tenant_checked ON tenants")
    op.execute("DROP TRIGGER tenant_membership_stored_role ON tenant_memberships")
    op.execute("DROP FUNCTION tenant_started()")
    op.execute("DROP FUNCTION tenant_checked()")
    op.execute("DROP FUNCTION tenant_membership_stored_role()")
    op.execute("ALTER TABLE tenants DROP CONSTRAINT ck_tenant_slug_reserved")
    op.execute("ALTER TABLE tenant_memberships DROP COLUMN role_id")
    op.execute("DROP TABLE tenant_role_capabilities")
    op.execute("DROP TABLE tenant_roles")
    op.execute("DROP TABLE tenant_features")
    op.execute("DROP TABLE tenant_security_settings")
    op.execute("DROP TABLE platform_security_settings")
    # 4. The catalogue: the 19 permissions and the Telegram moderator's defaults go, the two
    #    labels and the CHECK come back.
    new_keys = _quoted(tuple(row[0] for row in _CATALOGUE))
    op.execute(f"DELETE FROM capability_roles WHERE capability_key IN ({new_keys})")
    op.execute("DELETE FROM capability_roles WHERE role = 'telegram_moderator'")
    op.execute(f"DELETE FROM capabilities WHERE key IN ({new_keys})")
    for key, _, _, label, order in _PF_M3:
        op.execute(
            f"UPDATE capabilities SET label = '{label}', sort_order = {order} WHERE key = '{key}'"
        )
    op.execute("ALTER TABLE capabilities DROP COLUMN feature_key")
    op.execute("ALTER TABLE capabilities DROP COLUMN group_label")
    op.execute("ALTER TABLE capability_roles DROP CONSTRAINT capability_roles_role_check")
    op.execute("""
        ALTER TABLE capability_roles ADD CONSTRAINT capability_roles_role_check
        CHECK (role IN ('admin', 'agent'))
    """)
    op.execute("DROP TABLE features")
    op.execute("ALTER TABLE users DROP COLUMN is_super_admin")
    # 5. The one GRANT.
    op.execute(f"""
        REVOKE INSERT ({_TENANT_COLUMNS_INSERT}), UPDATE ({_TENANT_COLUMNS_UPDATE})
        ON tenants FROM ai_control
    """)
