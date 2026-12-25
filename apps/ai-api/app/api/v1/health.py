"""GET /health/live and GET /health — matching contracts/openapi.yaml exactly."""

from __future__ import annotations

from fastapi import APIRouter, Request
from starlette.responses import JSONResponse

from app.application.health_probes import build_probes, optional_probes
from app.application.health_service import ComponentState, run_health_check

SERVICE_NAME = "ai-api"
SERVICE_VERSION = "0.1.0"

router = APIRouter()

# Kept under its name of TG-M1, which `test_health_block.py` imports (D-TG-31).
_optional_probes = optional_probes


@router.get("/health/live")
async def liveness() -> dict[str, str]:
    """Always 200 while the process is up. Touches no dependency."""
    return {"status": "alive", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@router.get("/health")
async def readiness(request: Request) -> JSONResponse:
    # The list lives in `health_probes`, which the health recorder shares (PF-M3.2 D-PF-84).
    report = await run_health_check(build_probes(request.app.state))
    status_code = 200 if report.status == ComponentState.OK else 503
    return JSONResponse(status_code=status_code, content=report.model_dump(mode="json"))
