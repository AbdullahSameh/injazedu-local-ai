"""Concurrent component health checks with a uniform per-probe timeout (FR-007, research D-08).

Each probe reports its own status; this module owns timing, the timeout cap, exception handling,
and the aggregation rule that decides the overall verdict.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, field_serializer

DEFAULT_PROBE_TIMEOUT_S = 1.0


class ComponentState(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    DOWN = "down"


class ComponentReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ComponentState
    required: bool
    latency_ms: int = 0
    detail: str = ""
    # `model_runtime`'s only — active profile names and `capture_payloads` state (M1
    # contracts/gateway-interface.md §8). `None` for every other component.
    gateway: dict[str, Any] | None = None
    # `telegram_ingestion`'s only (TG-M1 contracts/health-ingestion.md §1). `None` for every
    # other component. Must be a declared field, not an ad-hoc keyword: `frozen=True` without
    # `extra="forbid"` means pydantic v2 accepts and silently drops an undeclared one (probe 3,
    # D-TG-32) — a health payload with no ingestion data in it, looking green throughout.
    ingestion: dict[str, Any] | None = None
    # PF-M1a (specs/014 contracts/health.md H3), declared for the same reason. `None` for every
    # other component.
    # `scheduler`'s only: heartbeat age, holder, thresholds and per-job last dispatch ages.
    scheduler: dict[str, Any] | None = None
    # `queues`' only: per declared queue, depth, oldest waiting age and dead-letter count.
    queues: dict[str, Any] | None = None
    # `gateway_state`'s only: open breakers and lane holders with their ages.
    gateway_state: dict[str, Any] | None = None
    # `ingress`'s only (PF-M4a, specs/021 contracts/ingress.md H1): whether it answers and can
    # store, open channels, what it refused in the last hour, and the newest delivery's age.
    ingress: dict[str, Any] | None = None
    # `messaging`'s only (CM-M1, specs/020 contracts/messaging-core.md H2): counts and ages.
    messaging: dict[str, Any] | None = None
    # `files`'s only (CM-M2, specs/023 contracts/channels-panel.md S1): counts and ages.
    files: dict[str, Any] | None = None


class HealthReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: ComponentState
    checked_at: datetime
    duration_ms: int
    components: dict[str, ComponentReport]

    @field_serializer("checked_at")
    def _serialize_checked_at(self, value: datetime) -> str:
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class ProbeSpec:
    name: str
    required: bool
    run: Callable[[], Awaitable[ComponentReport]]


def aggregate(components: dict[str, ComponentReport]) -> ComponentState:
    """Overall verdict: ok only when every required component is ok."""
    required = [c for c in components.values() if c.required]
    if any(c.status == ComponentState.DOWN for c in required):
        return ComponentState.DOWN
    if any(c.status == ComponentState.DEGRADED for c in required):
        return ComponentState.DEGRADED
    return ComponentState.OK


async def _run_one(probe: ProbeSpec, timeout_s: float) -> ComponentReport:
    start = time.monotonic()
    try:
        report = await asyncio.wait_for(probe.run(), timeout=timeout_s)
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return report.model_copy(update={"latency_ms": elapsed_ms})
    except TimeoutError:
        return ComponentReport(
            status=ComponentState.DOWN,
            required=probe.required,
            latency_ms=int(timeout_s * 1000),
            detail=f"timed out after {timeout_s:g}s",
        )
    except Exception as exc:  # noqa: BLE001 — any probe failure reports down, never crashes the endpoint
        elapsed_ms = int((time.monotonic() - start) * 1000)
        return ComponentReport(
            status=ComponentState.DOWN,
            required=probe.required,
            latency_ms=elapsed_ms,
            detail=str(exc),
        )


async def run_health_check(
    probes: list[ProbeSpec], timeout_s: float = DEFAULT_PROBE_TIMEOUT_S
) -> HealthReport:
    start = time.monotonic()
    results = await asyncio.gather(*(_run_one(probe, timeout_s) for probe in probes))
    components = {probe.name: result for probe, result in zip(probes, results, strict=True)}
    duration_ms = int((time.monotonic() - start) * 1000)
    return HealthReport(
        status=aggregate(components),
        checked_at=datetime.now(UTC),
        duration_ms=duration_ms,
        components=components,
    )
