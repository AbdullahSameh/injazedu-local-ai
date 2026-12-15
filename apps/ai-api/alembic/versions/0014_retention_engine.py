"""PF-M6b retention registry and audited payload removal. All classes arrive unapproved.

Revision ID: 0014
Revises: 0013

The cluster role is provisioned separately (MTD-16/17). This revision narrows the
default ACLs for the registry and audit record, and UPDATE on telegram_updates.
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

# FR-716: additions to telegram_updates need an explicit privilege decision.
_RUNTIME_COLUMNS = (
    "id, bot_id, update_id, update_type, chat_id, received_at, processed_at, process_error"
)


def _check_role(conn: sa.Connection, role: str = "ai_retention") -> None:
    ready = conn.scalar(
        sa.text("""
            SELECT NOT r.rolcanlogin
               AND pg_has_role('ai_migrator', r.oid, 'MEMBER')
               AND pg_has_role('ai_migrator', r.oid, 'SET')
               AND NOT EXISTS (
                   SELECT FROM pg_auth_members m
                   WHERE m.roleid = r.oid AND m.member <> 'ai_migrator'::regrole
               )
               AND has_schema_privilege(r.oid, 'public', 'USAGE')
               AND has_schema_privilege(r.oid, 'public', 'CREATE')
            FROM pg_roles r WHERE r.rolname = :role
        """),
        {"role": role},
    )
    if not ready:
        raise RuntimeError(
            f"0014 requires {role} NOLOGIN with schema rights and only ai_migrator as member. "
            "Run make retention-role in development or scripts/prod/retention-role.sh "
            "in production (PF-M6b quickstart §2)."
        )


def upgrade() -> None:
    _check_role(op.get_bind())
    _create_registry()
    _create_events()
    op.execute("ALTER TABLE telegram_updates ALTER COLUMN payload DROP NOT NULL")
    op.create_check_constraint(
        "ck_telegram_updates_payload_purged",
        "telegram_updates",
        "payload IS NOT NULL OR payload_purged_at IS NOT NULL",
    )
    op.create_index("ix_telegram_messages_source_update", "telegram_messages", ["source_update_id"])
    _grant_privileges()
    _create_verdicts()
    _create_dry_run()
    _create_purge()


def _create_registry() -> None:
    op.execute("""
        CREATE FUNCTION retention_scope_sha256(
            p_action text, p_table text, p_columns text[], p_purged_at text,
            p_marker text, p_clock text, p_days integer, p_precondition text, p_version integer
        ) RETURNS text LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
            SELECT encode(sha256(convert_to(
                'v1|' || p_action || '|' || p_table || '|' ||
                (SELECT string_agg(col, ',' ORDER BY col COLLATE "C")
                   FROM unnest(p_columns) AS cols(col)) || '|' ||
                coalesce(p_purged_at, '') || '|' || coalesce(p_marker, '') || '|' ||
                p_clock || '|' || p_days::text || '|' || coalesce(p_precondition, '') || '|' ||
                coalesce(p_version::text, ''), 'UTF8')), 'hex')
        $$
    """)
    op.execute("""
        CREATE TABLE retention_classes (
            key text PRIMARY KEY CONSTRAINT ck_retention_key CHECK (key ~ '^[a-z0-9_]+$'),
            plan_row text NOT NULL,
            category text NOT NULL CONSTRAINT ck_retention_category CHECK (category IN (
                'customer_data', 'conversation_history', 'raw_payloads', 'media',
                'technical_logs', 'analytics', 'staff_accounts', 'evaluation_sets')),
            action text NOT NULL CONSTRAINT ck_retention_action
                CHECK (action IN ('archive','purge')),
            table_name text NOT NULL,
            columns text[] NOT NULL CONSTRAINT ck_retention_columns CHECK (
                cardinality(columns) > 0 AND array_position(columns, NULL) IS NULL),
            purged_at_column text,
            marker_column text,
            clock_column text NOT NULL,
            period_days integer NOT NULL CONSTRAINT ck_retention_period CHECK (period_days > 0),
            precondition text,
            precondition_version integer,
            scope_sha256 text GENERATED ALWAYS AS (retention_scope_sha256(
                action, table_name, columns, purged_at_column, marker_column, clock_column,
                period_days, precondition, precondition_version)) STORED NOT NULL,
            scope_approved_sha256 text,
            scope_approved_by text,
            scope_approved_at timestamptz,
            first_run_confirmed_sha256 text,
            first_run_confirmed_by text,
            first_run_confirmed_at timestamptz,
            first_run_confirmed_count bigint,
            enabled_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_retention_precondition CHECK (
                (precondition IS NULL) = (precondition_version IS NULL)),
            CONSTRAINT ck_retention_action_shape CHECK (
                (action = 'purge' AND purged_at_column IS NOT NULL AND marker_column IS NULL)
                OR (action = 'archive' AND purged_at_column IS NULL)),
            CONSTRAINT ck_retention_approval CHECK (
                num_nonnulls(scope_approved_sha256, scope_approved_by, scope_approved_at) IN (0,3)),
            CONSTRAINT ck_retention_confirmation CHECK (
                num_nonnulls(first_run_confirmed_sha256, first_run_confirmed_by,
                             first_run_confirmed_at, first_run_confirmed_count) IN (0,4)),
            CONSTRAINT ck_retention_confirm_needs_purge CHECK (
                first_run_confirmed_sha256 IS NULL OR action = 'purge')
        )
    """)
    op.execute("""
        INSERT INTO retention_classes (
            key, plan_row, category, action, table_name, columns, purged_at_column, clock_column,
            period_days, precondition, precondition_version, enabled_at
        ) VALUES
            ('telegram_message_text', '4', 'conversation_history', 'archive', 'telegram_messages',
             ARRAY['normalized_text','original_text'], NULL, 'created_at', 90, NULL, NULL, now()),
            ('telegram_member_names', '4', 'conversation_history', 'archive', 'telegram_users',
             ARRAY['display_name','username'], NULL, 'last_seen_at', 90,
             'telegram_non_moderator', 1, now()),
            ('telegram_update_payloads', '6', 'raw_payloads', 'purge', 'telegram_updates',
             ARRAY['payload'], 'payload_purged_at', 'received_at', 90,
             'telegram_update_preserved', 1, NULL)
    """)


def _create_events() -> None:
    op.execute("""
        CREATE TABLE purge_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            class_key text NOT NULL REFERENCES retention_classes (key),
            table_name text NOT NULL,
            columns text[] NOT NULL,
            scope_sha256 text NOT NULL,
            outcome text NOT NULL CONSTRAINT ck_purge_outcome
                CHECK (outcome IN ('purged','refused')),
            reason text,
            batch_limit integer NOT NULL CONSTRAINT ck_purge_limit
                CHECK (batch_limit BETWEEN 1 AND 10000),
            row_count integer NOT NULL,
            min_row_id bigint,
            max_row_id bigint,
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT ck_purge_reason CHECK (
                (outcome = 'purged' AND reason IS NULL) OR
                (outcome = 'refused' AND reason IS NOT NULL AND reason IN (
                    'not_purge_class', 'not_enabled', 'scope_not_approved',
                    'first_run_not_confirmed', 'precondition_mismatch', 'unknown_precondition'))),
            CONSTRAINT ck_purge_count CHECK (
                row_count >= 0 AND (outcome <> 'refused' OR row_count = 0)),
            CONSTRAINT ck_purge_range CHECK (
                (row_count = 0 AND min_row_id IS NULL AND max_row_id IS NULL)
                OR (row_count > 0 AND min_row_id IS NOT NULL AND max_row_id IS NOT NULL
                    AND min_row_id <= max_row_id))
        )
    """)
    op.execute(
        "CREATE INDEX ix_purge_events_class_time ON purge_events (class_key, occurred_at DESC)"
    )


def _grant_privileges() -> None:
    op.execute("""
        REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON retention_classes, purge_events
        FROM ai_app, ai_control
    """)
    op.execute(
        "GRANT SELECT ON retention_classes, telegram_messages, moderation_actions TO ai_retention"
    )
    op.execute("GRANT INSERT ON purge_events TO ai_retention")
    op.execute("REVOKE UPDATE ON telegram_updates FROM ai_app, ai_control")
    op.execute(f"GRANT UPDATE ({_RUNTIME_COLUMNS}) ON telegram_updates TO ai_app, ai_control")
    op.execute(
        "GRANT UPDATE (payload, payload_purged_at), SELECT ON telegram_updates TO ai_retention"
    )


def _create_verdicts() -> None:
    # telegram_update_preserved v1. The dry run and the definer share this ordered CASE.
    op.execute("""
        CREATE VIEW retention_telegram_update_verdicts WITH (security_invoker = true) AS
        SELECT u.id,
            CASE
                WHEN u.payload_purged_at IS NOT NULL THEN 'purged'
                WHEN u.received_at >= now() - make_interval(days => c.period_days)
                    THEN 'within_period'
                WHEN u.processed_at IS NULL THEN 'unprocessed'
                WHEN u.process_error IS NOT NULL THEN 'failed'
                WHEN u.update_type IN ('message', 'edited_message',
                                       'chat_member', 'my_chat_member') THEN 'only_copy'
                WHEN NOT EXISTS (SELECT FROM telegram_messages m WHERE m.source_update_id = u.id)
                 AND NOT EXISTS (SELECT FROM moderation_actions a WHERE a.source_update_id = u.id)
                    THEN 'not_cited'
                ELSE 'due'
            END AS verdict
        FROM telegram_updates u
        JOIN retention_classes c ON c.key = 'telegram_update_payloads'
    """)
    op.execute("GRANT SELECT ON retention_telegram_update_verdicts TO ai_retention")
    op.execute("""
        REVOKE INSERT, UPDATE, DELETE ON retention_telegram_update_verdicts FROM ai_app, ai_control
    """)


def _create_dry_run() -> None:
    op.execute("""
        CREATE FUNCTION retention_dry_run(p_class_key text)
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
            ELSE
                RAISE EXCEPTION 'Unsupported precondition or scope for retention class %', c.key;
            END IF;
        END;
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION retention_dry_run(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION retention_dry_run(text) TO ai_app, ai_control")


def _create_purge() -> None:
    # Qualify relations even with the fixed search path: a caller can have temporary tables.
    op.execute("""
        CREATE FUNCTION purge_content(p_class_key text, p_batch_limit integer)
        RETURNS TABLE (outcome text, reason text, row_count integer)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
        DECLARE
            c public.retention_classes%ROWTYPE;
            assignments text;
            first_id bigint;
            last_id bigint;
        BEGIN
            IF p_batch_limit IS NULL OR p_batch_limit NOT BETWEEN 1 AND 10000 THEN
                RAISE EXCEPTION 'Invalid batch limit, expected 1 to 10000';
            END IF;
            SELECT * INTO c FROM public.retention_classes WHERE key = p_class_key;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'Unknown retention class %', p_class_key;
            END IF;

            reason := CASE
                WHEN c.action <> 'purge' THEN 'not_purge_class'
                WHEN c.enabled_at IS NULL THEN 'not_enabled'
                WHEN c.scope_approved_sha256 IS DISTINCT FROM c.scope_sha256
                    THEN 'scope_not_approved'
                WHEN c.first_run_confirmed_sha256 IS DISTINCT FROM c.scope_sha256
                    THEN 'first_run_not_confirmed'
                WHEN c.precondition IS DISTINCT FROM 'telegram_update_preserved'
                  OR c.precondition_version IS DISTINCT FROM 1 THEN 'unknown_precondition'
                WHEN c.table_name <> 'telegram_updates' OR c.clock_column <> 'received_at'
                  OR c.key <> 'telegram_update_payloads' THEN 'precondition_mismatch'
            END;

            IF reason IS NOT NULL THEN
                outcome := 'refused';
                row_count := 0;
            ELSE
                PERFORM pg_advisory_xact_lock(hashtext('retention:' || p_class_key));
                SELECT string_agg(format('%I = NULL', col), ', ') INTO assignments
                FROM unnest(c.columns) AS cols(col);

                EXECUTE format('
                    WITH changed AS (
                        UPDATE public.%I t SET %s, %I = now()
                        WHERE t.id IN (
                            SELECT v.id FROM public.retention_telegram_update_verdicts v
                            WHERE v.verdict = ''due'' ORDER BY v.id LIMIT $1
                        ) AND t.%I IS NULL
                        -- The class may have changed while this call waited for the lock.
                        AND EXISTS (
                            SELECT FROM public.retention_classes r
                            WHERE r.key = $2 AND r.scope_sha256 = $3 AND r.enabled_at IS NOT NULL
                              AND r.scope_approved_sha256 = $3 AND r.first_run_confirmed_sha256 = $3
                        )
                        RETURNING t.id
                    )
                    SELECT count(*)::integer, min(id), max(id) FROM changed',
                    c.table_name, assignments, c.purged_at_column, c.purged_at_column
                ) INTO row_count, first_id, last_id USING p_batch_limit, c.key, c.scope_sha256;
                outcome := 'purged';
            END IF;

            INSERT INTO public.purge_events (
                class_key, table_name, columns, scope_sha256, outcome, reason,
                batch_limit, row_count, min_row_id, max_row_id
            ) VALUES (
                c.key, c.table_name, c.columns, c.scope_sha256, outcome, reason,
                p_batch_limit, row_count, first_id, last_id
            );
            RETURN NEXT;
        END;
        $$
    """)
    op.execute("REVOKE ALL ON FUNCTION purge_content(text, integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION purge_content(text, integer) TO ai_app")
    op.execute("ALTER FUNCTION purge_content(text, integer) OWNER TO ai_retention")


def downgrade() -> None:
    count = op.get_bind().scalar(
        sa.text("SELECT count(*) FROM telegram_updates WHERE payload IS NULL")
    )
    if count:
        raise RuntimeError(f"Cannot downgrade 0014: {count} purged payloads cannot be restored")

    op.execute("DROP FUNCTION purge_content(text, integer)")
    op.execute("DROP FUNCTION retention_dry_run(text)")
    op.execute("DROP VIEW retention_telegram_update_verdicts")
    op.drop_index("ix_telegram_messages_source_update", table_name="telegram_messages")
    op.execute("GRANT UPDATE ON telegram_updates TO ai_app, ai_control")
    op.execute(f"REVOKE UPDATE ({_RUNTIME_COLUMNS}) ON telegram_updates FROM ai_app, ai_control")
    op.execute(
        "REVOKE UPDATE (payload, payload_purged_at), SELECT ON telegram_updates FROM ai_retention"
    )
    op.execute("REVOKE SELECT ON telegram_messages, moderation_actions FROM ai_retention")
    op.drop_constraint("ck_telegram_updates_payload_purged", "telegram_updates", type_="check")
    op.execute("ALTER TABLE telegram_updates ALTER COLUMN payload SET NOT NULL")
    op.drop_table("purge_events")
    op.drop_table("retention_classes")
    op.execute("""
        DROP FUNCTION retention_scope_sha256(
            text, text, text[], text, text, text, integer, text, integer)
    """)
