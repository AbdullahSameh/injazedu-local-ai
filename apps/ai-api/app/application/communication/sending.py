"""One reply: taken, asked, sent and settled (CM-M1-E5; specs/020 contracts/messaging-core.md O).

This is the only module that calls a channel's `send`, and only after an `allow` that was recorded
in the step that took the reply (O7, Core N1). `tests/communication/test_policy_in_sending.py` reads
the source for it. A file goes to the provider first (`reply_files.py`; specs/023
contracts/sending.md O, U).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.application.communication.dispatch import ACTIVE, DueReply, take_due
from app.application.communication.meta_questions import follow_up
from app.application.communication.processing import Channels
from app.application.communication.rules import finish, may_leave, wait
from app.application.platform.tenancy import load_tenant_subject, tenant_transaction
from app.domain.communication.events import (
    Accepted,
    Address,
    OutgoingFile,
    Rejected,
    SendOutcome,
    SendRequest,
    TemplateContent,
    Unknown,
)
from app.domain.communication.sending import SEND_TIMEOUT_S, after
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import AccountRef, ChannelAdapter, Credentials

logger = logging.getLogger(__name__)

# The pauses before the outcome is stored again (D-CM-21).
_STORE_AGAIN_S = (0.1, 0.5)

# Given the connection, the organisation and its number (022 contracts/vault.md O5).
CredentialsFor = Callable[[Connection, TenantId, int], Credentials]


@dataclass(frozen=True)
class Taken:
    """A reply that is `sending`, with what the channel needs."""

    adapter: ChannelAdapter
    account: AccountRef
    request: SendRequest
    attempts: int


async def send_reply(
    conn: AsyncConnection,
    tenant_id: TenantId,
    outbound_id: int,
    channels: Channels,
    credentials_for: CredentialsFor,
) -> list[DueReply]:
    """O1–O8. Returns the organisation's next replies, already marked as handed out."""
    taken = await conn.run_sync(_take, tenant_id, outbound_id, channels)
    if taken is None:
        return await conn.run_sync(next_replies, tenant_id)
    outcome = await _call(conn, taken, credentials_for, tenant_id)
    if not await stored(conn, tenant_id, outbound_id, _settle, outcome, taken):
        return []  # It stays `sending`, and the dispatcher makes it `unknown` (D4).
    return await conn.run_sync(next_replies, tenant_id)


async def stored(
    conn: AsyncConnection,
    tenant_id: TenantId,
    outbound_id: int,
    settle: Callable[..., None],
    *what: object,
) -> bool:
    """D-CM-21: the call is over, so its outcome is worth three tries."""
    for pause in (*_STORE_AGAIN_S, None):
        try:
            await conn.run_sync(settle, tenant_id, outbound_id, *what)
            return True
        except DBAPIError as exc:
            logger.error(
                "outcome of a reply not stored (%s)",
                type(exc.orig).__name__,
                extra={"tenant_id": tenant_id, "outbound_id": outbound_id},
            )
            if pause is not None:
                await asyncio.sleep(pause)
    return False


async def _call(
    conn: AsyncConnection, taken: Taken, credentials_for: CredentialsFor, tenant_id: TenantId
) -> SendOutcome:
    """O3: no transaction is open while the channel is asked. What an adapter did not foresee is
    `unknown`, because nobody can prove that nothing was sent (D-CM-19)."""
    extra = {"tenant_id": tenant_id, "outbound_id": taken.request.reference}
    try:
        credentials = await conn.run_sync(credentials_for, tenant_id, taken.account.id)
    except Exception as exc:
        logger.error("no credentials for a channel account (%s)", type(exc).__name__, extra=extra)
        return Rejected("no_secret", retryable=True, provably_not_sent=True)
    try:
        return await asyncio.wait_for(
            taken.adapter.send(taken.account, credentials, taken.request), SEND_TIMEOUT_S
        )
    except TimeoutError:
        return Unknown("timeout")
    except Exception as exc:
        logger.error("a channel failed while sending (%s)", type(exc).__name__, extra=extra)
        return Unknown("error")


def _take(
    conn: Connection, tenant_id: TenantId, outbound_id: int, channels: Channels
) -> Taken | None:
    """O2: lock, ask the rules, record the answer and take the reply, in one transaction."""
    with tenant_transaction(conn, tenant_id):
        load_tenant_subject(conn, "outbound_messages", tenant_id, outbound_id)
        scope = {"t": tenant_id, "o": outbound_id}
        reply = conn.execute(
            text(f"""
            SELECT o.*, a.provider, a.external_id, w.waba_id FROM outbound_messages o
            JOIN channel_accounts a ON a.tenant_id = o.tenant_id AND a.id = o.channel_account_id
            LEFT JOIN whatsapp_accounts w
              ON w.tenant_id = a.tenant_id AND w.id = a.whatsapp_account_id
            WHERE o.tenant_id = :t AND o.id = :o AND o.send_state = 'queued' AND {ACTIVE}
              AND o.not_before <= now()
              AND (o.media_storage_key IS NULL OR o.provider_media_id IS NOT NULL)
              AND NOT EXISTS (
                  SELECT FROM outbound_messages e
                  WHERE e.tenant_id = o.tenant_id AND e.conversation_id = o.conversation_id
                    AND e.id < o.id AND e.send_state IN ('queued', 'sending'))
            FOR UPDATE OF o
            """),
            scope,
        ).one_or_none()
        if reply is None:
            return None
        adapter = channels.get(reply.provider)
        if adapter is None:
            finish(conn, tenant_id, outbound_id, "rejected", "no_adapter")
            return None
        facts = may_leave(conn, tenant_id, outbound_id)
        if facts is None:
            return None
        attempts = conn.execute(
            text("""
            UPDATE outbound_messages
            SET send_state = 'sending', claimed_at = now(), attempts = attempts + 1,
                error_code = NULL, outside_window = :outside
            WHERE tenant_id = :t AND id = :o RETURNING attempts
            """),
            {**scope, "outside": not facts.window_open},  # P8 counts them.
        ).scalar_one()
        account = AccountRef(reply.channel_account_id, reply.external_id, reply.waba_id)
        return Taken(adapter, account, _request(conn, scope, reply), attempts)


def _request(conn: Connection, scope: dict[str, int], reply: Any) -> SendRequest:
    addresses = conn.execute(
        text("""
        SELECT i.kind, i.value FROM conversations c
        JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
        JOIN contact_identities own
          ON own.tenant_id = t.tenant_id AND own.id = t.contact_identity_id
        JOIN contact_identities i ON i.tenant_id = own.tenant_id AND i.contact_id = own.contact_id
                                 AND i.channel_account_id = t.channel_account_id
        WHERE c.tenant_id = :t AND c.id = :c AND i.value IS NOT NULL AND i.retired_at IS NULL
        -- 023 M2: where the latest message came from, and the number if it had both.
        ORDER BY i.last_seen_at DESC, i.kind NOT IN ('wa_id', 'phone'), i.id
        """),
        {"t": scope["t"], "c": reply.conversation_id},
    ).all()
    template = None
    if reply.message_template_id is not None:
        row = conn.execute(
            text("""
            SELECT name, language, components FROM message_templates
            WHERE tenant_id = :t AND id = :id
            """),
            {"t": scope["t"], "id": reply.message_template_id},
        ).one()
        template = TemplateContent(
            row.name, row.language, reply.template_params or {}, tuple(row.components)
        )
    quoted = None
    if reply.reply_to_message_id is not None:
        quoted = conn.scalar(
            text("SELECT provider_message_id FROM messages WHERE tenant_id = :t AND id = :id"),
            {"t": scope["t"], "id": reply.reply_to_message_id},
        )
    return SendRequest(
        reference=reply.id,
        to=tuple(Address(row.kind, row.value) for row in addresses),
        text=reply.body,
        template=template,
        file=(
            OutgoingFile(
                reply.media_storage_key, reply.media_mime_type, reply.media_file_name,
                reply.provider_media_id,
            )
            if reply.media_storage_key
            else None
        ),
        reply_to=quoted,
    )


def _settle(
    conn: Connection, tenant_id: TenantId, outbound_id: int, outcome: SendOutcome, taken: Taken
) -> None:
    """O4. A status may have settled the reply already: then nothing changes (S3)."""
    with tenant_transaction(conn, tenant_id):
        if isinstance(outcome, Accepted):
            conn.execute(
                text("SELECT accept_outbound(:t, :o, :p, now())"),
                {"t": tenant_id, "o": outbound_id, "p": outcome.provider_message_id},
            )
            conn.execute(
                text("""
                UPDATE outbound_messages SET waiting_rule = NULL, waiting_since = NULL
                WHERE tenant_id = :t AND id = :o AND waiting_rule IS NOT NULL
                """),
                {"t": tenant_id, "o": outbound_id},
            )
            return
        settle_refusal(conn, tenant_id, outbound_id, outcome, taken.attempts, "sending")
        if isinstance(outcome, Rejected):
            follow_up(conn, tenant_id, taken.account.id, taken.adapter.follows(outcome.code))


def settle_refusal(
    conn: Connection,
    tenant_id: TenantId,
    outbound_id: int,
    outcome: Rejected | Unknown,
    attempts: int,
    state: str,
) -> None:
    """What did not leave: it waits, is tried again, or has ended. `state` is the one in which it
    was taken: a reply whose file is uploaded is still `queued`."""
    step = after(outcome, attempts)
    if step.waiting_rule is not None:
        wait(
            conn, tenant_id, outbound_id, step.waiting_rule, step.pause_s, error=step.error_code,
            tried=True,
        )  # fmt: skip
        return
    conn.execute(
        text("""
        UPDATE outbound_messages SET send_state = :next, error_code = :error,
            not_before = CASE WHEN :next = 'queued'
                              THEN now() + make_interval(secs => :pause) ELSE not_before END,
            dispatched_at = CASE WHEN :next = 'queued' THEN NULL ELSE dispatched_at END,
            finished_at = CASE WHEN :next = 'queued' THEN NULL ELSE now() END,
            waiting_rule = NULL, waiting_since = NULL, upload_claimed_at = NULL
        WHERE tenant_id = :t AND id = :o AND send_state = :state
        """),
        {"t": tenant_id, "o": outbound_id, "state": state, "next": step.state,
         "error": step.error_code, "pause": step.pause_s},
    )  # fmt: skip


def next_replies(conn: Connection, tenant_id: TenantId) -> list[DueReply]:
    """O8: what comes next leaves at once, and not at the next pass."""
    with tenant_transaction(conn, tenant_id):
        return take_due(conn, tenant_id)
