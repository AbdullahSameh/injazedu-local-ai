"""FastAPI entrypoint. Configuration is validated before the port is bound (FR-005)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict

import dramatiq
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from app.api.v1.health import SERVICE_VERSION
from app.api.v1.health import router as health_router
from app.application.communication import channel_status
from app.application.communication import health as messaging_health
from app.application.health_recorder import recording
from app.application.health_service import ComponentReport, ComponentState
from app.application.moderation import ingestion_probe
from app.application.probes import ingress as ingress_probe
from app.infrastructure.config import Settings, load_settings
from app.infrastructure.db import make_engine
from app.infrastructure.logging import configure_logging
from app.infrastructure.queue import make_broker
from app.infrastructure.redis import make_redis_client


async def _telegram_ingestion_probe(engine: AsyncEngine, settings: Settings) -> ComponentReport:
    # ingestion_probe.py may not import health_service (the moderation forward boundary
    # permits only app.application.moderation), so the wrapping happens here (D-TG-31).
    result = await ingestion_probe.check(engine=engine, settings=settings)
    return ComponentReport(
        status=ComponentState(result.status),
        required=result.required,
        detail=result.detail,
        ingestion=result.ingestion,
    )


async def _messaging_probe(engine: AsyncEngine) -> ComponentReport:
    """CM-M1. Wrapped here for the same reason (specs/020 contracts/messaging-core.md B1)."""
    counts = await messaging_health.check(engine)
    status = ComponentState.DEGRADED if counts.needs_attention else ComponentState.OK
    return ComponentReport(status=status, required=False, messaging=asdict(counts))


async def _files_probe(engine: AsyncEngine) -> ComponentReport:
    """CM-M2 (specs/023 contracts/channels-panel.md S1)."""
    counts = await messaging_health.check_files(engine)
    status = ComponentState.DEGRADED if counts.needs_attention else ComponentState.OK
    return ComponentReport(status=status, required=False, files=asdict(counts))


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """PF-M3.2: the health recorder runs from the app's start to its stop (contracts R1)."""

    async def webhooks() -> None:
        """PF-M4b: how each webhook address and its secrets are."""
        await channel_status.record(app.state.engine, ingress_probe.status)

    async with recording(app.state, app.state.settings.health_record_interval_s, webhooks):
        yield


def create_app() -> FastAPI:
    settings = load_settings()
    configure_logging(settings.log_level)
    dramatiq.set_broker(make_broker(settings))

    from app.api.v1.diagnostics import router as diagnostics_router

    # PF-M1a (FR-619, D-PF-13): the documentation pages are off unless a setting turns them on,
    # so a forgotten setting fails closed (ISS-24). With them off, the three paths answer 404.
    docs_enabled = settings.api_docs_enabled
    app = FastAPI(
        title="InjazEdu Local AI — ai-api",
        version=SERVICE_VERSION,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=_lifespan,
    )
    app.state.settings = settings
    app.state.engine = make_engine(settings)
    app.state.redis = make_redis_client(settings)
    # D-TG-31: always wired, regardless of credential — an absent credential is one of the four
    # states the block itself must distinguish (G6), not a reason to omit the block.
    app.state.ingestion_probe = lambda: _telegram_ingestion_probe(app.state.engine, settings)
    app.state.messaging_probe = lambda: _messaging_probe(app.state.engine)
    app.state.files_probe = lambda: _files_probe(app.state.engine)

    app.include_router(health_router)
    app.include_router(diagnostics_router)
    return app


app = create_app()
