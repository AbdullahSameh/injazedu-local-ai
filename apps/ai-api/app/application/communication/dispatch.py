"""The dispatcher's pass: it reads the work from Postgres and hands it out (CM-M1-E4, E5,
PF-M4-E4; specs/020 contracts/messaging-core.md D). Handing something out twice does no harm."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import Connection, text

from app.application.communication.accounts import routes
from app.application.communication.processing import Channels
from app.application.platform.tenancy import tenant_transaction
from app.domain.communication.events import UnreadableBody
from app.domain.communication.sending import STALE_SENDING_S
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import ChannelAdapter

logger = logging.getLogger(__name__)

BATCH = 100
# FR-1202: something handed out is handed out again after this long, if it is still open.
HAND_OUT_AGAIN_S = 60

HandOut = Callable[[TenantId, int], object]


def dispatch(
    conn: Connection, channels: Channels, hand_out_event: HandOut, hand_out_reply: HandOut
) -> None:
    """One organisation's trouble never holds up another's work, nor the deliveries (D6)."""
    for tenant_id, event_id in _attempt(lambda: _route_events(conn, channels)) or ():
        hand_out_event(tenant_id, event_id)
    for tenant_id in _attempt(lambda: active_tenants(conn)) or ():
        for reply_id in _attempt(lambda t=tenant_id: _due_replies(conn, t), tenant_id) or ():  # type: ignore[misc]
            hand_out_reply(tenant_id, reply_id)


def _attempt[T](work: Callable[[], T], tenant_id: TenantId | None = None) -> T | None:
    try:
        return work()
    except Exception as exc:
        logger.error(
            "channel dispatch failed (%s)", type(exc).__name__, extra={"tenant_id": tenant_id}
        )
        return None


def active_tenants(conn: Connection) -> list[TenantId]:
    with conn.begin():
        return [
            TenantId(id_)
            for id_ in conn.scalars(
                text("SELECT id FROM tenants WHERE status = 'active' ORDER BY id")
            )
        ]


def _route_events(conn: Connection, channels: Channels) -> list[tuple[TenantId, int]]:
    """D2. The only read of messaging across organisations: a delivery has none yet."""
    handed: list[tuple[TenantId, int]] = []
    if not channels:
        return handed
    with conn.begin():
        waiting = conn.execute(
            text("""
            SELECT id, provider, body FROM inbound_events
            WHERE state = 'pending' AND provider = ANY (:providers)
              AND (dispatched_at IS NULL OR dispatched_at < now() - make_interval(secs => :again))
            ORDER BY id LIMIT :batch FOR UPDATE SKIP LOCKED
            """),
            {"providers": list(channels), "again": HAND_OUT_AGAIN_S, "batch": BATCH},
        ).all()
        for event in waiting:
            tenant_id, problem = _destination(conn, channels[event.provider], event)
            if tenant_id is not None:
                handed.append((tenant_id, event.id))
            conn.execute(
                text("""
                UPDATE inbound_events SET dispatched_at = now(),
                    state = CASE WHEN CAST(:error AS text) IS NULL THEN state ELSE :state END,
                    process_error = coalesce(:error, process_error)
                WHERE id = :id
                """),
                {"id": event.id, "state": problem and problem[0], "error": problem and problem[1]},
            )
    return handed


def _destination(
    conn: Connection, adapter: ChannelAdapter, event: Any
) -> tuple[TenantId | None, tuple[str, str] | None]:
    """The organisation, or the state and error of a delivery that has none."""
    try:
        accounts = adapter.accounts(event.body)
    except UnreadableBody:
        return None, ("failed", "bad_body")
    except Exception as exc:
        # An adapter's own fault. Without this, one delivery would stop all the others.
        logger.error("delivery not readable (%s)", type(exc).__name__, extra={"event_id": event.id})
        return None, ("failed", "error")
    tenants = {r.tenant_id for r in routes(conn, event.provider, accounts).values() if r}
    if not tenants:
        return None, ("unroutable", "unknown_account")
    if len(tenants) > 1:
        return None, ("unroutable", "several_organisations")
    return TenantId(tenants.pop()), None


def _due_replies(conn: Connection, tenant_id: TenantId) -> list[int]:
    """D3, D4."""
    with tenant_transaction(conn, tenant_id):
        conn.execute(
            text("""
            UPDATE outbound_messages SET send_state = 'unknown', error_code = 'interrupted',
                                         finished_at = now()
            WHERE tenant_id = :t AND send_state = 'sending'
              AND claimed_at < now() - make_interval(secs => :stale)
            """),
            {"t": tenant_id, "stale": STALE_SENDING_S},
        )
        return take_due(conn, tenant_id)


def take_due(
    conn: Connection, tenant_id: TenantId, conversation_id: int | None = None
) -> list[int]:
    """The due replies that may leave now: the first open one of each conversation (EC-10). They are
    marked as handed out, in the caller's transaction."""
    return list(
        conn.scalars(
            text("""
            WITH due AS (
                SELECT o.id FROM outbound_messages o
                WHERE o.tenant_id = :t AND o.send_state = 'queued' AND o.not_before <= now()
                  AND (CAST(:c AS bigint) IS NULL OR o.conversation_id = :c)
                  AND (o.dispatched_at IS NULL
                       OR o.dispatched_at < now() - make_interval(secs => :again))
                  AND NOT EXISTS (
                      SELECT FROM outbound_messages e
                      WHERE e.tenant_id = o.tenant_id AND e.conversation_id = o.conversation_id
                        AND e.id < o.id AND e.send_state IN ('queued', 'sending'))
                ORDER BY o.id LIMIT :batch FOR UPDATE SKIP LOCKED
            )
            UPDATE outbound_messages o SET dispatched_at = now() FROM due
            WHERE o.tenant_id = :t AND o.id = due.id RETURNING o.id
            """),
            {"t": tenant_id, "c": conversation_id, "again": HAND_OUT_AGAIN_S, "batch": BATCH},
        )
    )
