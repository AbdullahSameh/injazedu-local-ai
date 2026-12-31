"""CM-M1's three tasks (specs/020 contracts/messaging-core.md D, P, O). They join the messaging
package, which knows no moderation, with moderation's normaliser (D-CM-12) and with the channels.
PF-M4b's look after the secrets (specs/022 contracts/vault.md C1). And CM-M2's: questions to Meta
(specs/023 contracts/asking-meta.md Q) and customers' files (contracts/receiving.md F).

None of them retries by itself: the dispatcher hands the work out again (D-CM-04). No exception
leaves them, because Dramatiq would log its text, and a database error repeats stored values (B6).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import cast

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from sqlalchemy import Connection

from app.application.communication.credentials import credentials_for
from app.application.communication.dispatch import HandOuts, dispatch, next_parts
from app.application.communication.files import fetch_file as fetch_one_file
from app.application.communication.meta_questions import answer_question
from app.application.communication.processing import process_part
from app.application.communication.reply_files import upload_file
from app.application.communication.sending import send_reply
from app.application.communication.upkeep import ask_by_time, count_apps, look_after_secrets
from app.application.moderation.text import normalize
from app.application.platform.tenancy import TenantSubjectMismatch
from app.domain.platform.tenancy import TenantId
from app.infrastructure.config import load_settings
from app.infrastructure.db import run_with_worker_async_connection, run_with_worker_connection
from app.infrastructure.media_store import LocalMediaStore, LocalUploads
from app.infrastructure.vault import KeyRing
from app.providers.channels.base import Credentials
from app.providers.channels.registry import CHANNELS

logger = logging.getLogger(__name__)

# D1: set while a dispatch waits in the queue, so a stopped worker finds one a minute and not one
# every five seconds.
WAITING_MARK = "ai:channel:dispatch:waiting"
UPKEEP_MARK = "ai:channel:vault_upkeep:waiting"
CHANNEL_MARK = "ai:channel:upkeep:waiting"
WAITING_S = 60


def request_dispatch() -> None:
    """The scheduler's `channel_dispatch` job."""
    _request(WAITING_MARK, dispatch_channel_work)


def request_upkeep() -> None:
    """The scheduler's `vault_upkeep` job."""
    _request(UPKEEP_MARK, vault_upkeep)


def request_channel_upkeep() -> None:
    """The scheduler's `channel_upkeep` job."""
    _request(CHANNEL_MARK, channel_upkeep)


def _request(mark: str, actor: dramatiq.Actor[[], None]) -> None:
    client = cast(RedisBroker, dramatiq.get_broker()).client
    if not client.set(mark, "1", nx=True, ex=WAITING_S):
        return
    try:
        actor.send()
    except Exception:
        client.delete(mark)
        raise


@dramatiq.actor(queue_name="channel_inbound", max_retries=0)
def dispatch_channel_work() -> None:
    """A task without an organisation (EC-7): it finds it and hands it out."""

    def work() -> None:
        cast(RedisBroker, dramatiq.get_broker()).client.delete(WAITING_MARK)
        run_with_worker_connection(
            lambda conn: dispatch(conn, CHANNELS, _hand_outs()), load_settings()
        )

    _contained("channel dispatch", work)


@dramatiq.actor(queue_name="default", max_retries=0)
def vault_upkeep() -> None:
    """The other one: the secrets of every organisation and of the platform (022 D-PF-146)."""

    def work() -> None:
        cast(RedisBroker, dramatiq.get_broker()).client.delete(UPKEEP_MARK)
        run_with_worker_connection(
            lambda conn: look_after_secrets(conn, KeyRing()), load_settings()
        )

    _contained("vault upkeep", work)


@dramatiq.actor(queue_name="default", max_retries=0)
def channel_upkeep() -> None:
    """CM-M2: how much each app sends (023 receiving.md X1), and what Meta is asked because an hour
    or a day has passed (asking-meta.md Q5, T1). Neither stops the other."""

    def count() -> None:
        cast(RedisBroker, dramatiq.get_broker()).client.delete(CHANNEL_MARK)
        run_with_worker_connection(count_apps, load_settings())

    _contained("counting of apps", count)
    _contained(
        "channel upkeep", lambda: run_with_worker_connection(ask_by_time, load_settings())
    )


@dramatiq.actor(queue_name="channel_inbound", max_retries=0)
def process_inbound_part(tenant_id: int, part_id: int) -> None:
    tenant = TenantId(tenant_id)

    def process(conn: Connection) -> list[int]:
        process_part(conn, tenant, part_id, CHANNELS, normalize)
        return next_parts(conn, tenant)  # 023 receiving.md X6.

    def work() -> None:
        for following in run_with_worker_connection(process, load_settings()):
            process_inbound_part.send(tenant_id, following)

    _contained("delivery", work, tenant_id=tenant_id, part_id=part_id)


@dramatiq.actor(queue_name="channel_outbound", max_retries=0)
def send_outbound(tenant_id: int, outbound_id: int) -> None:
    def work() -> None:
        tenant = TenantId(tenant_id)
        following = run_with_worker_async_connection(
            lambda conn: send_reply(conn, tenant, outbound_id, CHANNELS, _credentials_for),
            load_settings(),
        )
        _hand_outs().replies(tenant, following)

    _contained("reply", work, tenant_id=tenant_id, outbound_id=outbound_id)


@dramatiq.actor(queue_name="channel_media", max_retries=0)
def upload_reply_file(tenant_id: int, outbound_id: int) -> None:
    """023 sending.md O1: before `send_outbound`, in the file service."""

    def work() -> None:
        tenant = TenantId(tenant_id)
        following = run_with_worker_async_connection(
            lambda conn: upload_file(
                conn, tenant, outbound_id, CHANNELS, _credentials_for, LocalMediaStore(),
                LocalUploads(),
            ),  # fmt: skip
            load_settings(),
        )
        _hand_outs().replies(tenant, following)

    _contained("file of a reply", work, tenant_id=tenant_id, outbound_id=outbound_id)


@dramatiq.actor(queue_name="channel_outbound", max_retries=0)
def ask_meta(tenant_id: int, question_id: int) -> None:
    def work() -> None:
        following = run_with_worker_async_connection(
            lambda conn: answer_question(conn, TenantId(tenant_id), question_id, KeyRing()),
            load_settings(),
        )
        for next_id in following:  # 023 asking-meta.md G7.
            ask_meta.send(tenant_id, next_id)

    _contained("question to Meta", work, tenant_id=tenant_id, question_id=question_id)


@dramatiq.actor(queue_name="channel_media", max_retries=0)
def fetch_file(tenant_id: int, attachment_id: int) -> None:
    def work() -> None:
        following = run_with_worker_async_connection(
            lambda conn: fetch_one_file(
                conn, TenantId(tenant_id), attachment_id, CHANNELS, _credentials_for,
                LocalMediaStore(),
            ),  # fmt: skip
            load_settings(),
        )
        for file_id in following:
            fetch_file.send(tenant_id, file_id)

    _contained("file", work, tenant_id=tenant_id, attachment_id=attachment_id)


@dramatiq.actor(queue_name="channel_media", max_retries=0)
def tidy_files() -> None:
    """F9, once a day: what a stopped worker left behind, and files of the panel that no reply has
    taken. A task without an organisation."""

    def work() -> None:
        removed = LocalMediaStore().tidy() + LocalUploads().tidy()
        if removed:
            logger.info("unfinished files removed", extra={"row_count": removed})

    _contained("tidying of files", work)


def _hand_outs() -> HandOuts:
    return HandOuts(
        part=process_inbound_part.send,
        reply=send_outbound.send,
        upload=upload_reply_file.send,
        question=ask_meta.send,
        file=fetch_file.send,
    )


def _credentials_for(conn: Connection, tenant_id: TenantId, account_id: int) -> Credentials:
    """022 O5: read, opened and used once."""
    return credentials_for(conn, tenant_id, account_id, KeyRing())


def _contained(what: str, work: Callable[[], None], **ids: int) -> None:
    try:
        work()
    except TenantSubjectMismatch:
        pass  # `load_tenant_subject` logged it with its ids.
    except Exception as exc:
        logger.error("%s failed (%s)", what, type(exc).__name__, extra=ids)
