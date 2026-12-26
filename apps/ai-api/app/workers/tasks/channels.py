"""CM-M1's three tasks (specs/020 contracts/messaging-core.md D, P, O). They join the messaging
package, which knows no moderation, with moderation's normaliser (D-CM-12) and with the channels.

None of them retries by itself: the dispatcher hands the work out again (D-CM-04). No exception
leaves them, because Dramatiq would log its text, and a database error repeats stored values (B6).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import cast

import dramatiq
from dramatiq.brokers.redis import RedisBroker

from app.application.communication.dispatch import dispatch
from app.application.communication.processing import process_event
from app.application.communication.sending import send_reply
from app.application.moderation.text import normalize
from app.application.platform.tenancy import TenantSubjectMismatch
from app.domain.platform.tenancy import TenantId
from app.infrastructure.config import load_settings
from app.infrastructure.db import run_with_worker_async_connection, run_with_worker_connection
from app.providers.channels.base import Secret
from app.providers.channels.registry import CHANNELS

logger = logging.getLogger(__name__)

# D1: set while a dispatch waits in the queue, so a stopped worker finds one a minute and not one
# every five seconds.
WAITING_MARK = "ai:channel:dispatch:waiting"
WAITING_S = 60


def request_dispatch() -> None:
    """The scheduler's `channel_dispatch` job."""
    client = cast(RedisBroker, dramatiq.get_broker()).client
    if not client.set(WAITING_MARK, "1", nx=True, ex=WAITING_S):
        return
    try:
        dispatch_channel_work.send()
    except Exception:
        client.delete(WAITING_MARK)
        raise


@dramatiq.actor(queue_name="channel_inbound", max_retries=0)
def dispatch_channel_work() -> None:
    """The only task without an organisation (EC-7): it finds it and hands it out."""

    def work() -> None:
        cast(RedisBroker, dramatiq.get_broker()).client.delete(WAITING_MARK)
        run_with_worker_connection(
            lambda conn: dispatch(conn, CHANNELS, process_inbound_event.send, send_outbound.send),
            load_settings(),
        )

    _contained("channel dispatch", work)


@dramatiq.actor(queue_name="channel_inbound", max_retries=0)
def process_inbound_event(tenant_id: int, event_id: int) -> None:
    _contained(
        "delivery",
        lambda: run_with_worker_connection(
            lambda conn: process_event(conn, TenantId(tenant_id), event_id, CHANNELS, normalize),
            load_settings(),
        ),
        tenant_id=tenant_id,
        event_id=event_id,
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


def _secret_for(account_id: int) -> Secret:
    """CM-M2 reads the account's token here. Until then no channel exists that would ask."""
    raise LookupError("no channel credentials before CM-M2")


def _contained(what: str, work: Callable[[], None], **ids: int) -> None:
    try:
        work()
    except TenantSubjectMismatch:
        pass  # `load_tenant_subject` logged it with its ids.
    except Exception as exc:
        logger.error("%s failed (%s)", what, type(exc).__name__, extra=ids)
