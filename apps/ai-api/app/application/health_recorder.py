"""Records each part's health for the panel (PF-M3.2; specs/018 contracts/system-health.md R).

It runs inside `ai-api` and depends on no worker, scheduler or queue, because it reports on them
(D-PF-83). Any failure ends one round and never the loop, and its log line holds the kind of error
and nothing else: a probe's or the database's own text may name a group, an address or a token.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager, suppress
from datetime import timedelta
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.health_parts import PARTS, Verdict, checked_notes, judge, settle
from app.application.health_probes import build_probes
from app.application.health_service import run_health_check
from app.application.probes.worker import processes_by_queue
from app.infrastructure.models_health import system_health

logger = logging.getLogger(__name__)

# R2: each probe's cap. `/health` gives 1 s; here a slow answer would become a false Stopped (F48).
PROBE_TIMEOUT_S = 5.0
# R5: a round that hangs elsewhere, such as a write that waits for a lock, ends too.
ROUND_TIMEOUT_S = 20.0
# R6: a report counts for three intervals.
FRESH_INTERVALS = 3


class HealthRecorder:
    """Keeps what the last round found and what is shown, in memory only (D-PF-86)."""

    def __init__(
        self, state: Any, interval_s: int, also: Callable[[], Awaitable[None]] | None = None
    ) -> None:
        self._state = state
        self._interval_s = interval_s
        self._also = also
        self._shown: dict[str, Verdict] = {}
        self._previous: dict[str, Verdict] = {}

    async def record_once(self) -> None:
        settings = self._state.settings
        report = await run_health_check(
            build_probes(self._state, http_timeout_s=PROBE_TIMEOUT_S), timeout_s=PROBE_TIMEOUT_S
        )
        found = judge(
            report,
            await self._processes(),
            updates_oldest_limit_s=settings.health_queue_oldest_degraded_s,
        )
        shown = {
            part: settle(self._shown.get(part), self._previous.get(part), found[part])
            for part in PARTS
        }
        await _write(self._state.engine, shown, fresh_s=FRESH_INTERVALS * self._interval_s)
        self._shown, self._previous = shown, found

    async def _processes(self) -> Mapping[str, frozenset[str]] | None:
        """None when the heartbeats could not be read. Redis being down is judged on its own."""
        try:
            return await asyncio.wait_for(processes_by_queue(self._state.redis), PROBE_TIMEOUT_S)
        except Exception:  # noqa: BLE001 — H3 has a word for it, and the round goes on
            return None

    async def run(self) -> None:
        """R4: the first round one interval after start, so a deploy's restarts are not recorded."""
        while True:
            await asyncio.sleep(self._interval_s)
            await self.round()

    async def round(self) -> None:
        try:
            await asyncio.wait_for(self.record_once(), ROUND_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 — R5
            logger.warning("health round failed: %s", type(exc).__name__)
        if self._also is None:
            return
        # 022 contracts/webhook-addresses.md T3: a step of its own, so neither can stop the other.
        try:
            await asyncio.wait_for(self._also(), ROUND_TIMEOUT_S)
        except Exception as exc:  # noqa: BLE001 — T3
            logger.warning("channel status failed: %s", type(exc).__name__)


async def _write(engine: AsyncEngine, shown: Mapping[str, Verdict], *, fresh_s: int) -> None:
    """All parts in one statement, on the database's clock (data-model §1)."""
    now = sa.func.now()
    statement = insert(system_health).values(
        [
            {
                "part": part,
                "state": verdict.state,
                "notes": checked_notes(verdict.notes),
                "since": now,
                "checked_at": now,
                "fresh_until": now + timedelta(seconds=fresh_s),
            }
            for part, verdict in shown.items()
        ]
    )
    new = statement.excluded
    async with engine.begin() as conn:
        await conn.execute(
            statement.on_conflict_do_update(
                index_elements=[system_health.c.part],
                set_={
                    "since": sa.case(
                        (system_health.c.state == new.state, system_health.c.since),
                        else_=new.checked_at,
                    ),
                    "state": new.state,
                    "notes": new.notes,
                    "checked_at": new.checked_at,
                    "fresh_until": new.fresh_until,
                },
            )
        )


@asynccontextmanager
async def recording(
    state: Any, interval_s: int, also: Callable[[], Awaitable[None]] | None = None
) -> AsyncIterator[None]:
    """R1: runs the recorder while the app runs. An interval of 0 starts nothing. `also` runs after
    each round (PF-M4b)."""
    if interval_s == 0:
        yield
        return
    recorder = HealthRecorder(state, interval_s, also)
    task = asyncio.create_task(recorder.run(), name="health-recorder")
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
