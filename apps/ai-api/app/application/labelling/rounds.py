"""Draws the round that the panel requested (DE-M1a FR-1103, FR-1104, FR-1112;
`specs/019-de-m1a-labelling/contracts/sampling.md` J).

The source of bursts is a parameter, so this package knows nothing of moderation (D-DE-03).
Everything happens in one transaction in the organisation's context: a round is drawn completely
or not at all. No text ever reaches this module.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any, Protocol

import sqlalchemy as sa
from sqlalchemy import Connection

from app.application.platform.tenancy import tenant_transaction
from app.domain.labelling import Draw, draw, week_of
from app.domain.platform.tenancy import TenantId
from app.infrastructure.models_labelling import label_rounds, label_samples, label_strata

logger = logging.getLogger(__name__)


class Burst(Protocol):
    @property
    def subject_id(self) -> int: ...
    @property
    def day(self) -> date: ...
    @property
    def stratum(self) -> str: ...
    @property
    def message_ids(self) -> tuple[int, ...]: ...


class Frame(Protocol):
    @property
    def rule_version(self) -> int: ...
    @property
    def burst_gap_s(self) -> int: ...
    @property
    def without_text(self) -> int: ...
    @property
    def acknowledgements(self) -> int: ...
    @property
    def bursts(self) -> Sequence[Burst]: ...


class Context(Protocol):
    @property
    def replied_to_ids(self) -> tuple[int, ...]: ...
    @property
    def earlier_ids(self) -> tuple[int, ...]: ...


class BurstSource(Protocol):
    """The port: moderation's reader, given by the task."""

    def read_frame(
        self, conn: Connection, *, group_id: int, first_day: date, last_day: date
    ) -> Frame: ...

    def read_context(
        self, conn: Connection, bursts: Mapping[int, Sequence[int]]
    ) -> Mapping[int, Context]: ...


def draw_requested_round(conn: Connection, tenant_id: TenantId, source: BurstSource) -> str | None:
    """J1–J5. Draws the organisation's requested round, if there is one that nobody else is
    drawing, and returns its new status. `conn` must be idle."""
    round_id: int | None = None
    try:
        with tenant_transaction(conn, tenant_id):
            requested = conn.execute(
                sa.select(label_rounds)
                .where(label_rounds.c.tenant_id == tenant_id, label_rounds.c.status == "requested")
                .with_for_update(skip_locked=True)
            ).one_or_none()
            if requested is None:
                return None
            round_id = requested.id
            return _draw(conn, requested, source)
    except Exception as error:
        if round_id is None:
            raise
        # The kind of error only: a message could hold a value (N3).
        logger.error(
            "label round draw failed (%s)",
            type(error).__name__,
            extra={"tenant_id": tenant_id, "item_id": round_id},
        )
    # J4: the draw left nothing behind. If this fails too, the next minute tries again.
    with tenant_transaction(conn, tenant_id):
        _set(conn, tenant_id, round_id, status="failed", failure="error")
    return "failed"


def _draw(conn: Connection, requested: sa.Row[Any], source: BurstSource) -> str:
    frame = source.read_frame(
        conn,
        group_id=requested.group_id,
        first_day=requested.first_day,
        last_day=requested.last_day,
    )
    facts = {
        "rule_version": frame.rule_version,
        "burst_gap_s": frame.burst_gap_s,
        "without_text": frame.without_text,
        "acknowledgements": frame.acknowledgements,
    }
    if not frame.bursts:
        _set(
            conn,
            requested.tenant_id,
            requested.id,
            status="failed",
            failure="nothing_to_label",
            **facts,
        )
        return "failed"

    subjects: dict[tuple[str, int], list[int]] = defaultdict(list)
    for burst in frame.bursts:
        subjects[burst.stratum, week_of(burst.day, requested.first_day)].append(burst.subject_id)
    drawn = draw(
        subjects,
        weeks=((requested.last_day - requested.first_day).days + 1) // 7,
        size_open=requested.size_open,
        size_declined=requested.size_declined,
        twice_each=requested.twice_each,
        seed=requested.seed,
    )
    _store(conn, requested, drawn, {b.subject_id: b.message_ids for b in frame.bursts}, source)
    _set(conn, requested.tenant_id, requested.id, status="ready", drawn_at=sa.func.now(), **facts)
    return "ready"


def _store(
    conn: Connection,
    requested: sa.Row[Any],
    drawn: Draw,
    message_ids: Mapping[int, tuple[int, ...]],
    source: BurstSource,
) -> None:
    owner = {"tenant_id": requested.tenant_id, "round_id": requested.id}
    conn.execute(
        sa.insert(label_strata),
        [
            {
                **owner,
                "stratum": cell.stratum,
                "week": cell.week,
                "population": cell.population,
                "sampled": cell.sampled,
            }
            for cell in drawn.cells
        ],
    )
    stratum_id = {
        (row.stratum, row.week): row.id
        for row in conn.execute(
            sa.select(label_strata.c.id, label_strata.c.stratum, label_strata.c.week).where(
                label_strata.c.tenant_id == requested.tenant_id,
                label_strata.c.round_id == requested.id,
            )
        )
    }
    context = source.read_context(
        conn, {burst.subject_id: message_ids[burst.subject_id] for burst in drawn.bursts}
    )
    conn.execute(
        sa.insert(label_samples),
        [
            {
                **owner,
                "stratum_id": stratum_id[burst.stratum, burst.week],
                "subject_type": "telegram_burst",
                "subject_id": burst.subject_id,
                "message_ids": list(message_ids[burst.subject_id]),
                "replied_to_ids": list(context[burst.subject_id].replied_to_ids),
                "earlier_ids": list(context[burst.subject_id].earlier_ids),
                "labels_needed": burst.labels_needed,
            }
            for burst in drawn.bursts
        ],
    )


def _set(conn: Connection, tenant_id: int, round_id: int, **values: object) -> None:
    """One guarded step out of `requested`. A round closed meanwhile stays closed."""
    conn.execute(
        sa.update(label_rounds)
        .where(
            label_rounds.c.tenant_id == tenant_id,
            label_rounds.c.id == round_id,
            label_rounds.c.status == "requested",
        )
        .values(**values)
    )
