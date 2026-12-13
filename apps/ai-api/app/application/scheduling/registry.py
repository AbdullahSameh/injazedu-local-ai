"""The scheduler's job specification and its startup validation (PF-M1a; contracts/scheduler.md V2,
V3; data-model.md §3).

Pure: no I/O. The registry itself is assembled in the composition root `app/scheduler_main.py`
(research D-PF-06), because a job's `send` is usually an actor's `.send`, and only a composition
root may import a domain's actors from outside it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass

_JOB_NAME = re.compile(r"[a-z0-9_]+")


@dataclass(frozen=True)
class JobSpec:
    """One periodic job: enqueue it at most once per `interval_s` (G1).

    `send` only enqueues — usually an actor's `.send`, whose return value is ignored. The work
    itself runs in a worker, never in the scheduler (research D-PF-01).
    """

    name: str
    interval_s: float
    send: Callable[[], object]


def validate_registry(jobs: Sequence[JobSpec], cycle_s: float) -> None:
    """Raises `ValueError` naming the first bad entry (V2: unique names matching `[a-z0-9_]+`;
    V3: `interval_s ≥ SCHEDULER_CYCLE_S`). An empty registry is valid."""
    seen: set[str] = set()
    for job in jobs:
        if not _JOB_NAME.fullmatch(job.name):
            raise ValueError(f"scheduler job {job.name!r}: the name must match [a-z0-9_]+")
        if job.name in seen:
            raise ValueError(f"scheduler job {job.name!r}: duplicate name")
        if job.interval_s < cycle_s:
            raise ValueError(
                f"scheduler job {job.name!r}: interval_s {job.interval_s} is below "
                f"SCHEDULER_CYCLE_S {cycle_s}"
            )
        seen.add(job.name)
