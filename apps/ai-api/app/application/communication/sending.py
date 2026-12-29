"""One reply: taken, asked, sent and settled (CM-M1-E5; specs/020 contracts/messaging-core.md O).

This is the only module that calls a channel's `send`, and only after an `allow` that was recorded
in the step that took the reply (O7, Core N1). `tests/communication/test_policy_in_sending.py` reads
the source for it.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

from app.application.communication.dispatch import take_due
from app.application.communication.processing import Channels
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
from app.domain.communication.policy import VERSION, SendFacts, decide
from app.domain.communication.sending import SEND_TIMEOUT_S, after
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import AccountRef, ChannelAdapter, Secret

logger = logging.getLogger(__name__)

# The pauses before the outcome is stored again (D-CM-21).
_STORE_AGAIN_S = (0.1, 0.5)

# Given the connection, the organisation and its number (022 contracts/vault.md O5).
SecretFor = Callable[[Connection, TenantId, int], Secret]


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
    secret_for: SecretFor,
) -> int | None:
    """O1–O8. Returns the conversation's next reply, already marked as handed out, or None."""
    taken = await conn.run_sync(_take, tenant_id, outbound_id, channels)
    if taken is None:
        return await conn.run_sync(_next, tenant_id, outbound_id)
    outcome = await _call(conn, taken, secret_for, tenant_id)
    for pause in (*_STORE_AGAIN_S, None):
        try:
            await conn.run_sync(_settle, tenant_id, outbound_id, outcome, taken.attempts)
            break
        except DBAPIError as exc:
            logger.error(
                "outcome of a reply not stored (%s)",
                type(exc.orig).__name__,
                extra={"tenant_id": tenant_id, "outbound_id": outbound_id},
            )
            if pause is None:
                return None  # It stays `sending`, and the dispatcher makes it `unknown` (D4).
            await asyncio.sleep(pause)
    return await conn.run_sync(_next, tenant_id, outbound_id)


async def _call(
    conn: AsyncConnection, taken: Taken, secret_for: SecretFor, tenant_id: TenantId
) -> SendOutcome:
    """O3: no transaction is open while the channel is asked. What an adapter did not foresee is
    `unknown`, because nobody can prove that nothing was sent (D-CM-19)."""
    extra = {"tenant_id": tenant_id, "outbound_id": taken.request.reference}
    try:
        secret = await conn.run_sync(secret_for, tenant_id, taken.account.id)
    except Exception as exc:
        logger.error("no secret for a channel account (%s)", type(exc).__name__, extra=extra)
        return Rejected("no_secret", retryable=True, provably_not_sent=True)
    try:
        return await asyncio.wait_for(
            taken.adapter.send(taken.account, secret, taken.request), SEND_TIMEOUT_S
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
            text("""
            SELECT o.*, a.provider, a.external_id FROM outbound_messages o
            JOIN channel_accounts a ON a.tenant_id = o.tenant_id AND a.id = o.channel_account_id
            WHERE o.tenant_id = :t AND o.id = :o AND o.send_state = 'queued'
              AND o.not_before <= now()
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
            _finish(conn, scope, "rejected", "no_adapter")
            return None

        facts = SendFacts(**conn.execute(_FACTS, scope).mappings().one())
        verdict = decide(facts)
        conn.execute(
            text("""
            INSERT INTO policy_decisions (tenant_id, outbound_message_id, policy_version, verdict,
                                          rule_codes, facts)
            VALUES (:t, :o, :version, :verdict, :rules, CAST(:facts AS jsonb))
            """),
            {**scope, "version": VERSION, "verdict": verdict.answer, "rules": list(verdict.rules),
             "facts": json.dumps(asdict(facts))},
        )  # fmt: skip
        if verdict.answer != "allow":
            _finish(conn, scope, "blocked", verdict.rules[0])
            return None
        attempts = conn.execute(
            text("""
            UPDATE outbound_messages SET send_state = 'sending', claimed_at = now(),
                                         attempts = attempts + 1, error_code = NULL
            WHERE tenant_id = :t AND id = :o RETURNING attempts
            """),
            scope,
        ).scalar_one()
        account = AccountRef(reply.channel_account_id, reply.external_id)
        return Taken(adapter, account, _request(conn, scope, reply), attempts)


def _finish(conn: Connection, scope: dict[str, int], state: str, error: str | None) -> None:
    conn.execute(
        text("""
        UPDATE outbound_messages SET send_state = :state, error_code = :error, finished_at = now()
        WHERE tenant_id = :t AND id = :o
        """),
        {**scope, "state": state, "error": error},
    )


# F1. One query, so that all facts are of the same moment.
_FACTS = text("""
    SELECT a.provider, a.status AS account_status, a.sending_enabled, o.kind, o.origin, o.purpose,
           w.is_open AS window_open,
           EXISTS (SELECT FROM messages m
                   WHERE m.tenant_id = o.tenant_id AND m.conversation_id = o.conversation_id
                     AND m.direction = 'in' AND m.kind <> 'reaction') AS customer_wrote,
           coalesce(own.action = 'opt_in', false) AS opted_in,
           coalesce(own.action = 'opt_out', false) AS opted_out,
           coalesce(service.action = 'opt_out', false) AS stopped,
           service.action IS NOT DISTINCT FROM 'opt_out' AND EXISTS (
               SELECT FROM messages m
               JOIN conversations mc ON mc.tenant_id = m.tenant_id AND mc.id = m.conversation_id
               WHERE m.tenant_id = o.tenant_id AND mc.thread_id = c.thread_id
                 AND m.direction = 'in' AND m.kind <> 'reaction'
                 AND m.provider_ts > service.occurred_at) AS wrote_since_stop,
           (SELECT count(*) FROM outbound_messages s
            JOIN conversations sc ON sc.tenant_id = s.tenant_id AND sc.id = s.conversation_id
            WHERE s.tenant_id = o.tenant_id AND sc.thread_id = c.thread_id AND s.id <> o.id
              AND s.origin = 'system' AND s.send_state NOT IN ('rejected', 'blocked', 'cancelled')
              AND service.action = 'opt_out' AND s.created_at >= service.occurred_at
           ) AS confirmations_since_stop
    FROM outbound_messages o
    JOIN channel_accounts a ON a.tenant_id = o.tenant_id AND a.id = o.channel_account_id
    JOIN conversations c ON c.tenant_id = o.tenant_id AND c.id = o.conversation_id
    JOIN channel_thread_window w ON w.tenant_id = c.tenant_id AND w.thread_id = c.thread_id
    JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
    JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
    LEFT JOIN contact_consent_current own
      ON own.tenant_id = o.tenant_id AND own.contact_id = i.contact_id
     AND own.channel_account_id = o.channel_account_id AND own.purpose = o.purpose
    LEFT JOIN contact_consent_current service
      ON service.tenant_id = o.tenant_id AND service.contact_id = i.contact_id
     AND service.channel_account_id = o.channel_account_id AND service.purpose = 'service'
    WHERE o.tenant_id = :t AND o.id = :o
""")


def _request(conn: Connection, scope: dict[str, int], reply: Any) -> SendRequest:
    addresses = conn.execute(
        text("""
        SELECT i.kind, i.value FROM conversations c
        JOIN channel_threads t ON t.tenant_id = c.tenant_id AND t.id = c.thread_id
        JOIN contact_identities own
          ON own.tenant_id = t.tenant_id AND own.id = t.contact_identity_id
        JOIN contact_identities i ON i.tenant_id = own.tenant_id AND i.contact_id = own.contact_id
                                 AND i.channel_account_id = t.channel_account_id
        WHERE c.tenant_id = :t AND c.id = :c AND i.value IS NOT NULL
        ORDER BY i.id <> own.id, i.last_seen_at DESC, i.id
        """),
        {"t": scope["t"], "c": reply.conversation_id},
    ).all()
    template = None
    if reply.message_template_id is not None:
        row = conn.execute(
            text("SELECT name, language FROM message_templates WHERE tenant_id = :t AND id = :id"),
            {"t": scope["t"], "id": reply.message_template_id},
        ).one()
        template = TemplateContent(row.name, row.language, reply.template_params or {})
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
            OutgoingFile(reply.media_storage_key, reply.media_mime_type)
            if reply.media_storage_key
            else None
        ),
        reply_to=quoted,
    )


def _settle(
    conn: Connection, tenant_id: TenantId, outbound_id: int, outcome: SendOutcome, attempts: int
) -> None:
    """O4. A status may have settled the reply already: then nothing changes (S3)."""
    with tenant_transaction(conn, tenant_id):
        if isinstance(outcome, Accepted):
            conn.execute(
                text("SELECT accept_outbound(:t, :o, :p, now())"),
                {"t": tenant_id, "o": outbound_id, "p": outcome.provider_message_id},
            )
            return
        step = after(outcome, attempts)
        conn.execute(
            text("""
            UPDATE outbound_messages SET send_state = :state, error_code = :error,
                not_before = CASE WHEN :state = 'queued'
                                  THEN now() + make_interval(secs => :pause) ELSE not_before END,
                dispatched_at = CASE WHEN :state = 'queued' THEN NULL ELSE dispatched_at END,
                finished_at = CASE WHEN :state = 'queued' THEN NULL ELSE now() END
            WHERE tenant_id = :t AND id = :o AND send_state = 'sending'
            """),
            {"t": tenant_id, "o": outbound_id, "state": step.state, "error": step.error_code,
             "pause": step.pause_s},
        )  # fmt: skip


def _next(conn: Connection, tenant_id: TenantId, outbound_id: int) -> int | None:
    """O8: the next reply of the conversation leaves at once, and not at the next pass."""
    with tenant_transaction(conn, tenant_id):
        conversation_id = conn.scalar(
            text("SELECT conversation_id FROM outbound_messages WHERE tenant_id = :t AND id = :o"),
            {"t": tenant_id, "o": outbound_id},
        )
        due = take_due(conn, tenant_id, conversation_id) if conversation_id is not None else []
        return next(iter(due), None)
