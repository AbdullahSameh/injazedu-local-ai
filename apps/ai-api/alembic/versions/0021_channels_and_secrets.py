"""PF-M4b: Meta apps, WhatsApp accounts, webhook addresses, the vault, and a delivery's parts.

`specs/022-pf-m4b-channels-and-secrets/data-model.md`; D-PF-133…D-PF-162. It adds 12 tables, two
views and six functions, and changes two rules: what counts as a repeated delivery, and when a
number is unique. No `SECURITY DEFINER` function and no retention class.

The default ACL gives `ai_app` and `ai_control` every right on a new table, so all of it is taken
back and data-model §6 is given. `ai_ingress` gets two columns more to write and one view to read, a
dated exception in docs/plan/platform/multi-tenant-architecture.md §5 rule 3.
"""

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

_ID = """id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            UNIQUE (tenant_id, id),"""
_PLATFORM_ID = "id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,"
_META_ID = "~ '^[0-9]{5,25}$'"
_NAME = "text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80)"
_UNOWNED = "'unknown_account', 'unknown_number', 'not_connected'"

# From the children up, for the downgrade.
_TABLES = (
    "inbound_event_parts",
    "vault_checks",
    "vault_sealed",
    "vault_secrets",
    "vault_keys",
    "webhook_address_status",
    "webhook_addresses",
    "whatsapp_connections",
    "channel_tokens",
    "whatsapp_accounts",
    "meta_app_access",
    "meta_apps",
)
# data-model §6: per login and table, the rights on the table and on columns. Anything not here is
# taken away.
_GRANTS = {
    "ai_control": {
        "meta_apps": "SELECT, INSERT, UPDATE (name, enabled)",
        "meta_app_access": (
            "SELECT, INSERT, UPDATE (given_by_user_id, given_at, ended_at, ended_by_user_id)"
        ),
        "whatsapp_accounts": (
            "SELECT, INSERT,"
            " UPDATE (name, waba_id, confirmed_at, confirmed_by, confirmed_by_user_id,"
            " suspended_at)"
        ),
        "channel_tokens": "SELECT, INSERT",
        "whatsapp_connections": (
            "SELECT, INSERT, UPDATE (token_id, for_sending, ended_at, ended_by_user_id)"
        ),
        # Without `receiving`: CM-M2 unlocks it (D-PF-142).
        "webhook_addresses": (
            "SELECT, INSERT (app_id, tenant_id, path_key, enabled, created_by_user_id),"
            " UPDATE (enabled, recheck_requested_at)"
        ),
        "webhook_address_status": "SELECT",
        "vault_keys": "SELECT",
        "vault_secrets": (
            "SELECT, INSERT, UPDATE (valid_until, ended_at, end_reason, ended_by_user_id)"
        ),
        "vault_sealed": "INSERT",
        "vault_checks": "SELECT",
    },
    "ai_app": {
        "meta_apps": "SELECT",
        "meta_app_access": "SELECT",
        "whatsapp_accounts": "SELECT",
        "channel_tokens": "SELECT",
        "whatsapp_connections": "SELECT",
        "webhook_addresses": "SELECT",
        "webhook_address_status": "SELECT, INSERT, UPDATE",
        "vault_keys": "SELECT",
        "vault_secrets": "SELECT, UPDATE (ended_at, end_reason)",
        "vault_sealed": "SELECT, DELETE",
        "vault_checks": "SELECT, INSERT, UPDATE",
        "inbound_event_parts": (
            "SELECT, INSERT, UPDATE (state, dispatched_at, attempts, processed_at, process_error,"
            " parse_complete)"
        ),
    },
}
# Sending stays locked: `sending_enabled` and the provider's two ratings are not the panel's
# (D-PF-142). It narrows `0019`, which nothing uses yet.
_NUMBER_COLUMNS = (
    "external_id, display_name, status, timezone, reopen_window_hours, whatsapp_account_id,"
    " account_in_use"
)


def upgrade() -> None:
    _create_apps()
    _create_accounts()
    _create_addresses()
    _create_vault()
    _change_numbers()
    _change_deliveries()
    _create_views()
    _create_functions()
    _set_privileges()
    _register_catalogue()


def _create_apps() -> None:
    op.execute(f"""
        CREATE TABLE meta_apps (
            {_PLATFORM_ID}
            meta_app_id text NOT NULL CHECK (meta_app_id {_META_ID}),
            name {_NAME},
            -- Empty: the platform's own, which several organisations may use.
            owner_tenant_id bigint REFERENCES tenants(id),
            enabled boolean NOT NULL DEFAULT true,
            created_by_user_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    # An organisation's app that is off frees its App ID, so that a super admin can take it from
    # somebody who typed it first, and a mistyped one can be entered again. The platform's keeps
    # its own: several organisations may use it (panel contract L5).
    op.execute("""
        CREATE UNIQUE INDEX uq_meta_app ON meta_apps (meta_app_id)
        WHERE enabled OR owner_tenant_id IS NULL
    """)
    # D-PF-133: an organisation's right to an app is a row, and every use of the app refers to it.
    op.execute(f"""
        CREATE TABLE meta_app_access (
            {_ID}
            app_id bigint NOT NULL REFERENCES meta_apps(id),
            given_by_user_id bigint REFERENCES users(id),
            given_at timestamptz NOT NULL DEFAULT now(),
            ended_at timestamptz,
            ended_by_user_id bigint REFERENCES users(id),
            CONSTRAINT uq_meta_app_access UNIQUE (tenant_id, app_id),
            CONSTRAINT ck_meta_app_access_ended
                CHECK (ended_at IS NOT NULL OR ended_by_user_id IS NULL)
        )
    """)
    # What never changes again. Each trigger says in its condition when that is.
    op.execute("""
        CREATE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '%', TG_ARGV[0] USING ERRCODE = 'check_violation';
        END $$
    """)
    # D-PF-162: an organisation's own app is its own for ever, whatever a page or a script does.
    op.execute("""
        CREATE FUNCTION meta_app_access_fits() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            -- An app that cannot be seen yet is refused too: whose it is, nobody can say.
            IF NOT EXISTS (SELECT FROM meta_apps a WHERE a.id = NEW.app_id
                           AND coalesce(a.owner_tenant_id, NEW.tenant_id) = NEW.tenant_id) THEN
                RAISE EXCEPTION 'own_app_is_its_owners' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER meta_app_access_fits BEFORE INSERT ON meta_app_access
        FOR EACH ROW EXECUTE FUNCTION meta_app_access_fits()
    """)
    op.execute("""
        CREATE TRIGGER meta_app_access_fixed BEFORE UPDATE ON meta_app_access
        FOR EACH ROW WHEN ((OLD.tenant_id, OLD.app_id) IS DISTINCT FROM (NEW.tenant_id, NEW.app_id))
        EXECUTE FUNCTION refuse_change('meta_app_access_fixed')
    """)
    op.execute("""
        CREATE TRIGGER meta_app_owner_fixed BEFORE UPDATE ON meta_apps
        FOR EACH ROW WHEN (OLD.owner_tenant_id IS DISTINCT FROM NEW.owner_tenant_id)
        EXECUTE FUNCTION refuse_change('meta_app_owner_fixed')
    """)


def _create_accounts() -> None:
    op.execute(f"""
        CREATE TABLE whatsapp_accounts (
            {_ID}
            waba_id text NOT NULL CHECK (waba_id {_META_ID}),
            name {_NAME},
            confirmed_at timestamptz,
            confirmed_by text CHECK (confirmed_by IN ('super_admin', 'meta')),
            confirmed_by_user_id bigint REFERENCES users(id),
            -- For a while: nothing is received or sent, and it stays the organisation's.
            suspended_at timestamptz,
            in_use boolean NOT NULL
                GENERATED ALWAYS AS (confirmed_at IS NOT NULL AND suspended_at IS NULL) STORED,
            created_by_user_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_whatsapp_account_own UNIQUE (tenant_id, waba_id),
            CONSTRAINT uq_whatsapp_account_state UNIQUE (tenant_id, id, in_use),
            CONSTRAINT ck_whatsapp_account_confirmed CHECK (CASE confirmed_by
                WHEN 'super_admin' THEN confirmed_at IS NOT NULL
                    AND confirmed_by_user_id IS NOT NULL
                WHEN 'meta' THEN confirmed_at IS NOT NULL AND confirmed_by_user_id IS NULL
                ELSE confirmed_at IS NULL AND confirmed_by_user_id IS NULL END),
            CONSTRAINT ck_whatsapp_account_suspended
                CHECK (suspended_at IS NULL OR confirmed_at IS NOT NULL)
        )
    """)
    # FR-1406: an ID that nobody has confirmed blocks nobody. A confirmed one is taken for ever,
    # also while its account is suspended.
    op.execute("""
        CREATE UNIQUE INDEX uq_whatsapp_account_confirmed ON whatsapp_accounts (waba_id)
        WHERE confirmed_at IS NOT NULL
    """)
    # D-PF-161: whose a confirmed account is never changes, so no message can reach a second
    # organisation. After a mistake the operator switches the first trigger off, by hand
    # (quickstart.md §8).
    op.execute("""
        CREATE TRIGGER whatsapp_account_fixed BEFORE UPDATE ON whatsapp_accounts
        FOR EACH ROW WHEN (OLD.confirmed_at IS NOT NULL AND
            (OLD.tenant_id, OLD.waba_id, OLD.confirmed_at, OLD.confirmed_by,
             OLD.confirmed_by_user_id)
            IS DISTINCT FROM
            (NEW.tenant_id, NEW.waba_id, NEW.confirmed_at, NEW.confirmed_by,
             NEW.confirmed_by_user_id))
        EXECUTE FUNCTION refuse_change('confirmed_account_fixed')
    """)
    op.execute("""
        CREATE TRIGGER whatsapp_account_kept BEFORE DELETE ON whatsapp_accounts
        FOR EACH ROW WHEN (OLD.confirmed_at IS NOT NULL)
        EXECUTE FUNCTION refuse_change('confirmed_account_fixed')
    """)
    # The place of one access token. A new value keeps the place, so the connections stay.
    op.execute(f"""
        CREATE TABLE channel_tokens (
            {_ID}
            app_id bigint NOT NULL,
            created_by_user_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_channel_token_app UNIQUE (tenant_id, app_id, id),
            FOREIGN KEY (tenant_id, app_id) REFERENCES meta_app_access (tenant_id, app_id)
        )
    """)
    op.execute(f"""
        CREATE TABLE whatsapp_connections (
            {_ID}
            whatsapp_account_id bigint NOT NULL,
            app_id bigint NOT NULL,
            token_id bigint,
            for_sending boolean NOT NULL DEFAULT false,
            created_by_user_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            ended_at timestamptz,
            ended_by_user_id bigint REFERENCES users(id),
            CONSTRAINT ck_whatsapp_connection_ended
                CHECK (ended_at IS NOT NULL OR ended_by_user_id IS NULL),
            FOREIGN KEY (tenant_id, whatsapp_account_id)
                REFERENCES whatsapp_accounts (tenant_id, id),
            FOREIGN KEY (tenant_id, app_id) REFERENCES meta_app_access (tenant_id, app_id),
            FOREIGN KEY (tenant_id, app_id, token_id)
                REFERENCES channel_tokens (tenant_id, app_id, id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_whatsapp_connection ON whatsapp_connections
            (tenant_id, whatsapp_account_id, app_id) WHERE ended_at IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_whatsapp_connection_sending ON whatsapp_connections
            (tenant_id, whatsapp_account_id) WHERE for_sending AND ended_at IS NULL
    """)


def _create_addresses() -> None:
    # Platform-level: a stranger's call names no organisation.
    op.execute(f"""
        CREATE TABLE webhook_addresses (
            {_PLATFORM_ID}
            app_id bigint NOT NULL REFERENCES meta_apps(id),
            -- Empty: the app's main address. Otherwise dedicated to one organisation.
            tenant_id bigint REFERENCES tenants(id),
            path_key text NOT NULL CHECK (path_key ~ '^[A-Za-z0-9]{{32}}$'),
            enabled boolean NOT NULL DEFAULT true,
            receiving boolean NOT NULL DEFAULT false,
            recheck_requested_at timestamptz,
            created_by_user_id bigint REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_webhook_address_key UNIQUE (path_key),
            FOREIGN KEY (tenant_id, app_id) REFERENCES meta_app_access (tenant_id, app_id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_webhook_address_main ON webhook_addresses (app_id)
        WHERE tenant_id IS NULL
    """)
    op.execute("""
        CREATE TABLE webhook_address_status (
            address_id bigint PRIMARY KEY REFERENCES webhook_addresses(id),
            verified_at timestamptz,
            last_delivery_at timestamptz,
            signatures_refused_1h integer NOT NULL DEFAULT 0 CHECK (signatures_refused_1h >= 0),
            unreadable_1h integer NOT NULL DEFAULT 0 CHECK (unreadable_1h >= 0),
            unknown_account_7d integer NOT NULL DEFAULT 0 CHECK (unknown_account_7d >= 0),
            unknown_number_7d integer NOT NULL DEFAULT 0 CHECK (unknown_number_7d >= 0),
            not_connected_7d integer NOT NULL DEFAULT 0 CHECK (not_connected_7d >= 0),
            unowned_kept integer NOT NULL DEFAULT 0 CHECK (unowned_kept >= 0),
            checked_at timestamptz NOT NULL
        )
    """)


def _create_vault() -> None:
    op.execute(f"""
        CREATE TABLE vault_keys (
            {_PLATFORM_ID}
            reader text NOT NULL CHECK (reader IN ('ingress', 'worker')),
            name text NOT NULL,
            public_key bytea NOT NULL CHECK (octet_length(public_key) = 32),
            created_at timestamptz NOT NULL DEFAULT now(),
            retired_at timestamptz,
            CONSTRAINT uq_vault_key_name UNIQUE (name),
            CONSTRAINT ck_vault_key_name
                CHECK (name = left(encode(sha256(public_key), 'hex'), 16))
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_vault_key_current ON vault_keys (reader) WHERE retired_at IS NULL
    """)
    # One row for each value that was ever set. It holds no value.
    op.execute("""
        CREATE TABLE vault_secrets (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint REFERENCES tenants(id),
            kind text NOT NULL CHECK (kind IN ('app_secret', 'verify_token', 'access_token')),
            app_id bigint REFERENCES meta_apps(id),
            address_id bigint REFERENCES webhook_addresses(id),
            token_id bigint,
            fingerprint text NOT NULL CHECK (fingerprint ~ '^[0-9a-f]{8}$'),
            expires_on date,
            set_by_user_id bigint REFERENCES users(id),
            set_at timestamptz NOT NULL DEFAULT now(),
            valid_until timestamptz,
            ended_at timestamptz,
            end_reason text CHECK (end_reason IN ('replaced', 'leaked', 'revoked', 'expired')),
            ended_by_user_id bigint REFERENCES users(id),
            UNIQUE (tenant_id, id),
            CONSTRAINT ck_vault_secret_subject CHECK (
                num_nonnulls(app_id, address_id, token_id) = 1
                AND CASE kind WHEN 'app_secret' THEN app_id IS NOT NULL
                              WHEN 'verify_token' THEN address_id IS NOT NULL
                              ELSE token_id IS NOT NULL AND tenant_id IS NOT NULL END),
            CONSTRAINT ck_vault_secret_expires
                CHECK (expires_on IS NULL OR kind = 'access_token'),
            CONSTRAINT ck_vault_secret_former CHECK (valid_until IS NULL OR kind = 'app_secret'),
            CONSTRAINT ck_vault_secret_ended CHECK (
                (ended_at IS NULL) = (end_reason IS NULL)
                AND (ended_at IS NOT NULL OR ended_by_user_id IS NULL)),
            FOREIGN KEY (tenant_id, token_id) REFERENCES channel_tokens (tenant_id, id)
        )
    """)
    for name, state in (("current", "IS NULL"), ("former", "IS NOT NULL")):
        op.execute(f"""
            CREATE UNIQUE INDEX uq_vault_secret_{name} ON vault_secrets
                (tenant_id, kind, app_id, address_id, token_id) NULLS NOT DISTINCT
            WHERE ended_at IS NULL AND valid_until {state}
        """)
    # A secret belongs to whoever owns its app, address or token; what is over stays over; and a
    # former app secret counts for seven days at most (FR-1418).
    op.execute("""
        CREATE FUNCTION vault_secret_rules() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.valid_until IS NOT NULL OR NEW.ended_at IS NOT NULL THEN
                    RAISE EXCEPTION 'vault_secret_starts_current' USING ERRCODE = 'check_violation';
                END IF;
                IF NEW.tenant_id IS DISTINCT FROM (CASE NEW.kind
                    WHEN 'app_secret' THEN
                        (SELECT a.owner_tenant_id FROM meta_apps a WHERE a.id = NEW.app_id)
                    WHEN 'verify_token' THEN
                        (SELECT coalesce(w.tenant_id, a.owner_tenant_id)
                         FROM webhook_addresses w JOIN meta_apps a ON a.id = w.app_id
                         WHERE w.id = NEW.address_id)
                    ELSE NEW.tenant_id END) THEN
                    RAISE EXCEPTION 'vault_secret_owner' USING ERRCODE = 'check_violation';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.ended_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'vault_secret_is_over' USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.valid_until IS DISTINCT FROM OLD.valid_until AND (
                   NEW.valid_until IS NULL OR NEW.valid_until > now() + interval '7 days'
                   OR NEW.valid_until > OLD.valid_until) THEN
                RAISE EXCEPTION 'vault_secret_only_ends' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER vault_secret_rules BEFORE INSERT OR UPDATE ON vault_secrets
        FOR EACH ROW EXECUTE FUNCTION vault_secret_rules()
    """)
    op.execute("""
        CREATE TABLE vault_sealed (
            secret_id bigint NOT NULL REFERENCES vault_secrets(id),
            key_id bigint NOT NULL REFERENCES vault_keys(id),
            -- A sealed box is 48 bytes longer than its value.
            sealed bytea NOT NULL CHECK (octet_length(sealed) BETWEEN 49 AND 8192),
            sealed_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (secret_id, key_id)
        )
    """)
    # D-PF-137, N4: an access token can never be stored for the public service.
    op.execute("""
        CREATE FUNCTION vault_sealed_fits() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        DECLARE
            v_reader text;
            v_retired timestamptz;
            v_kind text;
            v_over boolean;
        BEGIN
            SELECT k.reader, k.retired_at INTO v_reader, v_retired
            FROM vault_keys k WHERE k.id = NEW.key_id;
            IF v_retired IS NOT NULL THEN
                RAISE EXCEPTION 'vault_key_retired' USING ERRCODE = 'check_violation';
            END IF;
            SELECT s.kind, s.ended_at IS NOT NULL OR coalesce(s.valid_until <= now(), false)
            INTO v_kind, v_over FROM vault_secrets s WHERE s.id = NEW.secret_id;
            IF v_over THEN
                RAISE EXCEPTION 'vault_secret_is_over' USING ERRCODE = 'check_violation';
            END IF;
            IF (v_kind, v_reader) NOT IN (('app_secret', 'ingress'), ('app_secret', 'worker'),
                                          ('verify_token', 'ingress'),
                                          ('access_token', 'worker')) THEN
                RAISE EXCEPTION 'vault_wrong_reader' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER vault_sealed_fits BEFORE INSERT OR UPDATE ON vault_sealed
        FOR EACH ROW EXECUTE FUNCTION vault_sealed_fits()
    """)
    op.execute("""
        CREATE TABLE vault_checks (
            secret_id bigint NOT NULL REFERENCES vault_secrets(id),
            reader text NOT NULL CHECK (reader IN ('ingress', 'worker')),
            opens boolean NOT NULL,
            checked_at timestamptz NOT NULL,
            PRIMARY KEY (secret_id, reader)
        )
    """)


def _change_numbers() -> None:
    op.execute("ALTER TABLE channel_accounts ADD COLUMN whatsapp_account_id bigint")
    op.execute(
        "ALTER TABLE channel_accounts ADD COLUMN account_in_use boolean NOT NULL DEFAULT false"
    )
    # F114: a number is in use when its account is, in the same step and without a trigger.
    op.execute("""
        ALTER TABLE channel_accounts
            ADD CONSTRAINT channel_accounts_whatsapp_account_fkey
                FOREIGN KEY (tenant_id, whatsapp_account_id, account_in_use)
                REFERENCES whatsapp_accounts (tenant_id, id, in_use) ON UPDATE CASCADE,
            ADD CONSTRAINT ck_channel_account_in_use
                CHECK (whatsapp_account_id IS NOT NULL OR NOT account_in_use),
            ADD CONSTRAINT uq_channel_account_own UNIQUE (tenant_id, provider, external_id),
            DROP CONSTRAINT uq_channel_account_route
    """)
    # FR-1406, MTD-03 as amended. Not for WhatsApp: there the confirmed account decides whose a
    # message is, and nobody checks a number, so whoever typed one first would block its owner.
    op.execute("""
        CREATE UNIQUE INDEX uq_channel_account_route ON channel_accounts (provider, external_id)
        WHERE provider <> 'whatsapp_cloud'
    """)
    op.execute("""
        CREATE INDEX ix_channel_accounts_whatsapp ON channel_accounts
            (tenant_id, whatsapp_account_id)
    """)


def _change_deliveries() -> None:
    op.execute(f"""
        ALTER TABLE inbound_events
            ADD COLUMN app_id bigint REFERENCES meta_apps(id),
            ADD COLUMN address_id bigint REFERENCES webhook_addresses(id),
            ADD COLUMN parts_expected integer CHECK (parts_expected >= 0),
            ADD COLUMN unowned_reasons text[] NOT NULL DEFAULT '{{}}',
            ADD CONSTRAINT ck_inbound_event_unowned
                CHECK (unowned_reasons <@ ARRAY[{_UNOWNED}]::text[]),
            DROP CONSTRAINT uq_inbound_event_body,
            ADD CONSTRAINT uq_inbound_event_body
                UNIQUE NULLS NOT DISTINCT (provider, app_id, body_sha256),
            DROP CONSTRAINT inbound_events_process_error_check,
            ADD CONSTRAINT inbound_events_process_error_check CHECK (process_error IN (
                {_UNOWNED}, 'several_organisations', 'bad_body', 'error'))
    """)
    op.execute("CREATE INDEX ix_inbound_events_address ON inbound_events (address_id, id)")
    op.execute("""
        CREATE INDEX ix_inbound_events_app_open ON inbound_events (app_id, id)
        WHERE state <> 'processed'
    """)
    # D-PF-154: one place of a delivery, for the organisation that owns it.
    op.execute(f"""
        CREATE TABLE inbound_event_parts (
            {_ID}
            event_id bigint NOT NULL REFERENCES inbound_events(id),
            business_account text,
            account text,
            state text NOT NULL DEFAULT 'pending'
                CHECK (state IN ('pending', 'processed', 'failed', 'released')),
            dispatched_at timestamptz,
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            processed_at timestamptz,
            process_error text CHECK (process_error IN ('bad_body', 'error')),
            parse_complete boolean,
            CONSTRAINT ck_inbound_event_part_place
                CHECK (num_nonnulls(business_account, account) > 0),
            CONSTRAINT ck_inbound_event_part_processed CHECK (
                (state = 'processed') = (processed_at IS NOT NULL)
                AND (state = 'processed') = (parse_complete IS NOT NULL)),
            CONSTRAINT ck_inbound_event_part_error CHECK (CASE state
                WHEN 'processed' THEN process_error IS NULL
                WHEN 'failed' THEN process_error IS NOT NULL
                ELSE true END)
        )
    """)
    # N4: across all organisations, so that nobody ever gets what another one has received.
    op.execute("""
        CREATE UNIQUE INDEX uq_inbound_event_part ON inbound_event_parts
            (event_id, business_account, account) NULLS NOT DISTINCT WHERE state <> 'released'
    """)
    op.execute("""
        CREATE INDEX ix_inbound_event_parts_open ON inbound_event_parts (tenant_id, id)
        WHERE state = 'pending'
    """)


def _create_views() -> None:
    # The only view with its owner's rights (D-PF-140): `ai_ingress` may read it, and no table.
    # `security_barrier`: a function in the caller's condition never sees the rows it leaves out.
    op.execute("""
        CREATE VIEW open_webhook_addresses WITH (security_barrier = true) AS
        SELECT w.id AS address_id, w.app_id, w.path_key, w.receiving,
               s.id AS secret_id, s.kind, k.name AS key_name, v.sealed
        FROM webhook_addresses w
        JOIN meta_apps a ON a.id = w.app_id AND a.enabled
        JOIN vault_secrets s
          ON ((s.kind = 'app_secret' AND s.app_id = w.app_id)
              OR (s.kind = 'verify_token' AND s.address_id = w.id))
         AND s.ended_at IS NULL AND (s.valid_until IS NULL OR s.valid_until > now())
        JOIN vault_sealed v ON v.secret_id = s.id
        JOIN vault_keys k ON k.id = v.key_id AND k.reader = 'ingress'
        WHERE w.enabled
          AND (w.tenant_id IS NULL OR EXISTS (
              SELECT FROM meta_app_access x
              WHERE x.tenant_id = w.tenant_id AND x.app_id = w.app_id AND x.ended_at IS NULL))
    """)
    # R-8: what a number still needs, and the token it sends with. The panel's steps and the worker
    # read the same row.
    op.execute("""
        CREATE VIEW channel_readiness WITH (security_invoker = true) AS
        SELECT n.tenant_id, n.id AS channel_account_id, n.account_in_use,
               c.id AS connection_id, c.app_id,
               coalesce(a.enabled AND x.ended_at IS NULL, false) AS app_in_use,
               EXISTS (SELECT FROM vault_secrets s
                       WHERE s.kind = 'app_secret' AND s.app_id = c.app_id
                         AND s.ended_at IS NULL AND s.valid_until IS NULL) AS app_secret_set,
               EXISTS (SELECT FROM webhook_addresses w
                       JOIN webhook_address_status t ON t.address_id = w.id
                       WHERE w.app_id = c.app_id AND w.tenant_id IS NULL
                         AND t.verified_at IS NOT NULL) AS address_verified,
               (SELECT s.id FROM vault_secrets s
                WHERE s.tenant_id = n.tenant_id AND s.kind = 'access_token'
                  AND s.token_id = c.token_id AND s.ended_at IS NULL) AS token_secret_id
        FROM channel_accounts n
        LEFT JOIN whatsapp_connections c
          ON c.tenant_id = n.tenant_id AND c.whatsapp_account_id = n.whatsapp_account_id
         AND c.for_sending AND c.ended_at IS NULL
        LEFT JOIN meta_apps a ON a.id = c.app_id
        LEFT JOIN meta_app_access x ON x.tenant_id = c.tenant_id AND x.app_id = c.app_id
        WHERE n.provider = 'whatsapp_cloud'
    """)


def _create_functions() -> None:
    # contracts/deliveries.md F. Without the app, whoever owns one could write in another's name
    # (FR-1430), so the function that did not ask for it goes away (D-PF-144).
    op.execute("DROP FUNCTION resolve_channel_account(text, text)")
    op.execute("""
        CREATE FUNCTION resolve_delivery_part(
            p_provider text, p_app_id bigint, p_waba_id text, p_external_id text)
        RETURNS TABLE (tenant_id bigint, channel_account_id bigint, reason text)
        LANGUAGE sql STABLE AS $$
            SELECT CASE WHEN r.reason IS NULL THEN w.tenant_id END,
                   CASE WHEN r.reason IS NULL THEN n.id END,
                   r.reason
            FROM (SELECT) AS always
            LEFT JOIN whatsapp_accounts w
              ON p_provider = 'whatsapp_cloud' AND w.waba_id = p_waba_id AND w.in_use
            LEFT JOIN channel_accounts n
              ON n.tenant_id = w.tenant_id AND n.provider = p_provider
             AND n.external_id = p_external_id AND n.account_in_use
             AND n.status <> 'disconnected'
            CROSS JOIN LATERAL (SELECT CASE
                WHEN w.id IS NULL THEN 'unknown_account'
                WHEN NOT EXISTS (
                    SELECT FROM whatsapp_connections c
                    JOIN meta_app_access x ON x.tenant_id = c.tenant_id AND x.app_id = c.app_id
                    WHERE c.tenant_id = w.tenant_id AND c.whatsapp_account_id = w.id
                      AND c.app_id = p_app_id AND c.ended_at IS NULL AND x.ended_at IS NULL)
                    THEN 'not_connected'
                WHEN p_external_id IS NOT NULL AND n.id IS NULL THEN 'unknown_number'
                END AS reason) r
        $$
    """)
    # contracts/deliveries.md T. A delivery's state is worked out from its parts, never counted up.
    op.execute("""
        CREATE FUNCTION settle_inbound_event(p_event_id bigint) RETURNS void
        LANGUAGE plpgsql AS $$
        DECLARE
            e inbound_events%ROWTYPE;
            p record;
            v_state text;
            v_error text;
        BEGIN
            -- Not FOR UPDATE: the messages of another part refer to this row and hold a key lock on
            -- it, and two parts that finish at once would wait for each other.
            SELECT * INTO e FROM inbound_events WHERE id = p_event_id FOR NO KEY UPDATE;
            SELECT count(*) AS n, count(*) FILTER (WHERE state = 'pending') AS open,
                   min(process_error) FILTER (WHERE state = 'failed') AS failed,
                   bool_and(parse_complete) AS complete
            INTO p FROM inbound_event_parts WHERE event_id = p_event_id AND state <> 'released';
            -- Not split yet, or not readable at all.
            IF e.parts_expected IS NULL OR (e.state = 'failed' AND p.n = 0) THEN
                RETURN;
            END IF;
            IF p.n < e.parts_expected OR p.open > 0 THEN
                v_state := 'pending';
            ELSIF p.failed IS NOT NULL THEN
                v_state := 'failed';
                v_error := p.failed;
            ELSIF e.unowned_reasons <> '{}' OR p.n = 0 THEN
                v_state := 'unroutable';
                v_error := CASE
                    WHEN 'unknown_account' = ANY (e.unowned_reasons) THEN 'unknown_account'
                    WHEN 'unknown_number' = ANY (e.unowned_reasons) THEN 'unknown_number'
                    WHEN 'not_connected' = ANY (e.unowned_reasons) THEN 'not_connected'
                    ELSE 'unknown_account' END;
            ELSE
                v_state := 'processed';
            END IF;
            UPDATE inbound_events
            SET state = v_state, process_error = v_error,
                processed_at = CASE WHEN v_state = 'processed'
                                    THEN coalesce(processed_at, now()) END,
                parse_complete = CASE WHEN v_state = 'processed' THEN p.complete END
            WHERE id = p_event_id;
        END $$
    """)


def _set_privileges() -> None:
    for login in ("ai_app", "ai_control"):
        op.execute(f"REVOKE ALL ON {', '.join(_TABLES)} FROM {login}")
        for table, rights in _GRANTS[login].items():
            op.execute(f"GRANT {rights} ON {table} TO {login}")
        op.execute(f"REVOKE ALL ON open_webhook_addresses, channel_readiness FROM {login}")
        op.execute(f"GRANT SELECT ON channel_readiness TO {login}")
    op.execute("GRANT SELECT ON open_webhook_addresses TO ai_ingress")
    op.execute("GRANT INSERT (app_id, address_id) ON inbound_events TO ai_ingress")
    op.execute("GRANT UPDATE (parts_expected, unowned_reasons) ON inbound_events TO ai_app")
    op.execute("REVOKE INSERT, UPDATE ON channel_accounts FROM ai_control")
    op.execute(f"""
        GRANT INSERT (tenant_id, provider, {_NUMBER_COLUMNS}), UPDATE ({_NUMBER_COLUMNS})
        ON channel_accounts TO ai_control
    """)


def _register_catalogue() -> None:
    op.execute("""
        INSERT INTO features (key, label, registered_by, sort_order)
        VALUES ('channels', 'Channels', 'PF-M4b', 30)
    """)
    op.execute("""
        INSERT INTO tenant_features (tenant_id, feature_key, enabled) VALUES (1, 'channels', true)
    """)
    op.execute("""
        INSERT INTO capabilities
            (key, label, is_governance, registered_by, sort_order, group_label, feature_key)
        VALUES ('channels.manage', 'Manage channels', true, 'PF-M4b', 225, 'Management',
                'channels')
    """)
    op.execute("""
        INSERT INTO capability_roles (capability_key, role, default_granted)
        VALUES ('channels.manage', 'admin', true)
    """)
    op.execute("""
        INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
        SELECT r.tenant_id, r.id, 'channels.manage' FROM tenant_roles r WHERE r.template = 'admin'
    """)


def downgrade() -> None:
    # FR-1441. The locks keep a row from arriving between the check and the drop.
    op.execute(
        "LOCK TABLE meta_apps, whatsapp_accounts, inbound_events, channel_accounts"
        " IN ACCESS EXCLUSIVE MODE"
    )
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM meta_apps) OR EXISTS (SELECT FROM whatsapp_accounts)
               OR EXISTS (SELECT FROM inbound_events) THEN
                RAISE EXCEPTION 'channels_in_use: an app, an account or a delivery exists;'
                    ' switch the feature off, or repair forward' USING ERRCODE = 'check_violation';
            END IF;
        END $$
    """)
    op.execute("DELETE FROM tenant_role_capabilities WHERE capability_key = 'channels.manage'")
    op.execute("DELETE FROM capability_roles WHERE capability_key = 'channels.manage'")
    op.execute("DELETE FROM capabilities WHERE key = 'channels.manage'")
    op.execute("DELETE FROM tenant_features WHERE feature_key = 'channels'")
    op.execute("DELETE FROM features WHERE key = 'channels'")

    op.execute("DROP FUNCTION settle_inbound_event(bigint)")
    op.execute("DROP FUNCTION resolve_delivery_part(text, bigint, text, text)")
    op.execute("DROP VIEW channel_readiness")
    op.execute("DROP VIEW open_webhook_addresses")
    # Before the columns go, so that no right stays behind in the catalogue.
    op.execute("REVOKE INSERT (app_id, address_id) ON inbound_events FROM ai_ingress")
    op.execute("REVOKE UPDATE (parts_expected, unowned_reasons) ON inbound_events FROM ai_app")
    op.execute("REVOKE INSERT, UPDATE ON channel_accounts FROM ai_control")
    op.execute("GRANT INSERT, UPDATE ON channel_accounts TO ai_control")
    op.execute("DROP TABLE inbound_event_parts")
    op.execute("""
        ALTER TABLE inbound_events
            DROP CONSTRAINT uq_inbound_event_body,
            DROP CONSTRAINT inbound_events_process_error_check,
            DROP COLUMN app_id, DROP COLUMN address_id, DROP COLUMN parts_expected,
            DROP COLUMN unowned_reasons,
            ADD CONSTRAINT uq_inbound_event_body UNIQUE (provider, body_sha256),
            ADD CONSTRAINT inbound_events_process_error_check CHECK (process_error IN (
                'unknown_account', 'several_organisations', 'bad_body', 'error'))
    """)
    op.execute("DROP INDEX uq_channel_account_route")
    op.execute("""
        ALTER TABLE channel_accounts
            DROP CONSTRAINT uq_channel_account_own,
            DROP COLUMN whatsapp_account_id, DROP COLUMN account_in_use,
            ADD CONSTRAINT uq_channel_account_route UNIQUE (provider, external_id)
    """)
    for table in _TABLES:
        if table != "inbound_event_parts":
            op.execute(f"DROP TABLE {table}")
    for name in (
        "vault_sealed_fits", "vault_secret_rules", "meta_app_access_fits", "refuse_change",
    ):  # fmt: skip
        op.execute(f"DROP FUNCTION {name}()")
    op.execute("""
        CREATE FUNCTION resolve_channel_account(p_provider text, p_external_id text)
        RETURNS TABLE (tenant_id bigint, channel_account_id bigint)
        LANGUAGE sql STABLE AS $$
            SELECT a.tenant_id, a.id FROM channel_accounts a
            WHERE a.provider = p_provider AND a.external_id = p_external_id
        $$
    """)
