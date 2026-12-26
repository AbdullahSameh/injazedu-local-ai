"""CM-M1: the messaging core — deliveries, contacts, conversations, messages, the outbox, consents
and the sending rules' record (CM-M1-E1, PF-M4-E2).

`specs/020-cm-m1-messaging-core/data-model.md`; D-CM-06…D-CM-10, D-CM-14…D-CM-17, D-CM-20. It only
adds: 18 tables, three views, 16 functions, six retention classes and a wider `retention_dry_run`.
Every function runs with its caller's rights; `purge_content` stays the only definer and is not
touched. The two GRANTs give back a few columns of an UPDATE that the line before took away.
"""

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

_PROVIDERS = "('whatsapp_cloud', 'messenger', 'instagram', 'telegram_bot')"
_PURPOSES = "('service', 'utility', 'marketing')"
# A provider's code, or `other` (app/domain/communication/events.py clean_code). Never a sentence.
_CODE = "~ '^[A-Za-z0-9_.:-]{1,64}$'"
_ID = """id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            UNIQUE (tenant_id, id),"""

# From the children up, for the downgrade.
_TABLES = (
    "quick_replies",
    "conversation_labels",
    "labels",
    "conversation_notes",
    "policy_decisions",
    "message_status_events",
    "message_attachments",
    "contact_consents",
    "conversation_events",
    "messages",
    "outbound_messages",
    "message_templates",
    "conversations",
    "channel_threads",
    "contact_identities",
    "contacts",
    "channel_accounts",
    "inbound_events",
)
_VIEWS = ("conversation_timing", "contact_consent_current", "channel_thread_window")
_CLASSES = (
    "inbound_event_bodies",
    "channel_message_text",
    "channel_reply_text",
    "conversation_note_text",
    "contact_profiles",
    "contact_addresses",
)


def upgrade() -> None:
    _create_helpers()
    _create_receiving()
    _create_people()
    _create_conversations()
    _create_messages()
    _create_records()
    _create_inbox_tools()
    _create_views()
    _create_conversation_functions()
    _create_message_functions()
    _create_inbox_functions()
    _set_privileges()
    _register_retention()


def _create_helpers() -> None:
    op.execute("""
        CREATE FUNCTION assert_tenant(p_tenant_id bigint) RETURNS void
        LANGUAGE plpgsql STABLE AS $$
        BEGIN
            IF p_tenant_id IS NULL OR p_tenant_id IS DISTINCT FROM
               NULLIF(current_setting('app.tenant_id', true), '')::bigint THEN
                RAISE EXCEPTION 'tenant_context_mismatch';
            END IF;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION assert_member(p_tenant_id bigint, p_user_id bigint) RETURNS void
        LANGUAGE plpgsql STABLE AS $$
        BEGIN
            IF NOT EXISTS (SELECT FROM tenant_memberships
                           WHERE tenant_id = p_tenant_id AND user_id = p_user_id
                             AND status = 'active')
               AND NOT EXISTS (SELECT FROM users WHERE id = p_user_id AND is_super_admin) THEN
                RAISE EXCEPTION 'not_a_member';
            END IF;
        END $$
    """)
    # `convert_to` is only STABLE, so the generated column needs this IMMUTABLE wrapper.
    op.execute("""
        CREATE FUNCTION contact_identity_hash(p_kind text, p_value text) RETURNS text
        LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
            SELECT encode(sha256(convert_to(p_kind || ':' || p_value, 'UTF8')), 'hex')
        $$
    """)
    # S2: the one order of delivery states. "Delivered" beats "failed".
    op.execute("""
        CREATE FUNCTION delivery_rank(p_state text) RETURNS integer
        LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
            SELECT array_position(ARRAY['none', 'sent', 'failed', 'delivered', 'read'], p_state)
        $$
    """)


def _create_receiving() -> None:
    # Platform-level (MTD-04): a delivery is stored before its organisation is known.
    op.execute(f"""
        CREATE TABLE inbound_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            provider text NOT NULL CHECK (provider IN {_PROVIDERS}),
            received_at timestamptz NOT NULL DEFAULT now(),
            body_sha256 text NOT NULL CHECK (body_sha256 ~ '^[0-9a-f]{{64}}$'),
            body jsonb,
            signature_ok boolean NOT NULL CHECK (signature_ok),
            state text NOT NULL DEFAULT 'pending'
                CHECK (state IN ('pending', 'processed', 'failed', 'unroutable')),
            dispatched_at timestamptz,
            processed_at timestamptz,
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            process_error text CHECK (process_error IN (
                'unknown_account', 'several_organisations', 'bad_body', 'error')),
            parse_complete boolean,
            body_purged_at timestamptz,
            CONSTRAINT uq_inbound_event_body UNIQUE (provider, body_sha256),
            CONSTRAINT ck_inbound_event_body CHECK ((body IS NULL) = (body_purged_at IS NOT NULL)),
            CONSTRAINT ck_inbound_event_processed CHECK (
                (state = 'processed') = (processed_at IS NOT NULL)
                AND (state = 'processed') = (parse_complete IS NOT NULL)),
            CONSTRAINT ck_inbound_event_error CHECK (CASE state
                WHEN 'processed' THEN process_error IS NULL
                WHEN 'pending' THEN true
                ELSE process_error IS NOT NULL END)
        )
    """)
    op.execute("""
        CREATE INDEX ix_inbound_events_open ON inbound_events (state, id)
        WHERE state <> 'processed'
    """)


def _create_people() -> None:
    op.execute(f"""
        CREATE TABLE channel_accounts (
            {_ID}
            provider text NOT NULL CHECK (provider IN {_PROVIDERS}),
            external_id text NOT NULL,
            waba_id text,
            display_name text NOT NULL,
            status text NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'paused', 'restricted', 'disconnected')),
            sending_enabled boolean NOT NULL DEFAULT false,
            quality_rating text,
            messaging_tier text,
            timezone text NOT NULL DEFAULT 'Asia/Riyadh',
            reopen_window_hours integer NOT NULL DEFAULT 72
                CHECK (reopen_window_hours BETWEEN 0 AND 720),
            created_at timestamptz NOT NULL DEFAULT now(),
            -- MTD-03: one account belongs to one organisation in the whole system.
            CONSTRAINT uq_channel_account_route UNIQUE (provider, external_id)
        )
    """)
    op.execute(f"""
        CREATE TABLE contacts (
            {_ID}
            display_name text,
            locale text,
            merged_into_id bigint CHECK (merged_into_id <> id),
            archived_at timestamptz,
            deleted_at timestamptz,
            deleted_by_user_id bigint REFERENCES users(id),
            erased_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (tenant_id, merged_into_id) REFERENCES contacts (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE contact_identities (
            {_ID}
            contact_id bigint NOT NULL,
            channel_account_id bigint NOT NULL,
            kind text NOT NULL CHECK (kind IN (
                'wa_bsuid', 'wa_id', 'phone', 'psid', 'igsid', 'tg_user_id')),
            value text,
            value_hash text GENERATED ALWAYS AS (contact_identity_hash(kind, value)) STORED,
            first_seen_at timestamptz NOT NULL DEFAULT now(),
            last_seen_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_contact_identity
                UNIQUE (tenant_id, channel_account_id, kind, value_hash),
            FOREIGN KEY (tenant_id, contact_id) REFERENCES contacts (tenant_id, id),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_contact_identities_contact ON contact_identities (tenant_id, contact_id)
    """)
    op.execute(f"""
        CREATE TABLE contact_consents (
            {_ID}
            contact_id bigint NOT NULL,
            channel_account_id bigint NOT NULL,
            purpose text NOT NULL CHECK (purpose IN {_PURPOSES}),
            action text NOT NULL CHECK (action IN ('opt_in', 'opt_out')),
            source text NOT NULL CHECK (source IN (
                'keyword', 'agent', 'form', 'template_button', 'import')),
            evidence_ref text NOT NULL CHECK (evidence_ref ~ '^[a-z_]+:[A-Za-z0-9_-]{{1,64}}$'),
            recorded_by_user_id bigint REFERENCES users(id),
            occurred_at timestamptz NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_consent_agent
                CHECK (source <> 'agent' OR recorded_by_user_id IS NOT NULL),
            FOREIGN KEY (tenant_id, contact_id) REFERENCES contacts (tenant_id, id),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_contact_consents ON contact_consents
            (tenant_id, contact_id, channel_account_id, purpose, occurred_at DESC, id DESC)
    """)


def _create_conversations() -> None:
    op.execute(f"""
        CREATE TABLE channel_threads (
            {_ID}
            channel_account_id bigint NOT NULL,
            contact_identity_id bigint NOT NULL,
            last_inbound_at timestamptz,
            last_outbound_at timestamptz,
            CONSTRAINT uq_channel_thread
                UNIQUE (tenant_id, channel_account_id, contact_identity_id),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id),
            FOREIGN KEY (tenant_id, contact_identity_id)
                REFERENCES contact_identities (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE conversations (
            {_ID}
            thread_id bigint NOT NULL,
            status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'pending', 'resolved')),
            assignee_user_id bigint REFERENCES users(id),
            priority text NOT NULL DEFAULT 'normal' CHECK (priority IN ('normal', 'high')),
            opened_at timestamptz NOT NULL,
            resolved_at timestamptz,
            reopened_count integer NOT NULL DEFAULT 0 CHECK (reopened_count >= 0),
            archived_at timestamptz,
            CONSTRAINT ck_conversation_resolved
                CHECK ((status = 'resolved') = (resolved_at IS NOT NULL)),
            FOREIGN KEY (tenant_id, thread_id) REFERENCES channel_threads (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_conversation_unresolved ON conversations (tenant_id, thread_id)
        WHERE status <> 'resolved'
    """)
    op.execute("""
        CREATE INDEX ix_conversations_status ON conversations (tenant_id, status, opened_at DESC)
    """)
    op.execute("""
        CREATE INDEX ix_conversations_thread ON conversations (tenant_id, thread_id, id DESC)
    """)
    op.execute(f"""
        CREATE TABLE conversation_events (
            {_ID}
            conversation_id bigint NOT NULL,
            kind text NOT NULL CHECK (kind IN (
                'opened', 'reopened', 'message_received', 'message_sent', 'assigned',
                'status_changed', 'note_added', 'label_applied', 'label_removed',
                'consent_recorded')),
            actor_kind text NOT NULL CHECK (actor_kind IN ('customer', 'user', 'system')),
            actor_user_id bigint REFERENCES users(id),
            payload jsonb NOT NULL DEFAULT '{{}}',
            occurred_at timestamptz NOT NULL,
            CONSTRAINT ck_conversation_event_actor
                CHECK ((actor_kind = 'user') = (actor_user_id IS NOT NULL)),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_conversation_events ON conversation_events
            (tenant_id, conversation_id, occurred_at, id)
    """)


def _create_messages() -> None:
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
    op.execute(f"""
        CREATE TABLE outbound_messages (
            {_ID}
            conversation_id bigint NOT NULL,
            channel_account_id bigint NOT NULL,
            client_request_id uuid NOT NULL,
            origin text NOT NULL CHECK (origin IN (
                'agent', 'auto_fixed', 'ai_auto', 'workflow', 'broadcast', 'system')),
            author_user_id bigint REFERENCES users(id),
            purpose text NOT NULL CHECK (purpose IN {_PURPOSES}),
            kind text NOT NULL CHECK (kind IN ('text', 'media', 'template')),
            body text CHECK (char_length(body) BETWEEN 1 AND 4096),
            message_template_id bigint,
            template_params jsonb,
            media_storage_key text,
            media_mime_type text,
            reply_to_message_id bigint,
            body_purged_at timestamptz,
            send_state text NOT NULL DEFAULT 'queued' CHECK (send_state IN (
                'queued', 'sending', 'accepted', 'rejected', 'blocked', 'unknown', 'cancelled')),
            delivery_state text NOT NULL DEFAULT 'none'
                CHECK (delivery_state IN ('none', 'sent', 'failed', 'delivered', 'read')),
            provider_message_id text,
            error_code text CHECK (error_code {_CODE}),
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            not_before timestamptz NOT NULL DEFAULT now(),
            dispatched_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            claimed_at timestamptz,
            finished_at timestamptz,
            CONSTRAINT uq_outbound_request UNIQUE (tenant_id, client_request_id),
            CONSTRAINT ck_outbound_author CHECK ((origin = 'agent') = (author_user_id IS NOT NULL)),
            CONSTRAINT ck_outbound_content CHECK (CASE kind
                WHEN 'text' THEN (body IS NOT NULL OR body_purged_at IS NOT NULL)
                    AND media_storage_key IS NULL AND message_template_id IS NULL
                WHEN 'media' THEN media_storage_key IS NOT NULL AND media_mime_type IS NOT NULL
                    AND message_template_id IS NULL
                ELSE message_template_id IS NOT NULL AND media_storage_key IS NULL
                    AND body IS NULL END),
            CONSTRAINT ck_outbound_accepted
                CHECK (send_state <> 'accepted' OR provider_message_id IS NOT NULL),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id),
            FOREIGN KEY (tenant_id, message_template_id)
                REFERENCES message_templates (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_outbound_open ON outbound_messages (tenant_id, conversation_id, id)
        WHERE send_state IN ('queued', 'sending')
    """)
    op.execute("""
        CREATE INDEX ix_outbound_conversation ON outbound_messages (tenant_id, conversation_id, id)
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_outbound_provider ON outbound_messages
            (tenant_id, channel_account_id, provider_message_id)
        WHERE provider_message_id IS NOT NULL
    """)
    op.execute(f"""
        CREATE TABLE messages (
            {_ID}
            conversation_id bigint NOT NULL,
            channel_account_id bigint NOT NULL,
            direction text NOT NULL CHECK (direction IN ('in', 'out')),
            provider_message_id text NOT NULL,
            kind text NOT NULL CHECK (kind IN (
                'text', 'image', 'audio', 'video', 'document', 'sticker', 'location', 'contacts',
                'button', 'reaction', 'template', 'unsupported')),
            text text,
            text_purged_at timestamptz,
            reply_to_message_id bigint,
            provider_ts timestamptz NOT NULL,
            received_at timestamptz NOT NULL DEFAULT now(),
            origin text NOT NULL CHECK (origin IN (
                'customer', 'agent', 'auto_fixed', 'ai_auto', 'workflow', 'broadcast',
                'external_echo', 'system')),
            outbound_message_id bigint,
            inbound_event_id bigint REFERENCES inbound_events(id),
            CONSTRAINT uq_channel_message
                UNIQUE (tenant_id, channel_account_id, provider_message_id),
            CONSTRAINT ck_message_direction CHECK ((direction = 'in') = (origin = 'customer')),
            -- EC-8: a reply's text is on outbound_messages, and nowhere else.
            CONSTRAINT ck_message_one_copy CHECK (
                outbound_message_id IS NULL OR (direction = 'out' AND text IS NULL)),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id),
            FOREIGN KEY (tenant_id, reply_to_message_id) REFERENCES messages (tenant_id, id),
            FOREIGN KEY (tenant_id, outbound_message_id)
                REFERENCES outbound_messages (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_messages_conversation ON messages
            (tenant_id, conversation_id, provider_ts, id)
    """)
    op.execute("""
        ALTER TABLE outbound_messages ADD CONSTRAINT outbound_messages_reply_to_fkey
            FOREIGN KEY (tenant_id, reply_to_message_id) REFERENCES messages (tenant_id, id)
    """)
    op.execute(f"""
        CREATE TABLE message_attachments (
            {_ID}
            message_id bigint NOT NULL,
            provider_media_id text,
            mime_type text,
            size_bytes bigint,
            sha256 text,
            storage_key text,
            download_state text NOT NULL DEFAULT 'pending' CHECK (download_state IN (
                'pending', 'stored', 'failed', 'rejected', 'expired', 'purged')),
            attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
            last_error text CHECK (last_error {_CODE}),
            FOREIGN KEY (tenant_id, message_id) REFERENCES messages (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_message_attachments ON message_attachments (tenant_id, message_id)
    """)


def _create_records() -> None:
    op.execute(f"""
        CREATE TABLE message_status_events (
            {_ID}
            channel_account_id bigint NOT NULL,
            outbound_message_id bigint,
            provider_message_id text NOT NULL,
            status text NOT NULL CHECK (status IN ('sent', 'delivered', 'read', 'failed')),
            provider_ts timestamptz NOT NULL,
            error_code text CHECK (error_code {_CODE}),
            pricing jsonb,
            received_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_message_status UNIQUE
                (tenant_id, channel_account_id, provider_message_id, status, provider_ts),
            FOREIGN KEY (tenant_id, channel_account_id) REFERENCES channel_accounts (tenant_id, id),
            FOREIGN KEY (tenant_id, outbound_message_id)
                REFERENCES outbound_messages (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE policy_decisions (
            {_ID}
            outbound_message_id bigint NOT NULL,
            policy_version text NOT NULL,
            verdict text NOT NULL
                CHECK (verdict IN ('allow', 'deny', 'template_required', 'defer')),
            rule_codes text[] NOT NULL DEFAULT '{{}}',
            facts jsonb NOT NULL,
            decided_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_policy_decision_codes
                CHECK ((verdict = 'allow') = (cardinality(rule_codes) = 0)),
            FOREIGN KEY (tenant_id, outbound_message_id)
                REFERENCES outbound_messages (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_policy_decisions ON policy_decisions (tenant_id, outbound_message_id, id)
    """)


def _create_inbox_tools() -> None:
    op.execute(f"""
        CREATE TABLE labels (
            {_ID}
            name text NOT NULL,
            color text NOT NULL,
            archived_at timestamptz,
            CONSTRAINT uq_label_name UNIQUE (tenant_id, name)
        )
    """)
    op.execute(f"""
        CREATE TABLE conversation_labels (
            {_ID}
            conversation_id bigint NOT NULL,
            label_id bigint NOT NULL,
            applied_by_user_id bigint NOT NULL REFERENCES users(id),
            applied_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_conversation_label UNIQUE (tenant_id, conversation_id, label_id),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id),
            FOREIGN KEY (tenant_id, label_id) REFERENCES labels (tenant_id, id)
        )
    """)
    op.execute(f"""
        CREATE TABLE quick_replies (
            {_ID}
            title text NOT NULL,
            body text NOT NULL,
            created_by_user_id bigint REFERENCES users(id),
            archived_at timestamptz
        )
    """)
    op.execute(f"""
        CREATE TABLE conversation_notes (
            {_ID}
            conversation_id bigint NOT NULL,
            body text,
            body_purged_at timestamptz,
            author_user_id bigint NOT NULL REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_conversation_note_body
                CHECK ((body IS NULL) = (body_purged_at IS NOT NULL)),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_conversation_notes ON conversation_notes (tenant_id, conversation_id, id)
    """)


def _create_views() -> None:
    # D-CM-09: the only definition of the 24 hours. A bot on Telegram has no end to it.
    op.execute("""
        CREATE VIEW channel_thread_window WITH (security_invoker = true) AS
        SELECT t.tenant_id, t.id AS thread_id, t.channel_account_id,
               CASE WHEN a.provider <> 'telegram_bot'
                    THEN t.last_inbound_at + interval '24 hours' END AS closes_at,
               CASE WHEN a.provider = 'telegram_bot' THEN t.last_inbound_at IS NOT NULL
                    ELSE coalesce(t.last_inbound_at + interval '24 hours' > now(), false)
               END AS is_open
        FROM channel_threads t
        JOIN channel_accounts a ON a.tenant_id = t.tenant_id AND a.id = t.channel_account_id
    """)
    # FR-1228: the latest by the customer's own time holds, whichever was stored last.
    op.execute("""
        CREATE VIEW contact_consent_current WITH (security_invoker = true) AS
        SELECT DISTINCT ON (tenant_id, contact_id, channel_account_id, purpose)
               tenant_id, contact_id, channel_account_id, purpose, action, source, occurred_at,
               id AS consent_id
        FROM contact_consents
        ORDER BY tenant_id, contact_id, channel_account_id, purpose, occurred_at DESC, id DESC
    """)
    # FR-1212: a first response is a person's. An automatic message never counts.
    op.execute("""
        CREATE VIEW conversation_timing WITH (security_invoker = true) AS
        SELECT c.tenant_id, c.id AS conversation_id, c.opened_at, received.first_inbound_at,
               answered.first_response_at, c.resolved_at
        FROM conversations c
        LEFT JOIN LATERAL (
            SELECT min(e.occurred_at) AS first_inbound_at FROM conversation_events e
            WHERE e.tenant_id = c.tenant_id AND e.conversation_id = c.id
              AND e.kind = 'message_received'
        ) received ON true
        LEFT JOIN LATERAL (
            SELECT min(e.occurred_at) AS first_response_at FROM conversation_events e
            WHERE e.tenant_id = c.tenant_id AND e.conversation_id = c.id
              AND e.kind = 'message_sent' AND e.actor_kind = 'user'
              AND e.occurred_at >= received.first_inbound_at
        ) answered ON true
    """)


def _create_conversation_functions() -> None:
    # D-CM-17: an ordinary function until PF-M5, which makes it a definer owned by `ai_routing`.
    op.execute("""
        CREATE FUNCTION resolve_channel_account(p_provider text, p_external_id text)
        RETURNS TABLE (tenant_id bigint, channel_account_id bigint)
        LANGUAGE sql STABLE AS $$
            SELECT a.tenant_id, a.id FROM channel_accounts a
            WHERE a.provider = p_provider AND a.external_id = p_external_id
        $$
    """)
    op.execute("""
        CREATE FUNCTION ensure_open_conversation(
            p_tenant_id bigint, p_thread_id bigint, p_occurred_at timestamptz)
        RETURNS TABLE (conversation_id bigint, outcome text)
        LANGUAGE plpgsql AS $$
        DECLARE
            c conversations%ROWTYPE;
            hours integer;
            assignee bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            -- One writer per thread.
            SELECT a.reopen_window_hours INTO hours
            FROM channel_threads t
            JOIN channel_accounts a ON a.tenant_id = t.tenant_id AND a.id = t.channel_account_id
            WHERE t.tenant_id = p_tenant_id AND t.id = p_thread_id FOR UPDATE OF t;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'thread_not_found';
            END IF;

            SELECT * INTO c FROM conversations v
            WHERE v.tenant_id = p_tenant_id AND v.thread_id = p_thread_id
              AND v.status <> 'resolved' FOR UPDATE;
            IF FOUND THEN
                IF c.status = 'pending' THEN
                    UPDATE conversations SET status = 'open'
                    WHERE tenant_id = p_tenant_id AND id = c.id;
                    INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                                     payload, occurred_at)
                    VALUES (p_tenant_id, c.id, 'status_changed', 'customer',
                            '{"from": "pending", "to": "open"}', p_occurred_at);
                END IF;
                RETURN QUERY SELECT c.id, 'existing'::text;
                RETURN;
            END IF;

            SELECT * INTO c FROM conversations v
            WHERE v.tenant_id = p_tenant_id AND v.thread_id = p_thread_id
            ORDER BY v.id DESC LIMIT 1 FOR UPDATE;
            IF FOUND AND p_occurred_at < c.resolved_at + make_interval(hours => hours) THEN
                -- An assignee who left would hide the conversation under their name.
                SELECT m.user_id INTO assignee FROM tenant_memberships m
                WHERE m.tenant_id = p_tenant_id AND m.user_id = c.assignee_user_id
                  AND m.status = 'active';
                UPDATE conversations
                SET status = 'open', resolved_at = NULL, archived_at = NULL,
                    reopened_count = reopened_count + 1, assignee_user_id = assignee
                WHERE tenant_id = p_tenant_id AND id = c.id;
                INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                                 occurred_at)
                VALUES (p_tenant_id, c.id, 'reopened', 'customer', p_occurred_at);
                RETURN QUERY SELECT c.id, 'reopened'::text;
                RETURN;
            END IF;

            INSERT INTO conversations (tenant_id, thread_id, opened_at)
            VALUES (p_tenant_id, p_thread_id, p_occurred_at) RETURNING * INTO c;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             occurred_at)
            VALUES (p_tenant_id, c.id, 'opened', 'customer', p_occurred_at);
            RETURN QUERY SELECT c.id, 'opened'::text;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION assign_conversation(
            p_tenant_id bigint, p_conversation_id bigint, p_assignee_user_id bigint,
            p_actor_user_id bigint)
        RETURNS boolean LANGUAGE plpgsql AS $$
        DECLARE
            before bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            IF p_assignee_user_id IS NOT NULL THEN
                PERFORM assert_member(p_tenant_id, p_assignee_user_id);
            END IF;
            SELECT assignee_user_id INTO before FROM conversations
            WHERE tenant_id = p_tenant_id AND id = p_conversation_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'conversation_not_found';
            END IF;
            IF before IS NOT DISTINCT FROM p_assignee_user_id THEN
                RETURN false;
            END IF;
            UPDATE conversations SET assignee_user_id = p_assignee_user_id
            WHERE tenant_id = p_tenant_id AND id = p_conversation_id;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (p_tenant_id, p_conversation_id, 'assigned', 'user', p_actor_user_id,
                    jsonb_build_object('from', before, 'to', p_assignee_user_id), now());
            RETURN true;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION take_conversation(
            p_tenant_id bigint, p_conversation_id bigint, p_actor_user_id bigint)
        RETURNS boolean LANGUAGE plpgsql AS $$
        DECLARE
            holder bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            SELECT assignee_user_id INTO holder FROM conversations
            WHERE tenant_id = p_tenant_id AND id = p_conversation_id FOR UPDATE;
            IF holder <> p_actor_user_id THEN
                RAISE EXCEPTION 'already_assigned';
            END IF;
            RETURN assign_conversation(p_tenant_id, p_conversation_id, p_actor_user_id,
                                       p_actor_user_id);
        END $$
    """)
    op.execute("""
        CREATE FUNCTION set_conversation_status(
            p_tenant_id bigint, p_conversation_id bigint, p_status text, p_actor_user_id bigint,
            p_seen_message_id bigint DEFAULT NULL)
        RETURNS boolean LANGUAGE plpgsql AS $$
        DECLARE
            before text;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            SELECT status INTO before FROM conversations
            WHERE tenant_id = p_tenant_id AND id = p_conversation_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'conversation_not_found';
            END IF;
            IF before = p_status THEN
                RETURN false;
            END IF;
            -- FR-1211: nobody resolves a message they have not seen.
            IF p_status = 'resolved' AND EXISTS (
                SELECT FROM messages m
                WHERE m.tenant_id = p_tenant_id AND m.conversation_id = p_conversation_id
                  AND m.direction = 'in' AND m.kind <> 'reaction'
                  AND m.id > coalesce(p_seen_message_id, 0)) THEN
                RAISE EXCEPTION 'newer_message';
            END IF;
            BEGIN
                UPDATE conversations
                SET status = p_status,
                    resolved_at = CASE WHEN p_status = 'resolved' THEN now() END,
                    reopened_count = reopened_count + (before = 'resolved')::integer
                WHERE tenant_id = p_tenant_id AND id = p_conversation_id;
            EXCEPTION WHEN unique_violation THEN
                RAISE EXCEPTION 'another_conversation_open';
            END;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (p_tenant_id, p_conversation_id, 'status_changed', 'user', p_actor_user_id,
                    jsonb_build_object('from', before, 'to', p_status), now());
            RETURN true;
        END $$
    """)


def _create_message_functions() -> None:
    op.execute("""
        CREATE FUNCTION enqueue_outbound(
            p_tenant_id bigint, p_conversation_id bigint, p_client_request_id uuid, p_origin text,
            p_author_user_id bigint, p_purpose text, p_kind text, p_body text DEFAULT NULL,
            p_message_template_id bigint DEFAULT NULL, p_template_params jsonb DEFAULT NULL,
            p_media_storage_key text DEFAULT NULL, p_media_mime_type text DEFAULT NULL,
            p_reply_to_message_id bigint DEFAULT NULL)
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
                    media_storage_key, media_mime_type, reply_to_message_id)
                VALUES (
                    p_tenant_id, p_conversation_id, account, p_client_request_id, p_origin,
                    p_author_user_id, p_purpose, p_kind, p_body, p_message_template_id,
                    p_template_params, p_media_storage_key, p_media_mime_type,
                    p_reply_to_message_id)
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
    op.execute("""
        CREATE FUNCTION accept_outbound(
            p_tenant_id bigint, p_outbound_id bigint, p_provider_message_id text,
            p_accepted_at timestamptz)
        RETURNS boolean LANGUAGE plpgsql AS $$
        DECLARE
            o outbound_messages%ROWTYPE;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            UPDATE outbound_messages
            SET send_state = 'accepted', provider_message_id = p_provider_message_id,
                error_code = NULL, finished_at = now()
            WHERE tenant_id = p_tenant_id AND id = p_outbound_id
              AND send_state IN ('sending', 'unknown')
            RETURNING * INTO o;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            INSERT INTO messages (
                tenant_id, conversation_id, channel_account_id, direction, provider_message_id,
                kind, provider_ts, origin, outbound_message_id, reply_to_message_id)
            VALUES (
                o.tenant_id, o.conversation_id, o.channel_account_id, 'out', p_provider_message_id,
                CASE WHEN o.kind <> 'media' THEN o.kind
                     WHEN o.media_mime_type LIKE 'image/%' THEN 'image'
                     ELSE 'document' END,
                p_accepted_at, o.origin, o.id, o.reply_to_message_id);
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (o.tenant_id, o.conversation_id, 'message_sent',
                    CASE WHEN o.author_user_id IS NULL THEN 'system' ELSE 'user' END,
                    o.author_user_id, jsonb_build_object('outbound_id', o.id, 'origin', o.origin),
                    p_accepted_at);
            UPDATE channel_threads t
            SET last_outbound_at = greatest(t.last_outbound_at, p_accepted_at)
            FROM conversations c
            WHERE c.tenant_id = o.tenant_id AND c.id = o.conversation_id
              AND t.tenant_id = c.tenant_id AND t.id = c.thread_id;
            -- S4: statuses that came before the reply was known to be accepted.
            UPDATE outbound_messages
            SET delivery_state = early.status, error_code = early.error_code
            FROM (SELECT s.status, s.error_code FROM message_status_events s
                  WHERE s.tenant_id = o.tenant_id AND s.channel_account_id = o.channel_account_id
                    AND s.provider_message_id = p_provider_message_id
                  ORDER BY delivery_rank(s.status) DESC, s.id LIMIT 1) early
            WHERE tenant_id = o.tenant_id AND id = o.id;
            RETURN true;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION apply_status(
            p_tenant_id bigint, p_channel_account_id bigint, p_provider_message_id text,
            p_status text, p_provider_ts timestamptz, p_reference bigint DEFAULT NULL,
            p_error_code text DEFAULT NULL, p_pricing jsonb DEFAULT NULL)
        RETURNS text LANGUAGE plpgsql AS $$
        DECLARE
            o outbound_messages%ROWTYPE;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            SELECT * INTO o FROM outbound_messages
            WHERE tenant_id = p_tenant_id AND channel_account_id = p_channel_account_id
              AND provider_message_id = p_provider_message_id FOR UPDATE;
            IF NOT FOUND AND p_reference IS NOT NULL THEN
                SELECT * INTO o FROM outbound_messages
                WHERE tenant_id = p_tenant_id AND channel_account_id = p_channel_account_id
                  AND id = p_reference AND send_state IN ('sending', 'unknown') FOR UPDATE;
                -- The reply may have been accepted while this waited for its row.
                IF NOT FOUND THEN
                    SELECT * INTO o FROM outbound_messages
                    WHERE tenant_id = p_tenant_id AND channel_account_id = p_channel_account_id
                      AND provider_message_id = p_provider_message_id FOR UPDATE;
                END IF;
            END IF;
            INSERT INTO message_status_events (
                tenant_id, channel_account_id, outbound_message_id, provider_message_id, status,
                provider_ts, error_code, pricing)
            VALUES (p_tenant_id, p_channel_account_id, o.id, p_provider_message_id, p_status,
                    p_provider_ts, p_error_code, p_pricing)
            ON CONFLICT ON CONSTRAINT uq_message_status DO NOTHING;
            IF o.id IS NULL THEN
                RETURN 'unmatched';
            END IF;
            IF o.provider_message_id IS NULL THEN
                PERFORM accept_outbound(p_tenant_id, o.id, p_provider_message_id, p_provider_ts);
                RETURN 'reconciled';
            END IF;
            UPDATE outbound_messages
            SET delivery_state = p_status,
                error_code = CASE WHEN p_status = 'failed' THEN p_error_code END
            WHERE tenant_id = p_tenant_id AND id = o.id
              AND delivery_rank(p_status) > delivery_rank(delivery_state);
            RETURN 'applied';
        END $$
    """)


def _create_inbox_functions() -> None:
    op.execute("""
        CREATE FUNCTION add_note(
            p_tenant_id bigint, p_conversation_id bigint, p_body text, p_author_user_id bigint)
        RETURNS bigint LANGUAGE plpgsql AS $$
        DECLARE
            note bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_author_user_id);
            PERFORM FROM conversations WHERE tenant_id = p_tenant_id AND id = p_conversation_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'conversation_not_found';
            END IF;
            INSERT INTO conversation_notes (tenant_id, conversation_id, body, author_user_id)
            VALUES (p_tenant_id, p_conversation_id, p_body, p_author_user_id)
            RETURNING id INTO note;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (p_tenant_id, p_conversation_id, 'note_added', 'user', p_author_user_id,
                    jsonb_build_object('note_id', note), now());
            RETURN note;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION apply_label(
            p_tenant_id bigint, p_conversation_id bigint, p_label_id bigint, p_actor_user_id bigint)
        RETURNS boolean LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            PERFORM FROM conversations WHERE tenant_id = p_tenant_id AND id = p_conversation_id;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'conversation_not_found';
            END IF;
            PERFORM FROM labels
            WHERE tenant_id = p_tenant_id AND id = p_label_id AND archived_at IS NULL;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'label_not_found';
            END IF;
            INSERT INTO conversation_labels (tenant_id, conversation_id, label_id,
                                             applied_by_user_id)
            VALUES (p_tenant_id, p_conversation_id, p_label_id, p_actor_user_id)
            ON CONFLICT ON CONSTRAINT uq_conversation_label DO NOTHING;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (p_tenant_id, p_conversation_id, 'label_applied', 'user', p_actor_user_id,
                    jsonb_build_object('label_id', p_label_id), now());
            RETURN true;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION remove_label(
            p_tenant_id bigint, p_conversation_id bigint, p_label_id bigint, p_actor_user_id bigint)
        RETURNS boolean LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            DELETE FROM conversation_labels
            WHERE tenant_id = p_tenant_id AND conversation_id = p_conversation_id
              AND label_id = p_label_id;
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (p_tenant_id, p_conversation_id, 'label_removed', 'user', p_actor_user_id,
                    jsonb_build_object('label_id', p_label_id), now());
            RETURN true;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION record_consent(
            p_tenant_id bigint, p_contact_id bigint, p_channel_account_id bigint, p_purpose text,
            p_action text, p_source text, p_evidence_ref text, p_occurred_at timestamptz,
            p_recorded_by_user_id bigint DEFAULT NULL, p_conversation_id bigint DEFAULT NULL)
        RETURNS bigint LANGUAGE plpgsql AS $$
        DECLARE
            consent bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            IF p_recorded_by_user_id IS NOT NULL THEN
                PERFORM assert_member(p_tenant_id, p_recorded_by_user_id);
            END IF;
            INSERT INTO contact_consents (
                tenant_id, contact_id, channel_account_id, purpose, action, source, evidence_ref,
                recorded_by_user_id, occurred_at)
            VALUES (p_tenant_id, p_contact_id, p_channel_account_id, p_purpose, p_action, p_source,
                    p_evidence_ref, p_recorded_by_user_id, p_occurred_at)
            RETURNING id INTO consent;
            IF p_conversation_id IS NOT NULL THEN
                INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                                 actor_user_id, payload, occurred_at)
                VALUES (p_tenant_id, p_conversation_id, 'consent_recorded',
                        CASE WHEN p_recorded_by_user_id IS NULL THEN 'customer' ELSE 'user' END,
                        p_recorded_by_user_id,
                        jsonb_build_object('consent_id', consent, 'purpose', p_purpose,
                                           'action', p_action), p_occurred_at);
            END IF;
            RETURN consent;
        END $$
    """)


def _set_privileges() -> None:
    """Data-model §7. The migrator's default ACL gives both logins every right on a new table, so
    this takes back what the design does not give."""
    for login, tables in {
        "ai_app": {
            "UPDATE, DELETE, TRUNCATE": (
                "inbound_events, outbound_messages, messages, message_status_events,"
                " policy_decisions, conversation_events, contact_consents"
            ),
            "DELETE, TRUNCATE": (
                "channel_accounts, contacts, contact_identities, channel_threads, conversations,"
                " message_attachments, message_templates"
            ),
            "INSERT, UPDATE, DELETE, TRUNCATE": (
                "conversation_notes, labels, conversation_labels, quick_replies"
            ),
        },
        "ai_control": {
            "ALL": "inbound_events",
            "UPDATE, DELETE, TRUNCATE": (
                "outbound_messages, conversation_events, contact_consents, conversation_notes"
            ),
            "DELETE, TRUNCATE": "channel_accounts, contacts, conversations, labels, quick_replies",
            "UPDATE, TRUNCATE": "conversation_labels",
            "INSERT, UPDATE, DELETE, TRUNCATE": (
                "messages, message_status_events, policy_decisions, message_attachments,"
                " message_templates, contact_identities, channel_threads"
            ),
        },
    }.items():
        for rights, names in tables.items():
            op.execute(f"REVOKE {rights} ON {names} FROM {login}")
        op.execute(f"REVOKE INSERT, UPDATE, DELETE ON {', '.join(_VIEWS)} FROM {login}")
    # D-CM-20: what happened to a delivery or a reply may change. What was said may not.
    op.execute("""
        GRANT UPDATE (state, dispatched_at, processed_at, attempts, process_error, parse_complete)
        ON inbound_events TO ai_app
    """)
    op.execute("""
        GRANT UPDATE (send_state, delivery_state, provider_message_id, error_code, attempts,
                      not_before, dispatched_at, claimed_at, finished_at)
        ON outbound_messages TO ai_app
    """)


def _register_retention() -> None:
    """R-11, CM-M1-A9: registered and counted. The bodies are neither approved nor switched on."""
    op.execute("""
        INSERT INTO retention_classes (
            key, plan_row, category, action, table_name, columns, purged_at_column, clock_column,
            period_days, precondition, precondition_version, enabled_at
        ) VALUES
            ('inbound_event_bodies', '5', 'raw_payloads', 'purge', 'inbound_events',
             ARRAY['body'], 'body_purged_at', 'received_at', 30, 'inbound_event_preserved', 1,
             NULL),
            ('channel_message_text', '3', 'conversation_history', 'archive', 'messages',
             ARRAY['text'], NULL, 'received_at', 365, 'conversation_closed', 1, now()),
            ('channel_reply_text', '3', 'conversation_history', 'archive', 'outbound_messages',
             ARRAY['body','template_params'], NULL, 'created_at', 365, 'conversation_closed', 1,
             now()),
            ('conversation_note_text', '3', 'conversation_history', 'archive',
             'conversation_notes', ARRAY['body'], NULL, 'created_at', 365, 'conversation_closed',
             1, now()),
            ('contact_profiles', '1', 'customer_data', 'archive', 'contacts',
             ARRAY['display_name','locale'], NULL, 'created_at', 730, 'contact_inactive', 1,
             now()),
            ('contact_addresses', '1', 'customer_data', 'archive', 'contact_identities',
             ARRAY['value'], NULL, 'first_seen_at', 730, 'contact_inactive', 1, now())
    """)
    _replace_dry_run(_MESSAGING_BRANCHES)


def _replace_dry_run(branches: str) -> None:
    """`0014`'s body, word for word, with `branches` before its last ELSE. None of them restores
    `0014`'s own."""
    op.execute(_DRY_RUN_START + branches + _DRY_RUN_END)


# Each branch names the exact scope it knows, as the three before it do: a changed row of the
# registry is refused and never miscounted.
_MESSAGING_BRANCHES = """            ELSIF c.action = 'purge'
               AND c.precondition = 'inbound_event_preserved'
               AND c.precondition_version = 1 AND c.table_name = 'inbound_events'
               AND c.clock_column = 'received_at' THEN
                RETURN QUERY
                    SELECT reasons.kind, coalesce(counts.n, 0)
                    FROM unnest(ARRAY['purged','within_period','unprocessed','failed',
                                      'unroutable','not_fully_read','due']) reasons(kind)
                    LEFT JOIN (
                        SELECT CASE
                            WHEN e.body_purged_at IS NOT NULL THEN 'purged'
                            WHEN e.received_at >= cutoff THEN 'within_period'
                            WHEN e.state = 'pending' THEN 'unprocessed'
                            WHEN e.state <> 'processed' THEN e.state
                            WHEN NOT e.parse_complete THEN 'not_fully_read'
                            ELSE 'due'
                        END AS kind, count(*) AS n
                        FROM public.inbound_events e GROUP BY 1
                    ) counts ON counts.kind = reasons.kind;
            ELSIF c.action = 'archive' AND c.precondition = 'conversation_closed'
               AND c.precondition_version = 1 AND (c.table_name, c.clock_column) IN (
                   ('messages', 'received_at'), ('outbound_messages', 'created_at'),
                   ('conversation_notes', 'created_at')) THEN
                RETURN QUERY EXECUTE format($q$
                    SELECT reasons.kind, coalesce(counts.n, 0)
                    FROM unnest(ARRAY['archived','within_period']) reasons(kind)
                    LEFT JOIN (
                        SELECT CASE WHEN r.%2$I < $1 AND v.resolved_at < $1 THEN 'archived'
                                    ELSE 'within_period' END AS kind, count(*) AS n
                        FROM public.%1$I r
                        JOIN public.conversations v
                          ON v.tenant_id = r.tenant_id AND v.id = r.conversation_id
                        GROUP BY 1
                    ) counts ON counts.kind = reasons.kind
                $q$, c.table_name, c.clock_column) USING cutoff;
            ELSIF c.action = 'archive' AND c.precondition = 'contact_inactive'
               AND c.precondition_version = 1 AND (c.table_name, c.clock_column) IN (
                   ('contacts', 'created_at'), ('contact_identities', 'first_seen_at')) THEN
                RETURN QUERY EXECUTE format($q$
                    SELECT reasons.kind, coalesce(counts.n, 0)
                    FROM unnest(ARRAY['archived','within_period']) reasons(kind)
                    LEFT JOIN (
                        SELECT CASE WHEN r.%2$I < $1 AND NOT EXISTS (
                            SELECT FROM public.contact_identities i
                            JOIN public.channel_threads t
                              ON t.tenant_id = i.tenant_id AND t.contact_identity_id = i.id
                            WHERE i.tenant_id = r.tenant_id AND i.contact_id = r.%3$I
                              AND greatest(t.last_inbound_at, t.last_outbound_at) >= $1
                        ) THEN 'archived' ELSE 'within_period' END AS kind, count(*) AS n
                        FROM public.%1$I r GROUP BY 1
                    ) counts ON counts.kind = reasons.kind
                $q$, c.table_name, c.clock_column,
                     CASE c.table_name WHEN 'contacts' THEN 'id' ELSE 'contact_id' END)
                USING cutoff;
"""

_DRY_RUN_START = """
        CREATE OR REPLACE FUNCTION retention_dry_run(p_class_key text)
        RETURNS TABLE (verdict text, row_count bigint)
        LANGUAGE plpgsql STABLE SECURITY INVOKER AS $$
        DECLARE
            c public.retention_classes%ROWTYPE;
            cutoff timestamptz;
        BEGIN
            SELECT * INTO c FROM public.retention_classes WHERE key = p_class_key;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Unknown retention class %', p_class_key;
            END IF;
            IF EXISTS (
                SELECT FROM unnest(c.columns || ARRAY[c.purged_at_column, c.marker_column]) col
                WHERE col IS NOT NULL AND NOT EXISTS (
                    SELECT FROM pg_catalog.pg_attribute a
                    WHERE a.attrelid = to_regclass(format('public.%I', c.table_name))
                      AND a.attname = col AND a.attnum > 0 AND NOT a.attisdropped
                )
            ) THEN
                RAISE EXCEPTION 'Missing registered column for retention class %', p_class_key;
            END IF;

            cutoff := now() - make_interval(days => c.period_days);
            IF c.action = 'purge' AND c.key = 'telegram_update_payloads'
               AND c.precondition = 'telegram_update_preserved' AND c.precondition_version = 1
               AND c.table_name = 'telegram_updates' AND c.clock_column = 'received_at' THEN
                RETURN QUERY
                    SELECT reasons.kind, coalesce(counts.n, 0)
                    FROM unnest(ARRAY['purged','within_period','unprocessed','failed',
                                      'only_copy','not_cited','due']) reasons(kind)
                    LEFT JOIN (
                        SELECT v.verdict, count(*) AS n
                        FROM public.retention_telegram_update_verdicts v GROUP BY v.verdict
                    ) counts ON counts.verdict = reasons.kind;
            ELSIF c.action = 'archive' AND c.precondition IS NULL
               AND c.table_name = 'telegram_messages' AND c.clock_column = 'created_at' THEN
                RETURN QUERY
                    SELECT totals.kind, totals.n
                    FROM (
                        SELECT count(*) FILTER (WHERE created_at < cutoff) AS archived,
                               count(*) FILTER (WHERE created_at >= cutoff) AS recent
                        FROM public.telegram_messages
                    ) counts
                    CROSS JOIN LATERAL (VALUES ('archived', counts.archived),
                                               ('within_period', counts.recent)) totals(kind, n);
            ELSIF c.action = 'archive' AND c.precondition = 'telegram_non_moderator'
               AND c.precondition_version = 1 AND c.table_name = 'telegram_users'
               AND c.clock_column = 'last_seen_at' THEN
                RETURN QUERY
                    SELECT reasons.kind, coalesce(counts.n, 0)
                    FROM unnest(ARRAY['archived','within_period','moderator']) reasons(kind)
                    LEFT JOIN (
                        SELECT CASE
                            WHEN EXISTS (SELECT FROM public.moderators m
                                         WHERE m.telegram_user_id = u.id) THEN 'moderator'
                            WHEN u.last_seen_at < cutoff THEN 'archived'
                            ELSE 'within_period'
                        END AS kind, count(*) AS n
                        FROM public.telegram_users u GROUP BY 1
                    ) counts ON counts.kind = reasons.kind;
"""

_DRY_RUN_END = """            ELSE
                RAISE EXCEPTION 'Unsupported precondition or scope for retention class %', c.key;
            END IF;
        END;
        $$
    """


def downgrade() -> None:
    # EC-13: a customer's message, stop or delivery cannot be made again. The locks keep one from
    # arriving between the check and the drop. A row of `purge_events` names its class for good.
    op.execute(
        "LOCK TABLE messages, contact_consents, inbound_events, purge_events"
        " IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM messages) OR EXISTS (SELECT FROM contact_consents)
               OR EXISTS (SELECT FROM inbound_events)
               OR EXISTS (SELECT FROM purge_events WHERE class_key IN {_CLASSES}) THEN
                RAISE EXCEPTION 'customer_data_exist: the messaging tables hold customer data;'
                    ' repair forward' USING ERRCODE = 'check_violation';
            END IF;
        END $$
    """)
    _replace_dry_run("")
    op.execute(f"DELETE FROM retention_classes WHERE key IN {_CLASSES}")
    for name in (
        "record_consent",
        "remove_label",
        "apply_label",
        "add_note",
        "apply_status",
        "accept_outbound",
        "enqueue_outbound",
        "set_conversation_status",
        "take_conversation",
        "assign_conversation",
        "ensure_open_conversation",
        "resolve_channel_account",
    ):
        op.execute(f"DROP FUNCTION {name}")
    for view in _VIEWS:
        op.execute(f"DROP VIEW {view}")
    op.execute("ALTER TABLE outbound_messages DROP CONSTRAINT outbound_messages_reply_to_fkey")
    for table in _TABLES:
        op.execute(f"DROP TABLE {table}")
    for name in ("delivery_rank", "contact_identity_hash", "assert_member", "assert_tenant"):
        op.execute(f"DROP FUNCTION {name}")
