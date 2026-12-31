"""CM-M2: what Meta says about an account, templates, files, waiting replies, and the locks that
only Meta's answer opens.

`specs/023-cm-m2-whatsapp-channel/data-model.md`; D-CM-23…D-CM-65. It adds four tables, makes
`message_templates` anew, and changes nine tables. No `SECURITY DEFINER` function, no permission and
no feature.

The default ACL gives `ai_app` and `ai_control` every right on a new table, so all of it is taken
back and data-model §7 is given. Two dated exceptions in
docs/plan/platform/multi-tenant-architecture.md §5 rule 3: `ai_app` may add a sealed value, and
`ai_ingress` one more column.
"""

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

_ID = """id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            UNIQUE (tenant_id, id),"""
_CODE = "~ '^[A-Za-z0-9_.:-]{1,64}$'"
_META_ID = "~ '^[0-9]{5,25}$'"
_CONSENT_SOURCES = "'keyword', 'agent', 'form', 'template_button', 'import'"
_CLASSES = "('channel_message_files', 'channel_reply_files')"

# From the children up, for the downgrade.
_TABLES = ("meta_questions", "meta_connection_state", "meta_numbers", "meta_app_load")

# data-model §7. Anything not here is taken away.
_QUESTION = "tenant_id, connection_id, channel_account_id, kind, asked_by_user_id"
_GRANTS = {
    "ai_control": {
        # Everything but the sealed PIN, which it may only add.
        "meta_questions": (
            f"SELECT (id, {_QUESTION}, asked_at, not_before, handed_out_at, taken_at, answered_at,"
            f" code, details, pin_key_id), INSERT ({_QUESTION}, sealed_pin, pin_key_id)"
        ),
        "meta_connection_state": "SELECT",
        "meta_numbers": "SELECT",
        "meta_app_load": "SELECT",
        "message_templates": "SELECT",
    },
    "ai_app": {
        "meta_questions": (
            "SELECT, INSERT, UPDATE (asked_at, not_before, handed_out_at, taken_at, answered_at,"
            " code, details, sealed_pin, pin_key_id)"
        ),
        "meta_connection_state": "SELECT, INSERT, UPDATE",
        "meta_numbers": "SELECT, INSERT, UPDATE",
        "meta_app_load": "SELECT, INSERT, UPDATE",
        "message_templates": "SELECT, INSERT, UPDATE (status, quality, synced_at, replaced_at)",
    },
}
_TOKEN_COLUMNS = (
    "checked_secret_id, checked_at, expires_at, never_ends, renewal_tried_at, renewal_code"
)
_OUTBOX_COLUMNS = (
    "provider_media_id, upload_claimed_at, waiting_rule, waiting_since, outside_window"
)


def upgrade() -> None:
    _create_questions()
    _remake_templates()
    _change_accounts()
    _change_vault()
    _change_people_and_messages()
    _change_functions()
    _change_views()
    _set_privileges()
    _register_retention()


def _create_questions() -> None:
    # D-CM-47: a person's question is a row of its own; a job uses its row again and again.
    op.execute(f"""
        CREATE TABLE meta_questions (
            {_ID}
            connection_id bigint NOT NULL,
            channel_account_id bigint,
            kind text NOT NULL
                CHECK (kind IN ('connection', 'subscribe', 'templates', 'register', 'renew')),
            asked_by_user_id bigint REFERENCES users(id),
            asked_at timestamptz NOT NULL DEFAULT now(),
            not_before timestamptz NOT NULL DEFAULT now(),
            handed_out_at timestamptz,
            taken_at timestamptz,
            answered_at timestamptz,
            code text CHECK (code {_CODE}),
            details text[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(details) <= 20
                AND array_to_string(details, ',') ~ '^[A-Za-z0-9_.:,-]*$'),
            sealed_pin bytea CHECK (octet_length(sealed_pin) BETWEEN 49 AND 1024),
            pin_key_id bigint REFERENCES vault_keys(id),
            CONSTRAINT ck_meta_question_number
                CHECK ((kind = 'register') = (channel_account_id IS NOT NULL)),
            CONSTRAINT ck_meta_question_answer CHECK ((answered_at IS NULL) = (code IS NULL)),
            -- D-CM-49: it is gone before the call, whatever happens afterwards.
            CONSTRAINT ck_meta_question_pin CHECK (
                (sealed_pin IS NULL) = (pin_key_id IS NULL)
                AND (sealed_pin IS NULL
                     OR kind = 'register' AND taken_at IS NULL AND answered_at IS NULL)),
            FOREIGN KEY (tenant_id, connection_id) REFERENCES whatsapp_connections (tenant_id, id),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_meta_question_job ON meta_questions (tenant_id, connection_id, kind)
        WHERE asked_by_user_id IS NULL
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_meta_question_open ON meta_questions
            (tenant_id, connection_id, kind, channel_account_id) NULLS NOT DISTINCT
        WHERE asked_by_user_id IS NOT NULL AND answered_at IS NULL
    """)
    op.execute("""
        CREATE INDEX ix_meta_questions_open ON meta_questions (tenant_id, id)
        WHERE answered_at IS NULL
    """)
    # D-CM-48: per connection, because during a move two apps have two tokens.
    op.execute(f"""
        CREATE TABLE meta_connection_state (
            {_ID}
            connection_id bigint NOT NULL,
            secret_id bigint,
            waba_id text CHECK (waba_id {_META_ID}),
            code text CHECK (code {_CODE}),
            answered_at timestamptz,
            tried_at timestamptz NOT NULL DEFAULT now(),
            tried_code text NOT NULL CHECK (tried_code {_CODE}),
            name text CHECK (char_length(name) <= 200),
            ownership_type text CHECK (ownership_type {_CODE}),
            review_status text CHECK (review_status {_CODE}),
            verification_status text CHECK (verification_status {_CODE}),
            subscribed boolean NOT NULL DEFAULT false,
            subscribed_at timestamptz,
            blocked_reason text CHECK (blocked_reason {_CODE}),
            blocked_since timestamptz,
            payment_needed_since timestamptz,
            templates_read_at timestamptz,
            CONSTRAINT uq_meta_connection_state UNIQUE (tenant_id, connection_id),
            CONSTRAINT ck_meta_connection_state_answer
                CHECK ((code IS NULL) = (answered_at IS NULL)),
            CONSTRAINT ck_meta_connection_state_blocked
                CHECK ((blocked_reason IS NULL) = (blocked_since IS NULL)),
            FOREIGN KEY (tenant_id, connection_id) REFERENCES whatsapp_connections (tenant_id, id),
            FOREIGN KEY (tenant_id, secret_id) REFERENCES vault_secrets (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE meta_numbers (
            {_ID}
            whatsapp_account_id bigint NOT NULL,
            external_id text NOT NULL CHECK (external_id {_META_ID}),
            display_phone text CHECK (char_length(display_phone) <= 40),
            verified_name text CHECK (char_length(verified_name) <= 200),
            status text CHECK (status {_CODE}),
            host_platform text CHECK (host_platform {_CODE}),
            quality text NOT NULL DEFAULT 'UNKNOWN'
                CHECK (quality IN ('GREEN', 'YELLOW', 'RED', 'UNKNOWN')),
            -- Neither a limit nor `unlimited`: not known.
            people_limit integer CHECK (people_limit >= 0),
            unlimited boolean NOT NULL DEFAULT false,
            registered boolean NOT NULL DEFAULT false,
            blocked_reason text CHECK (blocked_reason {_CODE}),
            blocked_since timestamptz,
            listed boolean NOT NULL DEFAULT true,
            seen_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_meta_number UNIQUE (tenant_id, whatsapp_account_id, external_id),
            CONSTRAINT ck_meta_number_limit CHECK (NOT unlimited OR people_limit IS NULL),
            CONSTRAINT ck_meta_number_blocked
                CHECK ((blocked_reason IS NULL) = (blocked_since IS NULL)),
            FOREIGN KEY (tenant_id, whatsapp_account_id)
                REFERENCES whatsapp_accounts (tenant_id, id)
        )
    """)
    # Platform-level (D-CM-60): an app may serve several organisations.
    op.execute("""
        CREATE TABLE meta_app_load (
            app_id bigint PRIMARY KEY REFERENCES meta_apps(id),
            deliveries_24h bigint NOT NULL DEFAULT 0 CHECK (deliveries_24h >= 0),
            bytes_24h bigint NOT NULL DEFAULT 0 CHECK (bytes_24h >= 0),
            over_since timestamptz,
            checked_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def _remake_templates() -> None:
    """Empty everywhere (F151). One row for each version, so a sent message keeps its words."""
    op.execute(
        "ALTER TABLE outbound_messages"
        " DROP CONSTRAINT outbound_messages_tenant_id_message_template_id_fkey"
    )
    op.execute("DROP TABLE message_templates")
    op.execute(f"""
        CREATE TABLE message_templates (
            {_ID}
            whatsapp_account_id bigint NOT NULL,
            meta_template_id text NOT NULL CHECK (meta_template_id {_CODE}),
            name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 512),
            language text NOT NULL CHECK (language {_CODE}),
            category text NOT NULL CHECK (category IN (
                'utility', 'marketing', 'authentication', 'free_service', 'other')),
            components jsonb NOT NULL DEFAULT '[]',
            value_form text NOT NULL DEFAULT 'none'
                CHECK (value_form IN ('positional', 'named', 'none')),
            content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{{64}}$'),
            status text NOT NULL CHECK (status {_CODE}),
            quality text CHECK (quality {_CODE}),
            synced_at timestamptz NOT NULL DEFAULT now(),
            created_at timestamptz NOT NULL DEFAULT now(),
            replaced_at timestamptz,
            FOREIGN KEY (tenant_id, whatsapp_account_id)
                REFERENCES whatsapp_accounts (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_message_template_current ON message_templates
            (tenant_id, whatsapp_account_id, name, language) WHERE replaced_at IS NULL
    """)
    _refer_to_templates()


def _refer_to_templates() -> None:
    op.execute("""
        ALTER TABLE outbound_messages
            ADD CONSTRAINT outbound_messages_tenant_id_message_template_id_fkey
            FOREIGN KEY (tenant_id, message_template_id)
            REFERENCES message_templates (tenant_id, id)
    """)


def _change_accounts() -> None:
    op.execute("""
        ALTER TABLE channel_accounts
            ADD COLUMN confirmed_at timestamptz,
            DROP COLUMN quality_rating, DROP COLUMN messaging_tier, DROP COLUMN waba_id
    """)
    # FR-1506. A number that its organisation disconnected can be connected by another one, as Meta
    # does it.
    op.execute("""
        CREATE UNIQUE INDEX uq_channel_number_confirmed ON channel_accounts (external_id)
        WHERE provider = 'whatsapp_cloud' AND confirmed_at IS NOT NULL AND status <> 'disconnected'
    """)
    # FR-1503, FR-1506: what Meta has said opens these locks, for every login. The panel can write
    # none of what is read here.
    op.execute("""
        CREATE FUNCTION channel_number_rules() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        DECLARE
            v_connects boolean := TG_OP = 'INSERT';
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                v_connects := (OLD.tenant_id, OLD.external_id, OLD.whatsapp_account_id)
                    IS DISTINCT FROM (NEW.tenant_id, NEW.external_id, NEW.whatsapp_account_id)
                    -- Meanwhile it may have become somebody else's.
                    OR (OLD.status = 'disconnected' AND NEW.status <> 'disconnected')
                    OR (OLD.confirmed_at IS NULL AND NEW.confirmed_at IS NOT NULL);
            END IF;
            IF v_connects THEN
                -- D-CM-79: whoever takes a number takes it in the whole system, and Meta's list is
                -- read for accounts too that nobody has connected yet, or somebody else has.
                IF NOT EXISTS (
                    SELECT FROM whatsapp_accounts a
                    WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.whatsapp_account_id
                      AND a.confirmed_by = 'meta') THEN
                    RAISE EXCEPTION 'account_not_connected' USING ERRCODE = 'check_violation';
                END IF;
                IF NOT EXISTS (
                    SELECT FROM meta_numbers m
                    WHERE m.tenant_id = NEW.tenant_id
                      AND m.whatsapp_account_id = NEW.whatsapp_account_id
                      AND m.external_id = NEW.external_id AND m.listed) THEN
                    RAISE EXCEPTION 'number_not_listed' USING ERRCODE = 'check_violation';
                END IF;
                NEW.confirmed_at := now();
            ELSIF NEW.confirmed_at IS DISTINCT FROM OLD.confirmed_at THEN
                RAISE EXCEPTION 'number_stays_confirmed' USING ERRCODE = 'check_violation';
            END IF;
            IF NEW.sending_enabled AND (TG_OP = 'INSERT' OR NOT OLD.sending_enabled)
               AND NOT (NEW.confirmed_at IS NOT NULL AND NEW.account_in_use AND EXISTS (
                   SELECT FROM whatsapp_accounts a
                   WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.whatsapp_account_id
                     AND a.confirmed_by = 'meta')) THEN
                RAISE EXCEPTION 'number_not_connected' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER channel_number_rules BEFORE INSERT OR UPDATE ON channel_accounts
        FOR EACH ROW WHEN (NEW.provider = 'whatsapp_cloud')
        EXECUTE FUNCTION channel_number_rules()
    """)
    op.execute("""
        CREATE FUNCTION whatsapp_account_confirmed() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.confirmed_at IS NOT NULL THEN
                    RETURN NEW;  -- `whatsapp_account_fixed` looks after it from then on.
                END IF;
            END IF;
            IF NEW.confirmed_by IS DISTINCT FROM 'meta' OR NOT EXISTS (
                SELECT FROM whatsapp_connections c
                JOIN meta_connection_state s
                  ON s.tenant_id = c.tenant_id AND s.connection_id = c.id
                JOIN vault_secrets v
                  ON v.tenant_id = s.tenant_id AND v.id = s.secret_id
                 AND v.kind = 'access_token' AND v.token_id = c.token_id AND v.ended_at IS NULL
                WHERE c.tenant_id = NEW.tenant_id AND c.whatsapp_account_id = NEW.id
                  AND c.ended_at IS NULL AND s.code = 'ok' AND s.waba_id = NEW.waba_id
                  AND s.answered_at >= now() - interval '15 minutes') THEN
                RAISE EXCEPTION 'not_confirmed_by_meta' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER whatsapp_account_confirmed BEFORE INSERT OR UPDATE ON whatsapp_accounts
        FOR EACH ROW WHEN (NEW.confirmed_at IS NOT NULL)
        EXECUTE FUNCTION whatsapp_account_confirmed()
    """)
    # FR-1513: nothing is switched on that would answer Meta with an error.
    op.execute("""
        CREATE FUNCTION webhook_address_receives() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.receiving THEN
                    RETURN NEW;
                END IF;
            END IF;
            IF NOT EXISTS (SELECT FROM meta_apps a WHERE a.id = NEW.app_id AND a.enabled)
               OR 2 <> (
                   SELECT count(DISTINCT s.kind) FROM vault_secrets s
                   JOIN vault_checks c
                     ON c.secret_id = s.id AND c.reader = 'ingress' AND c.opens
                   WHERE s.ended_at IS NULL AND s.valid_until IS NULL
                     AND ((s.kind = 'app_secret' AND s.app_id = NEW.app_id)
                          OR (s.kind = 'verify_token' AND s.address_id = NEW.id))) THEN
                RAISE EXCEPTION 'address_not_ready' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER webhook_address_receives BEFORE INSERT OR UPDATE ON webhook_addresses
        FOR EACH ROW WHEN (NEW.receiving) EXECUTE FUNCTION webhook_address_receives()
    """)


def _change_vault() -> None:
    # D-CM-50: Meta says when a token ends, so it stands with the token and the value it was asked
    # for. It counts only while `checked_secret_id` is the current value.
    op.execute(
        "ALTER TABLE vault_secrets DROP CONSTRAINT ck_vault_secret_expires, DROP COLUMN expires_on"
    )
    op.execute(f"""
        ALTER TABLE channel_tokens
            ADD COLUMN checked_secret_id bigint,
            ADD COLUMN checked_at timestamptz,
            ADD COLUMN expires_at timestamptz,
            ADD COLUMN never_ends boolean NOT NULL DEFAULT false,
            ADD COLUMN renewal_tried_at timestamptz,
            ADD COLUMN renewal_code text CHECK (renewal_code {_CODE}),
            ADD CONSTRAINT ck_channel_token_end CHECK (NOT never_ends OR expires_at IS NULL),
            ADD CONSTRAINT ck_channel_token_checked
                CHECK ((checked_secret_id IS NULL) = (checked_at IS NULL)),
            ADD CONSTRAINT channel_tokens_checked_secret_fkey
                FOREIGN KEY (tenant_id, checked_secret_id) REFERENCES vault_secrets (tenant_id, id)
    """)
    _replace_vault_rules(_ONLY_RENEWS, _ONLY_ITS_OWN)


# D-CM-62: what a right on a table cannot say. "In the same step" is the start of the transaction,
# which the database sets for `set_at`, and which the worker writes as `now()`.
_ONLY_RENEWS = """                IF current_user = 'ai_app' AND NOT (
                    NEW.kind = 'access_token' AND NEW.set_by_user_id IS NULL AND EXISTS (
                        SELECT FROM vault_secrets f
                        WHERE f.tenant_id = NEW.tenant_id AND f.kind = 'access_token'
                          AND f.token_id = NEW.token_id AND f.ended_at = now()
                          AND f.end_reason = 'replaced')) THEN
                    RAISE EXCEPTION 'worker_may_only_renew' USING ERRCODE = 'check_violation';
                END IF;
"""
_ONLY_ITS_OWN = """            IF current_user = 'ai_app' AND NOT EXISTS (
                SELECT FROM vault_secrets s
                WHERE s.id = NEW.secret_id AND s.kind = 'access_token'
                  AND s.set_at = now() AND s.set_by_user_id IS NULL) THEN
                RAISE EXCEPTION 'worker_may_only_renew' USING ERRCODE = 'check_violation';
            END IF;
"""


def _replace_vault_rules(secret: str, sealed: str) -> None:
    """`0021`'s two functions, word for word, with a rule for the worker's login."""
    op.execute(f"""
        CREATE OR REPLACE FUNCTION vault_secret_rules() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
{secret}                IF NEW.valid_until IS NOT NULL OR NEW.ended_at IS NOT NULL THEN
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
    op.execute(f"""
        CREATE OR REPLACE FUNCTION vault_sealed_fits() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, public, pg_temp AS $$
        DECLARE
            v_reader text;
            v_retired timestamptz;
            v_kind text;
            v_over boolean;
        BEGIN
{sealed}            SELECT k.reader, k.retired_at INTO v_reader, v_retired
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


def _change_people_and_messages() -> None:
    # D-CM-51: an address is retired, never moved, because a thread hangs on it (F164).
    op.execute("""
        ALTER TABLE contact_identities
            ADD COLUMN retired_at timestamptz,
            ADD COLUMN retired_reason text CHECK (retired_reason IN ('changed', 'taken')),
            ADD CONSTRAINT ck_contact_identity_retired
                CHECK ((retired_at IS NULL) = (retired_reason IS NULL)),
            DROP CONSTRAINT uq_contact_identity
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_contact_identity ON contact_identities
            (tenant_id, channel_account_id, kind, value_hash) WHERE retired_at IS NULL
    """)
    # For the same person on another number. The hash is of the kind too.
    op.execute("""
        CREATE INDEX ix_contact_identities_value ON contact_identities (tenant_id, value_hash)
    """)
    op.execute(f"""
        ALTER TABLE messages
            ADD COLUMN unsupported_type text CHECK (unsupported_type {_CODE}),
            ADD CONSTRAINT ck_message_unsupported
                CHECK (unsupported_type IS NULL OR kind = 'unsupported')
    """)
    op.execute("""
        CREATE INDEX ix_messages_number_received ON messages
            (tenant_id, channel_account_id, received_at)
    """)
    op.execute("""
        ALTER TABLE message_attachments
            ADD COLUMN file_name text CHECK (char_length(file_name) <= 240),
            ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(),
            ADD COLUMN not_before timestamptz NOT NULL DEFAULT now(),
            ADD COLUMN claimed_at timestamptz
    """)
    op.execute("""
        CREATE INDEX ix_message_attachments_open ON message_attachments (tenant_id, id)
        WHERE download_state = 'pending'
    """)
    op.execute("""
        CREATE INDEX ix_message_attachments_lost ON message_attachments (tenant_id, not_before)
        WHERE download_state IN ('failed', 'expired', 'rejected')
    """)
    op.execute(f"""
        ALTER TABLE outbound_messages
            ADD COLUMN media_file_name text CHECK (char_length(media_file_name) <= 240),
            ADD COLUMN media_size_bytes bigint CHECK (media_size_bytes > 0),
            ADD COLUMN provider_media_id text CHECK (char_length(provider_media_id) <= 200),
            ADD COLUMN upload_claimed_at timestamptz,
            ADD COLUMN waiting_rule text CHECK (waiting_rule {_CODE}),
            ADD COLUMN waiting_since timestamptz,
            ADD COLUMN outside_window boolean NOT NULL DEFAULT false,
            ADD CONSTRAINT ck_outbound_waiting
                CHECK ((waiting_rule IS NULL) = (waiting_since IS NULL)),
            DROP CONSTRAINT ck_outbound_content,
            ADD CONSTRAINT ck_outbound_content CHECK (CASE kind
                WHEN 'text' THEN (body IS NOT NULL OR body_purged_at IS NOT NULL)
                    AND media_storage_key IS NULL AND message_template_id IS NULL
                WHEN 'media' THEN media_storage_key IS NOT NULL AND media_mime_type IS NOT NULL
                    AND message_template_id IS NULL
                -- A template's header may be a file.
                ELSE message_template_id IS NOT NULL AND body IS NULL
                    AND (media_storage_key IS NULL) = (media_mime_type IS NULL) END)
    """)
    op.execute("""
        CREATE INDEX ix_outbound_outside ON outbound_messages (tenant_id, claimed_at)
        WHERE outside_window
    """)
    op.execute("""
        CREATE INDEX ix_outbound_number_created ON outbound_messages
            (tenant_id, channel_account_id, created_at)
    """)
    op.execute("ALTER TABLE inbound_events ADD COLUMN body_bytes integer CHECK (body_bytes >= 0)")
    op.execute("""
        CREATE INDEX ix_inbound_events_load ON inbound_events (app_id, received_at)
        INCLUDE (body_bytes)
    """)
    # Receiving P9: how many messages of a part could not be stored.
    op.execute("""
        ALTER TABLE inbound_event_parts ADD COLUMN unreadable_messages integer NOT NULL DEFAULT 0
            CHECK (unreadable_messages >= 0)
    """)
    op.execute("""
        CREATE INDEX ix_inbound_event_parts_unreadable ON inbound_event_parts
            (tenant_id, processed_at) WHERE unreadable_messages > 0
    """)

    # Receiving P10: offers switched off in the provider's own app.
    _name_consent_sources(f"{_CONSENT_SOURCES}, 'channel_setting'")


def _name_consent_sources(sources: str) -> None:
    op.execute(f"""
        ALTER TABLE contact_consents DROP CONSTRAINT contact_consents_source_check,
            ADD CONSTRAINT contact_consents_source_check CHECK (source IN ({sources}))
    """)


def _change_functions() -> None:
    # Receiving S2…S4, D-CM-52: the one definition of a stop, for the whole organisation. The same
    # person is who shares a WhatsApp ID that either has or had, or a phone number that is live on
    # both sides. An address that became somebody else's joins nobody.
    op.execute("""
        CREATE FUNCTION contact_consent_state(
            p_tenant_id bigint, p_contact_id bigint, p_channel_account_id bigint)
        RETURNS TABLE (purpose text, action text, occurred_at timestamptz)
        LANGUAGE sql STABLE AS $$
            WITH person AS (
                SELECT p_contact_id AS contact_id
                UNION
                SELECT o.contact_id FROM contact_identities i
                JOIN contact_identities o
                  ON o.tenant_id = i.tenant_id AND o.value_hash = i.value_hash
                WHERE i.tenant_id = p_tenant_id AND i.contact_id = p_contact_id
                  AND CASE WHEN i.kind IN ('phone', 'wa_id')
                           THEN i.retired_at IS NULL AND o.retired_at IS NULL
                           ELSE i.retired_reason IS DISTINCT FROM 'taken'
                            AND o.retired_reason IS DISTINCT FROM 'taken' END
            ), said AS (
                SELECT c.* FROM contact_consents c JOIN person USING (contact_id)
                WHERE c.tenant_id = p_tenant_id
            ), counts AS (
                -- Marketing: agreed to on this number by this contact. A stop is the person's.
                SELECT s.* FROM said s
                WHERE s.purpose <> 'marketing' OR s.action = 'opt_out'
                   OR (s.contact_id = p_contact_id
                       AND s.channel_account_id = p_channel_account_id)
            )
            SELECT DISTINCT ON (k.purpose) k.purpose, k.action, k.occurred_at FROM counts k
            ORDER BY k.purpose, k.occurred_at DESC, k.id DESC
        $$
    """)
    _believe_a_proof(always=True)
    _replace_owner_of_a_part(" AND w.confirmed_by = 'meta'")
    op.execute(f"DROP FUNCTION enqueue_outbound({_ENQUEUE_TYPES})")
    _create_enqueue(
        """,
            p_media_file_name text DEFAULT NULL, p_media_size_bytes bigint DEFAULT NULL""",
        ", media_file_name, media_size_bytes",
        """,
                    p_media_file_name, p_media_size_bytes""",
    )


# Sending S5, D-CM-78. `0019` believed our reference only while a reply was being sent. Since then a
# refusal by Meta can bring it back into the queue, and Meta may have sent it all the same.
_PROOF = {
    "accept_outbound(bigint, bigint, text, timestamptz)": (
        (
            "AND send_state IN ('sending', 'unknown')",
            "AND (send_state IN ('sending', 'unknown')"
            " OR send_state <> 'accepted' AND claimed_at IS NOT NULL)",
        ),
        (
            "error_code = NULL, finished_at = now()",
            "error_code = NULL, finished_at = now(), waiting_rule = NULL, waiting_since = NULL",
        ),
    ),
    "apply_status(bigint, bigint, text, text, timestamptz, bigint, text, jsonb)": (
        (
            "AND id = p_reference AND send_state IN ('sending', 'unknown') FOR UPDATE",
            "AND id = p_reference AND (send_state IN ('sending', 'unknown')"
            " OR send_state <> 'accepted' AND claimed_at IS NOT NULL AND p_status <> 'failed')"
            " FOR UPDATE",
        ),
    ),
}


def _believe_a_proof(*, always: bool) -> None:
    """Exchanges these pieces of `0019`'s two functions, or puts them back."""
    for function, pieces in _PROOF.items():
        for before, after in pieces:
            old, new = (before, after) if always else (after, before)
            op.execute(f"""
                DO $do$
                DECLARE
                    v_body text := pg_get_functiondef('{function}'::regprocedure);
                BEGIN
                    IF array_length(string_to_array(v_body, $old${old}$old$), 1) <> 2 THEN
                        RAISE EXCEPTION 'function_not_as_expected: {function.partition("(")[0]}';
                    END IF;
                    EXECUTE replace(v_body, $old${old}$old$, $new${new}$new$);
                END $do$
            """)


def _replace_owner_of_a_part(rule: str) -> None:
    """FR-1513: only an account that Meta has confirmed gets messages. Otherwise `0021`'s."""
    op.execute(f"""
        CREATE OR REPLACE FUNCTION resolve_delivery_part(
            p_provider text, p_app_id bigint, p_waba_id text, p_external_id text)
        RETURNS TABLE (tenant_id bigint, channel_account_id bigint, reason text)
        LANGUAGE sql STABLE AS $$
            SELECT CASE WHEN r.reason IS NULL THEN w.tenant_id END,
                   CASE WHEN r.reason IS NULL THEN n.id END,
                   r.reason
            FROM (SELECT) AS always
            LEFT JOIN whatsapp_accounts w
              ON p_provider = 'whatsapp_cloud' AND w.waba_id = p_waba_id AND w.in_use{rule}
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


_ENQUEUE_TYPES = (
    "bigint, bigint, uuid, text, bigint, text, text, text, bigint, jsonb, text, text, bigint"
)


def _create_enqueue(parameters: str, columns: str, values: str) -> None:
    """`0019`'s function, with the file's name and size at the end of each of its lists."""
    op.execute(f"""
        CREATE FUNCTION enqueue_outbound(
            p_tenant_id bigint, p_conversation_id bigint, p_client_request_id uuid, p_origin text,
            p_author_user_id bigint, p_purpose text, p_kind text, p_body text DEFAULT NULL,
            p_message_template_id bigint DEFAULT NULL, p_template_params jsonb DEFAULT NULL,
            p_media_storage_key text DEFAULT NULL, p_media_mime_type text DEFAULT NULL,
            p_reply_to_message_id bigint DEFAULT NULL{parameters})
        RETURNS bigint LANGUAGE plpgsql AS $$
        DECLARE
            c conversations%ROWTYPE;
            account bigint;
            reply_id bigint;
            reply_conversation bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            IF p_origin = 'agent' THEN
                PERFORM assert_member(p_tenant_id, p_author_user_id);
            END IF;
            SELECT * INTO c FROM conversations
            WHERE tenant_id = p_tenant_id AND id = p_conversation_id FOR SHARE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'conversation_not_found';
            END IF;
            -- FR-1213: a repeated request gets the same reply, even after the end.
            SELECT id, conversation_id INTO reply_id, reply_conversation FROM outbound_messages
            WHERE tenant_id = p_tenant_id AND client_request_id = p_client_request_id;
            IF NOT FOUND THEN
                IF c.status = 'resolved' THEN
                    RAISE EXCEPTION 'conversation_resolved';
                END IF;
                SELECT channel_account_id INTO account FROM channel_threads
                WHERE tenant_id = p_tenant_id AND id = c.thread_id;
                INSERT INTO outbound_messages (
                    tenant_id, conversation_id, channel_account_id, client_request_id, origin,
                    author_user_id, purpose, kind, body, message_template_id, template_params,
                    media_storage_key, media_mime_type, reply_to_message_id{columns})
                VALUES (
                    p_tenant_id, p_conversation_id, account, p_client_request_id, p_origin,
                    p_author_user_id, p_purpose, p_kind, p_body, p_message_template_id,
                    p_template_params, p_media_storage_key, p_media_mime_type,
                    p_reply_to_message_id{values})
                ON CONFLICT ON CONSTRAINT uq_outbound_request DO NOTHING
                RETURNING id, conversation_id INTO reply_id, reply_conversation;
                IF NOT FOUND THEN
                    -- The same request, committed by another session meanwhile.
                    SELECT id, conversation_id INTO reply_id, reply_conversation
                    FROM outbound_messages
                    WHERE tenant_id = p_tenant_id AND client_request_id = p_client_request_id;
                END IF;
            END IF;
            IF reply_conversation <> p_conversation_id THEN
                RAISE EXCEPTION 'client_request_reused';
            END IF;
            RETURN reply_id;
        END $$
    """)


# Receiving X1, X2: a count that is too old limits nobody, so a worker that stands still locks
# nobody out.
_OVER_LIMIT = """,
               EXISTS (SELECT FROM meta_app_load l
                       WHERE l.app_id = w.app_id AND l.over_since IS NOT NULL
                         AND l.checked_at > now() - interval '5 minutes') AS over_limit,
               -- Receiving X3: the own apps of one organisation are one party. No app has a
               -- negative number.
               coalesce(-a.owner_tenant_id, a.id) AS party"""
# FR-1512…FR-1514: what the steps on the page and P14 ask besides.
_READY = """,
               coalesce(w.confirmed_by = 'meta', false) AS account_confirmed,
               coalesce(m.blocked_reason IS NOT NULL OR NOT m.listed, false) AS number_blocked,
               s.blocked_reason IS NOT NULL AS account_blocked,
               n.confirmed_at IS NOT NULL AS number_confirmed,
               coalesce(m.registered AND m.listed, false) AS registered,
               EXISTS (SELECT FROM whatsapp_connections r
                       JOIN webhook_addresses h
                         ON h.app_id = r.app_id AND h.enabled AND h.receiving
                        AND (h.tenant_id IS NULL OR h.tenant_id = r.tenant_id)
                       WHERE r.tenant_id = n.tenant_id
                         AND r.whatsapp_account_id = n.whatsapp_account_id
                         AND r.ended_at IS NULL) AS receiving,
               n.sending_enabled,
               (SELECT v.id FROM vault_secrets v
                WHERE v.kind = 'app_secret' AND v.app_id = c.app_id
                  AND v.ended_at IS NULL AND v.valid_until IS NULL) AS app_secret_id,
               (SELECT t.expires_at FROM channel_tokens t
                JOIN vault_secrets v ON v.tenant_id = t.tenant_id AND v.id = t.checked_secret_id
                WHERE t.tenant_id = c.tenant_id AND t.id = c.token_id
                  AND v.ended_at IS NULL) AS token_expires_at"""
_READY_FROM = """
        LEFT JOIN whatsapp_accounts w
          ON w.tenant_id = n.tenant_id AND w.id = n.whatsapp_account_id
        LEFT JOIN meta_connection_state s ON s.tenant_id = c.tenant_id AND s.connection_id = c.id
        LEFT JOIN meta_numbers m
          ON m.tenant_id = n.tenant_id AND m.whatsapp_account_id = n.whatsapp_account_id
         AND m.external_id = n.external_id"""


def _change_views() -> None:
    op.execute("DROP VIEW channel_readiness")
    op.execute("DROP VIEW open_webhook_addresses")
    _create_views(_OVER_LIMIT, _READY, _READY_FROM)
    # FR-1551, D-CM-74: the one definition of a secret that the signatures speak against. Strangers
    # can send wrong ones, so they count only where the right ones have just stopped.
    op.execute("""
        CREATE VIEW doubted_app_secrets WITH (security_invoker = true) AS
        SELECT DISTINCT w.app_id
        FROM webhook_addresses w
        JOIN meta_apps a ON a.id = w.app_id AND a.enabled
        JOIN webhook_address_status s ON s.address_id = w.id
        WHERE w.enabled AND w.receiving AND s.signatures_refused_1h >= 10
          AND s.last_delivery_at <= now() - interval '1 hour'
          AND s.last_delivery_at > now() - interval '25 hours'
          AND s.checked_at > now() - interval '5 minutes'
    """)
    for login in ("ai_app", "ai_control"):
        op.execute(f"REVOKE ALL ON doubted_app_secrets FROM {login}")
        op.execute(f"GRANT SELECT ON doubted_app_secrets TO {login}")


def _create_views(over_limit: str, ready: str, ready_from: str) -> None:
    """`0021`'s two views and their rights, with what is asked besides."""
    op.execute(f"""
        CREATE VIEW open_webhook_addresses WITH (security_barrier = true) AS
        SELECT w.id AS address_id, w.app_id, w.path_key, w.receiving,
               s.id AS secret_id, s.kind, k.name AS key_name, v.sealed{over_limit}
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
    op.execute(f"""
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
                  AND s.token_id = c.token_id AND s.ended_at IS NULL) AS token_secret_id{ready}
        FROM channel_accounts n
        LEFT JOIN whatsapp_connections c
          ON c.tenant_id = n.tenant_id AND c.whatsapp_account_id = n.whatsapp_account_id
         AND c.for_sending AND c.ended_at IS NULL
        LEFT JOIN meta_apps a ON a.id = c.app_id
        LEFT JOIN meta_app_access x ON x.tenant_id = c.tenant_id AND x.app_id = c.app_id{ready_from}
        WHERE n.provider = 'whatsapp_cloud'
    """)
    for login in ("ai_app", "ai_control"):
        op.execute(f"REVOKE ALL ON open_webhook_addresses, channel_readiness FROM {login}")
        op.execute(f"GRANT SELECT ON channel_readiness TO {login}")
    op.execute("GRANT SELECT ON open_webhook_addresses TO ai_ingress")


def _set_privileges() -> None:
    for login, tables in _GRANTS.items():
        op.execute(f"REVOKE ALL ON {', '.join(tables)} FROM {login}")
        for table, rights in tables.items():
            op.execute(f"GRANT {rights} ON {table} TO {login}")
    # FR-1512, FR-1515: the two switches. What they ask is in the triggers.
    op.execute("GRANT UPDATE (sending_enabled) ON channel_accounts TO ai_control")
    op.execute("GRANT UPDATE (receiving) ON webhook_addresses TO ai_control")
    # Narrower than `0019`: a number is the panel's, and only Meta's list confirms it.
    op.execute("REVOKE INSERT, UPDATE ON channel_accounts FROM ai_app")
    op.execute("GRANT UPDATE (confirmed_at) ON channel_accounts TO ai_app")
    op.execute(f"GRANT UPDATE ({_TOKEN_COLUMNS}) ON channel_tokens TO ai_app")
    op.execute("GRANT INSERT (tenant_id, kind, token_id, fingerprint) ON vault_secrets TO ai_app")
    op.execute("GRANT INSERT ON vault_sealed TO ai_app")
    op.execute(f"GRANT UPDATE ({_OUTBOX_COLUMNS}) ON outbound_messages TO ai_app")
    op.execute("GRANT INSERT (body_bytes) ON inbound_events TO ai_ingress")
    op.execute("GRANT UPDATE (unreadable_messages) ON inbound_event_parts TO ai_app")


def _register_retention() -> None:
    """FR-1535: counted only. The files themselves stay, and nothing is purged."""
    op.execute("""
        INSERT INTO retention_classes (
            key, plan_row, category, action, table_name, columns, purged_at_column, clock_column,
            period_days, precondition, precondition_version, enabled_at
        ) VALUES
            ('channel_message_files', '7', 'media', 'archive', 'message_attachments',
             ARRAY['storage_key','file_name'], NULL, 'created_at', 365,
             'message_conversation_closed', 1, now()),
            ('channel_reply_files', '7', 'media', 'archive', 'outbound_messages',
             ARRAY['media_storage_key','media_file_name'], NULL, 'created_at', 365,
             'conversation_closed', 1, now())
    """)
    _replace_dry_run(_FILES_BRANCH)


_FILES_BRANCH = """            ELSIF c.action = 'archive'
               AND c.precondition = 'message_conversation_closed'
               AND c.precondition_version = 1 AND c.table_name = 'message_attachments'
               AND c.clock_column = 'created_at' THEN
                RETURN QUERY
                    SELECT reasons.kind, coalesce(counts.n, 0)
                    FROM unnest(ARRAY['archived','within_period']) reasons(kind)
                    LEFT JOIN (
                        SELECT CASE WHEN r.created_at < cutoff AND v.resolved_at < cutoff
                                    THEN 'archived' ELSE 'within_period' END AS kind,
                               count(*) AS n
                        FROM public.message_attachments r
                        JOIN public.messages m ON m.tenant_id = r.tenant_id AND m.id = r.message_id
                        JOIN public.conversations v
                          ON v.tenant_id = m.tenant_id AND v.id = m.conversation_id
                        GROUP BY 1
                    ) counts ON counts.kind = reasons.kind;
"""


def _replace_dry_run(branch: str) -> None:
    """`0019`'s body, which that revision keeps in three pieces, with `branch` after its own."""
    script = op.get_context().script
    assert script is not None
    old = script.get_revision("0019").module
    op.execute(old._DRY_RUN_START + old._MESSAGING_BRANCHES + branch + old._DRY_RUN_END)


def downgrade() -> None:
    # FR-1560. The locks keep a row from arriving between the check and the drop.
    op.execute(
        "LOCK TABLE whatsapp_accounts, messages, outbound_messages, contact_consents, purge_events"
        " IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM whatsapp_accounts WHERE confirmed_by = 'meta')
               OR EXISTS (SELECT FROM messages) OR EXISTS (SELECT FROM outbound_messages)
               OR EXISTS (SELECT FROM contact_consents WHERE source = 'channel_setting')
               OR EXISTS (SELECT FROM purge_events WHERE class_key IN {_CLASSES}) THEN
                RAISE EXCEPTION 'channel_in_use: an account confirmed by Meta or a message exists;'
                    ' switch the feature off, or repair forward' USING ERRCODE = 'check_violation';
            END IF;
        END $$
    """)
    _name_consent_sources(_CONSENT_SOURCES)
    _replace_dry_run("")
    op.execute(f"DELETE FROM retention_classes WHERE key IN {_CLASSES}")

    # Before the columns go, so that no right stays behind in the catalogue.
    op.execute("REVOKE UPDATE (unreadable_messages) ON inbound_event_parts FROM ai_app")
    op.execute("REVOKE INSERT (body_bytes) ON inbound_events FROM ai_ingress")
    op.execute(f"REVOKE UPDATE ({_OUTBOX_COLUMNS}) ON outbound_messages FROM ai_app")
    op.execute("REVOKE INSERT ON vault_sealed FROM ai_app")
    op.execute(
        "REVOKE INSERT (tenant_id, kind, token_id, fingerprint) ON vault_secrets FROM ai_app"
    )
    op.execute(f"REVOKE UPDATE ({_TOKEN_COLUMNS}) ON channel_tokens FROM ai_app")
    op.execute("REVOKE UPDATE (confirmed_at) ON channel_accounts FROM ai_app")
    op.execute("GRANT INSERT, UPDATE ON channel_accounts TO ai_app")
    op.execute("REVOKE UPDATE (receiving) ON webhook_addresses FROM ai_control")
    op.execute("REVOKE UPDATE (sending_enabled) ON channel_accounts FROM ai_control")

    op.execute("DROP VIEW doubted_app_secrets")
    op.execute("DROP VIEW channel_readiness")
    op.execute("DROP VIEW open_webhook_addresses")
    _create_views("", "", "")
    op.execute(f"DROP FUNCTION enqueue_outbound({_ENQUEUE_TYPES}, text, bigint)")
    _create_enqueue("", "", "")
    _believe_a_proof(always=False)
    _replace_owner_of_a_part("")
    op.execute("DROP FUNCTION contact_consent_state(bigint, bigint, bigint)")

    op.execute("DROP INDEX ix_inbound_event_parts_unreadable")
    op.execute("ALTER TABLE inbound_event_parts DROP COLUMN unreadable_messages")
    op.execute("DROP INDEX ix_inbound_events_load")
    op.execute("ALTER TABLE inbound_events DROP COLUMN body_bytes")
    op.execute("DROP INDEX ix_outbound_number_created")
    op.execute("DROP INDEX ix_outbound_outside")
    op.execute("""
        ALTER TABLE outbound_messages
            DROP CONSTRAINT ck_outbound_content,
            DROP COLUMN media_file_name, DROP COLUMN media_size_bytes,
            DROP COLUMN provider_media_id, DROP COLUMN upload_claimed_at,
            DROP COLUMN waiting_rule, DROP COLUMN waiting_since, DROP COLUMN outside_window,
            ADD CONSTRAINT ck_outbound_content CHECK (CASE kind
                WHEN 'text' THEN (body IS NOT NULL OR body_purged_at IS NOT NULL)
                    AND media_storage_key IS NULL AND message_template_id IS NULL
                WHEN 'media' THEN media_storage_key IS NOT NULL AND media_mime_type IS NOT NULL
                    AND message_template_id IS NULL
                ELSE message_template_id IS NOT NULL AND media_storage_key IS NULL
                    AND body IS NULL END)
    """)
    op.execute("DROP INDEX ix_message_attachments_lost")
    op.execute("DROP INDEX ix_message_attachments_open")
    op.execute("""
        ALTER TABLE message_attachments
            DROP COLUMN file_name, DROP COLUMN created_at, DROP COLUMN not_before,
            DROP COLUMN claimed_at
    """)
    op.execute("DROP INDEX ix_messages_number_received")
    op.execute("ALTER TABLE messages DROP COLUMN unsupported_type")
    op.execute("DROP INDEX ix_contact_identities_value")
    op.execute("DROP INDEX uq_contact_identity")
    op.execute("""
        ALTER TABLE contact_identities
            DROP COLUMN retired_at, DROP COLUMN retired_reason,
            ADD CONSTRAINT uq_contact_identity
                UNIQUE (tenant_id, channel_account_id, kind, value_hash)
    """)

    _replace_vault_rules("", "")
    op.execute("""
        ALTER TABLE channel_tokens
            DROP COLUMN checked_secret_id, DROP COLUMN checked_at, DROP COLUMN expires_at,
            DROP COLUMN never_ends, DROP COLUMN renewal_tried_at, DROP COLUMN renewal_code
    """)
    op.execute("""
        ALTER TABLE vault_secrets
            ADD COLUMN expires_on date,
            ADD CONSTRAINT ck_vault_secret_expires
                CHECK (expires_on IS NULL OR kind = 'access_token')
    """)

    for table, name in (
        ("webhook_addresses", "webhook_address_receives"),
        ("whatsapp_accounts", "whatsapp_account_confirmed"),
        ("channel_accounts", "channel_number_rules"),
    ):
        op.execute(f"DROP TRIGGER {name} ON {table}")
        op.execute(f"DROP FUNCTION {name}()")
    op.execute("DROP INDEX uq_channel_number_confirmed")
    op.execute("""
        ALTER TABLE channel_accounts
            DROP COLUMN confirmed_at, ADD COLUMN waba_id text, ADD COLUMN quality_rating text,
            ADD COLUMN messaging_tier text
    """)

    op.execute(
        "ALTER TABLE outbound_messages"
        " DROP CONSTRAINT outbound_messages_tenant_id_message_template_id_fkey"
    )
    op.execute("DROP TABLE message_templates")
    op.execute(f"""
        CREATE TABLE message_templates (
            {_ID}
            channel_account_id bigint NOT NULL,
            name text NOT NULL,
            language text NOT NULL,
            category text NOT NULL CHECK (category IN ('utility', 'marketing', 'authentication')),
            status text NOT NULL,
            components jsonb NOT NULL DEFAULT '[]',
            quality text,
            synced_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_message_template UNIQUE (tenant_id, channel_account_id, name, language),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id)
        )
    """)
    _refer_to_templates()
    op.execute("REVOKE DELETE, TRUNCATE ON message_templates FROM ai_app")
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON message_templates FROM ai_control")
    for table in _TABLES:
        op.execute(f"DROP TABLE {table}")
