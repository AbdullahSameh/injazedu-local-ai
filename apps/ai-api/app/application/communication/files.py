"""Customers' files, from Meta into the media store (CM-M2-E3, FR-1531…FR-1534; specs/023
contracts/receiving.md F, D-CM-31, D-CM-54).

Only the service `ai-media` runs this, on a queue of its own: a file may take minutes, and replies
and moderation do not wait for it. The row says everything: what is due, who has it, how often it
was tried and why it did not come. No name and no address of a file is ever logged.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.application.communication.meta_questions import ask_about_number
from app.application.communication.processing import Channels
from app.application.platform.tenancy import load_tenant_subject, tenant_transaction
from app.domain.platform.media import MediaChanged, MediaStore, MediaTooLarge, StoredMedia
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import (
    NOT_FOUND,
    AccountRef,
    ChannelAdapter,
    Credentials,
    MediaFailed,
    MediaRef,
)

logger = logging.getLogger(__name__)

CredentialsFor = Callable[[Connection, TenantId, int], Credentials]

MB = 1024 * 1024
MOST_BYTES = 100 * MB
# F2. One organisation's large files take only a share of the threads.
AT_ONCE = 2
CLAIMED_FOR_S = 900
# F3. At a megabyte a second, and a minute to begin with.
BEGINS_S = 60
# F5.
PAUSES_S = (10, 30, 120, 600, 3600)
THEN_EVERY_S = 6 * 3600
META_KEEPS_DAYS = 7
# Of the view `channel_readiness`: Meta would give us a file of this number now.
FETCHABLE = """r.account_in_use AND r.app_in_use AND NOT r.account_blocked
                      AND r.token_secret_id IS NOT NULL"""
DISK_FULL = "disk_full"
FULL_PAUSE_S = 600


@dataclass(frozen=True)
class _Wanted:
    adapter: ChannelAdapter
    account: AccountRef
    ref: MediaRef
    size_bytes: int | None
    sha256: str | None
    tries: int
    last_error: str | None


@dataclass(frozen=True)
class _Came:
    stored: StoredMedia
    mime_type: str | None


# --- Handing out ---


def due_files(conn: Connection, tenant_id: TenantId) -> list[int]:
    """F2: the oldest first, and at most two of an organisation at a time. A suspended one is asked
    as well (F10): Meta deletes a file after 7 days. What has no access to Meta now is left alone,
    and due again with its access."""
    with tenant_transaction(conn, tenant_id):
        # Two passes at once would each count without the other's.
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended('channel:files:' || :t, 0))"),
            {"t": str(int(tenant_id))},
        )
        ids = {"t": tenant_id, "claimed": CLAIMED_FOR_S}
        conn.execute(
            text("""
            UPDATE message_attachments a
            SET download_state = 'expired', claimed_at = NULL, not_before = now(),
                last_error = coalesce(a.last_error, 'too_late')
            FROM messages m
            WHERE a.tenant_id = :t AND a.download_state = 'pending'
              AND (a.claimed_at IS NULL OR a.claimed_at < now() - make_interval(secs => :claimed))
              AND m.tenant_id = a.tenant_id AND m.id = a.message_id
              AND m.received_at < now() - make_interval(days => :days)
            """),
            {**ids, "days": META_KEEPS_DAYS},
        )
        return sorted(
            conn.scalars(
                text(f"""
                WITH running AS (
                    SELECT count(*) AS n FROM message_attachments
                    WHERE tenant_id = :t AND download_state = 'pending'
                      AND claimed_at >= now() - make_interval(secs => :claimed)
                ), due AS MATERIALIZED (
                    SELECT a.id FROM message_attachments a
                    JOIN messages m ON m.tenant_id = a.tenant_id AND m.id = a.message_id
                    JOIN channel_readiness r ON r.tenant_id = m.tenant_id
                     AND r.channel_account_id = m.channel_account_id
                    WHERE a.tenant_id = :t AND a.download_state = 'pending'
                      AND a.not_before <= now()
                      AND (a.claimed_at IS NULL
                           OR a.claimed_at < now() - make_interval(secs => :claimed))
                      AND {FETCHABLE}
                    ORDER BY a.id LIMIT greatest(0, :most - (SELECT n FROM running))
                    FOR UPDATE OF a SKIP LOCKED
                )
                UPDATE message_attachments a SET claimed_at = now() FROM due
                WHERE a.tenant_id = :t AND a.id = due.id RETURNING a.id
                """),
                {**ids, "most": AT_ONCE},
            )
        )


# --- One file ---


async def fetch_file(
    conn: AsyncConnection,
    tenant_id: TenantId,
    attachment_id: int,
    channels: Channels,
    credentials_for: CredentialsFor,
    store: MediaStore,
) -> list[int]:
    """Returns the organisation's next files, already claimed."""
    room = store.has_room()
    wanted = await conn.run_sync(_take, tenant_id, attachment_id, channels, room)
    if wanted is not None:
        outcome = await _fetched(conn, tenant_id, attachment_id, wanted, credentials_for, store)
        await conn.run_sync(_settle, tenant_id, attachment_id, wanted, outcome)
    return await conn.run_sync(due_files, tenant_id)


def _take(
    conn: Connection, tenant_id: TenantId, attachment_id: int, channels: Channels, room: bool
) -> _Wanted | None:
    """The try counts from here on, so a file that stops the worker does not come back for ever."""
    with tenant_transaction(conn, tenant_id):
        load_tenant_subject(conn, "message_attachments", tenant_id, attachment_id)
        ids = {"t": tenant_id, "f": attachment_id}
        row = conn.execute(
            text("""
            SELECT a.provider_media_id, a.size_bytes, a.sha256, a.attempts, a.last_error,
                   n.id AS number_id, n.provider, n.external_id, w.waba_id
            FROM message_attachments a
            JOIN messages m ON m.tenant_id = a.tenant_id AND m.id = a.message_id
            JOIN channel_accounts n ON n.tenant_id = m.tenant_id AND n.id = m.channel_account_id
            LEFT JOIN whatsapp_accounts w
              ON w.tenant_id = n.tenant_id AND w.id = n.whatsapp_account_id
            WHERE a.tenant_id = :t AND a.id = :f AND a.download_state = 'pending'
              AND a.claimed_at IS NOT NULL
            FOR UPDATE OF a SKIP LOCKED
            """),
            ids,
        ).one_or_none()
        if row is None:
            return None
        adapter = channels.get(row.provider)
        if adapter is None or row.provider_media_id is None:
            return None
        if not room:  # F7: no try of the file, and not its fault.
            conn.execute(
                text("""
                UPDATE message_attachments SET claimed_at = NULL, last_error = :error,
                    not_before = now() + make_interval(secs => :pause)
                WHERE tenant_id = :t AND id = :f
                """),
                {**ids, "error": DISK_FULL, "pause": FULL_PAUSE_S},
            )
            return None
        conn.execute(
            text("""
            UPDATE message_attachments SET claimed_at = now(), attempts = attempts + 1
            WHERE tenant_id = :t AND id = :f
            """),
            ids,
        )
        return _Wanted(
            adapter,
            AccountRef(row.number_id, row.external_id, row.waba_id),
            MediaRef(row.provider_media_id),
            row.size_bytes,
            row.sha256,
            row.attempts + 1,
            row.last_error,
        )


async def _fetched(
    conn: AsyncConnection,
    tenant_id: TenantId,
    attachment_id: int,
    wanted: _Wanted,
    credentials_for: CredentialsFor,
    store: MediaStore,
) -> _Came | MediaFailed:
    """F3: no transaction is open while the file comes in."""
    extra = {"tenant_id": tenant_id, "attachment_id": attachment_id}
    try:
        credentials = await conn.run_sync(credentials_for, tenant_id, wanted.account.id)
    except Exception as exc:
        logger.error("no credentials for a file (%s)", type(exc).__name__, extra=extra)
        return MediaFailed("no_secret")
    try:
        begun = asyncio.get_running_loop().time()
        async with asyncio.timeout_at(begun + BEGINS_S) as clock:
            async with wanted.adapter.fetch_media(
                wanted.account, credentials, wanted.ref
            ) as stream:
                most = min(
                    size for size in (stream.size_bytes, wanted.size_bytes, MOST_BYTES)
                    if size is not None
                )  # fmt: skip
                if (stream.size_bytes or 0) > MOST_BYTES:
                    return MediaFailed("too_large", rejected=True)
                clock.reschedule(begun + BEGINS_S + most / MB)
                announced = [hash_ for hash_ in (wanted.sha256, stream.sha256) if hash_]
                stored = await store.put(
                    tenant_id, stream.chunks, max_bytes=most, announced=announced
                )
                return _Came(stored, stream.mime_type)
    except MediaFailed as failed:
        return failed
    except MediaTooLarge:
        return MediaFailed("too_large", rejected=True)
    except MediaChanged:
        return MediaFailed("other_hash", rejected=True)
    except TimeoutError:
        return MediaFailed("too_slow")
    except Exception as exc:  # The disk, or an adapter's own fault.
        logger.error("a file could not be kept (%s)", type(exc).__name__, extra=extra)
        return MediaFailed("error")


def _settle(
    conn: Connection,
    tenant_id: TenantId,
    attachment_id: int,
    wanted: _Wanted,
    outcome: _Came | MediaFailed,
) -> None:
    ids = {"t": tenant_id, "f": attachment_id}
    with tenant_transaction(conn, tenant_id):
        if isinstance(outcome, _Came):
            conn.execute(
                text("""
                UPDATE message_attachments
                SET download_state = 'stored', storage_key = :key, sha256 = :hash,
                    size_bytes = :size, mime_type = coalesce(mime_type, :mime), last_error = NULL,
                    claimed_at = NULL
                WHERE tenant_id = :t AND id = :f AND download_state = 'pending'
                """),
                {**ids, "key": outcome.stored.storage_key, "hash": outcome.stored.sha256,
                 "size": outcome.stored.size_bytes, "mime": outcome.mime_type},
            )  # fmt: skip
            return
        # Of a file that does not come any more, `not_before` says since when.
        state = _state(outcome, wanted)
        conn.execute(
            text("""
            UPDATE message_attachments
            SET download_state = :state, last_error = :error, claimed_at = NULL,
                not_before = now() + make_interval(secs => :pause)
            WHERE tenant_id = :t AND id = :f AND download_state = 'pending'
            """),
            {**ids, "state": state, "error": outcome.code,
             "pause": _pause(wanted.tries) if state == "pending" else 0},
        )  # fmt: skip
        if outcome.access:
            ask_about_number(conn, tenant_id, wanted.account.id)


def _state(failed: MediaFailed, wanted: _Wanted) -> str:
    """F5. "Not found" can also mean that our access has no right to it. That is asked about at once
    and every hour, and then no file is due. So after the short pauses, and for the second time in a
    row, it means what it says."""
    if failed.rejected:
        return "rejected"
    twice = failed.code == wanted.last_error == NOT_FOUND
    if twice and wanted.tries > len(PAUSES_S):
        return "expired"
    return "pending"


def _pause(tries: int) -> int:
    return PAUSES_S[tries - 1] if tries <= len(PAUSES_S) else THEN_EVERY_S
