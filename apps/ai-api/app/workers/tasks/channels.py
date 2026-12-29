"""CM-M1's three tasks (specs/020 contracts/messaging-core.md D, P, O). They join the messaging
package, which knows no moderation, with moderation's normaliser (D-CM-12) and with the channels.
And PF-M4b's look after the secrets (specs/022 contracts/vault.md C1).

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

from app.application.communication.credentials import access_token_for
from app.application.communication.dispatch import dispatch
from app.application.communication.processing import process_part
from app.application.communication.sending import send_reply
from app.application.communication.upkeep import look_after_secrets
from app.application.moderation.text import normalize
from app.application.platform.tenancy import TenantSubjectMismatch
from app.domain.platform.tenancy import TenantId
from app.infrastructure.config import load_settings
from app.infrastructure.db import run_with_worker_async_connection, run_with_worker_connection
from app.infrastructure.vault import KeyRing
from app.providers.channels.base import Secret
from app.providers.channels.registry import CHANNELS

logger = logging.getLogger(__name__)

# D1: set while a dispatch waits in the queue, so a stopped worker finds one a minute and not one
# every five seconds.
WAITING_MARK = "ai:channel:dispatch:waiting"
UPKEEP_MARK = "ai:channel:vault_upkeep:waiting"
WAITING_S = 60


def request_dispatch() -> None:
    """The scheduler's `channel_dispatch` job."""
    _request(WAITING_MARK, dispatch_channel_work)


def request_upkeep() -> None:
    """The scheduler's `vault_upkeep` job."""
    _request(UPKEEP_MARK, vault_upkeep)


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
            lambda conn: dispatch(conn, CHANNELS, process_inbound_part.send, send_outbound.send),
            load_settings(),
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


@dramatiq.actor(queue_name="channel_inbound", max_retries=0)
def process_inbound_part(tenant_id: int, part_id: int) -> None:
    _contained(
        "delivery",
        lambda: run_with_worker_connection(
            lambda conn: process_part(conn, TenantId(tenant_id), part_id, CHANNELS, normalize),
            load_settings(),
        ),
        tenant_id=tenant_id,
        part_id=part_id,
    )


@dramatiq.actor(queue_name="channel_outbound", max_retries=0)
def send_outbound(tenant_id: int, outbound_id: int) -> None:
    def work() -> None:
        following = run_with_worker_async_connection(
            lambda conn: send_reply(conn, TenantId(tenant_id), outbound_id, CHANNELS, _secret_for),
            load_settings(),
        )
        if following is not None:
            send_outbound.send(tenant_id, following)

    _contained("reply", work, tenant_id=tenant_id, outbound_id=outbound_id)


def _secret_for(conn: Connection, tenant_id: TenantId, account_id: int) -> Secret:
    """022 O5: read, opened and used once. Until CM-M2 no channel exists that would ask."""
    return access_token_for(conn, tenant_id, account_id, KeyRing())


def _contained(what: str, work: Callable[[], None], **ids: int) -> None:
    try:
        work()
    except TenantSubjectMismatch:
        pass  # `load_tenant_subject` logged it with its ids.
    except Exception as exc:
        logger.error("%s failed (%s)", what, type(exc).__name__, extra=ids)
