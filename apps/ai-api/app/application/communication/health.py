"""The numbers behind System health's lines Messaging and Channel files (FR-1235, FR-1551;
specs/020 contracts/messaging-core.md H2, H3; specs/023 contracts/channels-panel.md S). Counts and
ages only."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.communication.dispatch import active_tenants, all_tenants
from app.application.communication.files import DISK_FULL, FETCHABLE
from app.application.platform.tenancy import tenant_transaction
from app.providers.channels.base import UNKNOWN_SERVER

# H2: work that waits longer than this needs somebody's attention.
WAITING_LIMIT_S = 120
# 022 contracts/deliveries.md U4: older ones are kept, but no longer a warning. Nobody can clear
# one, and whoever has an app can cause one.
WARNING_DAYS = 7
# FR-1551: an access token that ends this soon. Its end is a moment, and Meta says it (D-CM-50).
TOKEN_WARNING_DAYS = 14
# 023 S1: a file may take minutes, so it may also wait longer than a message.
FILE_WAITING_LIMIT_S = 600
LOST_DAYS = 7


@dataclass(frozen=True)
class MessagingCounts:
    events_waiting: int = 0
    events_oldest_s: int = 0
    events_failed: int = 0
    events_unroutable: int = 0
    sends_waiting: int = 0
    sends_oldest_s: int = 0
    sends_unconfirmed: int = 0
    # PF-M4b (022 contracts/webhook-addresses.md H3).
    secrets_unreadable: int = 0
    tokens_ending: int = 0
    # CM-M2 (023 contracts/channels-panel.md S3, S4).
    accounts_blocked: int = 0
    app_secrets_wrong: int = 0
    apps_over_limit: int = 0
    replies_deferred: int = 0
    # Customers wrote them, and nobody sees them in a conversation (023 receiving.md P9).
    messages_unreadable: int = 0

    @property
    def needs_attention(self) -> bool:
        return bool(
            self.events_failed
            or self.events_unroutable
            or self.sends_unconfirmed
            or self.secrets_unreadable
            or self.tokens_ending
            or self.accounts_blocked
            or self.app_secrets_wrong
            or self.apps_over_limit
            or self.messages_unreadable
            or max(self.events_oldest_s, self.sends_oldest_s) > WAITING_LIMIT_S
        )


@dataclass(frozen=True)
class FileCounts:
    files_waiting: int = 0
    files_oldest_s: int = 0
    files_lost: int = 0
    # How many wait only because the disk is nearly full.
    without_room: int = 0
    # How many wait for a version of ours that knows their server (receiving.md F5).
    unknown_server: int = 0

    @property
    def needs_attention(self) -> bool:
        return (
            bool(self.without_room or self.unknown_server)
            or self.files_oldest_s > FILE_WAITING_LIMIT_S
        )


async def check(engine: AsyncEngine) -> MessagingCounts:
    async with engine.connect() as conn:
        return await conn.run_sync(count)


async def check_files(engine: AsyncEngine) -> FileCounts:
    async with engine.connect() as conn:
        return await conn.run_sync(count_files)


def count(conn: Connection) -> MessagingCounts:
    with conn.begin():
        events = conn.execute(
            text("""
            SELECT count(*) FILTER (WHERE state = 'pending') AS waiting,
                   coalesce(extract(epoch FROM now() - min(received_at)
                                               FILTER (WHERE state = 'pending')), 0) AS oldest_s,
                   count(*) FILTER (WHERE state = 'failed' AND recent) AS failed,
                   count(*) FILTER (WHERE recent AND (state = 'unroutable'
                                                      OR unowned_reasons <> '{}')) AS unroutable
            FROM inbound_events
            CROSS JOIN LATERAL (
                SELECT received_at > now() - make_interval(days => :days) AS recent) r
            WHERE state <> 'processed'
            """),
            {"days": WARNING_DAYS},
        ).one()
        unreadable = conn.scalar(
            text("""
            SELECT count(*) FROM vault_secrets s
            WHERE s.ended_at IS NULL AND (s.valid_until IS NULL OR s.valid_until > now())
              AND EXISTS (SELECT FROM vault_checks c WHERE c.secret_id = s.id AND NOT c.opens)
            """)
        )
        # An app is one thing to put right, however it was found and for how many accounts.
        wrong = set(conn.scalars(text("SELECT app_id FROM doubted_app_secrets")))
        over_limit = conn.scalar(
            text("""
            SELECT count(*) FROM meta_app_load l JOIN meta_apps a ON a.id = l.app_id AND a.enabled
            WHERE l.over_since IS NOT NULL AND l.checked_at > now() - interval '5 minutes'
            """)
        )
    unreadable_messages = 0
    for tenant_id in all_tenants(conn):  # A suspended organisation receives as well.
        with tenant_transaction(conn, tenant_id):
            unreadable_messages += conn.execute(
                text("""
                SELECT coalesce(sum(unreadable_messages), 0) FROM inbound_event_parts
                WHERE tenant_id = :t AND unreadable_messages > 0
                  AND processed_at > now() - make_interval(days => :days)
                """),
                {"t": tenant_id, "days": WARNING_DAYS},
            ).scalar_one()
    waiting = unconfirmed = ending = blocked = deferred = 0
    oldest_s = 0.0
    # H3: each organisation in its own context, so row-level security changes nothing here.
    for tenant_id in active_tenants(conn):
        with tenant_transaction(conn, tenant_id):
            replies = conn.execute(
                text("""
                SELECT count(*) FILTER (WHERE send_state = 'queued') AS waiting,
                       coalesce(extract(epoch FROM now() - min(not_before)
                                        FILTER (WHERE send_state = 'queued')), 0) AS oldest_s,
                       count(*) FILTER (WHERE send_state = 'unknown') AS unconfirmed,
                       -- Not late: WhatsApp's own limit says until when.
                       (SELECT count(*) FROM outbound_messages
                        WHERE tenant_id = :t AND send_state = 'queued'
                          AND waiting_rule IS NOT NULL AND not_before > now()) AS deferred
                FROM outbound_messages
                WHERE tenant_id = :t
                  AND ((send_state = 'queued' AND not_before <= now())
                       OR (send_state = 'unknown' AND finished_at > now() - interval '24 hours'))
                """),
                {"t": tenant_id},
            ).one()
            lost = conn.execute(
                text("""
                SELECT c.app_id, s.blocked_reason, c.whatsapp_account_id,
                       c.for_sending AND w.confirmed_by IS NOT NULL AS decides
                FROM meta_connection_state s
                JOIN whatsapp_connections c ON c.tenant_id = s.tenant_id AND c.id = s.connection_id
                     AND c.ended_at IS NULL
                JOIN whatsapp_accounts w ON w.tenant_id = c.tenant_id
                     AND w.id = c.whatsapp_account_id AND w.suspended_at IS NULL
                JOIN meta_apps a ON a.id = c.app_id AND a.enabled
                WHERE s.tenant_id = :t AND s.blocked_reason IS NOT NULL
                """),
                {"t": tenant_id},
            ).all()
            ending += (
                conn.scalar(
                    text("""
                    SELECT count(*) FROM channel_tokens k
                    -- An answer about a former value says nothing about this one.
                    JOIN vault_secrets s ON s.tenant_id = k.tenant_id
                         AND s.id = k.checked_secret_id AND s.ended_at IS NULL
                    WHERE k.tenant_id = :t
                      AND k.expires_at <= now() + make_interval(days => :days)
                      AND EXISTS (
                          SELECT FROM whatsapp_connections c
                          WHERE c.tenant_id = k.tenant_id AND c.token_id = k.id
                            AND c.ended_at IS NULL)
                    """),
                    {"t": tenant_id, "days": TOKEN_WARNING_DAYS},
                )
                or 0
            )
        blocked += sum(row.decides for row in lost)
        wrong.update(row.app_id for row in lost if row.blocked_reason == "wrong_app_secret")
        deferred += replies.deferred
        waiting += replies.waiting
        unconfirmed += replies.unconfirmed
        oldest_s = max(oldest_s, float(replies.oldest_s))
    return MessagingCounts(
        events_waiting=events.waiting,
        events_oldest_s=max(int(events.oldest_s), 0),
        events_failed=events.failed,
        events_unroutable=events.unroutable,
        sends_waiting=waiting,
        sends_oldest_s=max(int(oldest_s), 0),
        sends_unconfirmed=unconfirmed,
        secrets_unreadable=unreadable or 0,
        tokens_ending=ending,
        accounts_blocked=blocked,
        app_secrets_wrong=len(wrong),
        apps_over_limit=over_limit or 0,
        replies_deferred=deferred,
        messages_unreadable=int(unreadable_messages),
    )


def count_files(conn: Connection) -> FileCounts:
    """023 S1. A suspended organisation's files are fetched as well (receiving.md F10). What cannot
    be fetched before somebody restores the access is not due."""
    waiting = lost = without_room = unknown_server = 0
    oldest_s = 0.0
    for tenant_id in all_tenants(conn):
        with tenant_transaction(conn, tenant_id):
            row = conn.execute(
                text(f"""
                SELECT count(*) FILTER (WHERE a.not_before <= now()) AS waiting,
                       coalesce(extract(epoch FROM now() - min(a.not_before)
                                        FILTER (WHERE a.not_before <= now())), 0) AS oldest_s,
                       count(*) FILTER (WHERE a.last_error = :full) AS without_room,
                       count(*) FILTER (WHERE a.last_error = :server) AS unknown_server,
                       (SELECT count(*) FROM message_attachments
                        WHERE tenant_id = :t AND download_state IN ('failed', 'expired', 'rejected')
                          AND not_before > now() - make_interval(days => :days)) AS lost
                FROM message_attachments a
                JOIN messages m ON m.tenant_id = a.tenant_id AND m.id = a.message_id
                JOIN channel_readiness r ON r.tenant_id = m.tenant_id
                 AND r.channel_account_id = m.channel_account_id
                WHERE a.tenant_id = :t AND a.download_state = 'pending'
                  AND {FETCHABLE}
                """),
                {"t": tenant_id, "full": DISK_FULL, "server": UNKNOWN_SERVER, "days": LOST_DAYS},
            ).one()
        waiting += row.waiting
        lost += row.lost
        without_room += row.without_room
        unknown_server += row.unknown_server
        oldest_s = max(oldest_s, float(row.oldest_s))
    return FileCounts(waiting, int(oldest_s), lost, without_room, unknown_server)
