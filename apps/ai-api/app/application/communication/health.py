"""The four numbers behind System health's Messaging line (FR-1235; specs/020
contracts/messaging-core.md H2, H3). Counts and ages only."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.communication.dispatch import active_tenants
from app.application.platform.tenancy import tenant_transaction

# H2: work that waits longer than this needs somebody's attention.
WAITING_LIMIT_S = 120


@dataclass(frozen=True)
class MessagingCounts:
    events_waiting: int = 0
    events_oldest_s: int = 0
    events_failed: int = 0
    events_unroutable: int = 0
    sends_waiting: int = 0
    sends_oldest_s: int = 0
    sends_unconfirmed: int = 0

    @property
    def needs_attention(self) -> bool:
        return bool(
            self.events_failed
            or self.events_unroutable
            or self.sends_unconfirmed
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
                   count(*) FILTER (WHERE state = 'failed') AS failed,
                   count(*) FILTER (WHERE state = 'unroutable') AS unroutable
            FROM inbound_events WHERE state <> 'processed'
            """)
        ).one()
    waiting = unconfirmed = 0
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
    )
