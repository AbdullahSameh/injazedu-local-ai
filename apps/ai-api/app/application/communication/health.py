"""The numbers behind System health's Messaging line (FR-1235; specs/020
contracts/messaging-core.md H2, H3). Counts and ages only."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.communication.dispatch import active_tenants
from app.application.platform.tenancy import tenant_transaction

# H2: work that waits longer than this needs somebody's attention.
WAITING_LIMIT_S = 120
# 022 contracts/deliveries.md U4: older ones are kept, but no longer a warning. Nobody can clear
# one, and whoever has an app can cause one.
WARNING_DAYS = 7
# 022 FR-1421: an access token that ends this soon. Its end date is its last day, in the
# operator's time zone, as the Channels page counts it.
TOKEN_WARNING_DAYS = 14
TOKEN_TIME_ZONE = "Asia/Riyadh"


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

    @property
    def needs_attention(self) -> bool:
        return bool(
            self.events_failed
            or self.events_unroutable
            or self.sends_unconfirmed
            or self.secrets_unreadable
            or self.tokens_ending
            or max(self.events_oldest_s, self.sends_oldest_s) > WAITING_LIMIT_S
        )


async def check(engine: AsyncEngine) -> MessagingCounts:
    async with engine.connect() as conn:
        return await conn.run_sync(count)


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
    waiting = unconfirmed = ending = 0
    oldest_s = 0.0
    # H3: each organisation in its own context, so row-level security changes nothing here.
    for tenant_id in active_tenants(conn):
        with tenant_transaction(conn, tenant_id):
            replies = conn.execute(
                text("""
                SELECT count(*) FILTER (WHERE send_state = 'queued') AS waiting,
                       coalesce(extract(epoch FROM now() - min(not_before)
                                        FILTER (WHERE send_state = 'queued')), 0) AS oldest_s,
                       count(*) FILTER (WHERE send_state = 'unknown') AS unconfirmed
                FROM outbound_messages
                WHERE tenant_id = :t
                  AND ((send_state = 'queued' AND not_before <= now())
                       OR (send_state = 'unknown' AND finished_at > now() - interval '24 hours'))
                """),
                {"t": tenant_id},
            ).one()
            ending += (
                conn.scalar(
                    text("""
                    SELECT count(*) FROM vault_secrets s
                    WHERE s.tenant_id = :t AND s.kind = 'access_token' AND s.ended_at IS NULL
                      AND s.expires_on <= (now() AT TIME ZONE :zone)::date + :days
                      AND EXISTS (
                          SELECT FROM whatsapp_connections c
                          WHERE c.tenant_id = s.tenant_id AND c.token_id = s.token_id
                            AND c.ended_at IS NULL)
                    """),
                    {"t": tenant_id, "zone": TOKEN_TIME_ZONE, "days": TOKEN_WARNING_DAYS},
                )
                or 0
            )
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
    )
