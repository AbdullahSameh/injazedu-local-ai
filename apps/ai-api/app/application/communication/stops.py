"""What a customer does not want any more (CM-M1-E6; CM-M2, FR-1563…FR-1566; specs/020
contracts/messaging-policy.md K, specs/023 contracts/receiving.md P10). In the step that stores what
they did, with it as the proof.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, Row, text

from app.application.communication.contacts import Writer, find_contact, find_writer
from app.domain.communication.events import OffersChoice
from app.domain.communication.keywords import STOP_QUESTION, Word
from app.domain.platform.tenancy import TenantId

# The question about a stop has an id made of that stop, so it is found again, and is put once.
_QUESTIONS = uuid.UUID("5c1f3a52-6a0e-4c0b-9d53-7f3f2f0c8b11")
_OFFERS = ("marketing",)
_EVERYTHING = ("service", "utility", "marketing")


@dataclass(frozen=True)
class Said:
    """A message with one of the words in it. `button_of` is the purpose of the message whose button
    was pressed, `unknown` if it is none of ours, and None for a written text."""

    message_id: int
    conversation_id: int
    at: datetime
    button_of: str | None


def stop_or_start(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    writer: Writer,
    word: Word | None,
    said: Said,
) -> None:
    """K4, K5, K8…K12."""
    if word is None:
        return
    state = _state(conn, tenant_id, account_id, writer.contact_id)
    stopped = state.get("service") == "opt_out"
    asks = False
    if word == "stop":
        asked = _last_question(conn, tenant_id, writer.contact_id)
        if said.button_of == "marketing":
            word = "stop_offers"
        elif stopped or (asked and asked.send_state != "queued"):
            word = "stop_all"
        else:  # K10: nobody can answer a question that has not left yet.
            word, asks = "stop_offers", asked is None

    action = "opt_out" if word.startswith("stop") else "opt_in"
    purposes: Iterable[str] = ()
    if word == "stop_offers":
        purposes = _OFFERS
    elif word == "stop_all" or (word == "start_offers" and stopped):
        purposes = _EVERYTHING
    elif word == "start_offers" and state.get("marketing") == "opt_out":
        purposes = _OFFERS
    elif word == "start" and stopped and said.button_of is None:
        purposes = ("service", "utility")  # EC-4: offers only if they are asked for.
    source = "keyword" if said.button_of is None else "template_button"
    evidence = f"message:{said.message_id}"
    for purpose in purposes:
        _record(
            conn, tenant_id, writer.contact_id, account_id, purpose, action, source,
            evidence, said.at, said.conversation_id,
        )  # fmt: skip
    if asks:
        _ask(conn, tenant_id, said.conversation_id, evidence)
    if word == "stop_all":
        _take_question_back(conn, tenant_id, writer.contact_id)


def choose_offers(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    choice: OffersChoice,
    delivery_id: int,
    at: datetime,
) -> None:
    """P10. A stop of somebody who never wrote is kept too, for the day we would write first."""
    contact_id = find_contact(conn, tenant_id, account_id, choice.addresses)
    if choice.stopped:
        writer = find_writer(conn, tenant_id, account_id, choice.addresses, None, at)
        contact_id = writer.contact_id
    elif (
        contact_id is None
        or _state(conn, tenant_id, account_id, contact_id).get("marketing") != "opt_out"
    ):
        return
    action = "opt_out" if choice.stopped else "opt_in"
    known = conn.scalar(
        text("""
        SELECT EXISTS (
            SELECT FROM contact_consents
            WHERE tenant_id = :t AND contact_id = :c AND channel_account_id = :a
              AND purpose = 'marketing' AND source = 'channel_setting' AND action = :action
              AND occurred_at = :at)
        """),
        {"t": tenant_id, "c": contact_id, "a": account_id, "action": action, "at": at},
    )
    if not known:
        _record(
            conn, tenant_id, contact_id, account_id, "marketing", action, "channel_setting",
            f"delivery:{delivery_id}", at, None,
        )  # fmt: skip


def _state(
    conn: Connection, tenant_id: TenantId, account_id: int, contact_id: int
) -> dict[str, str]:
    """S3: what the person said last, on any number of the organisation."""
    rows = conn.execute(
        text("SELECT purpose, action FROM contact_consent_state(:t, :c, :a)"),
        {"t": tenant_id, "c": contact_id, "a": account_id},
    )
    return {row.purpose: row.action for row in rows}


def _record(
    conn: Connection,
    tenant_id: TenantId,
    contact_id: int,
    account_id: int,
    purpose: str,
    action: str,
    source: str,
    evidence: str,
    at: datetime,
    conversation_id: int | None,
) -> None:
    conn.execute(
        text("""
        SELECT record_consent(:t, :contact, :account, :purpose, :action, :source, :evidence, :at,
                              NULL, :conversation)
        """),
        {"t": tenant_id, "contact": contact_id, "account": account_id, "purpose": purpose,
         "action": action, "source": source, "evidence": evidence, "at": at,
         "conversation": conversation_id},
    )  # fmt: skip


def _last_question(
    conn: Connection, tenant_id: TenantId, contact_id: int
) -> Row[tuple[int, str]] | None:
    """K10: what became of our question, if they were asked since they last came back. After a stop
    that was taken back nothing was said, so the next one is asked about again (D-CM-104)."""
    stops = conn.scalars(
        text("""
        SELECT evidence_ref FROM contact_consents
        WHERE tenant_id = :t AND contact_id = :c AND purpose = 'marketing' AND action = 'opt_out'
          AND source IN ('keyword', 'template_button')
          AND id > coalesce((SELECT max(id) FROM contact_consents
                             WHERE tenant_id = :t AND contact_id = :c
                               AND action IN ('opt_in', 'cleared')), 0)
        """),
        {"t": tenant_id, "c": contact_id},
    )
    return conn.execute(
        text("""
        SELECT id, send_state FROM outbound_messages
        WHERE tenant_id = :t AND client_request_id = ANY (CAST(:requests AS uuid[]))
        ORDER BY id DESC LIMIT 1
        """),
        {"t": tenant_id, "requests": [_request(stop) for stop in stops]},
    ).one_or_none()


def _request(evidence: str) -> str:
    return str(uuid.uuid5(_QUESTIONS, evidence))


def _ask(conn: Connection, tenant_id: TenantId, conversation_id: int, evidence: str) -> None:
    """K9."""
    conn.execute(
        text("""
        SELECT enqueue_outbound(:t, :c, CAST(:request AS uuid), 'system', NULL, 'service', 'text',
                                :body)
        """),
        {"t": tenant_id, "c": conversation_id, "request": _request(evidence),
         "body": STOP_QUESTION},
    )  # fmt: skip


def _take_question_back(conn: Connection, tenant_id: TenantId, contact_id: int) -> None:
    """K11: it says that some messages go on. One that is being sent right now is left alone."""
    asked = _last_question(conn, tenant_id, contact_id)
    conn.execute(
        text("""
        UPDATE outbound_messages
        SET send_state = 'cancelled', finished_at = now(), waiting_rule = NULL, waiting_since = NULL
        WHERE tenant_id = :t AND id = :o AND send_state = 'queued'
        """),
        {"t": tenant_id, "o": asked.id if asked else None},
    )
