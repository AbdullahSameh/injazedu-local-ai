"""Writes down how each webhook address is, for the panel (PF-M4b FR-1433…FR-1435; specs/022
contracts/webhook-addresses.md T2–T4, contracts/deliveries.md U1, U7).

The public service may only add deliveries, so it cannot write this itself: it is asked, and the
rest is counted here. Ids, times and counts only.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.communication.accounts import KEPT_FOR_NOBODY

READER = "ingress"
# U1. What is older is still kept, and counted on its own (U7).
UNOWNED_DAYS = 7
_ADDRESS = ("id", "verified_age_s", "signatures_refused_1h", "unreadable_1h")


async def record(engine: AsyncEngine, ask: Callable[[], Awaitable[Any]]) -> None:
    """One round. If the service does not answer, or not as agreed, nothing is written (T4)."""
    told = await ask()
    addresses = [_numbers(row, _ADDRESS) for row in told["addresses"]]
    secrets = [{"id": int(row["id"]), "opens": row["opens"] is True} for row in told["secrets"]]
    async with engine.begin() as conn:
        # `greatest` leaves out what is null: a service that has just started knows of no handshake,
        # and the address is confirmed all the same (T2).
        await conn.execute(
            text(f"""
            INSERT INTO webhook_address_status AS s (
                address_id, verified_at, last_delivery_at, signatures_refused_1h, unreadable_1h,
                unknown_account_7d, unknown_number_7d, not_connected_7d, unowned_kept, checked_at)
            SELECT w.id, now() - make_interval(secs => t.verified_age_s), newest.last,
                   t.signatures_refused_1h, t.unreadable_1h,
                   d.unknown_account, d.unknown_number, d.not_connected, d.kept, now()
            FROM jsonb_to_recordset(CAST(:addresses AS jsonb)) AS t (
                id bigint, verified_age_s integer, signatures_refused_1h integer,
                unreadable_1h integer)
            JOIN webhook_addresses w ON w.id = t.id
            CROSS JOIN LATERAL (
                SELECT count(*) FILTER (WHERE recent AND 'unknown_account' = ANY (reasons))
                           AS unknown_account,
                       count(*) FILTER (WHERE recent AND 'unknown_number' = ANY (reasons))
                           AS unknown_number,
                       count(*) FILTER (WHERE recent AND 'not_connected' = ANY (reasons))
                           AS not_connected,
                       count(*) FILTER (WHERE {KEPT_FOR_NOBODY}) AS kept
                FROM inbound_events e
                CROSS JOIN LATERAL (
                    SELECT e.unowned_reasons AS reasons,
                           e.received_at > now() - make_interval(days => :days) AS recent) r
                -- Only what is not done, so that a round costs the same after years.
                WHERE e.address_id = w.id AND e.state <> 'processed'
            ) d
            LEFT JOIN LATERAL (
                SELECT received_at AS last FROM inbound_events
                WHERE address_id = w.id ORDER BY id DESC LIMIT 1
            ) newest ON true
            ON CONFLICT (address_id) DO UPDATE SET
                verified_at = greatest(s.verified_at, excluded.verified_at),
                last_delivery_at = greatest(s.last_delivery_at, excluded.last_delivery_at),
                signatures_refused_1h = excluded.signatures_refused_1h,
                unreadable_1h = excluded.unreadable_1h,
                unknown_account_7d = excluded.unknown_account_7d,
                unknown_number_7d = excluded.unknown_number_7d,
                not_connected_7d = excluded.not_connected_7d,
                unowned_kept = excluded.unowned_kept,
                checked_at = excluded.checked_at
            """),
            {"addresses": json.dumps(addresses), "days": UNOWNED_DAYS},
        )
        # A secret that ended a moment ago keeps its last answer.
        await conn.execute(
            text("""
            INSERT INTO vault_checks (secret_id, reader, opens, checked_at)
            SELECT s.id, :reader, t.opens, now()
            FROM jsonb_to_recordset(CAST(:secrets AS jsonb)) AS t (id bigint, opens boolean)
            JOIN vault_secrets s ON s.id = t.id AND s.ended_at IS NULL
            ON CONFLICT (secret_id, reader)
            DO UPDATE SET opens = excluded.opens, checked_at = excluded.checked_at
            """),
            {"reader": READER, "secrets": json.dumps(secrets)},
        )


def _numbers(row: Mapping[str, Any], names: tuple[str, ...]) -> dict[str, int | None]:
    """Whole numbers or nothing, whatever the answer holds."""
    return {name: None if row[name] is None else int(row[name]) for name in names}
