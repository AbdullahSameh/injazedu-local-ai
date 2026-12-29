"""Whose a place of a delivery is (022 contracts/deliveries.md F, D-PF-144)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import Connection, text

from app.domain.communication.events import Place, Provider

# U1, U7: an open delivery with something that belongs to nobody, or that could not be sorted at
# all. SQL over `inbound_events AS e`.
KEPT_FOR_NOBODY = """(e.state = 'unroutable' OR (e.state = 'failed' AND (
    e.unowned_reasons <> '{}' OR (e.process_error = 'error' AND e.parts_expected IS NULL))))"""


@dataclass(frozen=True)
class Owner:
    """The organisation and its number; the number is empty when the place names none (F3). Or the
    reason why nobody owns it."""

    tenant_id: int | None = None
    account_id: int | None = None
    reason: str | None = None


def owner_of(conn: Connection, provider: Provider, app_id: int | None, place: Place) -> Owner:
    """`app_id` is the app that signed the delivery. Without it, whoever owns a Meta app could write
    in another organisation's name (FR-1430)."""
    row = conn.execute(
        text("SELECT * FROM resolve_delivery_part(:provider, :app, :business, :account)"),
        {"provider": provider, "app": app_id, "business": place.business_account,
         "account": place.account},
    ).one()  # fmt: skip
    return Owner(row.tenant_id, row.channel_account_id, row.reason)


def owners_of(
    conn: Connection, provider: Provider, app_id: int | None, places: Collection[Place]
) -> list[tuple[Place, Owner]]:
    """The same for all places of a delivery that is being sorted, in one question."""
    in_order = list(places)
    rows = conn.execute(
        text("""
        SELECT r.* FROM unnest(CAST(:businesses AS text[]), CAST(:accounts AS text[]))
             WITH ORDINALITY AS p (business, account, nr)
        CROSS JOIN LATERAL resolve_delivery_part(:provider, :app, p.business, p.account) r
        ORDER BY p.nr
        """),
        {"provider": provider, "app": app_id,
         "businesses": [p.business_account for p in in_order],
         "accounts": [p.account for p in in_order]},
    ).all()  # fmt: skip
    return [
        (place, Owner(row.tenant_id, row.channel_account_id, row.reason))
        for place, row in zip(in_order, rows, strict=True)
    ]
