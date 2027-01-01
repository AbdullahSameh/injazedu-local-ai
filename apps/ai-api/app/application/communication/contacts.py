"""Who wrote: the contact, their addresses and their thread (CM-M1-E4, CM-M2-E1; specs/020
contracts/messaging-core.md C1, C3; specs/023 contracts/receiving.md I, D-CM-29, D-CM-51). The
caller holds the account's lock.

An address is retired and never moved, because a thread hangs on it: `changed` if WhatsApp announced
a new one, `taken` if a phone number is somebody else's now. "Known" means known and not retired.
"""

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
# These can become somebody else's.
_PHONES = ("wa_id", "phone")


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
    """I1–I3: an ID says who it is. A phone number does so only for somebody without one, because
    the number can belong to another person tomorrow, and the ID cannot."""
    if not addresses:
        raise ValueError("a message without an address")
    addresses = sorted(addresses, key=_rank)
    scope = {"t": tenant_id, "a": account_id}
    known = {address: _holder(conn, scope, address) for address in addresses}
    contact_id = _writer_among(conn, scope, known)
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
    for address, holder in known.items():
        _give(conn, scope, contact_id, address, holder, seen_at)
    conn.execute(
        text("""
        UPDATE contact_identities SET last_seen_at = greatest(last_seen_at, :at)
        WHERE tenant_id = :t AND channel_account_id = :a AND contact_id = :c AND retired_at IS NULL
          AND value_hash = ANY (SELECT contact_identity_hash(k, v)
                                FROM unnest(CAST(:kinds AS text[]), CAST(:values AS text[]))
                                     AS given (k, v))
        """),
        {**scope, "c": contact_id, "at": seen_at, "kinds": [a.kind for a in addresses],
         "values": [a.value for a in addresses]},
    )  # fmt: skip
    return Writer(contact_id, _thread(conn, scope, contact_id, addresses))


def find_contact(
    conn: Connection, tenant_id: TenantId, account_id: int, addresses: Sequence[Address]
) -> int | None:
    """Who that is, by the same rules, without storing anything."""
    scope = {"t": tenant_id, "a": account_id}
    ranked = sorted(addresses, key=_rank)
    return _writer_among(conn, scope, {a: _holder(conn, scope, a) for a in ranked})


def change_addresses(
    conn: Connection,
    tenant_id: TenantId,
    account_id: int,
    former: Sequence[Address],
    current: Sequence[Address],
    at: datetime,
) -> bool:
    """I4: WhatsApp says that somebody has another ID now. False if the new one is already another
    contact's: two contacts are never merged here (020 Core N6)."""
    scope = {"t": tenant_id, "a": account_id}
    held = [_holder(conn, scope, a) for a in former if a.kind not in _PHONES]
    contact_id = next((holder.contact_id for holder in held if holder), None)
    if contact_id is None:
        return True  # They never wrote, or it was announced before.
    known = {address: _holder(conn, scope, address) for address in current}
    owners = {h.contact_id for a, h in known.items() if h and a.kind not in _PHONES}
    if owners:
        return owners == {contact_id}
    conn.execute(
        text("""
        UPDATE contact_identities SET retired_at = now(), retired_reason = 'changed'
        WHERE tenant_id = :t AND channel_account_id = :a AND contact_id = :c AND retired_at IS NULL
          AND (kind = ANY (:phones)
               OR value_hash = ANY (SELECT contact_identity_hash(k, v)
                                    FROM unnest(CAST(:kinds AS text[]), CAST(:values AS text[]))
                                         AS given (k, v)))
        """),
        {**scope, "c": contact_id, "phones": list(_PHONES), "kinds": [a.kind for a in former],
         "values": [a.value for a in former]},
    )  # fmt: skip
    for address in current:
        # Asked again: their own number may just have been retired.
        _give(conn, scope, contact_id, address, _holder(conn, scope, address), at)
    return True


@dataclass(frozen=True)
class _Holder:
    contact_id: int
    last_seen_at: datetime


def _writer_among(
    conn: Connection, scope: dict[str, int], known: dict[Address, _Holder | None]
) -> int | None:
    by_id = [holder for address, holder in known.items() if address.kind not in _PHONES]
    for holder in by_id:
        if holder:
            return holder.contact_id
    for address, holder in known.items():
        # D-CM-29. Without an ID the number is all there is. With a new ID it is only theirs if
        # nobody with an ID of their own has it.
        if address.kind in _PHONES and holder and not (by_id and _has_id(conn, scope, holder)):
            return holder.contact_id
    return None


def _has_id(conn: Connection, scope: dict[str, int], holder: _Holder) -> bool:
    return bool(
        conn.scalar(
            text("""
            SELECT EXISTS (
                SELECT FROM contact_identities
                WHERE tenant_id = :t AND channel_account_id = :a AND contact_id = :c
                  AND retired_at IS NULL AND kind <> ALL (:phones))
            """),
            {**scope, "c": holder.contact_id, "phones": list(_PHONES)},
        )
    )


def _give(
    conn: Connection,
    scope: dict[str, int],
    contact_id: int,
    address: Address,
    holder: _Holder | None,
    at: datetime,
) -> None:
    """Adds an address to a contact. A phone number is taken from whoever had it, unless they wrote
    with it later than this: then a message was only late, and a reply to its writer must not go to
    the number's new owner."""
    if holder is not None:
        if holder.contact_id == contact_id or address.kind not in _PHONES:
            return
        if holder.last_seen_at > at:
            return
        conn.execute(
            text("""
            UPDATE contact_identities SET retired_at = now(), retired_reason = 'taken'
            WHERE tenant_id = :t AND channel_account_id = :a AND kind = :kind
              AND value_hash = contact_identity_hash(:kind, :value) AND retired_at IS NULL
            """),
            {**scope, "kind": address.kind, "value": address.value},
        )
    conn.execute(
        text("""
        INSERT INTO contact_identities (tenant_id, contact_id, channel_account_id, kind, value,
                                        first_seen_at, last_seen_at)
        VALUES (:t, :c, :a, :kind, :value, :at, :at)
        """),
        {**scope, "c": contact_id, "kind": address.kind, "value": address.value, "at": at},
    )


def _holder(conn: Connection, scope: dict[str, int], address: Address) -> _Holder | None:
    row = conn.execute(
        text("""
        SELECT contact_id, last_seen_at FROM contact_identities
        WHERE tenant_id = :t AND channel_account_id = :a AND kind = :kind
          AND value_hash = contact_identity_hash(:kind, :value) AND retired_at IS NULL
        """),
        {**scope, "kind": address.kind, "value": address.value},
    ).one_or_none()
    return None if row is None else _Holder(row.contact_id, row.last_seen_at)


def _thread(
    conn: Connection, scope: dict[str, int], contact_id: int, addresses: Sequence[Address]
) -> int:
    """C3: the contact's newest thread on this account, or a new one on their strongest address. It
    stays theirs when its address is retired (I5)."""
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
              AND i.retired_at IS NULL
            ORDER BY given.n LIMIT 1
            RETURNING id
            """),
            {**scope, "c": contact_id, "kinds": [a.kind for a in addresses],
             "values": [a.value for a in addresses]},
        ).scalar_one()
    )  # fmt: skip
