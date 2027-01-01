"""The health recorder on `injaz_ai_test`, as the runtime login `ai_app` (PF-M3.2 FR-1014, FR-1018,
FR-1019, SC-1010; contracts/system-health.md R1-R7, N1).

Every probe is stubbed, so no test here reads a development stack's Redis, model or bot.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Iterator
from dataclasses import asdict
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest
import pytest_asyncio
from app.application import health_recorder
from app.application.communication.health import FileCounts, MessagingCounts
from app.application.health_parts import PARTS, QUEUES, Verdict
from app.application.health_recorder import HealthRecorder, recording
from app.application.health_service import ComponentReport, ComponentState
from app.application.probes import broker as broker_probe
from app.application.probes import database as database_probe
from app.application.probes import gateway_state as gateway_state_probe
from app.application.probes import ingress as ingress_probe
from app.application.probes import model_runtime as model_runtime_probe
from app.application.probes import queues as queues_probe
from app.application.probes import scheduler as scheduler_probe
from app.application.probes import worker as worker_probe
from sqlalchemy import Engine, Row, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from tests.health.conftest import _ensure_schema_at_head
from tests.support.redis_db import REDIS_URL

OK, DEGRADED, DOWN = ComponentState.OK, ComponentState.DEGRADED, ComponentState.DOWN
INTERVAL_S = 30
IDLE = {"waiting": 0, "delayed": 0, "oldest_waiting_age_s": None, "dead_letters": 0}
BOT = {
    "credential": "configured",
    "bot_identity": "resolved",
    "seconds_since_last_poll": 5,
    "pending_updates": 0,
    "oldest_pending_update_age_s": None,
    "stood_down": False,
    "bot_not_admin_in": [],
}


@pytest.fixture
def table() -> Iterator[Engine]:
    """The migrator's view of `system_health`, empty before and after: `ai_app` may not delete."""
    url = os.environ["TEST_DATABASE_URL"]
    _ensure_schema_at_head(url)
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE system_health"))
        yield engine
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE system_health"))
    finally:
        engine.dispose()


@pytest_asyncio.fixture
async def app_engine(table: Engine) -> AsyncIterator[AsyncEngine]:
    password = os.getenv("AI_APP_PASSWORD")
    if not password:
        pytest.skip("AI_APP_PASSWORD is not set — cannot connect as ai_app")
    url = make_url(os.environ["TEST_DATABASE_URL"]).set(username="ai_app", password=password)
    engine = create_async_engine(url)
    try:
        yield engine
    finally:
        await engine.dispose()


class Stubs:
    """What each probe answers. An exception is raised, and a number is slept for."""

    def __init__(self) -> None:
        self.answers: dict[str, Any] = {
            "database": ComponentReport(status=OK, required=True),
            "broker": ComponentReport(status=OK, required=True),
            "worker": ComponentReport(status=OK, required=True),
            "scheduler": ComponentReport(
                status=OK,
                required=True,
                scheduler={"jobs": {"retention_daily": {"last_dispatch_age_s": 60}}},
            ),
            "model_runtime": ComponentReport(status=OK, required=False),
            "queues": ComponentReport(
                status=OK, required=False, queues={name: IDLE for name in QUEUES}
            ),
            "gateway_state": ComponentReport(
                status=OK, required=False, gateway_state={"open_breakers": [], "lanes": {}}
            ),
            "telegram_ingestion": ComponentReport(status=OK, required=False, ingestion=BOT),
            "ingress": ComponentReport(
                status=OK,
                required=False,
                ingress={
                    "answers": True, "can_store": True, "channels_open": 0,
                    "signatures_refused_1h": 0, "unreadable_1h": 0, "last_delivery_age_s": None,
                },
            ),  # fmt: skip
            "messaging": ComponentReport(
                status=OK, required=False, messaging=asdict(MessagingCounts())
            ),
            "files": ComponentReport(status=OK, required=False, files=asdict(FileCounts())),
            "heartbeats": {name: frozenset({"one"}) for name in QUEUES},
        }

    def check(self, name: str) -> Any:
        async def answer(*_args: object, **_kwargs: object) -> Any:
            value = self.answers[name]
            if isinstance(value, Exception):
                raise value
            if isinstance(value, float):
                await asyncio.sleep(value)
            return value

        return answer


@pytest.fixture
def stubs(monkeypatch: pytest.MonkeyPatch) -> Stubs:
    stubs = Stubs()
    for module, name in (
        (database_probe, "database"),
        (broker_probe, "broker"),
        (worker_probe, "worker"),
        (scheduler_probe, "scheduler"),
        (model_runtime_probe, "model_runtime"),
        (queues_probe, "queues"),
        (gateway_state_probe, "gateway_state"),
        (ingress_probe, "ingress"),
    ):
        monkeypatch.setattr(module, "check", stubs.check(name))
    monkeypatch.setattr(health_recorder, "processes_by_queue", stubs.check("heartbeats"))
    return stubs


def _state(engine: Any, stubs: Stubs) -> SimpleNamespace:
    return SimpleNamespace(
        settings=SimpleNamespace(
            ollama_base_url="http://unused",
            gateway_capture_payloads=False,
            worker_heartbeat_ttl_s=15,
            health_queue_oldest_degraded_s=900,
            gateway_call_timeout_s=120,
        ),
        engine=engine,
        redis=None,
        ingestion_probe=stubs.check("telegram_ingestion"),
        messaging_probe=stubs.check("messaging"),
        files_probe=stubs.check("files"),
    )


@pytest.fixture
def recorder(app_engine: AsyncEngine, stubs: Stubs) -> HealthRecorder:
    return HealthRecorder(_state(app_engine, stubs), INTERVAL_S)


def _rows(table: Engine) -> dict[str, Row[Any]]:
    with table.connect() as conn:
        rows = conn.execute(text("SELECT * FROM system_health")).all()
    return {row.part: row for row in rows}


# --- One round (R2, R3, R6) ---


async def test_a_round_writes_every_part_at_one_moment(
    recorder: HealthRecorder, table: Engine
) -> None:
    await recorder.record_once()

    rows = _rows(table)
    assert set(rows) == set(PARTS)
    assert {row.state for row in rows.values()} == {"working"}
    [checked_at] = {row.checked_at for row in rows.values()}
    for row in rows.values():
        assert row.since == checked_at
        assert row.fresh_until - checked_at == timedelta(seconds=3 * INTERVAL_S)
    assert rows["worker"].notes == [{"code": "processes", "count": 1}]
    assert rows["telegram"].notes == [{"code": "last_poll", "age_s": 5}]


async def test_since_stays_with_the_word_and_moves_when_it_changes(
    recorder: HealthRecorder, stubs: Stubs, table: Engine
) -> None:
    await recorder.record_once()
    first = _rows(table)["telegram"]

    stubs.answers["telegram_ingestion"] = ComponentReport(
        status=OK, required=False, ingestion={**BOT, "seconds_since_last_poll": 9}
    )
    await recorder.record_once()
    second = _rows(table)["telegram"]
    assert (second.state, second.since) == ("working", first.since)
    assert second.checked_at > first.checked_at
    assert second.notes == [{"code": "last_poll", "age_s": 9}], "the numbers are always the newest"

    # Worse once is held, with its earlier numbers. The second time it is shown, and `since` moves.
    stubs.answers["telegram_ingestion"] = ComponentReport(
        status=OK, required=False, ingestion={**BOT, "stood_down": True}
    )
    await recorder.record_once()
    held = _rows(table)["telegram"]
    assert (held.state, held.since, held.notes) == ("working", first.since, second.notes)
    await recorder.record_once()
    stopped = _rows(table)["telegram"]
    assert (stopped.state, stopped.since) == ("stopped", stopped.checked_at)
    assert _rows(table)["database"].since == first.since


async def test_after_a_restart_the_first_round_is_shown_and_since_is_kept(
    recorder: HealthRecorder, app_engine: AsyncEngine, stubs: Stubs, table: Engine
) -> None:
    await recorder.record_once()
    before = _rows(table)
    stubs.answers["broker"] = ComponentReport(status=DOWN, required=True)

    await HealthRecorder(_state(app_engine, stubs), INTERVAL_S).record_once()

    after = _rows(table)
    assert after["redis"].state == "stopped"
    assert after["classifier"].state == "unknown"
    assert after["model"].since == before["model"].since


async def test_a_probe_that_raises_or_hangs_costs_its_part_and_not_the_round(
    recorder: HealthRecorder, stubs: Stubs, table: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health_recorder, "PROBE_TIMEOUT_S", 0.1)
    stubs.answers["queues"] = RuntimeError("broken")
    stubs.answers["scheduler"] = 30.0
    stubs.answers["heartbeats"] = 30.0

    started = time.monotonic()
    await recorder.record_once()

    assert time.monotonic() - started < 5
    rows = _rows(table)
    for part in ("queues", "scheduler", "worker", "classifier"):
        assert (rows[part].state, rows[part].notes) == ("unknown", [{"code": "check_failed"}]), part
    assert rows["database"].state == rows["telegram"].state == "working"


async def test_the_model_probe_gets_the_recorders_own_limit(
    recorder: HealthRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2, F48: 5 s here, while `/health` leaves the probe at its own 1 s."""
    given: list[dict[str, object]] = []

    async def check(*_args: object, **kwargs: object) -> ComponentReport:
        given.append(kwargs)
        return ComponentReport(status=OK, required=False)

    monkeypatch.setattr(model_runtime_probe, "check", check)
    await recorder.record_once()
    assert given == [{"timeout_s": 5.0}]


async def test_a_refused_round_changes_nothing_and_is_not_remembered(
    recorder: HealthRecorder, stubs: Stubs, table: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    await recorder.record_once()
    before = _rows(table)
    with monkeypatch.context() as patch:
        patch.setattr(health_recorder, "settle", lambda *_args: Verdict("made_up"))
        with pytest.raises(Exception, match="system_health_state_check"):
            await recorder.record_once()
    assert _rows(table) == before

    await recorder.record_once()
    assert {row.state for row in _rows(table).values()} == {"working"}


# --- The loop (R1, R4, R5) ---


async def test_every_failure_ends_the_round_and_never_the_loop(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(health_recorder, "ROUND_TIMEOUT_S", 0.05)
    recorder = HealthRecorder(SimpleNamespace(), 0)
    outcomes = iter(["refused", "hang", "fine", "fine"])
    done: list[str] = []
    enough = asyncio.Event()

    async def record_once() -> None:
        outcome = next(outcomes, "stop")
        done.append(outcome)
        if outcome == "refused":
            raise PermissionError("someone@example.test may not write to Leak Group One")
        if outcome == "hang":
            await asyncio.sleep(30)
        if outcome == "stop":
            enough.set()

    monkeypatch.setattr(recorder, "record_once", record_once)
    with caplog.at_level(logging.DEBUG):
        task = asyncio.create_task(recorder.run())
        await asyncio.wait_for(enough.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert done[:5] == ["refused", "hang", "fine", "fine", "stop"]
    lines = [record.getMessage() for record in caplog.records if record.name.endswith("recorder")]
    assert lines == ["health round failed: PermissionError", "health round failed: TimeoutError"]
    assert "example.test" not in caplog.text
    assert "Leak Group" not in caplog.text


async def test_the_first_round_waits_one_interval() -> None:
    recorder = HealthRecorder(SimpleNamespace(), 300)
    task = asyncio.create_task(recorder.run())
    await asyncio.sleep(0.05)
    assert not task.done()
    assert recorder._shown == {}
    task.cancel()


def _recorder_tasks() -> list[asyncio.Task[Any]]:
    return [task for task in asyncio.all_tasks() if task.get_name() == "health-recorder"]


async def test_stopping_ends_the_loop_at_once_even_in_the_middle_of_a_round(
    app_engine: AsyncEngine, stubs: Stubs, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = asyncio.Event()

    async def endless(_self: HealthRecorder) -> None:
        started.set()
        await asyncio.sleep(30)

    monkeypatch.setattr(HealthRecorder, "record_once", endless)
    monkeypatch.setattr(health_recorder.HealthRecorder, "__init__", _with_no_wait)
    begun = time.monotonic()
    async with recording(_state(app_engine, stubs), 30):
        assert len(_recorder_tasks()) == 1
        await asyncio.wait_for(started.wait(), 5)
    assert _recorder_tasks() == []
    assert time.monotonic() - begun < 5


def _with_no_wait(self: HealthRecorder, state: Any, interval_s: int, also: Any = None) -> None:
    self._state, self._interval_s, self._shown, self._previous = state, 0, {}, {}
    self._also = also


@pytest.mark.parametrize(("value", "running"), [(None, 1), ("0", 0)])
async def test_the_app_runs_one_recorder_from_start_to_stop_unless_it_is_off(
    monkeypatch: pytest.MonkeyPatch, value: str | None, running: int
) -> None:
    # The first round comes after 30 s, so this app reaches neither address.
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://ai_app:x@localhost:5432/injaz_ai")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)
    monkeypatch.delenv("HEALTH_RECORD_INTERVAL_S", raising=False)
    if value is not None:
        monkeypatch.setenv("HEALTH_RECORD_INTERVAL_S", value)
    from app.main import create_app

    app = create_app()
    assert _recorder_tasks() == []
    async with app.router.lifespan_context(app):
        assert len(_recorder_tasks()) == running
    assert _recorder_tasks() == []


# --- N1: nothing personal and nothing secret (FR-1018, SC-1010) ---

_TOKEN = "123456789:" + "A" * 35  # built here, so that no token shape is committed
PLANTED = ("Leak Group One", "someone@example.test", _TOKEN, "/srv/secret/path", "حلقة التسريب")


async def test_planted_data_reaches_no_row_and_no_log_line(
    recorder: HealthRecorder,
    stubs: Stubs,
    table: Engine,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    planted = " ".join(PLANTED)
    gateway = {"open_breakers": [planted], "lanes": {planted: {"held": True, "age_s": 3}}}
    jobs = {"holder": planted, "jobs": {planted: {"last_dispatch_age_s": 1}}}
    bot = {**BOT, "bot_not_admin_in": list(PLANTED), "last_error": planted, "username": planted}
    stubs.answers |= {
        "database": ComponentReport(status=DOWN, required=True, detail=planted),
        "broker": ComponentReport(status=OK, required=True, detail=planted),
        "worker": RuntimeError(planted),
        "scheduler": ComponentReport(
            status=DEGRADED, required=True, detail=planted, scheduler=jobs
        ),
        "model_runtime": ComponentReport(
            status=OK, required=False, detail=planted, gateway={"llm_profile": planted}
        ),
        "queues": ComponentReport(
            status=DEGRADED, required=False, queues={planted: {**IDLE, "dead_letters": 2}}
        ),
        "gateway_state": ComponentReport(
            status=DEGRADED, required=False, detail=planted, gateway_state=gateway
        ),
        "telegram_ingestion": ComponentReport(
            status=DEGRADED, required=False, detail=planted, ingestion=bot
        ),
        "heartbeats": ValueError(planted),
    }

    with caplog.at_level(logging.DEBUG):
        await recorder.record_once()
        await recorder.record_once()
        # And a round that fails with the planted text in its error.
        monkeypatch.setattr(health_recorder, "settle", lambda *_args: _refused(planted))
        task = asyncio.create_task(recorder.run())
        monkeypatch.setattr(recorder, "_interval_s", 0)
        await asyncio.sleep(0.2)
        task.cancel()

    assert "health round failed: ValueError" in caplog.text
    rows = _rows(table)
    assert rows["telegram"].notes[0] == {"code": "not_admin", "count": len(PLANTED)}
    assert rows["model"].notes == [{"code": "calls_paused", "count": 1}]
    stored = json.dumps(
        [[row.part, row.state, row.notes] for row in rows.values()], ensure_ascii=False
    )
    for value in PLANTED:
        assert value not in stored, value
        assert value not in caplog.text, value


def _refused(planted: str) -> Verdict:
    raise ValueError(planted)
