"""Rows for the tests of revision 0018, written with plain SQL so that they read like the panel's
and the sampler's own statements (DE-M1a)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Connection, text

ROUND: dict[str, str] = {
    "tenant_id": "1",
    "number": "1",
    "group_id": "77",
    "first_day": "'2026-11-01'",
    "last_day": "'2026-11-28'",
    "size_open": "100",
    "size_declined": "100",
    "twice_each": "20",
    "policy": "'D_prime'",
    "guide_version": "1",
    "seed": "9007199254740991",
}
READY = {
    "status": "'ready'",
    "drawn_at": "now()",
    "rule_version": "1",
    "burst_gap_s": "90",
    "without_text": "0",
    "acknowledgements": "0",
}
STRATUM = {
    "tenant_id": "1",
    "stratum": "'open_rest'",
    "week": "1",
    "population": "9",
    "sampled": "3",
}
SAMPLE = {
    "tenant_id": "1",
    "subject_type": "'telegram_burst'",
    "subject_id": "500",
    "message_ids": "'{500,501}'",
    "labels_needed": "2",
}
LABEL = {
    "tenant_id": "1",
    "kind": "'label'",
    "needs_team": "'no'",
    "harm_if_missed": "NULL",
    "function": "'social'",
    "addressee": "'unclear'",
}


def statement(table: str, values: dict[str, str]) -> str:
    return f"INSERT INTO {table} ({', '.join(values)}) VALUES ({', '.join(values.values())})"


def insert(conn: Connection, table: str, base: dict[str, str], **changed: Any) -> int:
    row = {**base, **{key: str(value) for key, value in changed.items()}}
    return conn.execute(text(f"{statement(table, row)} RETURNING id")).scalar_one()


def ready_round(conn: Connection, user: int, *, tenant: int = 1, **changed: Any) -> tuple[int, int]:
    """A drawn round with one stratum: (round id, stratum id)."""
    round_id = insert(
        conn, "label_rounds", {**ROUND, **READY}, tenant_id=tenant, requested_by_user_id=user,
        **changed,
    )  # fmt: skip
    return round_id, insert(conn, "label_strata", STRATUM, tenant_id=tenant, round_id=round_id)
