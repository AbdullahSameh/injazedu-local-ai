"""CM-M3: the unified inbox. Who has a conversation, since when a customer waits, everything of a
conversation in one order, what one person was shown, marked documents, and a reply that a person
may cancel while it waits.

`specs/024-cm-m3-unified-inbox/data-model.md`; D-CM-83…D-CM-117. It adds one table and changes
eight, with one feature, six permissions, eight functions and one class of retention. No
`SECURITY DEFINER` function, and nothing is purged.

The default ACL gives `ai_app` and `ai_control` every right on a new table, so all of it is taken
back and data-model §8 is given: a dated exception in
docs/plan/platform/multi-tenant-architecture.md §5 rule 3. `ai_control` may now change four columns
of a reply, and the trigger `cancelled_is_the_end` lets it do one thing with them.
"""

from types import ModuleType

from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

_EVENT_KINDS = (
    "'opened', 'reopened', 'message_received', 'message_sent', 'assigned', 'status_changed',"
    " 'note_added', 'label_applied', 'label_removed', 'consent_recorded'"
)
_NEW_EVENT_KINDS = "'reply_cancelled', 'document_marked', 'mark_cleared'"
_COLORS = "'gray', 'red', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink'"
_CAPABILITIES = (
    "('inbox.view', 'inbox.reply', 'inbox.assign', 'inbox.agreements', 'inbox.marked_documents',"
    " 'inbox.manage')"
)
_VIEWS = ("conversation_timeline", "conversation_waiting", "conversation_holder")

# data-model §8. The mark is a person's: the worker neither sets nor changes it.
_MARK = "sensitive_kind, marked_by_user_id, marked_at"
_WORKERS_FILE_COLUMNS = (
    "tenant_id, message_id, provider_media_id, mime_type, size_bytes, sha256, storage_key,"
    " download_state, attempts, last_error, file_name, created_at, not_before, claimed_at"
)
_CANCELLING = "send_state, finished_at, waiting_rule, waiting_since"
_FUNCTIONS = (
    "inbox_pulse(bigint, bigint, bigint)",
    "conversations_new_for(bigint, bigint)",
    "take_stop_back(bigint, bigint, bigint, bigint)",
    "mark_conversation_read(bigint, bigint, bigint, bigint)",
    "mark_document(bigint, bigint, text, bigint)",
    "cancel_outbound(bigint, bigint, bigint)",
    "reply_to_conversation(bigint, bigint, bigint, boolean, uuid, text, text, text, bigint, jsonb,"
    " text, text, bigint, text, bigint)",
)


def upgrade() -> None:
    _create_reads()
    _change_tables()
    _create_views()
    _create_cancelling_rule()
    _create_answering()
    _create_marks()
    _change_stops()
    _create_stop_back()
    _create_news()
    _register_catalogue()
    _register_retention()
    _set_privileges()


def _earlier(revision: str) -> ModuleType:
    """What an earlier revision wrote, so that its text is in one place only."""
    script = op.get_context().script
    assert script is not None
    return script.get_revision(revision).module


def _create_reads() -> None:
    op.execute("""
        CREATE TABLE conversation_reads (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            conversation_id bigint NOT NULL,
            user_id bigint NOT NULL REFERENCES users(id),
            last_message_id bigint NOT NULL,
            seen_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_conversation_read UNIQUE (tenant_id, conversation_id, user_id),
            FOREIGN KEY (tenant_id, conversation_id) REFERENCES conversations (tenant_id, id),
            FOREIGN KEY (tenant_id, last_message_id) REFERENCES messages (tenant_id, id)
        )
    """)


def _change_tables() -> None:
    # D-CM-113, F191: when a message could be seen. Two steps, so that those of before stay empty.
    # The clock and not `now()`: a delivery with many messages is one transaction.
    op.execute("ALTER TABLE messages ADD COLUMN stored_at timestamptz")
    op.execute("ALTER TABLE messages ALTER COLUMN stored_at SET DEFAULT clock_timestamp()")
    op.execute("""
        ALTER TABLE message_attachments
            ADD COLUMN sensitive_kind text
                CHECK (sensitive_kind IN ('identity_document', 'payment_receipt')),
            ADD COLUMN marked_by_user_id bigint REFERENCES users(id),
            ADD COLUMN marked_at timestamptz,
            ADD CONSTRAINT ck_attachment_mark
                CHECK (num_nonnulls(sensitive_kind, marked_by_user_id, marked_at) IN (0, 3))
    """)
    # News Q3: replies that ended without an event, and deliveries that failed.
    op.execute("""
        CREATE INDEX ix_outbound_ended ON outbound_messages (tenant_id, finished_at)
        WHERE send_state IN ('rejected', 'blocked', 'unknown', 'cancelled')
    """)
    op.execute("""
        CREATE INDEX ix_status_failed ON message_status_events (tenant_id, id)
        WHERE status = 'failed'
    """)
    _name_event_kinds(f"{_EVENT_KINDS}, {_NEW_EVENT_KINDS}")
    _name_consent_actions("'opt_in', 'opt_out', 'cleared'")
    # Both tables are empty: no page has written into them yet.
    op.execute(f"""
        ALTER TABLE labels
            ADD CONSTRAINT labels_name_check CHECK (char_length(name) BETWEEN 1 AND 40),
            ADD CONSTRAINT labels_color_check CHECK (color IN ({_COLORS}))
    """)
    op.execute("""
        ALTER TABLE quick_replies
            ADD CONSTRAINT quick_replies_title_check CHECK (char_length(title) BETWEEN 1 AND 80),
            ADD CONSTRAINT quick_replies_body_check CHECK (char_length(body) BETWEEN 1 AND 4096)
    """)


def _name_event_kinds(kinds: str) -> None:
    op.execute(f"""
        ALTER TABLE conversation_events DROP CONSTRAINT conversation_events_kind_check,
            ADD CONSTRAINT conversation_events_kind_check CHECK (kind IN ({kinds}))
    """)


def _name_consent_actions(actions: str) -> None:
    op.execute(f"""
        ALTER TABLE contact_consents DROP CONSTRAINT contact_consents_action_check,
            ADD CONSTRAINT contact_consents_action_check CHECK (action IN ({actions}))
    """)


def _create_views() -> None:
    # FR-1620, D-CM-100: the one definition of who has a conversation. Nobody has a resolved one,
    # and nobody who left, is not active any more or may no longer reply has any.
    op.execute("""
        CREATE VIEW conversation_holder WITH (security_invoker = true) AS
        SELECT c.tenant_id, c.id AS conversation_id, m.user_id AS holder_user_id
        FROM conversations c
        LEFT JOIN tenant_member_capabilities m
          ON m.tenant_id = c.tenant_id AND m.user_id = c.assignee_user_id
         AND m.capability_key = 'inbox.reply' AND c.status <> 'resolved'
    """)
    # FR-1606, EC-7: since the first message that was stored after a person's last answer. What was
    # refused, cancelled or not delivered is no answer, and the system's own messages are none
    # either. A message of before this revision has only the time when its delivery arrived (F191).
    op.execute("""
        CREATE VIEW conversation_waiting WITH (security_invoker = true) AS
        SELECT c.tenant_id, c.id AS conversation_id, waiting.waits_since
        FROM conversations c
        LEFT JOIN LATERAL (
            SELECT max(o.created_at) AS answered_at FROM outbound_messages o
            WHERE o.tenant_id = c.tenant_id AND o.conversation_id = c.id AND o.origin = 'agent'
              AND o.send_state IN ('queued', 'sending', 'accepted', 'unknown')
              AND o.delivery_state <> 'failed'
        ) answered ON true
        LEFT JOIN LATERAL (
            SELECT min(m.provider_ts) AS waits_since FROM messages m
            WHERE m.tenant_id = c.tenant_id AND m.conversation_id = c.id
              AND m.direction = 'in' AND m.kind <> 'reaction'
              AND coalesce(m.stored_at, m.received_at)
                  > coalesce(answered.answered_at, '-infinity')
        ) waiting ON true
        WHERE c.status = 'open'
    """)
    # FR-1611. A reply of ours is shown as the reply, with its state, and not a second time as the
    # message that it became. Order by `at`, `item`, `item_id`.
    op.execute("""
        CREATE VIEW conversation_timeline WITH (security_invoker = true) AS
        SELECT m.tenant_id, m.conversation_id, m.provider_ts AS at, 'message'::text AS item,
               m.id AS item_id
        FROM messages m WHERE m.outbound_message_id IS NULL
        UNION ALL
        SELECT o.tenant_id, o.conversation_id, o.created_at, 'reply', o.id
        FROM outbound_messages o
        UNION ALL
        SELECT n.tenant_id, n.conversation_id, n.created_at, 'note', n.id
        FROM conversation_notes n
        UNION ALL
        SELECT e.tenant_id, e.conversation_id, e.occurred_at, 'event', e.id
        FROM conversation_events e
        WHERE e.kind NOT IN ('message_received', 'message_sent', 'note_added')
    """)


def _create_cancelling_rule() -> None:
    """Data-model §5, D-CM-98: `queued` again after "not confirmed" would send a message twice, so
    the right on the four columns alone would be too wide."""
    op.execute("""
        CREATE FUNCTION cancelled_is_the_end() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.send_state <> OLD.send_state
               AND (OLD.send_state = 'cancelled'
                    OR (NEW.send_state = 'cancelled' AND OLD.send_state <> 'queued')) THEN
                RAISE EXCEPTION 'only_a_waiting_reply_is_cancelled'
                    USING ERRCODE = 'check_violation';
            END IF;
            IF current_user = 'ai_control' AND NOT (
                OLD.send_state = 'queued' AND NEW.send_state = 'cancelled'
                AND NEW.finished_at IS NOT NULL
                AND NEW.waiting_rule IS NULL AND NEW.waiting_since IS NULL) THEN
                RAISE EXCEPTION 'panel_may_only_cancel' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER cancelled_is_the_end BEFORE UPDATE ON outbound_messages
        FOR EACH ROW EXECUTE FUNCTION cancelled_is_the_end()
    """)


def _create_answering() -> None:
    # FR-1620: a conversation is refused only to somebody else while somebody has it. `0019` asked
    # the column, which still names who left.
    op.execute("""
        CREATE OR REPLACE FUNCTION take_conversation(
            p_tenant_id bigint, p_conversation_id bigint, p_actor_user_id bigint)
        RETURNS boolean LANGUAGE plpgsql AS $$
        DECLARE
            holder bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM FROM conversations
            WHERE tenant_id = p_tenant_id AND id = p_conversation_id FOR UPDATE;
            SELECT holder_user_id INTO holder FROM conversation_holder
            WHERE tenant_id = p_tenant_id AND conversation_id = p_conversation_id;
            IF holder <> p_actor_user_id THEN
                RAISE EXCEPTION 'already_assigned';
            END IF;
            RETURN assign_conversation(p_tenant_id, p_conversation_id, p_actor_user_id,
                                       p_actor_user_id);
        END $$
    """)
    # Together T2, in its order. The lock makes a second person wait, and then see who was first.
    op.execute("""
        CREATE FUNCTION reply_to_conversation(
            p_tenant_id bigint, p_conversation_id bigint, p_actor_user_id bigint,
            p_for_others boolean, p_client_request_id uuid, p_purpose text, p_kind text,
            p_body text DEFAULT NULL, p_message_template_id bigint DEFAULT NULL,
            p_template_params jsonb DEFAULT NULL, p_media_storage_key text DEFAULT NULL,
            p_media_mime_type text DEFAULT NULL, p_reply_to_message_id bigint DEFAULT NULL,
            p_media_file_name text DEFAULT NULL, p_media_size_bytes bigint DEFAULT NULL)
        RETURNS bigint LANGUAGE plpgsql AS $$
        DECLARE
            before text;
            holder bigint;
            stored outbound_messages%ROWTYPE;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            SELECT status INTO before FROM conversations
            WHERE tenant_id = p_tenant_id AND id = p_conversation_id FOR UPDATE;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'conversation_not_found';
            END IF;
            SELECT * INTO stored FROM outbound_messages
            WHERE tenant_id = p_tenant_id AND client_request_id = p_client_request_id;
            IF FOUND THEN
                IF stored.conversation_id <> p_conversation_id
                   OR stored.author_user_id IS DISTINCT FROM p_actor_user_id THEN
                    RAISE EXCEPTION 'client_request_reused';
                END IF;
                RETURN stored.id;
            END IF;

            SELECT holder_user_id INTO holder FROM conversation_holder
            WHERE tenant_id = p_tenant_id AND conversation_id = p_conversation_id;
            IF holder <> p_actor_user_id AND p_for_others IS NOT TRUE THEN
                RAISE EXCEPTION 'already_assigned';
            END IF;
            IF p_reply_to_message_id IS NOT NULL AND NOT EXISTS (
                SELECT FROM messages WHERE tenant_id = p_tenant_id AND id = p_reply_to_message_id
                                       AND conversation_id = p_conversation_id) THEN
                RAISE EXCEPTION 'message_not_here';
            END IF;
            IF before = 'resolved' THEN
                PERFORM set_conversation_status(p_tenant_id, p_conversation_id, 'open',
                                                p_actor_user_id);
            END IF;
            IF holder IS NULL THEN
                PERFORM assign_conversation(p_tenant_id, p_conversation_id, p_actor_user_id,
                                            p_actor_user_id);
            END IF;
            RETURN enqueue_outbound(
                p_tenant_id, p_conversation_id, p_client_request_id, 'agent', p_actor_user_id,
                p_purpose, p_kind, p_body, p_message_template_id, p_template_params,
                p_media_storage_key, p_media_mime_type, p_reply_to_message_id, p_media_file_name,
                p_media_size_bytes);
        END $$
    """)
    # Together C. The sender takes a reply out of `queued` as well, and one of the two finds it. Who
    # may cancel is asked here, because no later step could make it good.
    op.execute("""
        CREATE FUNCTION cancel_outbound(
            p_tenant_id bigint, p_outbound_id bigint, p_actor_user_id bigint)
        RETURNS boolean LANGUAGE plpgsql AS $$
        DECLARE
            conversation bigint;
            author bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            SELECT conversation_id, author_user_id INTO conversation, author FROM outbound_messages
            WHERE tenant_id = p_tenant_id AND id = p_outbound_id AND origin = 'agent';
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            IF NOT EXISTS (
                SELECT FROM tenant_member_capabilities
                WHERE tenant_id = p_tenant_id AND user_id = p_actor_user_id
                  AND (capability_key = 'inbox.assign'
                       OR (capability_key = 'inbox.reply' AND author = p_actor_user_id))) THEN
                RAISE EXCEPTION 'not_allowed';
            END IF;
            UPDATE outbound_messages
            SET send_state = 'cancelled', finished_at = now(), waiting_rule = NULL,
                waiting_since = NULL
            WHERE tenant_id = p_tenant_id AND id = p_outbound_id AND send_state = 'queued';
            IF NOT FOUND THEN
                RETURN false;
            END IF;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (p_tenant_id, conversation, 'reply_cancelled', 'user', p_actor_user_id,
                    jsonb_build_object('outbound_id', p_outbound_id), now());
            RETURN true;
        END $$
    """)


def _create_marks() -> None:
    # Files M1, M6. Who may clear or change one is the panel's question.
    op.execute("""
        CREATE FUNCTION mark_document(
            p_tenant_id bigint, p_attachment_id bigint, p_kind text, p_actor_user_id bigint)
        RETURNS boolean LANGUAGE plpgsql AS $$
        DECLARE
            before text;
            conversation bigint;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            SELECT a.sensitive_kind, m.conversation_id INTO before, conversation
            FROM message_attachments a
            JOIN messages m ON m.tenant_id = a.tenant_id AND m.id = a.message_id
            WHERE a.tenant_id = p_tenant_id AND a.id = p_attachment_id AND m.direction = 'in'
            FOR UPDATE OF a;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'document_not_found';
            END IF;
            IF before IS NOT DISTINCT FROM p_kind THEN
                RETURN false;
            END IF;
            UPDATE message_attachments
            SET sensitive_kind = p_kind,
                marked_by_user_id = CASE WHEN p_kind IS NOT NULL THEN p_actor_user_id END,
                marked_at = CASE WHEN p_kind IS NOT NULL THEN now() END
            WHERE tenant_id = p_tenant_id AND id = p_attachment_id;
            INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind,
                                             actor_user_id, payload, occurred_at)
            VALUES (p_tenant_id, conversation,
                    CASE WHEN p_kind IS NULL THEN 'mark_cleared' ELSE 'document_marked' END,
                    'user', p_actor_user_id,
                    jsonb_strip_nulls(jsonb_build_object('attachment_id', p_attachment_id,
                                                         'document_kind', p_kind)), now());
            RETURN true;
        END $$
    """)


def _change_stops() -> None:
    """D-CM-104, D-CM-115. `0022`'s definition of who a person is and of what counts, in a function
    of its own, because taking a stop back has to know which stops there are, and the page has to
    say how one came about. A stop that was taken back counts for the person, like the stop."""
    op.execute("""
        CREATE FUNCTION contact_consent_history(
            p_tenant_id bigint, p_contact_id bigint, p_channel_account_id bigint)
        RETURNS TABLE (id bigint, purpose text, action text, occurred_at timestamptz, source text,
                       evidence_ref text, recorded_by_user_id bigint)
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
            )
            -- Marketing: agreed to on this number by this contact. A stop is the person's.
            SELECT c.id, c.purpose, c.action, c.occurred_at, c.source, c.evidence_ref,
                   c.recorded_by_user_id
            FROM contact_consents c JOIN person USING (contact_id)
            WHERE c.tenant_id = p_tenant_id
              AND (c.purpose <> 'marketing' OR c.action IN ('opt_out', 'cleared')
                   OR (c.contact_id = p_contact_id
                       AND c.channel_account_id = p_channel_account_id))
        $$
    """)
    op.execute("""
        CREATE OR REPLACE FUNCTION contact_consent_state(
            p_tenant_id bigint, p_contact_id bigint, p_channel_account_id bigint)
        RETURNS TABLE (purpose text, action text, occurred_at timestamptz)
        LANGUAGE sql STABLE AS $$
            SELECT DISTINCT ON (k.purpose) k.purpose, k.action, k.occurred_at
            FROM contact_consent_history(p_tenant_id, p_contact_id, p_channel_account_id) k
            ORDER BY k.purpose, k.occurred_at DESC, k.id DESC
        $$
    """)


def _create_stop_back() -> None:
    # Together O4. What stands is every stop since the last word that was none. `cleared` has the
    # time of the mistake and not of today: a stop that the customer wrote meanwhile, and that
    # arrives later, still holds.
    op.execute("""
        CREATE FUNCTION take_stop_back(
            p_tenant_id bigint, p_conversation_id bigint, p_message_id bigint,
            p_actor_user_id bigint)
        RETURNS text LANGUAGE plpgsql AS $$
        DECLARE
            person bigint;
            account bigint;
            said timestamptz;
            word text := 'message:' || p_message_id;
            mistakes text[];
            silenced_at timestamptz;
            named boolean;
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_actor_user_id);
            SELECT i.contact_id, t.channel_account_id, m.provider_ts INTO person, account, said
            FROM conversations c
            JOIN messages m ON m.tenant_id = c.tenant_id AND m.conversation_id = c.id
             AND m.id = p_message_id AND m.direction = 'in' AND m.kind <> 'reaction'
            JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
            JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
            WHERE c.tenant_id = p_tenant_id AND c.id = p_conversation_id FOR UPDATE OF c;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'message_not_here';
            END IF;

            WITH history AS (
                SELECT * FROM contact_consent_history(p_tenant_id, person, account)
            ), standing AS (
                SELECT h.purpose, max(h.occurred_at) AS stopped_at,
                       bool_or(h.source = 'agent' AND h.evidence_ref = word) AS mistaken,
                       bool_and(h.source = 'agent' AND h.evidence_ref = word) AS only_mistaken
                FROM history h
                WHERE h.action = 'opt_out' AND NOT EXISTS (
                    SELECT FROM history later
                    WHERE later.purpose = h.purpose AND later.action <> 'opt_out'
                      AND (later.occurred_at, later.id) > (h.occurred_at, h.id))
                GROUP BY h.purpose
            )
            SELECT array_agg(purpose ORDER BY purpose) FILTER (WHERE only_mistaken),
                   coalesce(bool_or(mistaken), false),
                   max(stopped_at) FILTER (WHERE purpose <> 'marketing')
            INTO mistakes, named, silenced_at FROM standing;

            IF mistakes IS NOT NULL THEN
                PERFORM record_consent(p_tenant_id, person, account, purpose, 'cleared', 'agent',
                                       word, said, p_actor_user_id, p_conversation_id)
                FROM unnest(mistakes) purpose;
                RETURN 'mistake';
            ELSIF named THEN
                -- Another stop stands beside the mistaken one, so nothing would end.
                RAISE EXCEPTION 'not_after_the_stop';
            ELSIF silenced_at IS NULL THEN
                -- Nothing is stopped, or only offers: those need an agreement (O5).
                RAISE EXCEPTION 'no_stop';
            ELSIF said <= silenced_at THEN
                RAISE EXCEPTION 'not_after_the_stop';
            END IF;
            PERFORM record_consent(p_tenant_id, person, account, purpose, 'opt_in', 'agent', word,
                                   said, p_actor_user_id, p_conversation_id)
            FROM unnest(ARRAY['service', 'utility']) purpose;
            RETURN 'asked';
        END $$
    """)


def _create_news() -> None:
    # Together R. No event: what a person has read is theirs.
    op.execute("""
        CREATE FUNCTION mark_conversation_read(
            p_tenant_id bigint, p_conversation_id bigint, p_user_id bigint, p_message_id bigint)
        RETURNS void LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_user_id);
            INSERT INTO conversation_reads (tenant_id, conversation_id, user_id, last_message_id)
            SELECT m.tenant_id, m.conversation_id, p_user_id, m.id FROM messages m
            WHERE m.tenant_id = p_tenant_id AND m.conversation_id = p_conversation_id
              AND m.id = p_message_id
            ON CONFLICT ON CONSTRAINT uq_conversation_read DO UPDATE
            SET last_message_id = excluded.last_message_id, seen_at = now()
            WHERE conversation_reads.last_message_id < excluded.last_message_id;
        END $$
    """)
    op.execute("""
        CREATE FUNCTION conversations_new_for(p_tenant_id bigint, p_user_id bigint)
        RETURNS TABLE (conversation_id bigint) LANGUAGE plpgsql STABLE AS $$
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            PERFORM assert_member(p_tenant_id, p_user_id);
            RETURN QUERY
                SELECT c.id FROM conversations c
                LEFT JOIN conversation_reads r
                  ON r.tenant_id = c.tenant_id AND r.conversation_id = c.id
                 AND r.user_id = p_user_id
                WHERE c.tenant_id = p_tenant_id AND c.status <> 'resolved' AND EXISTS (
                    SELECT FROM messages m
                    WHERE m.tenant_id = c.tenant_id AND m.conversation_id = c.id
                      AND m.direction = 'in' AND m.kind <> 'reaction'
                      AND m.id > coalesce(r.last_message_id, 0));
        END $$
    """)
    # News Q3. The last twenty and not only the last one: a transaction that began first may end
    # last, and its row would then be missed.
    op.execute("""
        CREATE FUNCTION inbox_pulse(p_tenant_id bigint, p_user_id bigint, p_conversation_id bigint)
        RETURNS TABLE (list_mark text, conversation_mark text, new_count bigint)
        LANGUAGE plpgsql STABLE AS $$
        BEGIN
            PERFORM assert_tenant(p_tenant_id);
            SELECT count(*) INTO new_count
            FROM conversations_new_for(p_tenant_id, p_user_id) n
            JOIN conversation_holder h
              ON h.tenant_id = p_tenant_id AND h.conversation_id = n.conversation_id
            WHERE h.holder_user_id IS NULL OR h.holder_user_id = p_user_id;

            SELECT md5(jsonb_build_array(
                new_count,
                ARRAY(SELECT id FROM messages WHERE tenant_id = p_tenant_id
                      ORDER BY id DESC LIMIT 20),
                ARRAY(SELECT id FROM outbound_messages WHERE tenant_id = p_tenant_id
                      ORDER BY id DESC LIMIT 20),
                ARRAY(SELECT id FROM conversation_events WHERE tenant_id = p_tenant_id
                      ORDER BY id DESC LIMIT 20),
                ARRAY(SELECT id FROM message_status_events
                      WHERE tenant_id = p_tenant_id AND status = 'failed'
                      ORDER BY id DESC LIMIT 20),
                ARRAY(SELECT id FROM outbound_messages
                      WHERE tenant_id = p_tenant_id
                        AND send_state IN ('rejected', 'blocked', 'unknown', 'cancelled')
                      ORDER BY finished_at DESC, id DESC LIMIT 20),
                ARRAY(SELECT id FROM outbound_messages
                      WHERE tenant_id = p_tenant_id AND send_state = 'queued'
                        AND waiting_since IS NOT NULL
                      ORDER BY waiting_since DESC, id DESC LIMIT 20)
            )::text) INTO list_mark;

            SELECT md5(jsonb_build_array(
                (SELECT jsonb_build_array(count(*), max(m.id)) FROM messages m
                 WHERE m.tenant_id = c.tenant_id AND m.conversation_id = c.id),
                (SELECT jsonb_build_array(count(*), max(e.id)) FROM conversation_events e
                 WHERE e.tenant_id = c.tenant_id AND e.conversation_id = c.id),
                (SELECT max(n.id) FROM conversation_notes n
                 WHERE n.tenant_id = c.tenant_id AND n.conversation_id = c.id),
                (SELECT jsonb_agg(jsonb_build_array(o.id, o.send_state, o.delivery_state,
                                                    o.waiting_rule) ORDER BY o.id)
                 FROM outbound_messages o
                 WHERE o.tenant_id = c.tenant_id AND o.conversation_id = c.id),
                (SELECT jsonb_agg(jsonb_build_array(a.id, a.download_state, a.sensitive_kind)
                                  ORDER BY a.id)
                 FROM messages m JOIN message_attachments a
                   ON a.tenant_id = m.tenant_id AND a.message_id = m.id
                 WHERE m.tenant_id = c.tenant_id AND m.conversation_id = c.id),
                h.holder_user_id,
                (SELECT jsonb_build_array(
                            w.status, a.status, a.sending_enabled, y.account_in_use,
                            y.account_confirmed, y.number_confirmed, y.account_blocked,
                            y.number_blocked)
                 FROM channel_accounts a JOIN tenants w ON w.id = a.tenant_id
                 LEFT JOIN channel_readiness y
                   ON y.tenant_id = a.tenant_id AND y.channel_account_id = a.id
                 WHERE a.tenant_id = t.tenant_id AND a.id = t.channel_account_id),
                (SELECT jsonb_agg(jsonb_build_array(s.purpose, s.action, s.occurred_at)
                                  ORDER BY s.purpose)
                 FROM contact_consent_state(i.tenant_id, i.contact_id, t.channel_account_id) s)
            )::text) INTO conversation_mark
            FROM conversations c
            JOIN conversation_holder h ON h.tenant_id = c.tenant_id AND h.conversation_id = c.id
            JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
            JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
            WHERE c.tenant_id = p_tenant_id AND c.id = p_conversation_id;
            RETURN NEXT;
        END $$
    """)


def _register_retention() -> None:
    """FR-1639, data-model §7: a marked file leaves the ordinary class and gets its own. Both are
    counted only. The period decides nothing about G21."""
    op.execute(
        "UPDATE retention_classes SET precondition_version = 2 WHERE key = 'channel_message_files'"
    )
    op.execute("""
        INSERT INTO retention_classes (
            key, plan_row, category, action, table_name, columns, purged_at_column, clock_column,
            period_days, precondition, precondition_version, enabled_at
        ) VALUES
            ('channel_marked_files', '7a', 'media', 'archive', 'message_attachments',
             ARRAY['storage_key','file_name'], NULL, 'created_at', 365,
             'marked_message_conversation_closed', 1, now())
    """)
    _earlier("0022")._replace_dry_run(_FILES_BRANCH)


_FILES_BRANCH = """            ELSIF c.action = 'archive'
               AND (c.precondition, c.precondition_version) IN (
                   ('message_conversation_closed', 2), ('marked_message_conversation_closed', 1))
               AND c.table_name = 'message_attachments' AND c.clock_column = 'created_at' THEN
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
                        WHERE (r.sensitive_kind IS NOT NULL)
                            = (c.precondition = 'marked_message_conversation_closed')
                        GROUP BY 1
                    ) counts ON counts.kind = reasons.kind;
"""


def _register_catalogue() -> None:
    op.execute("""
        INSERT INTO features (key, label, registered_by, sort_order)
        VALUES ('inbox', 'Inbox', 'CM-M3', 40)
    """)
    op.execute("""
        INSERT INTO tenant_features (tenant_id, feature_key, enabled) VALUES (1, 'inbox', true)
    """)
    op.execute("""
        INSERT INTO capabilities
            (key, label, is_governance, registered_by, sort_order, group_label, feature_key)
        SELECT key, label, false, 'CM-M3', sort_order, 'Inbox', 'inbox'
        FROM (VALUES
            ('inbox.view', 'See conversations, phone numbers and files', 250),
            ('inbox.reply', 'Reply, and work in own and free conversations', 260),
            ('inbox.assign', 'Assign to others, and act in their conversations', 270),
            ('inbox.agreements', 'Take back a stop, and record an agreement to offers', 280),
            ('inbox.marked_documents', 'Open every marked document, and remove marks', 290),
            ('inbox.manage', 'Manage labels and quick replies', 300)
        ) AS new (key, label, sort_order)
    """)
    op.execute("""
        INSERT INTO capability_roles (capability_key, role, default_granted)
        SELECT key, 'admin', true FROM capabilities WHERE feature_key = 'inbox'
        UNION ALL VALUES ('inbox.view', 'agent', true), ('inbox.reply', 'agent', true)
    """)
    # The roles that exist already and still come from a template. A role that an organisation made
    # itself gets nothing that nobody gave it.
    op.execute(f"""
        INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
        SELECT r.tenant_id, r.id, d.capability_key
        FROM tenant_roles r JOIN capability_roles d ON d.role = r.template AND d.default_granted
        WHERE d.capability_key IN {_CAPABILITIES}
    """)


def _set_privileges() -> None:
    op.execute("REVOKE ALL ON conversation_reads FROM ai_app, ai_control")
    op.execute("GRANT SELECT ON conversation_reads TO ai_app")
    op.execute("""
        GRANT SELECT, INSERT, UPDATE (last_message_id, seen_at) ON conversation_reads TO ai_control
    """)
    op.execute(f"REVOKE ALL ON {', '.join(_VIEWS)} FROM ai_app, ai_control")
    op.execute(f"GRANT SELECT ON {', '.join(_VIEWS)} TO ai_app, ai_control")
    op.execute(f"GRANT UPDATE ({_MARK}) ON message_attachments TO ai_control")
    op.execute("REVOKE INSERT, UPDATE ON message_attachments FROM ai_app")
    op.execute(f"""
        GRANT INSERT ({_WORKERS_FILE_COLUMNS}), UPDATE ({_WORKERS_FILE_COLUMNS})
        ON message_attachments TO ai_app
    """)
    op.execute(f"GRANT UPDATE ({_CANCELLING}) ON outbound_messages TO ai_control")


def downgrade() -> None:
    # FR-1657. `0022` does not know a mark, a reply that a person cancelled or a stop taken back,
    # and none of them can be made again. The locks keep one from arriving between check and drop.
    op.execute(
        "LOCK TABLE messages, message_attachments, outbound_messages, contact_consents,"
        " conversation_events, purge_events IN ACCESS EXCLUSIVE MODE"
    )
    op.execute(f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM message_attachments WHERE sensitive_kind IS NOT NULL)
               OR EXISTS (SELECT FROM outbound_messages
                          WHERE send_state = 'cancelled' AND origin = 'agent')
               OR EXISTS (SELECT FROM contact_consents WHERE action = 'cleared')
               OR EXISTS (SELECT FROM conversation_events WHERE kind IN ({_NEW_EVENT_KINDS}))
               OR EXISTS (SELECT FROM purge_events WHERE class_key = 'channel_marked_files') THEN
                RAISE EXCEPTION 'inbox_in_use: a marked document, a cancelled reply or a stop taken'
                    ' back exists; switch the feature off, or repair forward'
                    USING ERRCODE = 'check_violation';
            END IF;
        END $$
    """)
    # Before the columns go, so that no right stays behind in the catalogue.
    op.execute(f"REVOKE UPDATE ({_CANCELLING}) ON outbound_messages FROM ai_control")
    op.execute(f"""
        REVOKE INSERT ({_WORKERS_FILE_COLUMNS}), UPDATE ({_WORKERS_FILE_COLUMNS})
        ON message_attachments FROM ai_app
    """)
    op.execute("GRANT INSERT, UPDATE ON message_attachments TO ai_app")
    op.execute(f"REVOKE UPDATE ({_MARK}) ON message_attachments FROM ai_control")

    op.execute(f"DELETE FROM tenant_role_capabilities WHERE capability_key IN {_CAPABILITIES}")
    op.execute(f"DELETE FROM capability_roles WHERE capability_key IN {_CAPABILITIES}")
    op.execute(f"DELETE FROM capabilities WHERE key IN {_CAPABILITIES}")
    op.execute("DELETE FROM tenant_features WHERE feature_key = 'inbox'")
    op.execute("DELETE FROM features WHERE key = 'inbox'")

    _earlier("0022")._replace_dry_run(_earlier("0022")._FILES_BRANCH)
    op.execute("DELETE FROM retention_classes WHERE key = 'channel_marked_files'")
    op.execute(
        "UPDATE retention_classes SET precondition_version = 1 WHERE key = 'channel_message_files'"
    )

    for function in _FUNCTIONS:
        op.execute(f"DROP FUNCTION {function}")
    op.execute(_STATE_0022)
    op.execute("DROP FUNCTION contact_consent_history(bigint, bigint, bigint)")
    op.execute(_TAKE_0019)
    op.execute("DROP TRIGGER cancelled_is_the_end ON outbound_messages")
    op.execute("DROP FUNCTION cancelled_is_the_end()")
    for view in _VIEWS:
        op.execute(f"DROP VIEW {view}")

    op.execute("""
        ALTER TABLE quick_replies DROP CONSTRAINT quick_replies_title_check,
            DROP CONSTRAINT quick_replies_body_check
    """)
    op.execute("""
        ALTER TABLE labels DROP CONSTRAINT labels_name_check, DROP CONSTRAINT labels_color_check
    """)
    _name_consent_actions("'opt_in', 'opt_out'")
    _name_event_kinds(_EVENT_KINDS)
    op.execute("DROP INDEX ix_status_failed")
    op.execute("DROP INDEX ix_outbound_ended")
    op.execute("""
        ALTER TABLE message_attachments DROP CONSTRAINT ck_attachment_mark,
            DROP COLUMN marked_at, DROP COLUMN marked_by_user_id, DROP COLUMN sensitive_kind
    """)
    op.execute("ALTER TABLE messages DROP COLUMN stored_at")
    op.execute("DROP TABLE conversation_reads")


# What `0022` and `0019` wrote, word for word, for the way back.
_STATE_0022 = """
        CREATE OR REPLACE FUNCTION contact_consent_state(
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
"""
_TAKE_0019 = """
        CREATE OR REPLACE FUNCTION take_conversation(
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
"""
