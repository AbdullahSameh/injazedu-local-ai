"""Who wrote: the contact, their addresses and their thread (CM-M1-E4; specs/020
contracts/messaging-core.md C1–C3). The caller holds the account's lock."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text

from app.domain.communication.events import Address
from app.domain.platform.tenancy import TenantId

# C2. The order is ours and not the adapter's: `jsonb` does not keep the order of a body's keys.
# WhatsApp's own id first, because it is always there and a phone number can be missing (F63).
_STRONGEST_FIRST = ("wa_bsuid", "wa_id", "phone")


def _rank(address: Address) -> int:
    kinds = _STRONGEST_FIRST
    return kinds.index(address.kind) if address.kind in kinds else len(kinds)


@dataclass(frozen=True)
class Writer:
    contact_id: int
    thread_id: int


def find_writer(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    addresses: Sequence[Address],
    profile_name: str | None,
    seen_at: datetime,
) -> Writer:
    """C2: the contact of the first known address, strongest first. A new address is added to them,
    and one that belongs to somebody else stays there: contacts are never merged here (Core N6)."""
    if not addresses:
        raise ValueError("a message without an address")
    addresses = sorted(addresses, key=_rank)
    scope = {"t": tenant_id, "a": account_id}
    known = {address: _contact_of(conn, scope, address) for address in addresses}
    contact_id = next((known[a] for a in addresses if known[a] is not None), None)
    if contact_id is None:
        contact_id = conn.execute(
            text("INSERT INTO contacts (tenant_id, display_name) VALUES (:t, :name) RETURNING id"),
            {"t": tenant_id, "name": profile_name},
        ).scalar_one()
    elif profile_name:
        conn.execute(
            text("""
            UPDATE contacts SET display_name = :name
            WHERE tenant_id = :t AND id = :c AND display_name IS DISTINCT FROM :name
            """),
            {"t": tenant_id, "c": contact_id, "name": profile_name},
        )
    for address in addresses:
        if known[address] is None:
            conn.execute(
                text("""
                INSERT INTO contact_identities (tenant_id, contact_id, channel_account_id, kind,
                                                value, first_seen_at, last_seen_at)
                VALUES (:t, :c, :a, :kind, :value, :at, :at)
                ON CONFLICT ON CONSTRAINT uq_contact_identity DO NOTHING
                """),
                {**scope, "c": contact_id, "kind": address.kind, "value": address.value,
                 "at": seen_at},
            )  # fmt: skip
    conn.execute(
        text("""
        UPDATE contact_identities SET last_seen_at = greatest(last_seen_at, :at)
        WHERE tenant_id = :t AND channel_account_id = :a AND contact_id = :c
          AND value_hash = ANY (SELECT contact_identity_hash(k, v)
                                FROM unnest(CAST(:kinds AS text[]), CAST(:values AS text[]))
                                     AS given (k, v))
        """),
        {**scope, "c": contact_id, "at": seen_at, "kinds": [a.kind for a in addresses],
         "values": [a.value for a in addresses]},
    )  # fmt: skip
    return Writer(contact_id, _thread(conn, scope, contact_id, addresses))


def _contact_of(conn: Connection, scope: dict[str, int], address: Address) -> int | None:
    contact_id: int | None = conn.scalar(
        text("""
        SELECT contact_id FROM contact_identities
        WHERE tenant_id = :t AND channel_account_id = :a AND kind = :kind
          AND value_hash = contact_identity_hash(:kind, :value)
        """),
        {**scope, "kind": address.kind, "value": address.value},
    )
    return contact_id


def _thread(
    conn: Connection, scope: dict[str, int], contact_id: int, addresses: Sequence[Address]
) -> int:
    """C3: the contact's newest thread on this account, or a new one on their strongest address."""
    existing = conn.scalar(
        text("""
        SELECT t.id FROM channel_threads t
        JOIN contact_identities i ON i.tenant_id = t.tenant_id AND i.id = t.contact_identity_id
        WHERE t.tenant_id = :t AND t.channel_account_id = :a AND i.contact_id = :c
        ORDER BY t.id DESC LIMIT 1
        """),
        {**scope, "c": contact_id},
    )
    if existing is not None:
        return int(existing)
    # An address that belongs to somebody else cannot carry this contact's thread.
    return int(
        conn.execute(
            text("""
            INSERT INTO channel_threads (tenant_id, channel_account_id, contact_identity_id)
            SELECT i.tenant_id, i.channel_account_id, i.id
            FROM contact_identities i
            JOIN unnest(CAST(:kinds AS text[]), CAST(:values AS text[]))
                 WITH ORDINALITY AS given (k, v, n)
              ON i.kind = given.k AND i.value_hash = contact_identity_hash(given.k, given.v)
            WHERE i.tenant_id = :t AND i.channel_account_id = :a AND i.contact_id = :c
            ORDER BY given.n LIMIT 1
            RETURNING id
            """),
            {**scope, "c": contact_id, "kinds": [a.kind for a in addresses],
             "values": [a.value for a in addresses]},
        ).scalar_one()
    )  # fmt: skip
