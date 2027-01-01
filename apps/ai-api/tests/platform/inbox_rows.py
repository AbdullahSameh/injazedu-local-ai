"""Conversations for the tests of revision 0023, written with plain SQL as the migrator (CM-M3).

`messaging_rows.one_of_each` gives one row of every table. This gives conversations that mean
something: who wrote when, who answered, and what became of it. Times are seconds before now, and
nobody in them is real. The rows are what the worker or a former act left behind, so nothing here
proves an act.
"""

from __future__ import annotations

import itertools
import uuid
from dataclasses import dataclass

from app.domain.platform.media import media_key
from app.domain.platform.tenancy import TenantId
from sqlalchemy import Connection, text

from tests.platform.messaging_rows import insert
from tests.support.channel_rows import set_aside

_numbers = itertools.count(1)


@dataclass(frozen=True)
class Talk:
    tenant: int
    number: int
    contact: int
    thread: int
    conversation: int

    @property
    def here(self) -> dict[str, int]:
        return {"tenant_id": self.tenant, "conversation_id": self.conversation}


def _new(what: str) -> str:
    return f"planted-{what}-{next(_numbers)}"


def _ago(conn: Connection, seconds: float) -> object:
    """The database's own clock: inside one transaction `now()` does not move."""
    return conn.scalar(text("SELECT now() - make_interval(secs => :s)"), {"s": seconds})


def add_number(conn: Connection, tenant: int = 1) -> int:
    with set_aside(conn, "channel_accounts", "channel_number_rules"):
        return insert(
            conn, "channel_accounts", tenant_id=tenant, provider="whatsapp_cloud",
            external_id=_new("number"), display_name="Planted number",
        )  # fmt: skip


def talk(
    conn: Connection, number: int, *, tenant: int = 1, ago: float = 60, status: str = "open",
    holder: int | None = None, contact: int | None = None,
) -> Talk:  # fmt: skip
    """Without a message. The same `contact` again is that person on another number."""
    if contact is None:
        contact = insert(conn, "contacts", tenant_id=tenant, display_name="Planted customer")
    identity = insert(
        conn, "contact_identities", tenant_id=tenant, contact_id=contact,
        channel_account_id=number, kind="wa_bsuid", value=_new("person"),
    )  # fmt: skip
    thread = insert(
        conn, "channel_threads", tenant_id=tenant, channel_account_id=number,
        contact_identity_id=identity, last_inbound_at=_ago(conn, ago),
    )  # fmt: skip
    conversation = insert(
        conn, "conversations", tenant_id=tenant, thread_id=thread, status=status,
        assignee_user_id=holder, opened_at=_ago(conn, ago),
        resolved_at=_ago(conn, 0) if status == "resolved" else None,
    )  # fmt: skip
    return Talk(tenant, number, contact, thread, conversation)


def wrote(
    conn: Connection, at: Talk, *, ago: float = 60, received: float | None = None,
    stored: float | None = None, old: bool = False, kind: str = "text",
) -> int:  # fmt: skip
    """The customer's. `ago` is Meta's time. A message that came late has `received`, the arrival of
    its delivery, and `stored`, when it could be seen. An `old` one is of before `0023`, which has
    no such time."""
    received = ago if received is None else received
    return insert(
        conn, "messages", **at.here, channel_account_id=at.number, direction="in",
        origin="customer", kind=kind, text="Planted words" if kind == "text" else None,
        provider_message_id=_new("in"), provider_ts=_ago(conn, ago),
        received_at=_ago(conn, received),
        stored_at=None if old else _ago(conn, received if stored is None else stored),
    )  # fmt: skip


def replied(
    conn: Connection, at: Talk, author: int | None, *, ago: float = 30, state: str = "accepted",
    delivery: str = "none",
) -> int:  # fmt: skip
    """Without an author it is the system's. An accepted one has its message, as `accept_outbound`
    writes it."""
    origin = "system" if author is None else "agent"
    wamid = _new("out") if state == "accepted" else None
    reply = insert(
        conn, "outbound_messages", **at.here, channel_account_id=at.number, origin=origin,
        author_user_id=author, client_request_id=str(uuid.uuid4()), purpose="service",
        kind="text", body="Planted reply", send_state=state, delivery_state=delivery,
        provider_message_id=wamid, created_at=_ago(conn, ago),
        finished_at=None if state in ("queued", "sending") else _ago(conn, ago),
    )  # fmt: skip
    if wamid is not None:
        insert(
            conn, "messages", **at.here, channel_account_id=at.number, direction="out",
            origin=origin, kind="text", provider_message_id=wamid, provider_ts=_ago(conn, ago),
            received_at=_ago(conn, ago), outbound_message_id=reply,
        )  # fmt: skip
    return reply


def noted(conn: Connection, at: Talk, author: int, *, ago: float = 10) -> int:
    return insert(
        conn, "conversation_notes", **at.here, body="Planted note", author_user_id=author,
        created_at=_ago(conn, ago),
    )  # fmt: skip


def happened(conn: Connection, at: Talk, kind: str, *, ago: float = 10) -> int:
    return insert(
        conn, "conversation_events", **at.here, kind=kind, actor_kind="system",
        occurred_at=_ago(conn, ago),
    )  # fmt: skip


def said(
    conn: Connection, at: Talk, action: str = "opt_out", *, message: int, ago: float = 40,
    purpose: str = "marketing", recorded_by: int | None = None,
) -> int:  # fmt: skip
    """By a word of the customer, or recorded by a person."""
    return insert(
        conn, "contact_consents", tenant_id=at.tenant, contact_id=at.contact,
        channel_account_id=at.number, purpose=purpose, action=action,
        source="keyword" if recorded_by is None else "agent", recorded_by_user_id=recorded_by,
        evidence_ref=f"message:{message}", occurred_at=_ago(conn, ago),
    )  # fmt: skip


def sent_file(conn: Connection, at: Talk, *, kind: str = "image", state: str = "stored") -> int:
    """A customer's file with its message; gives the attachment. No file is on the disk."""
    message = wrote(conn, at, kind=kind)
    digest = f"{message:064x}"
    stored = state == "stored"
    where = media_key(TenantId(at.tenant), digest)
    return insert(
        conn, "message_attachments", tenant_id=at.tenant, message_id=message,
        provider_media_id="1", mime_type="image/png", download_state=state,
        **({"sha256": digest, "storage_key": where, "size_bytes": 7} if stored else {}),
    )  # fmt: skip
