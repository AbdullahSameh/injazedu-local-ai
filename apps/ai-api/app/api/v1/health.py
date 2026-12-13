"""GET /health/live and GET /health — matching contracts/openapi.yaml exactly."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from starlette.responses import JSONResponse

from app.application.health_service import ComponentState, ProbeSpec, run_health_check
from app.application.probes import broker as broker_probe
from app.application.probes import database as database_probe
from app.application.probes import gateway_state as gateway_state_probe
from app.application.probes import model_runtime as model_runtime_probe
from app.application.probes import queues as queues_probe
from app.application.probes import scheduler as scheduler_probe
from app.application.probes import worker as worker_probe

SERVICE_NAME = "ai-api"
SERVICE_VERSION = "0.1.0"

router = APIRouter()


def _optional_probes(state: Any) -> list[ProbeSpec]:
    """Adds a `ProbeSpec` for each composition-root-wired optional component — currently just
    Telegram ingestion — only when its state attribute is present (D-TG-31). This file imports
    nothing from moderation: the probe itself is an opaque callable read off `app.state`."""
    probes: list[ProbeSpec] = []
    ingestion_probe = getattr(state, "ingestion_probe", None)
    if ingestion_probe is not None:
        probes.append(ProbeSpec("telegram_ingestion", False, ingestion_probe))
    return probes


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    """Always 200 while the process is up. Touches no dependency."""
    return {"status": "alive", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@router.get("/health")
async def readiness(request: Request) -> JSONResponse:
    settings = request.app.state.settings
    engine = request.app.state.engine
    redis_client = request.app.state.redis

    probes = [
        ProbeSpec("database", database_probe.REQUIRED, lambda: database_probe.check(engine)),
        ProbeSpec("broker", broker_probe.REQUIRED, lambda: broker_probe.check(redis_client)),
        ProbeSpec(
            "worker",
            worker_probe.REQUIRED,
            lambda: worker_probe.check(redis_client, settings.worker_heartbeat_ttl_s),
        ),
        # PF-M1a (specs/014 contracts/health.md §1). Required: a dead scheduler or a late job
        # answers 503. Its thresholds travel in the scheduler's heartbeat, so no setting is read.
        ProbeSpec(
            "scheduler", scheduler_probe.REQUIRED, lambda: scheduler_probe.check(redis_client)
        ),
        ProbeSpec(
            "model_runtime",
            model_runtime_probe.REQUIRED,
            lambda: model_runtime_probe.check(
                settings.ollama_base_url, engine, settings.gateway_capture_payloads
            ),
        ),
        # PF-M1a, optional: they report, and never change the overall verdict.
        ProbeSpec(
            "queues",
            queues_probe.REQUIRED,
            lambda: queues_probe.check(
                redis_client, oldest_degraded_s=settings.health_queue_oldest_degraded_s
            ),
        ),
        ProbeSpec(
            "gateway_state",
            gateway_state_probe.REQUIRED,
            lambda: gateway_state_probe.check(
                redis_client, engine, call_timeout_s=settings.gateway_call_timeout_s
            ),
        ),
        *_optional_probes(request.app.state),
    ]

    report = await run_health_check(probes)
    status_code = 200 if report.status == ComponentState.OK else 503
    return JSONResponse(status_code=status_code, content=report.model_dump(mode="json"))
