"""One delivery, applied as a whole or not at all (CM-M1-E4, E6; specs/020
contracts/messaging-core.md P, C and S, contracts/messaging-policy.md K)."""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from app.application.communication.accounts import Route, routes
from app.application.communication.contacts import Writer, find_writer
from app.application.platform.tenancy import TenantSubjectMismatch, tenant_transaction
from app.domain.communication.events import (
    ChannelEvent,
    InboundMessage,
    OtherEvent,
    Provider,
    Reaction,
    StatusUpdate,
    UnreadableBody,
    clean_code,
)
from app.domain.communication.keywords import Normalizer, detect
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import ChannelAdapter

logger = logging.getLogger(__name__)

MAX_TRIES = 5

Channels = Mapping[Provider, ChannelAdapter]


def process_event(
    conn: Connection,
    tenant_id: TenantId,
    event_id: int,
    channels: Channels,
    normalize: Normalizer,
) -> None:
    """P1–P5. Nothing leaves here as an exception: a database error would repeat what a customer
    wrote (Core B6)."""
    with tenant_transaction(conn, tenant_id):
        # A try counts when it starts, in a step of its own, so a delivery that kills the process
        # stops too (D-CM-05).
        tries = conn.scalar(
            text("""
            UPDATE inbound_events SET attempts = attempts + 1
            WHERE id = :id AND state = 'pending' RETURNING attempts
            """),
            {"id": event_id},
        )
    if tries is None:
        return
    if tries > MAX_TRIES:
        _give_up(conn, tenant_id, event_id, "error")
        return
    try:
        with tenant_transaction(conn, tenant_id):
            _apply(conn, tenant_id, event_id, channels, normalize)
    except TenantSubjectMismatch:
        logger.warning(
            "tenant_subject_mismatch", extra={"tenant_id": tenant_id, "event_id": event_id}
        )
    except UnreadableBody:
        _give_up(conn, tenant_id, event_id, "bad_body")
    except Exception as exc:
        logger.error(
            "delivery not processed (%s)",
            type(exc).__name__,
            extra={"tenant_id": tenant_id, "event_id": event_id},
        )
        if tries == MAX_TRIES:
            _give_up(conn, tenant_id, event_id, "error")
        else:
            with tenant_transaction(conn, tenant_id):
                conn.execute(
                    text("""
                    UPDATE inbound_events SET process_error = 'error'
                    WHERE id = :id AND state = 'pending'
                    """),
                    {"id": event_id},
                )


def _give_up(conn: Connection, tenant_id: TenantId, event_id: int, error: str) -> None:
    with tenant_transaction(conn, tenant_id):
        conn.execute(
            text("""
            UPDATE inbound_events SET state = 'failed', process_error = :error
            WHERE id = :id AND state = 'pending'
            """),
            {"id": event_id, "error": error},
        )


def _apply(
    conn: Connection,
    tenant_id: TenantId,
    event_id: int,
    channels: Channels,
    normalize: Normalizer,
) -> None:
    delivery = conn.execute(
        text("""
        SELECT id, provider, body, received_at FROM inbound_events
        WHERE id = :id AND state = 'pending' FOR UPDATE
        """),
        {"id": event_id},
    ).one_or_none()
    adapter = None if delivery is None else channels.get(delivery.provider)
    if delivery is None or adapter is None:
        return

    accounts = routes(conn, delivery.provider, adapter.accounts(delivery.body))
    # P3: the dispatcher found this organisation, and it is checked again here.
    if any(route is not None and route.tenant_id != tenant_id for route in accounts.values()):
        raise TenantSubjectMismatch
    parsed = adapter.parse(delivery.body)
    _lock(conn, tenant_id, parsed.events, accounts)

    complete = parsed.complete
    for event in parsed.events:
        route = accounts.get(event.account)
        if route is None:
            continue
        applied = _apply_event(conn, tenant_id, route.account_id, event, delivery, normalize)
        complete = applied and complete

    # P4: with an account we do not know, the known parts are applied and the delivery stays open
    # to another try.
    routable = bool(accounts) and None not in accounts.values()
    conn.execute(
        text("""
        UPDATE inbound_events
        SET state = CASE WHEN :routable THEN 'processed' ELSE 'unroutable' END,
            processed_at = CASE WHEN :routable THEN now() END,
            parse_complete = CASE WHEN :routable THEN :complete END,
            process_error = CASE WHEN :routable THEN NULL ELSE 'unknown_account' END
        WHERE id = :id
        """),
        {"id": event_id, "routable": routable, "complete": complete},
    )


def _lock(
    conn: Connection,
    tenant_id: TenantId,
    events: tuple[ChannelEvent, ...],
    accounts: Mapping[str, Route | None],
) -> None:
    """C1, D-CM-16: deliveries of one account take turns while a person is looked for. In the order
    of the ids, so two deliveries never wait for each other."""
    named = {accounts.get(event.account) for event in events if isinstance(event, InboundMessage)}
    conn.execute(
        text("""
        SELECT id FROM channel_accounts WHERE tenant_id = :t AND id = ANY (:ids)
        ORDER BY id FOR NO KEY UPDATE
        """),
        {"t": tenant_id, "ids": [route.account_id for route in named if route is not None]},
    )


def _apply_event(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    event: ChannelEvent,
    delivery: Any,
    normalize: Normalizer,
) -> bool:
    """P6: True when the event was applied and found what it needed."""
    match event:
        case InboundMessage():
            return _message(conn, tenant_id, account_id, event, delivery, normalize)
        case Reaction():
            return _reaction(conn, tenant_id, account_id, event, delivery)
        case StatusUpdate():
            _status(conn, tenant_id, account_id, event)
            return True
        case OtherEvent():
            return False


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
        message.text, quoted, at, delivery,
    )  # fmt: skip
    for file in message.files:
        conn.execute(
            text("""
            INSERT INTO message_attachments (tenant_id, message_id, provider_media_id, mime_type,
                                             size_bytes, sha256)
            VALUES (:t, :m, :media, :mime, :size, :sha256)
            """),
            {"t": tenant_id, "m": message_id, "media": file.provider_media_id,
             "mime": file.mime_type, "size": file.size_bytes, "sha256": file.sha256},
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
    if message.kind == "text":
        _stop_or_start(
            conn, tenant_id, account_id, writer, conversation_id, message_id, at,
            detect(message.text, normalize),
        )  # fmt: skip
    return known and (message.reply_to is None or quoted is not None)


def _stop_or_start(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    writer: Writer,
    conversation_id: int,
    message_id: int,
    at: datetime,
    word: str | None,
) -> None:
    """Policy K4, K5: in the step that stores the message, with the message as its proof."""
    if word is None:
        return
    if word == "start" and not _stopped(conn, tenant_id, account_id, writer.contact_id):
        return
    action, purposes = (
        ("opt_out", ("service", "utility", "marketing"))
        if word == "stop"
        else ("opt_in", ("service", "utility"))
    )
    for purpose in purposes:
        conn.execute(
            text("""
            SELECT record_consent(:t, :contact, :account, :purpose, :action, 'keyword',
                                  :evidence, :at, NULL, :conversation)
            """),
            {"t": tenant_id, "contact": writer.contact_id, "account": account_id,
             "purpose": purpose, "action": action, "evidence": f"message:{message_id}", "at": at,
             "conversation": conversation_id},
        )  # fmt: skip


def _stopped(conn: Connection, tenant_id: TenantId, account_id: int, contact_id: int) -> bool:
    return bool(
        conn.scalar(
            text("""
            SELECT action = 'opt_out' FROM contact_consent_current
            WHERE tenant_id = :t AND channel_account_id = :a AND contact_id = :c
              AND purpose = 'service'
            """),
            {"t": tenant_id, "a": account_id, "c": contact_id},
        )
    )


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
) -> int:
    return int(
        conn.execute(
            text("""
            INSERT INTO messages (tenant_id, conversation_id, channel_account_id, direction,
                                  provider_message_id, kind, text, reply_to_message_id,
                                  provider_ts, received_at, origin, inbound_event_id)
            VALUES (:t, :c, :a, 'in', :p, :kind, :content, :reply_to, :at, :received, 'customer',
                    :event)
            RETURNING id
            """),
            {"t": tenant_id, "c": conversation_id, "a": account_id, "p": provider_message_id,
             "kind": kind, "content": content, "reply_to": reply_to, "at": at,
             "received": delivery.received_at, "event": delivery.id},
        ).scalar_one()
    )  # fmt: skip
