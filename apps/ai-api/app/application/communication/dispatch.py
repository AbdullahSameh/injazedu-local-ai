"""The dispatcher's pass: it reads the work from Postgres and hands it out (CM-M1-E4, E5,
PF-M4-E4; specs/020 contracts/messaging-core.md D). Handing something out twice does no harm.

A delivery is split by places first, each to the organisation that owns it
(specs/022 contracts/deliveries.md D). Since CM-M2 the questions to Meta and the files are handed
out as well (specs/023 contracts/asking-meta.md Q1, contracts/receiving.md F2).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any, NamedTuple

from sqlalchemy import Connection, text

from app.application.communication.accounts import KEPT_FOR_NOBODY, owners_of
from app.application.communication.files import due_files
from app.application.communication.meta_questions import close_abandoned, due_questions
from app.application.communication.processing import Channels
from app.application.platform.tenancy import tenant_transaction
from app.domain.communication.events import Place, UnreadableBody
from app.domain.communication.sending import STALE_SENDING_S, UPLOAD_CLAIMED_S
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import ChannelAdapter

logger = logging.getLogger(__name__)

BATCH = 100
# 023 X6. A delivery of a thousand messages takes seconds, and the worker has four threads for all
# organisations and for moderation. So one of them has two of its parts there at a time, and who
# finishes one hands out the next.
PARTS_AT_ONCE = 2
# 023 O5. The same for replies, because Meta may be silent for 30 seconds each time, and for the
# uploads of the file service.
REPLIES_AT_ONCE = 2
UPLOADS_AT_ONCE = 2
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


class DueReply(NamedTuple):
    """`upload`: its file goes to the provider first (023 O1)."""

    id: int
    upload: bool = False


@dataclass(frozen=True)
class HandOuts:
    """Where each kind of work goes."""

    part: HandOut
    reply: HandOut
    upload: HandOut
    question: HandOut
    file: HandOut

    def replies(self, tenant_id: TenantId, due: Iterable[DueReply]) -> None:
        for each in due:
            (self.upload if each.upload else self.reply)(tenant_id, each.id)


def dispatch(conn: Connection, channels: Channels, hand_out: HandOuts) -> None:
    """One organisation's trouble never holds up another's work, nor the deliveries (D6)."""
    found = _split(conn, channels)
    for tenant_id in _attempt(lambda: all_tenants(conn)) or ():
        places = found.get(tenant_id, [])
        parts = _attempt(lambda t=tenant_id, p=places: _parts(conn, t, p), tenant_id=tenant_id)  # type: ignore[misc]
        for part_id in parts or ():
            hand_out.part(tenant_id, part_id)
        files = _attempt(lambda t=tenant_id: due_files(conn, t), tenant_id=tenant_id)  # type: ignore[misc]
        for file_id in files or ():
            hand_out.file(tenant_id, file_id)
        _attempt(lambda t=tenant_id: close_abandoned(conn, t), tenant_id=tenant_id)  # type: ignore[misc]
    for tenant_id in _attempt(lambda: active_tenants(conn)) or ():
        replies = _attempt(lambda t=tenant_id: _due_replies(conn, t), tenant_id=tenant_id)  # type: ignore[misc]
        hand_out.replies(tenant_id, replies or ())
        questions = _attempt(lambda t=tenant_id: due_questions(conn, t), tenant_id=tenant_id)  # type: ignore[misc]
        for question_id in questions or ():
            hand_out.question(tenant_id, question_id)


def _attempt[T](work: Callable[[], T], **ids: int) -> T | None:
    try:
        return work()
    except Exception as exc:
        logger.error("channel dispatch failed (%s)", type(exc).__name__, extra=ids)
        return None


def all_tenants(conn: Connection) -> list[TenantId]:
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
    """The apps take turns, so many deliveries of one hold up no other. All apps of one organisation
    have one turn together (023 X1). Ids only: a hundred bodies at once would be too much for the
    worker."""

    def of(app: str) -> str:
        return f"""
            SELECT e.id, row_number() OVER (ORDER BY {_ORDER}) AS turn FROM inbound_events e
            WHERE {app} AND {_DUE} ORDER BY {_ORDER} LIMIT :batch"""

    with conn.begin():
        return list(
            conn.scalars(
                text(f"""
                SELECT id FROM (
                    SELECT due.id, row_number() OVER (
                        PARTITION BY a.owner_tenant_id,
                                     CASE WHEN a.owner_tenant_id IS NULL THEN a.id END
                        ORDER BY due.turn, due.id) AS turn
                    FROM meta_apps a CROSS JOIN LATERAL ({of("e.app_id = a.id")}) due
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


def next_parts(conn: Connection, tenant_id: TenantId) -> list[int]:
    """X6: what follows a part that is done."""
    return _parts(conn, tenant_id, [])


def _parts(conn: Connection, tenant_id: TenantId, found: list[FoundPlace]) -> list[int]:
    """022 D4, D6: adds this organisation's parts, and takes what is open. One that failed waits for
    its next try and is in nobody's way meanwhile."""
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
        # Two at once would each count without the other's.
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('channel:parts:' || :t, 0))"),
            {"t": str(int(tenant_id))},
        )
        # MATERIALIZED: a subquery may run again for every row, and take more than its limit.
        return sorted(
            conn.scalars(
                text("""
                WITH running AS (
                    SELECT count(*) AS n FROM inbound_event_parts
                    WHERE tenant_id = :t AND state = 'pending' AND process_error IS NULL
                      AND dispatched_at >= now() - make_interval(secs => :again)
                ), due AS MATERIALIZED (
                    SELECT id FROM inbound_event_parts
                    WHERE tenant_id = :t AND state = 'pending'
                      AND (dispatched_at IS NULL
                           OR dispatched_at < now() - make_interval(secs => :again))
                    ORDER BY id LIMIT greatest(0, :most - (SELECT n FROM running))
                    FOR UPDATE SKIP LOCKED
                )
                UPDATE inbound_event_parts p SET dispatched_at = now(), process_error = NULL
                FROM due WHERE p.tenant_id = :t AND p.id = due.id RETURNING p.id
                """),
                {"t": tenant_id, "again": HAND_OUT_AGAIN_S, "most": PARTS_AT_ONCE},
            )
        )


def _due_replies(conn: Connection, tenant_id: TenantId) -> list[DueReply]:
    """D3, D4."""
    with tenant_transaction(conn, tenant_id):
        conn.execute(
            text("""
            UPDATE outbound_messages SET send_state = 'unknown', error_code = 'interrupted',
                finished_at = now(), waiting_rule = NULL, waiting_since = NULL
            WHERE tenant_id = :t AND send_state = 'sending'
              AND claimed_at < now() - make_interval(secs => :stale)
            """),
            {"t": tenant_id, "stale": STALE_SENDING_S},
        )
        return take_due(conn, tenant_id)


def take_due(conn: Connection, tenant_id: TenantId) -> list[DueReply]:
    """The due replies that may leave now: the first open one of each conversation (EC-10), and no
    more than an organisation may have on its way (023 O5). They are marked as handed out, in the
    caller's transaction. One whose file is not at the provider yet goes there first (023 O1)."""
    # Two at once would each count without the other's.
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('channel:replies:' || :t, 0))"),
        {"t": str(int(tenant_id))},
    )
    ids = {"t": tenant_id, "again": HAND_OUT_AGAIN_S, "claimed": UPLOAD_CLAIMED_S}
    replies: list[DueReply] = []
    for upload, most in ((False, REPLIES_AT_ONCE), (True, UPLOADS_AT_ONCE)):
        found = conn.scalars(_TAKE_DUE, {**ids, "upload": upload, "most": most})
        replies += [DueReply(id_, upload) for id_ in sorted(found)]
    return replies


# 023 O6: a suspended organisation's replies wait, also the ones that follow one another.
ACTIVE = "EXISTS (SELECT FROM tenants WHERE id = :t AND status = 'active')"
_UPLOAD_FIRST = "({0}.media_storage_key IS NOT NULL AND {0}.provider_media_id IS NULL)"
_TAKE_DUE = text(f"""
    WITH running AS (
        SELECT count(*) AS n FROM outbound_messages r
        WHERE r.tenant_id = :t AND r.send_state IN ('queued', 'sending')
          AND {_UPLOAD_FIRST.format("r")} = :upload
          AND (r.send_state = 'sending'
               OR r.dispatched_at >= now() - make_interval(secs => :again)
               OR r.upload_claimed_at >= now() - make_interval(secs => :claimed))
    ), due AS MATERIALIZED (
        SELECT o.id FROM outbound_messages o
        WHERE o.tenant_id = :t AND o.send_state = 'queued' AND o.not_before <= now()
          AND {ACTIVE} AND {_UPLOAD_FIRST.format("o")} = :upload
          AND (o.dispatched_at IS NULL
               OR o.dispatched_at < now() - make_interval(secs => :again))
          AND (o.upload_claimed_at IS NULL
               OR o.upload_claimed_at < now() - make_interval(secs => :claimed))
          AND NOT EXISTS (
              SELECT FROM outbound_messages e
              WHERE e.tenant_id = o.tenant_id AND e.conversation_id = o.conversation_id
                AND e.id < o.id AND e.send_state IN ('queued', 'sending'))
        ORDER BY o.id LIMIT greatest(0, :most - (SELECT n FROM running))
        FOR UPDATE SKIP LOCKED
    )
    UPDATE outbound_messages o SET dispatched_at = now() FROM due
    WHERE o.tenant_id = :t AND o.id = due.id RETURNING o.id
""")
