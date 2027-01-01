"""The file of a reply, from the panel into the media store and to the provider (CM-M2-E4, FR-1537,
FR-1538; specs/023 contracts/sending.md O1, O2, U, D-CM-34, D-CM-53).

Only the service `ai-media` runs this. The message itself follows in `sending.py`, which asks the
rules again. A failed upload proves that nothing was sent, so it may be tried again.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import dataclass
from typing import BinaryIO

from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import AsyncConnection

from app.application.communication.dispatch import ACTIVE, DueReply
from app.application.communication.meta_questions import follow_up
from app.application.communication.processing import Channels
from app.application.communication.rules import finish, may_leave
from app.application.communication.sending import (
    CredentialsFor,
    next_replies,
    settle_refusal,
    stored,
)
from app.application.platform.tenancy import load_tenant_subject, tenant_transaction
from app.domain.communication.events import Rejected, Uploaded, UploadOutcome
from app.domain.communication.files import MB, allowed
from app.domain.communication.sending import UPLOAD_BEGINS_S, UPLOAD_CLAIMED_S, UPLOAD_MOST_S
from app.domain.platform.media import MediaChanged, MediaStore, MediaTooLarge, UploadStore
from app.domain.platform.tenancy import TenantId
from app.providers.channels.base import AccountRef, ChannelAdapter, OutgoingStream

logger = logging.getLogger(__name__)

NOT_ALLOWED = Rejected("file_not_allowed")
MISSING = Rejected("file_missing")
# Five tries, so somebody has about twenty minutes to make room.
NO_ROOM = Rejected("disk_full", retryable=True, provably_not_sent=True, retry_after_s=300)
_PIECE = 256 * 1024


class _NoRoom(Exception):
    pass


@dataclass(frozen=True)
class _Taken:
    adapter: ChannelAdapter
    account: AccountRef
    storage_key: str
    mime_type: str
    name: str | None
    size_bytes: int
    attempts: int


async def upload_file(
    conn: AsyncConnection,
    tenant_id: TenantId,
    outbound_id: int,
    channels: Channels,
    credentials_for: CredentialsFor,
    store: MediaStore,
    uploads: UploadStore,
) -> list[DueReply]:
    """Returns the organisation's next replies, already marked as handed out. This one is usually
    the first of them."""
    taken = await conn.run_sync(_take, tenant_id, outbound_id, channels)
    if taken is not None:
        outcome = await _uploaded(
            conn, tenant_id, outbound_id, taken, credentials_for, store, uploads
        )
        if not await stored(conn, tenant_id, outbound_id, _settle, taken, outcome):
            return []  # It is claimed for eleven minutes, and then it is uploaded again (U4).
    return await conn.run_sync(next_replies, tenant_id)


def _take(
    conn: Connection, tenant_id: TenantId, outbound_id: int, channels: Channels
) -> _Taken | None:
    """O2: the rules first, in the step that takes it. The try counts from here on."""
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
              AND o.media_storage_key IS NOT NULL AND o.provider_media_id IS NULL
              AND (o.upload_claimed_at IS NULL
                   OR o.upload_claimed_at < now() - make_interval(secs => :claimed))
              AND NOT EXISTS (
                  SELECT FROM outbound_messages e
                  WHERE e.tenant_id = o.tenant_id AND e.conversation_id = o.conversation_id
                    AND e.id < o.id AND e.send_state IN ('queued', 'sending'))
            FOR UPDATE OF o
            """),
            {**scope, "claimed": UPLOAD_CLAIMED_S},
        ).one_or_none()
        if reply is None:
            return None
        adapter = channels.get(reply.provider)
        if adapter is None:
            finish(conn, tenant_id, outbound_id, "rejected", "no_adapter")
            return None
        if may_leave(conn, tenant_id, outbound_id) is None:
            return None
        attempts = conn.execute(
            text("""
            UPDATE outbound_messages SET upload_claimed_at = now(), attempts = attempts + 1,
                                         error_code = NULL
            WHERE tenant_id = :t AND id = :o RETURNING attempts
            """),
            scope,
        ).scalar_one()
        return _Taken(
            adapter,
            AccountRef(reply.channel_account_id, reply.external_id, reply.waba_id),
            reply.media_storage_key,
            reply.media_mime_type,
            reply.media_file_name,
            reply.media_size_bytes or 0,
            attempts,
        )


async def _uploaded(
    conn: AsyncConnection,
    tenant_id: TenantId,
    outbound_id: int,
    taken: _Taken,
    credentials_for: CredentialsFor,
    store: MediaStore,
    uploads: UploadStore,
) -> UploadOutcome:
    """No transaction is open while the file is read and goes out."""
    extra = {"tenant_id": tenant_id, "outbound_id": outbound_id}
    try:
        file = await _stored(tenant_id, taken, store, uploads)
    except (FileNotFoundError, ValueError, MediaChanged, MediaTooLarge):
        return MISSING
    except _NoRoom:
        logger.error("a reply's file waits: the disk is nearly full", extra=extra)
        return NO_ROOM
    except Exception as exc:  # The disk.
        logger.error("a reply's file could not be kept (%s)", type(exc).__name__, extra=extra)
        return Rejected("error", retryable=True, provably_not_sent=True)
    with file:
        if not await asyncio.to_thread(_allowed, taken, file):
            return NOT_ALLOWED
        try:
            credentials = await conn.run_sync(credentials_for, tenant_id, taken.account.id)
        except Exception as exc:
            logger.error("no credentials for an upload (%s)", type(exc).__name__, extra=extra)
            return Rejected("no_secret", retryable=True, provably_not_sent=True)
        stream = OutgoingStream(taken.mime_type, taken.size_bytes, _read(file), taken.name)
        try:
            return await asyncio.wait_for(
                taken.adapter.upload_media(taken.account, credentials, stream),
                min(UPLOAD_BEGINS_S + taken.size_bytes / MB, UPLOAD_MOST_S),
            )
        except TimeoutError:
            return Rejected("timeout", retryable=True, provably_not_sent=True)
        except Exception as exc:
            logger.error("a channel failed at an upload (%s)", type(exc).__name__, extra=extra)
            return Rejected("error", retryable=True, provably_not_sent=True)


async def _stored(
    tenant_id: TenantId, taken: _Taken, store: MediaStore, uploads: UploadStore
) -> BinaryIO:
    """U2. The same content is one file, so another reply may have brought it already, also while
    this one looked."""
    try:
        return store.open(tenant_id, taken.storage_key)
    except FileNotFoundError:
        pass
    sha256 = taken.storage_key.rpartition("/")[2]
    try:
        with uploads.open(tenant_id, sha256) as file:
            if not store.has_room():
                raise _NoRoom
            await store.put(
                tenant_id, _read(file), max_bytes=taken.size_bytes, announced=(sha256,)
            )
    except FileNotFoundError:
        return store.open(tenant_id, taken.storage_key)
    uploads.remove(tenant_id, sha256)
    return store.open(tenant_id, taken.storage_key)


def _allowed(taken: _Taken, file: BinaryIO) -> bool:
    """U3, by its content. The panel has looked too, and is not believed. A customer's file with the
    same content may have been here before, so what is in the store proves nothing either."""
    size = file.seek(0, 2)
    file.seek(0)
    fits = size == taken.size_bytes and allowed(taken.mime_type, taken.name, size, _pieces(file))
    file.seek(0)
    return fits


def _pieces(file: BinaryIO) -> Iterator[bytes]:
    while piece := file.read(_PIECE):
        yield piece


async def _read(file: BinaryIO) -> AsyncIterator[bytes]:
    """Off the event loop, which other work of this thread shares."""
    read: Callable[[int], bytes] = file.read
    while piece := await asyncio.to_thread(read, _PIECE):
        yield piece


def _settle(
    conn: Connection, tenant_id: TenantId, outbound_id: int, taken: _Taken, outcome: UploadOutcome
) -> None:
    with tenant_transaction(conn, tenant_id):
        if isinstance(outcome, Uploaded):
            # U5: the message itself has all its tries.
            conn.execute(
                text("""
                UPDATE outbound_messages SET provider_media_id = :media, attempts = 0,
                    upload_claimed_at = NULL, dispatched_at = NULL, waiting_rule = NULL,
                    waiting_since = NULL
                WHERE tenant_id = :t AND id = :o AND send_state = 'queued'
                """),
                {"t": tenant_id, "o": outbound_id, "media": outcome.provider_media_id},
            )
            return
        settle_refusal(conn, tenant_id, outbound_id, outcome, taken.attempts, "queued")
        follow_up(conn, tenant_id, taken.account.id, taken.adapter.follows(outcome.code))
