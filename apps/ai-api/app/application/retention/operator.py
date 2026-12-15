"""Operator commands on the migrator connection, in the caller's transaction (PF-M6b O)."""

from typing import Any

from sqlalchemy import Connection, RowMapping, func, select, text, update

from app.application.retention.registry import RetentionClass
from app.infrastructure.models_retention import retention_classes as classes


class Refusal(ValueError):
    """A policy or input error safe to display to the operator."""


def _state(row: RowMapping) -> RetentionClass:
    return RetentionClass(
        key=row["key"],
        action=row["action"],
        enabled=row["enabled_at"] is not None,
        scope_sha256=row["scope_sha256"],
        scope_approved_sha256=row["scope_approved_sha256"],
        first_run_confirmed_sha256=row["first_run_confirmed_sha256"],
    )


def _validity(recorded: str | None, current: str) -> str:
    if recorded is None:
        return "none"
    return "current" if recorded == current else "superseded"


def status(conn: Connection) -> list[dict[str, Any]]:
    """Include the recorded hashes and attribution even when the scope has changed."""
    rows = conn.execute(select(classes).order_by(classes.c.key)).mappings()
    reports = []
    for row in rows:
        state = _state(row)
        reports.append(
            {
                **row,
                "approval": _validity(state.scope_approved_sha256, state.scope_sha256),
                "confirmation": _validity(state.first_run_confirmed_sha256, state.scope_sha256),
                "enabled": state.enabled,
                "runnable": state.runnable,
                "not_runnable_reason": state.not_runnable_reason,
            }
        )
    return reports


def dry_run(conn: Connection, key: str) -> dict[str, Any]:
    # The hash and counts come from the same statement snapshot.
    rows = conn.execute(
        text("""
        SELECT c.scope_sha256, d.verdict, d.row_count
        FROM retention_classes c
        CROSS JOIN LATERAL retention_dry_run(c.key) d
        WHERE c.key = :key
    """),
        {"key": key},
    ).all()
    if not rows:
        raise Refusal(f"Unknown retention class: {key}")
    return {
        "key": key,
        "scope_sha256": rows[0].scope_sha256,
        "counts": {row.verdict: row.row_count for row in rows},
    }


def _write(conn: Connection, key: str, **changes: Any) -> dict[str, Any]:
    row = (
        conn.execute(
            update(classes).where(classes.c.key == key).values(**changes).returning(classes)
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise Refusal(f"Unknown retention class: {key}")
    state = _state(row)
    return {"key": state.key, "scope_sha256": state.scope_sha256, "runnable": state.runnable}


def approve(conn: Connection, key: str, *, by: str) -> dict[str, Any]:
    if not by.strip():
        raise Refusal("Approval requires --by NAME")
    return _write(
        conn,
        key,
        scope_approved_sha256=classes.c.scope_sha256,
        scope_approved_by=by.strip(),
        scope_approved_at=func.now(),
    )


def confirm(conn: Connection, key: str, *, by: str, expect: int) -> dict[str, Any]:
    """Lock the policy row through the fresh count, comparison and confirmation write."""
    if not by.strip():
        raise Refusal("Confirmation requires --by NAME")
    row = (
        conn.execute(select(classes).where(classes.c.key == key).with_for_update())
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise Refusal(f"Unknown retention class: {key}")
    state = _state(row)
    if state.action != "purge":
        raise Refusal(f"{key} is not a purge class")
    if state.scope_approved_sha256 != state.scope_sha256:
        raise Refusal(f"{key} requires approval of its current scope")

    due = dry_run(conn, key)["counts"]["due"]
    if due != expect:
        raise Refusal(f"{key} expected {expect} due rows, found {due}. Review a new dry run.")
    return _write(
        conn,
        key,
        first_run_confirmed_sha256=classes.c.scope_sha256,
        first_run_confirmed_by=by.strip(),
        first_run_confirmed_at=func.now(),
        first_run_confirmed_count=due,
    )


def enable(conn: Connection, key: str) -> dict[str, Any]:
    return _write(conn, key, enabled_at=func.now())


def pause(conn: Connection, key: str) -> dict[str, Any]:
    return _write(conn, key, enabled_at=None)
