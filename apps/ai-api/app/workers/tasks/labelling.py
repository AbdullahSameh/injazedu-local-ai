"""The scheduler's `label_rounds` job (DE-M1a, contracts/sampling.md J). It joins the labelling
package, which knows no moderation, with moderation's reader of bursts (D-DE-03)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

import dramatiq
from sqlalchemy import Connection

from app.application.labelling.rounds import draw_requested_round
from app.application.moderation import label_frame
from app.domain.platform.tenancy import TenantId
from app.infrastructure.config import load_settings
from app.infrastructure.db import run_with_worker_connection


class TelegramBursts:
    """The bursts as TG-M3 builds them, with the gap that is in force."""

    def __init__(self, gap_s: int) -> None:
        self._gap_s = gap_s

    def read_frame(
        self, conn: Connection, *, group_id: int, first_day: date, last_day: date
    ) -> label_frame.Frame:
        return label_frame.read_frame(
            conn, group_id=group_id, first_day=first_day, last_day=last_day, gap_s=self._gap_s
        )

    def read_context(
        self, conn: Connection, bursts: Mapping[int, Sequence[int]]
    ) -> dict[int, label_frame.BurstContext]:
        return label_frame.read_context(conn, bursts)


@dramatiq.actor(queue_name="default", max_retries=0)
def draw_label_rounds(tenant_id: int) -> None:
    """J5: it does not retry by itself. The next minute sends it again."""
    settings = load_settings()
    source = TelegramBursts(settings.moderation_burst_gap_s)
    run_with_worker_connection(
        lambda conn: draw_requested_round(conn, TenantId(tenant_id), source), settings
    )
