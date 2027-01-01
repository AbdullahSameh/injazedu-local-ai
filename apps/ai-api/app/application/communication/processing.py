"""One place of a delivery, applied as a whole or not at all (CM-M1-E4, E6; specs/020
contracts/messaging-core.md P, C and S, contracts/messaging-policy.md K; specs/022
contracts/deliveries.md C; specs/023 contracts/receiving.md I, S, W)."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from app.application.communication.accounts import owner_of
from app.application.communication.contacts import change_addresses, find_writer
from app.application.communication.meta_questions import ask, follow_up
from app.application.communication.stops import Said, choose_offers, stop_or_start
from app.application.platform.tenancy import (
    TenantSubjectMismatch,
    load_tenant_subject,
    tenant_transaction,
)
from app.domain.communication.events import (
    AccountNews,
    ChannelEvent,
    IdentityChange,
    InboundMessage,
    OffersChoice,
    OtherEvent,
    Place,
    Provider,
    Reaction,
    StatusUpdate,
    UnreadableBody,
    UnreadableMessage,
    clean_code,
)
from app.domain.communication.keywords import Normalizer, detect
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import ChannelAdapter

logger = logging.getLogger(__name__)

MAX_TRIES = 5

Channels = Mapping[Provider, ChannelAdapter]


def process_part(
    conn: Connection,
    tenant_id: TenantId,
    part_id: int,
    channels: Channels,
    normalize: Normalizer,
) -> None:
    """P1–P5, for one place of a delivery (022 contracts/deliveries.md C). Nothing leaves here as an
    exception: a database error would repeat what a customer wrote (Core B6)."""
    with tenant_transaction(conn, tenant_id):
        try:
            load_tenant_subject(conn, "inbound_event_parts", tenant_id, part_id)
        except TenantSubjectMismatch:
            return  # It has been logged with its ids.
        # A try counts when it starts, in a step of its own, so a delivery that kills the process
        # stops too (D-CM-05).
        tries = conn.scalar(
            text("""
            UPDATE inbound_event_parts SET attempts = attempts + 1
            WHERE tenant_id = :t AND id = :id AND state = 'pending' RETURNING attempts
            """),
            {"t": tenant_id, "id": part_id},
        )
    if tries is None:
        return
    if tries > MAX_TRIES:
        _give_up(conn, tenant_id, part_id, "error")
        return
    try:
        with tenant_transaction(conn, tenant_id):
            _apply(conn, tenant_id, part_id, channels, normalize)
    except UnreadableBody:
        _give_up(conn, tenant_id, part_id, "bad_body")
    except Exception as exc:
        logger.error(
            "delivery not processed (%s)",
            type(exc).__name__,
            extra={"tenant_id": tenant_id, "part_id": part_id},
        )
        if tries == MAX_TRIES:
            _give_up(conn, tenant_id, part_id, "error")
        else:
            with tenant_transaction(conn, tenant_id):
                conn.execute(
                    text("""
                    UPDATE inbound_event_parts SET process_error = 'error'
                    WHERE tenant_id = :t AND id = :id AND state = 'pending'
                    """),
                    {"t": tenant_id, "id": part_id},
                )


def _give_up(conn: Connection, tenant_id: TenantId, part_id: int, error: str) -> None:
    with tenant_transaction(conn, tenant_id):
        event_id = conn.scalar(
            text("""
            UPDATE inbound_event_parts SET state = 'failed', process_error = :error
            WHERE tenant_id = :t AND id = :id AND state = 'pending' RETURNING event_id
            """),
            {"t": tenant_id, "id": part_id, "error": error},
        )
        if event_id is not None:
            _settle(conn, event_id)


def _settle(conn: Connection, event_id: int) -> None:
    conn.execute(text("SELECT settle_inbound_event(:id)"), {"id": event_id})


def _apply(
    conn: Connection,
    tenant_id: TenantId,
    part_id: int,
    channels: Channels,
    normalize: Normalizer,
) -> None:
    part = conn.execute(
        text("""
        SELECT event_id, business_account, account FROM inbound_event_parts
        WHERE tenant_id = :t AND id = :id AND state = 'pending' FOR UPDATE
        """),
        {"t": tenant_id, "id": part_id},
    ).one_or_none()
    if part is None:
        return
    delivery = conn.execute(
        text("SELECT id, provider, app_id, body, received_at FROM inbound_events WHERE id = :id"),
        {"id": part.event_id},
    ).one()
    adapter = channels.get(delivery.provider)
    if adapter is None:
        return

    place = Place(part.business_account, part.account)
    locked = _lock(conn, tenant_id, delivery.provider, place)
    # C3: asked only now. Whoever suspends the account changes the row that is locked here, so the
    # answer holds until this step ends (D-PF-155), and only for that row.
    owner = owner_of(conn, delivery.provider, delivery.app_id, place)
    if owner.tenant_id != tenant_id or owner.account_id not in (None, locked):
        conn.execute(
            text("""
            UPDATE inbound_event_parts SET state = 'released' WHERE tenant_id = :t AND id = :id
            """),
            {"t": tenant_id, "id": part_id},
        )
        _settle(conn, delivery.id)
        return

    parsed = adapter.parse(delivery.body)
    complete = parsed.complete
    news: set[str] = set()
    lost = 0
    for event in parsed.events:
        if event.place != place:
            continue
        if isinstance(event, AccountNews):
            news.add(event.about)
            continue
        if isinstance(event, UnreadableMessage):
            lost += 1
            continue
        applied = owner.account_id is not None and _apply_event(
            conn, tenant_id, owner.account_id, event, delivery, normalize, adapter
        )
        complete = applied and complete
    if news:
        _ask_about(conn, tenant_id, place, delivery.app_id, news)
    conn.execute(
        text("""
        UPDATE inbound_event_parts
        SET state = 'processed', processed_at = now(), parse_complete = :complete,
            process_error = NULL, unreadable_messages = :lost
        WHERE tenant_id = :t AND id = :id
        """),
        {"t": tenant_id, "id": part_id, "complete": complete and not lost, "lost": lost},
    )
    if lost:  # 023 P9: nobody sees them in a conversation.
        logger.warning(
            "messages could not be read",
            extra={"tenant_id": tenant_id, "part_id": part_id, "row_count": lost},
        )
    _settle(conn, delivery.id)


def _lock(conn: Connection, tenant_id: TenantId, provider: str, place: Place) -> int | None:
    """C1, D-CM-16: deliveries of one number take turns while a person is looked for."""
    number: int | None = conn.scalar(
        text("""
        SELECT id FROM channel_accounts
        WHERE tenant_id = :t AND provider = :provider AND external_id = :account
        FOR NO KEY UPDATE
        """),
        {"t": tenant_id, "provider": provider, "account": place.account},
    )
    return number


def _apply_event(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    event: ChannelEvent,
    delivery: Any,
    normalize: Normalizer,
    adapter: ChannelAdapter,
) -> bool:
    """P6: True when the event was applied and found what it needed."""
    match event:
        case InboundMessage():
            return _message(conn, tenant_id, account_id, event, delivery, normalize)
        case Reaction():
            return _reaction(conn, tenant_id, account_id, event, delivery)
        case StatusUpdate():
            _status(conn, tenant_id, account_id, event)
            if event.status == "failed" and event.error_code is not None:
                # 023 sending.md E4: the same as if the answer had said so.
                follow_up(conn, tenant_id, account_id, adapter.follows(event.error_code))
            return True
        case IdentityChange():
            at = min(event.occurred_at, delivery.received_at)
            return change_addresses(conn, tenant_id, account_id, event.former, event.current, at)
        case OffersChoice():
            at = min(event.occurred_at, delivery.received_at)
            choose_offers(conn, tenant_id, account_id, event, delivery.id, at)
            return True
        case AccountNews() | OtherEvent() | UnreadableMessage():
            return False


def _ask_about(
    conn: Connection, tenant_id: TenantId, place: Place, app_id: int | None, news: set[str]
) -> None:
    """W2: news is a reason to ask Meta, with the app that signed it. It changes nothing itself."""
    connections = conn.scalars(
        text("""
        SELECT c.id FROM whatsapp_connections c
        JOIN whatsapp_accounts w ON w.tenant_id = c.tenant_id AND w.id = c.whatsapp_account_id
        WHERE c.tenant_id = :t AND w.waba_id = :waba AND c.app_id = :app
          AND c.ended_at IS NULL AND c.token_id IS NOT NULL
        ORDER BY c.id
        """),
        {"t": tenant_id, "waba": place.business_account, "app": app_id},
    ).all()
    for connection_id in connections:
        for kind in sorted(news):
            ask(conn, tenant_id, connection_id, kind)


def _message(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    message: InboundMessage,
    delivery: Any,
    normalize: Normalizer,
) -> bool:
    """C4–C6. A message that is already stored is skipped before anything else, so a repeated one
    never reopens a conversation, moves a time or records a stop again."""
    known = message.kind != "unsupported"
    if _message_id(conn, tenant_id, account_id, message.provider_message_id) is not None:
        return known
    # C5: the customer's own time, and never later than the arrival.
    at = min(message.occurred_at, delivery.received_at)
    writer = find_writer(conn, tenant_id, account_id, message.addresses, message.profile_name, at)
    conversation_id = conn.execute(
        text("SELECT conversation_id FROM ensure_open_conversation(:t, :thread, :at)"),
        {"t": tenant_id, "thread": writer.thread_id, "at": at},
    ).scalar_one()
    quoted = (
        None
        if message.reply_to is None
        else _message_id(conn, tenant_id, account_id, message.reply_to)
    )
    message_id = _store_message(
        conn, tenant_id, account_id, conversation_id, message.provider_message_id, message.kind,
        message.text, quoted, at, delivery, message.unsupported_type,
    )  # fmt: skip
    for file in message.files:
        conn.execute(
            text("""
            INSERT INTO message_attachments (tenant_id, message_id, provider_media_id, mime_type,
                                             size_bytes, sha256, file_name)
            VALUES (:t, :m, :media, :mime, :size, :sha256, :name)
            """),
            {"t": tenant_id, "m": message_id, "media": file.provider_media_id,
             "mime": file.mime_type, "size": file.size_bytes, "sha256": file.sha256,
             "name": file.name},
        )  # fmt: skip
    conn.execute(
        text("""
        INSERT INTO conversation_events (tenant_id, conversation_id, kind, actor_kind, payload,
                                         occurred_at)
        VALUES (:t, :c, 'message_received', 'customer',
                jsonb_build_object('message_id', CAST(:m AS bigint)), :at)
        """),
        {"t": tenant_id, "c": conversation_id, "m": message_id, "at": at},
    )
    conn.execute(
        text("""
        UPDATE channel_threads SET last_inbound_at = greatest(last_inbound_at, :at)
        WHERE tenant_id = :t AND id = :thread
        """),
        {"t": tenant_id, "thread": writer.thread_id, "at": at},
    )
    if message.kind in ("text", "button"):
        stop_or_start(
            conn, tenant_id, account_id, writer, detect(message.text, normalize),
            Said(message_id, conversation_id, at, _button_of(conn, tenant_id, message, quoted)),
        )  # fmt: skip
    return known and (message.reply_to is None or quoted is not None)


def _button_of(
    conn: Connection, tenant_id: TenantId, message: InboundMessage, quoted: int | None
) -> str | None:
    """K8: the purpose of our message whose button this is."""
    if message.kind != "button":
        return None
    purpose: str | None = conn.scalar(
        text("""
        SELECT o.purpose FROM messages m
        JOIN outbound_messages o ON o.tenant_id = m.tenant_id AND o.id = m.outbound_message_id
        WHERE m.tenant_id = :t AND m.id = :m
        """),
        {"t": tenant_id, "m": quoted},
    )
    return purpose or "unknown"


def _reaction(
    conn: Connection, tenant_id: TenantId, account_id: int, event: Reaction, delivery: Any
) -> bool:
    """C7: kept in the conversation of its message. It opens nothing and moves no time (EC-14)."""
    target = conn.execute(
        text("""
        SELECT id, conversation_id FROM messages
        WHERE tenant_id = :t AND channel_account_id = :a AND provider_message_id = :p
        """),
        {"t": tenant_id, "a": account_id, "p": event.target},
    ).one_or_none()
    if target is None:
        return False
    if _message_id(conn, tenant_id, account_id, event.provider_message_id) is None:
        _store_message(
            conn, tenant_id, account_id, target.conversation_id, event.provider_message_id,
            "reaction", event.emoji, target.id, min(event.occurred_at, delivery.received_at),
            delivery,
        )  # fmt: skip
    return True


def _status(conn: Connection, tenant_id: TenantId, account_id: int, event: StatusUpdate) -> None:
    pricing = None if event.pricing is None else json.dumps(dict(event.pricing))
    conn.execute(
        text("""
        SELECT apply_status(:t, :a, :p, :status, :at, :reference, :error, CAST(:pricing AS jsonb))
        """),
        {"t": tenant_id, "a": account_id, "p": event.provider_message_id, "status": event.status,
         "at": event.occurred_at, "reference": event.reference,
         "error": clean_code(event.error_code), "pricing": pricing},
    )  # fmt: skip


def _message_id(
    conn: Connection, tenant_id: TenantId, account_id: int, provider_message_id: str
) -> int | None:
    found: int | None = conn.scalar(
        text("""
        SELECT id FROM messages
        WHERE tenant_id = :t AND channel_account_id = :a AND provider_message_id = :p
        """),
        {"t": tenant_id, "a": account_id, "p": provider_message_id},
    )
    return found


def _store_message(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    conversation_id: int,
    provider_message_id: str,
    kind: str,
    content: str | None,
    reply_to: int | None,
    at: datetime,
    delivery: Any,
    unsupported_type: str | None = None,
) -> int:
    return int(
        conn.execute(
            text("""
            INSERT INTO messages (tenant_id, conversation_id, channel_account_id, direction,
                                  provider_message_id, kind, text, reply_to_message_id,
                                  provider_ts, received_at, origin, inbound_event_id,
                                  unsupported_type)
            VALUES (:t, :c, :a, 'in', :p, :kind, :content, :reply_to, :at, :received, 'customer',
                    :event, :unsupported)
            RETURNING id
            """),
            {"t": tenant_id, "c": conversation_id, "a": account_id, "p": provider_message_id,
             "kind": kind, "content": content, "reply_to": reply_to, "at": at,
             "received": delivery.received_at, "event": delivery.id,
             "unsupported": unsupported_type},
        ).scalar_one()
    )  # fmt: skip
