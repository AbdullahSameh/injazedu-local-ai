"""Looks after the secrets and the apps, every 30 seconds (PF-M4b; specs/022 contracts/vault.md C1,
E5. CM-M2; specs/023 contracts/receiving.md X1, contracts/asking-meta.md Q5, T1).

Like the dispatcher it works across organisations: a secret says itself whose it is, and an app may
serve several.
"""

from __future__ import annotations

import logging

from sqlalchemy import Connection, text

from app.application.communication.dispatch import active_tenants
from app.application.communication.meta_questions import ask
from app.application.communication.renewal import FROM_DAYS
from app.application.platform.tenancy import tenant_transaction
from app.domain.platform.tenancy import TenantId
from app.infrastructure.vault import CannotOpen, KeyRing

logger = logging.getLogger(__name__)

READER = "worker"
# 023 X1, our choice: about ten times what a busy organisation needs in a day.
MOST_DELIVERIES = 50_000
MOST_BYTES = 1024**3
# asking-meta.md Q5: without any news Meta is asked after an hour.
ASK_AGAIN_S = 3600


def look_after_secrets(conn: Connection, keys: KeyRing) -> None:
    _erase_what_is_over(conn)
    _check_what_counts(conn, keys)


def _erase_what_is_over(conn: Connection) -> None:
    """FR-1419: the row of a secret stays, its value does not. Time is the database's."""
    with conn.begin():
        conn.execute(
            text("""
            UPDATE vault_secrets SET ended_at = now(), end_reason = 'expired'
            WHERE ended_at IS NULL AND valid_until <= now()
            """)
        )
        conn.execute(
            text("""
            DELETE FROM vault_sealed v USING vault_secrets s
            WHERE s.id = v.secret_id AND s.ended_at IS NOT NULL
            """)
        )


def _check_what_counts(conn: Connection, keys: KeyRing) -> None:
    """C1: whether this service could use each value. The value itself goes nowhere."""
    with conn.begin():
        rows = conn.execute(
            text("""
            SELECT v.secret_id, k.name, v.sealed FROM vault_sealed v
            JOIN vault_keys k ON k.id = v.key_id AND k.reader = :reader
            JOIN vault_secrets s ON s.id = v.secret_id AND s.ended_at IS NULL
            """),
            {"reader": READER},
        ).all()
        for row in rows:
            conn.execute(
                text("""
                INSERT INTO vault_checks (secret_id, reader, opens, checked_at)
                VALUES (:id, :reader, :opens, now())
                ON CONFLICT (secret_id, reader)
                DO UPDATE SET opens = excluded.opens, checked_at = excluded.checked_at
                """),
                {"id": row.secret_id, "reader": READER,
                 "opens": _opens(keys, row.name, bytes(row.sealed))},
            )  # fmt: skip


def _opens(keys: KeyRing, name: str, box: bytes) -> bool:
    try:
        return bool(keys.open(name, box))
    except CannotOpen:
        return False


def count_apps(conn: Connection) -> None:
    """X1, FR-1521: how much each app has sent in 24 hours, and since when that is too much. All
    apps of one organisation have one limit together. The public service reads it with the open
    addresses, and counts nothing itself (D-CM-60)."""
    with conn.begin():
        conn.execute(
            text("""
            INSERT INTO meta_app_load AS known (app_id, deliveries_24h, bytes_24h, over_since,
                                                checked_at)
            SELECT a.id, l.deliveries, l.bytes,
                   CASE WHEN sum(l.deliveries) OVER party >= :deliveries
                          OR sum(l.bytes) OVER party >= :bytes THEN now() END, now()
            FROM meta_apps a
            CROSS JOIN LATERAL (
                SELECT count(*) AS deliveries, coalesce(sum(e.body_bytes), 0) AS bytes
                FROM inbound_events e
                WHERE e.app_id = a.id AND e.received_at > now() - interval '24 hours') l
            WINDOW party AS (PARTITION BY a.owner_tenant_id,
                                          CASE WHEN a.owner_tenant_id IS NULL THEN a.id END)
            ON CONFLICT (app_id) DO UPDATE
            SET deliveries_24h = excluded.deliveries_24h, bytes_24h = excluded.bytes_24h,
                over_since = CASE WHEN excluded.over_since IS NOT NULL
                                  THEN coalesce(known.over_since, excluded.over_since) END,
                checked_at = excluded.checked_at
            """),
            {"deliveries": MOST_DELIVERIES, "bytes": MOST_BYTES},
        )


def ask_by_time(conn: Connection) -> None:
    """Q5, T1: what nobody and no news has asked. An organisation's trouble is its own."""
    for tenant_id in active_tenants(conn):
        try:
            with tenant_transaction(conn, tenant_id):
                for connection_id, kind in _due(conn, tenant_id):
                    ask(conn, tenant_id, connection_id, kind)
        except Exception as exc:  # noqa: BLE001 — the next organisation is asked about
            logger.error(
                "channel upkeep failed (%s)", type(exc).__name__, extra={"tenant_id": tenant_id}
            )


def _due(conn: Connection, tenant_id: TenantId) -> list[tuple[int, str]]:
    """Of connections that Meta may be asked about (Q7). A question that waits, whoever asked, is
    enough. One that was interrupted has no answer, so it does not count as one."""
    rows = conn.execute(
        text("""
        WITH open AS MATERIALIZED (
            SELECT c.id, c.token_id, c.for_sending AND w.confirmed_by IS NOT NULL AS sends
            FROM whatsapp_connections c
            JOIN whatsapp_accounts w ON w.tenant_id = c.tenant_id AND w.id = c.whatsapp_account_id
             AND w.suspended_at IS NULL
            JOIN meta_apps a ON a.id = c.app_id AND a.enabled
            JOIN meta_app_access x ON x.tenant_id = c.tenant_id AND x.app_id = c.app_id
             AND x.ended_at IS NULL
            WHERE c.tenant_id = :t AND c.ended_at IS NULL AND c.token_id IS NOT NULL
        ), wanted AS (
            SELECT id, 'connection' AS kind FROM open
            UNION ALL SELECT id, 'templates' FROM open WHERE sends
            UNION ALL
            SELECT min(o.id), 'renew' FROM open o
            JOIN channel_tokens k ON k.tenant_id = :t AND k.id = o.token_id
            JOIN vault_secrets s ON s.tenant_id = k.tenant_id AND s.id = k.checked_secret_id
             AND s.ended_at IS NULL
            WHERE k.expires_at > now() AND k.expires_at <= now() + make_interval(days => :days)
              AND (k.renewal_tried_at IS NULL OR k.renewal_tried_at < now() - interval '1 day')
            GROUP BY k.id
        )
        SELECT w.id, w.kind FROM wanted w
        WHERE NOT EXISTS (
            SELECT FROM meta_questions q
            WHERE q.tenant_id = :t AND q.connection_id = w.id AND q.kind = w.kind
              AND (q.answered_at IS NULL
                   OR w.kind <> 'renew' AND q.code <> 'interrupted'
                      AND q.answered_at > now() - make_interval(secs => :again)))
        ORDER BY w.id, w.kind
        """),
        {"t": tenant_id, "days": FROM_DAYS, "again": ASK_AGAIN_S},
    )
    return [(row.id, row.kind) for row in rows]
