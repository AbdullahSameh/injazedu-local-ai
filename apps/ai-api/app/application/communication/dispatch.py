"""The dispatcher's pass: it reads the work from Postgres and hands it out (CM-M1-E4, E5,
PF-M4-E4; specs/020 contracts/messaging-core.md D). Handing something out twice does no harm.

A delivery is split by places first, each to the organisation that owns it
(specs/022 contracts/deliveries.md D).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from sqlalchemy import Connection, text

from app.application.communication.accounts import KEPT_FOR_NOBODY, owners_of
from app.application.communication.processing import Channels
from app.application.platform.tenancy import tenant_transaction
from app.domain.communication.events import Place, UnreadableBody
from app.domain.communication.sending import STALE_SENDING_S
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import ChannelAdapter

logger = logging.getLogger(__name__)

BATCH = 100
# FR-1202: something handed out is handed out again after this long, if it is still open.
HAND_OUT_AGAIN_S = 60
# D-PF-145: what belongs to nobody is looked at once an hour, as long as Meta would still send it.
# Afterwards only when a super admin asks (022 U5, U6).
LOOK_AGAIN_S = 3600
LOOK_AGAIN_DAYS = 7
# D9. A delivery that fails so often is given up, as a part is (C2).
MAX_TRIES = 5
# Meta puts at most 1,000 changes into one delivery.
MAX_PLACES = 1000

HandOut = Callable[[TenantId, int], object]
FoundPlace = tuple[int, Place]


def dispatch(
    conn: Connection, channels: Channels, hand_out_part: HandOut, hand_out_reply: HandOut
) -> None:
    """One organisation's trouble never holds up another's work, nor the deliveries (D6)."""
    found = _split(conn, channels)
    for tenant_id in _attempt(lambda: _tenants(conn)) or ():
        places = found.get(tenant_id, [])
        parts = _attempt(lambda t=tenant_id, p=places: _parts(conn, t, p), tenant_id=tenant_id)  # type: ignore[misc]
        for part_id in parts or ():
            hand_out_part(tenant_id, part_id)
    for tenant_id in _attempt(lambda: active_tenants(conn)) or ():
        replies = _attempt(lambda t=tenant_id: _due_replies(conn, t), tenant_id=tenant_id)  # type: ignore[misc]
        for reply_id in replies or ():
            hand_out_reply(tenant_id, reply_id)


def _attempt[T](work: Callable[[], T], **ids: int) -> T | None:
    try:
        return work()
    except Exception as exc:
        logger.error("channel dispatch failed (%s)", type(exc).__name__, extra=ids)
        return None


def _tenants(conn: Connection) -> list[TenantId]:
    """022 F7, D6: a suspended organisation receives as well."""
    with conn.begin():
        return [TenantId(i) for i in conn.scalars(text("SELECT id FROM tenants ORDER BY id"))]


def active_tenants(conn: Connection) -> list[TenantId]:
    with conn.begin():
        return [
            TenantId(id_)
            for id_ in conn.scalars(
                text("SELECT id FROM tenants WHERE status = 'active' ORDER BY id")
            )
        ]


def _split(conn: Connection, channels: Channels) -> dict[TenantId, list[FoundPlace]]:
    """022 D1–D3. The only read of messaging across organisations: a delivery has none yet, and may
    hold the messages of several. Any organisation with an app of its own can sign what it likes, so
    each delivery is one step of its own: its fault or its size is nobody else's (D9)."""
    found: dict[TenantId, list[FoundPlace]] = {}
    if not channels:
        return found
    for event_id in _attempt(lambda: _waiting(conn, channels)) or ():
        owned = _attempt(lambda e=event_id: _look(conn, channels, e), event_id=event_id)  # type: ignore[misc]
        for tenant_id, place in owned or ():
            found.setdefault(tenant_id, []).append((event_id, place))
    return found


# D1. A delivery whose parts are all there only waits for them, so it is not read again.
_DUE = f"""e.provider = ANY (:providers) AND CASE
    WHEN e.state = 'pending' THEN
        coalesce(e.dispatched_at, '-infinity') < now() - make_interval(secs => {HAND_OUT_AGAIN_S})
        AND (e.parts_expected IS NULL OR e.parts_expected > (
            SELECT count(*) FROM inbound_event_parts p
            WHERE p.event_id = e.id AND p.state <> 'released'))
    WHEN {KEPT_FOR_NOBODY} THEN
        (e.state = 'unroutable' OR e.unowned_reasons <> '{{}}')
            AND e.dispatched_at < now() - make_interval(secs => {LOOK_AGAIN_S})
            AND e.received_at > now() - make_interval(days => {LOOK_AGAIN_DAYS})
        OR coalesce(e.dispatched_at, '-infinity') < (
            SELECT w.recheck_requested_at FROM webhook_addresses w WHERE w.id = e.address_id)
    ELSE false END"""
# D9. Within one app: what is new, then what is waited for, then what belonged to nobody.
_ORDER = "e.state <> 'pending', e.dispatched_at IS NOT NULL, e.id"


def _waiting(conn: Connection, channels: Channels) -> list[int]:
    """The apps take turns, so many deliveries of one hold up no other. Ids only: a hundred bodies
    at once would be too much for the worker."""

    def of(app: str) -> str:
        return f"""
            SELECT e.id, row_number() OVER (ORDER BY {_ORDER}) AS turn FROM inbound_events e
            WHERE {app} AND {_DUE} ORDER BY {_ORDER} LIMIT :batch"""

    with conn.begin():
        return list(
            conn.scalars(
                text(f"""
                SELECT id FROM (
                    SELECT due.* FROM meta_apps a
                    CROSS JOIN LATERAL ({of("e.app_id = a.id")}) due
                    UNION ALL ({of("e.app_id IS NULL")})
                ) of_all ORDER BY turn, id LIMIT :batch
                """),
                {"providers": list(channels), "batch": BATCH},
            )
        )


def _look(conn: Connection, channels: Channels, event_id: int) -> list[tuple[TenantId, Place]]:
    """D9. The try is counted before the body is read, in a step of its own: a delivery that stops
    the worker must not come back for ever."""
    ids = {"id": event_id}
    with conn.begin():
        event = conn.execute(
            text(f"""
            SELECT e.state, e.attempts FROM inbound_events e WHERE e.id = :id AND {_DUE}
            FOR NO KEY UPDATE OF e SKIP LOCKED
            """),
            {**ids, "providers": list(channels)},
        ).one_or_none()
        if event is None:
            return []
        if event.attempts >= MAX_TRIES:
            logger.error("delivery given up", extra={"event_id": event_id})
            if event.state == "pending":
                _unreadable(conn, event_id, "error")
            else:  # It stays kept, until the next hour or the next request.
                conn.execute(
                    text("""
                    UPDATE inbound_events SET attempts = 0, dispatched_at = now() WHERE id = :id
                    """),
                    ids,
                )
            return []
        # A new one waits a minute for its next try. A kept one keeps its time, so that a request
        # for another look is not used up by a try that failed.
        conn.execute(
            text("""
            UPDATE inbound_events SET attempts = attempts + 1,
                dispatched_at = CASE WHEN state = 'pending' THEN now() ELSE dispatched_at END
            WHERE id = :id
            """),
            ids,
        )
    with conn.begin():
        # The number of the try says that nobody else has taken it in between. This waits for a
        # lock: a dispatcher that only looks holds one for a moment, and to skip costs a minute.
        delivery = conn.execute(
            text("""
            SELECT id, provider, app_id, body FROM inbound_events
            WHERE id = :id AND attempts = :try AND state <> 'processed'
            FOR NO KEY UPDATE
            """),
            {**ids, "try": event.attempts + 1},
        ).one_or_none()
        return [] if delivery is None else _owned(conn, channels[delivery.provider], delivery)


def _owned(conn: Connection, adapter: ChannelAdapter, event: Any) -> list[tuple[TenantId, Place]]:
    """The places that got an owner now. The delivery's own row says how many places have one, and
    why the others have none. It is written down before any part is added, so a stop in between
    leaves a delivery that is still open (D8)."""
    try:
        places = adapter.places(event.body)
    except UnreadableBody:
        _unreadable(conn, event.id, "bad_body")
        return []
    except Exception as exc:  # An adapter's own fault.
        logger.error("delivery not readable (%s)", type(exc).__name__, extra={"event_id": event.id})
        _unreadable(conn, event.id, "error")
        return []
    if len(places) > MAX_PLACES:
        _unreadable(conn, event.id, "bad_body")
        return []
    # D-PF-154: a place that somebody has received, or is about to, is not asked for again.
    taken = {
        Place(row.business_account, row.account)
        for row in conn.execute(
            text("""
            SELECT business_account, account FROM inbound_event_parts
            WHERE event_id = :id AND state <> 'released'
            """),
            {"id": event.id},
        )
    }
    owned: list[tuple[TenantId, Place]] = []
    reasons: set[str] = set()
    for place, owner in owners_of(conn, event.provider, event.app_id, places - taken):
        if owner.tenant_id is None:
            reasons.add(owner.reason or "unknown_account")
        else:
            owned.append((TenantId(owner.tenant_id), place))
    # One that had failed is open again, and `settle_inbound_event` works out what it is now.
    conn.execute(
        text("""
        UPDATE inbound_events
        SET dispatched_at = now(), attempts = 0, parts_expected = :expected,
            unowned_reasons = :reasons,
            state = CASE state WHEN 'failed' THEN 'pending' ELSE state END
        WHERE id = :id
        """),
        {"id": event.id, "expected": len(taken) + len(owned), "reasons": sorted(reasons)},
    )
    conn.execute(text("SELECT settle_inbound_event(:id)"), {"id": event.id})
    return owned


def _unreadable(conn: Connection, event_id: int, error: str) -> None:
    """How many parts it has is not known any more: one may have been given back. With `error` it
    then counts as kept, and is looked at again by hand (U6)."""
    conn.execute(
        text("""
        UPDATE inbound_events
        SET dispatched_at = now(), attempts = 0, state = 'failed', process_error = :error,
            parts_expected = NULL
        WHERE id = :id
        """),
        {"id": event_id, "error": error},
    )


def _parts(conn: Connection, tenant_id: TenantId, found: list[FoundPlace]) -> list[int]:
    """022 D4, D6: adds this organisation's parts, and takes what is open."""
    with tenant_transaction(conn, tenant_id):
        if found:
            conn.execute(
                text("""
                INSERT INTO inbound_event_parts (tenant_id, event_id, business_account, account)
                SELECT :t, p.* FROM unnest(CAST(:events AS bigint[]), CAST(:businesses AS text[]),
                                           CAST(:accounts AS text[])) AS p
                ON CONFLICT DO NOTHING
                """),
                {"t": tenant_id, "events": [event_id for event_id, _ in found],
                 "businesses": [place.business_account for _, place in found],
                 "accounts": [place.account for _, place in found]},
            )  # fmt: skip
        # MATERIALIZED: a subquery may run again for every row, and take more than its limit.
        return sorted(
            conn.scalars(
                text("""
                WITH due AS MATERIALIZED (
                    SELECT id FROM inbound_event_parts
                    WHERE tenant_id = :t AND state = 'pending'
                      AND (dispatched_at IS NULL
                           OR dispatched_at < now() - make_interval(secs => :again))
                    ORDER BY id LIMIT :batch FOR UPDATE SKIP LOCKED
                )
                UPDATE inbound_event_parts p SET dispatched_at = now() FROM due
                WHERE p.tenant_id = :t AND p.id = due.id RETURNING p.id
                """),
                {"t": tenant_id, "again": HAND_OUT_AGAIN_S, "batch": BATCH},
            )
        )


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
            WITH due AS MATERIALIZED (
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
