"""GET /health and GET /health/live over real HTTP-shaped requests, probes stubbed.

No real Postgres/Redis/Ollama/Telegram is touched — each probe is monkeypatched so the test
exercises the endpoint's own contract: complete component body, status-code mapping,
model_runtime and telegram_ingestion never affecting the overall verdict (FR-007, SC-003).

Amended by PF-M1a (FR-629, D-PF-20), 2026-12-13: `/health` gains three components
(specs/014-pf-m1a-runtime-reliability/contracts/health.md). `_ALL_COMPONENTS` lists them, `_client`
stubs their probes `ok`, and the cases at the end pin their verdicts: `scheduler` is required
(`down` or `degraded` answers 503), `queues` and `gateway_state` are optional (200), and a probe
that raises or overruns the 1 s cap reports its component `down` without failing the endpoint.
The original cases above are unchanged.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator

import pytest
from app.application.health_service import ComponentReport, ComponentState
from app.application.moderation import ingestion_probe
from app.application.probes import broker as broker_probe
from app.application.probes import database as database_probe
from app.application.probes import gateway_state as gateway_state_probe
from app.application.probes import model_runtime as model_runtime_probe
from app.application.probes import queues as queues_probe
from app.application.probes import scheduler as scheduler_probe
from app.application.probes import worker as worker_probe
from httpx import ASGITransport, AsyncClient

from tests.support.redis_db import REDIS_URL

_ALL_COMPONENTS = {
    "database",
    "broker",
    "worker",
    "model_runtime",
    "telegram_ingestion",
    "scheduler",
    "queues",
    "gateway_state",
    # CM-M1 (2026-12-26), 020 Core H2.
    "messaging",
    # PF-M4a (2026-12-27), 021 Ingress H1.
    "ingress",
    # CM-M2 (2026-12-30), 023 Panel S1.
    "files",
}


@pytest.fixture
def app_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://ai_app:x@localhost:5432/injaz_ai")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)


def _ok(detail: str = "") -> ComponentReport:
    return ComponentReport(status=ComponentState.OK, required=True, detail=detail)


def _down(detail: str = "") -> ComponentReport:
    return ComponentReport(status=ComponentState.DOWN, required=True, detail=detail)


async def _client(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[AsyncClient, None]:
    async def _ok_db(engine: object) -> ComponentReport:
        return _ok("PostgreSQL 16, extension vector 0.8.0")

    async def _ok_broker(redis_client: object) -> ComponentReport:
        return _ok("Redis 7.4")

    async def _ok_worker(redis_client: object, ttl_s: int) -> ComponentReport:
        return _ok("1 worker")

    async def _ok_model_runtime(
        base_url: str, engine: object, capture_payloads: bool
    ) -> ComponentReport:
        return ComponentReport(status=ComponentState.OK, required=False, detail="Ollama 0.33")

    async def _ok_ingestion(**_kwargs: object) -> ComponentReport:
        return ComponentReport(
            status=ComponentState.OK,
            required=False,
            detail="no credential configured",
            ingestion={"credential": "absent", "bot_identity": "not_attempted"},
        )

    async def _ok_scheduler(redis_client: object, **_kwargs: object) -> ComponentReport:
        return ComponentReport(
            status=ComponentState.OK,
            required=True,
            detail="holder 3f2a9c0d alive, 0 jobs",
            scheduler={"heartbeat_age_s": 3, "holder": "3f2a9c0d", "jobs": {}},
        )

    async def _ok_queues(redis_client: object, **_kwargs: object) -> ComponentReport:
        return ComponentReport(status=ComponentState.OK, required=False, queues={})

    async def _ok_gateway_state(
        redis_client: object, engine: object, **_kwargs: object
    ) -> ComponentReport:
        return ComponentReport(
            status=ComponentState.OK,
            required=False,
            gateway_state={"open_breakers": [], "lanes": {}},
        )

    monkeypatch.setattr(database_probe, "check", _ok_db)
    monkeypatch.setattr(scheduler_probe, "check", _ok_scheduler)
    monkeypatch.setattr(queues_probe, "check", _ok_queues)
    monkeypatch.setattr(gateway_state_probe, "check", _ok_gateway_state)
    monkeypatch.setattr(broker_probe, "check", _ok_broker)
    monkeypatch.setattr(worker_probe, "check", _ok_worker)
    monkeypatch.setattr(model_runtime_probe, "check", _ok_model_runtime)
    monkeypatch.setattr(ingestion_probe, "check", _ok_ingestion)

    from app.main import create_app

    app = create_app()
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.asyncio
async def test_liveness_always_returns_200(app_env: None, monkeypatch: pytest.MonkeyPatch) -> None:
    client = await _client(monkeypatch)
    async with client:
        response = await client.get("/health/live")

    assert response.status_code == 200
    assert response.json()["status"] == "alive"


@pytest.mark.asyncio
async def test_health_reports_all_components_when_everything_is_ok(
    app_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _client(monkeypatch)
    async with client:
        response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert set(body["components"]) == _ALL_COMPONENTS


@pytest.mark.asyncio
async def test_a_failing_required_probe_yields_503_naming_that_component(
    app_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _client(monkeypatch)

    async def _down_db(engine: object) -> ComponentReport:
        return _down("connection refused at postgres:5432")

    monkeypatch.setattr(database_probe, "check", _down_db)

    async with client:
        response = await client.get("/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "down"
    assert body["components"]["database"]["status"] == "down"
    assert "connection refused" in body["components"]["database"]["detail"]
    assert set(body["components"]) == _ALL_COMPONENTS


@pytest.mark.asyncio
async def test_a_failing_model_runtime_probe_still_yields_200(
    app_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _client(monkeypatch)

    async def _down_model_runtime(
        base_url: str, engine: object, capture_payloads: bool
    ) -> ComponentReport:
        return ComponentReport(status=ComponentState.DOWN, required=False, detail="unreachable")

    monkeypatch.setattr(model_runtime_probe, "check", _down_model_runtime)

    async with client:
        response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["components"]["model_runtime"]["status"] == "down"


# --- Added by PF-M1a (FR-611, FR-612, FR-614, FR-615, D-PF-09) ---


@pytest.mark.asyncio
async def test_a_down_scheduler_yields_503_and_overall_down(
    app_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _client(monkeypatch)

    async def _down_scheduler(redis_client: object, **_kwargs: object) -> ComponentReport:
        return ComponentReport(status=ComponentState.DOWN, required=True, detail="no heartbeat")

    monkeypatch.setattr(scheduler_probe, "check", _down_scheduler)

    async with client:
        response = await client.get("/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "down"
    assert body["components"]["scheduler"]["status"] == "down"
    assert body["components"]["scheduler"]["required"] is True


@pytest.mark.asyncio
async def test_a_late_job_yields_503_and_overall_degraded(
    app_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _client(monkeypatch)

    async def _late_scheduler(redis_client: object, **_kwargs: object) -> ComponentReport:
        return ComponentReport(
            status=ComponentState.DEGRADED,
            required=True,
            detail="late: retention_purge",
            scheduler={
                "heartbeat_age_s": 2,
                "holder": "3f2a9c0d",
                "jobs": {"retention_purge": {"interval_s": 86400, "last_dispatch_age_s": 90000}},
            },
        )

    monkeypatch.setattr(scheduler_probe, "check", _late_scheduler)

    async with client:
        response = await client.get("/health")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert body["components"]["scheduler"]["status"] == "degraded"
    assert "retention_purge" in body["components"]["scheduler"]["detail"]
    assert body["components"]["scheduler"]["scheduler"]["jobs"]["retention_purge"] == {
        "interval_s": 86400,
        "last_dispatch_age_s": 90000,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("component", ["queues", "gateway_state"])
async def test_a_degraded_optional_component_still_yields_200(
    app_env: None, monkeypatch: pytest.MonkeyPatch, component: str
) -> None:
    client = await _client(monkeypatch)

    async def _degraded(*_args: object, **_kwargs: object) -> ComponentReport:
        return ComponentReport(
            status=ComponentState.DEGRADED,
            required=False,
            detail="dead letters in default",
            **{component: {"example": 1}},
        )

    probe = queues_probe if component == "queues" else gateway_state_probe
    monkeypatch.setattr(probe, "check", _degraded)

    async with client:
        response = await client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["components"][component]["status"] == "degraded"
    assert body["components"][component]["required"] is False
    assert body["components"][component][component] == {"example": 1}


async def _raises(*_args: object, **_kwargs: object) -> ComponentReport:
    raise ConnectionError("redis unreachable")


async def _overruns(*_args: object, **_kwargs: object) -> ComponentReport:
    await asyncio.sleep(5)  # cancelled by the 1 s cap long before this returns
    raise AssertionError("unreachable")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("component", "failure", "expected_status", "reason"),
    [
        ("scheduler", _raises, 503, "redis unreachable"),
        ("scheduler", _overruns, 503, "timed out"),
        ("queues", _raises, 200, "redis unreachable"),
        ("queues", _overruns, 200, "timed out"),
        ("gateway_state", _raises, 200, "redis unreachable"),
    ],
)
async def test_a_new_probe_that_fails_reports_its_component_down_and_the_endpoint_answers(
    app_env: None,
    monkeypatch: pytest.MonkeyPatch,
    component: str,
    failure: object,
    expected_status: int,
    reason: str,
) -> None:
    """G1 (FR-615, US2 scenario 5): the 1 s cap and the exception guard cover the new probes."""
    client = await _client(monkeypatch)
    probe = {
        "scheduler": scheduler_probe,
        "queues": queues_probe,
        "gateway_state": gateway_state_probe,
    }[component]
    monkeypatch.setattr(probe, "check", failure)

    async with client:
        response = await client.get("/health")

    assert response.status_code == expected_status
    body = response.json()
    assert body["components"][component]["status"] == "down"
    assert reason in body["components"][component]["detail"]
    assert set(body["components"]) == _ALL_COMPONENTS


# --- Added by PF-M3.2 (2026-12-24; FR-1019, SC-1008): the probe list moved to `health_probes`, and
# the answer keeps the keys it had before (specs/018 research §4.1), in their order. The tests above
# are unchanged.


async def test_the_answer_keeps_its_keys_and_their_order(
    app_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = await _client(monkeypatch)
    async with client:
        body = (await client.get("/health")).json()

    assert list(body) == ["status", "checked_at", "duration_ms", "components"]
    assert list(body["components"]) == [
        "database",
        "broker",
        "worker",
        "scheduler",
        "model_runtime",
        "queues",
        "gateway_state",
        "ingress",
        "telegram_ingestion",
        "messaging",
        "files",
    ]
    for name, component in body["components"].items():
        assert list(component) == [
            "status",
            "required",
            "latency_ms",
            "detail",
            "gateway",
            "ingestion",
            "scheduler",
            "queues",
            "gateway_state",
            "ingress",
            "messaging",
            "files",
        ], name
