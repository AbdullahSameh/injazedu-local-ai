"""Whose number a delivery names (EC-7, D-CM-02)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import Connection, text


@dataclass(frozen=True)
class Route:
    tenant_id: int
    account_id: int


def routes(conn: Connection, provider: str, external_ids: Iterable[str]) -> dict[str, Route | None]:
    """The organisation and account of each external id, or None for one we do not know."""
    found: dict[str, Route | None] = {}
    for external_id in sorted(external_ids):
        row = conn.execute(
            text("SELECT tenant_id, channel_account_id FROM resolve_channel_account(:p, :e)"),
            {"p": provider, "e": external_id},
        ).one_or_none()
        found[external_id] = None if row is None else Route(row.tenant_id, row.channel_account_id)
    return found
