"""Looks after the secrets, every 30 seconds (PF-M4b; specs/022 contracts/vault.md C1, E5).

Like the dispatcher it works across organisations: a secret says itself whose it is.
"""

from __future__ import annotations

from sqlalchemy import Connection, text

from app.infrastructure.vault import CannotOpen, KeyRing

READER = "worker"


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
