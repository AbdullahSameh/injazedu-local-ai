"""`app.scheduler_main`, the `ai-scheduler` composition root (contracts/scheduler.md L3, V, N4;
research D-PF-07; spec FR-608, FR-609).

The SIGTERM test runs the loop in a child process and sends it a real signal, as
`tests/moderation/ingest/test_sigterm_releases_lease.py` does for the poller: without the handler
the child dies with the lease still set, and this test fails rather than the test run.
"""

from __future__ import annotations

import ast
import asyncio
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import dramatiq
import pytest
from app import scheduler_main
from app.application.scheduling import JobSpec, validate_registry
from app.application.scheduling.lease import lease_key
from dramatiq.brokers.stub import StubBroker
from redis.asyncio import Redis

from tests.support.redis_db import REDIS_URL

_APP_DIR = Path(__file__).resolve().parents[2]

_CHILD = """
import asyncio, os
from redis.asyncio import Redis
from app.application.scheduling.cycle import run_forever
from app.scheduler_main import _stop_on_sigterm
from tests.support.redis_db import REDIS_URL

async def main():
    redis = Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    try:
        await _stop_on_sigterm(
            run_forever(
                redis,
                (),
                cycle_s=0.05,
                lease_ttl_ms=30_000,
                heartbeat_ttl_s=30,
                late_grace_s=600,
                prefix=os.environ["SCHED_PREFIX"],
            )
        )
    finally:
        await redis.aclose()

asyncio.run(main())
"""

_SCHEDULER_VARS = (
    "SCHEDULER_CYCLE_S",
    "SCHEDULER_LEASE_TTL_S",
    "SCHEDULER_HEARTBEAT_STALE_S",
    "SCHEDULER_LATE_GRACE_S",
)


async def test_sigterm_releases_the_lease_and_exits_zero(
    sched_redis: Redis, sched_prefix: str
) -> None:
    child = subprocess.Popen(
        [sys.executable, "-c", _CHILD],
        cwd=_APP_DIR,
        env={**os.environ, "REDIS_URL": REDIS_URL, "SCHED_PREFIX": sched_prefix},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert child.stderr is not None
    try:
        deadline = time.monotonic() + 30
        while await sched_redis.exists(lease_key(sched_prefix)) == 0:
            assert child.poll() is None, child.stderr.read().decode()
            assert time.monotonic() < deadline, "the child never took the lease"
            await asyncio.sleep(0.05)

        child.send_signal(signal.SIGTERM)
        returncode = await asyncio.to_thread(child.wait, 10)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()

    assert returncode == 0, child.stderr.read().decode()
    # The lease's TTL is 30 s, so only the release on the exit path can have removed it.
    assert await sched_redis.exists(lease_key(sched_prefix)) == 0


def _settings_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (*_SCHEDULER_VARS, "TELEGRAM_BOT_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://ai_app:x@localhost:5432/injaz_ai")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)


def _isolate_process_globals(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Keeps `main()` from replacing this test process's broker and logging handlers."""
    brokers: list[Any] = []
    monkeypatch.setattr(dramatiq, "set_broker", brokers.append)
    monkeypatch.setattr(scheduler_main, "configure_logging", lambda level: None)
    return brokers


def test_startup_needs_no_telegram_token_and_opens_no_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _settings_env(monkeypatch)
    brokers = _isolate_process_globals(monkeypatch)

    import app.infrastructure.db as db

    def _forbidden(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("the scheduler opened a database engine")

    monkeypatch.setattr(db, "make_engine", _forbidden)
    seen: dict[str, Any] = {}

    async def fake_run_forever(redis: Redis, jobs: tuple[JobSpec, ...], **kwargs: Any) -> None:
        seen.update(kwargs, jobs=jobs)

    monkeypatch.setattr(scheduler_main, "run_forever", fake_run_forever)

    scheduler_main.main()

    assert len(brokers) == 1
    assert seen == {
        # PF-M6b (2026-12-14, FR-705) registers the first daily job.
        "jobs": scheduler_main.build_registry(),
        "cycle_s": 5,
        "lease_ttl_ms": 20_000,
        "heartbeat_ttl_s": 30,
        "late_grace_s": 600,
    }


def test_the_module_never_imports_the_database_layer() -> None:
    tree = ast.parse(Path(scheduler_main.__file__).read_text())
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    } | {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }

    assert "app.infrastructure.db" not in imported
    assert not any("sqlalchemy" in name for name in imported)


def test_an_invalid_registry_exits_1_naming_the_job(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _settings_env(monkeypatch)
    _isolate_process_globals(monkeypatch)
    monkeypatch.setattr(
        scheduler_main, "build_registry", lambda: (JobSpec("Bad-Name", 60, lambda: None),)
    )

    async def _never(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("the loop started with an invalid registry")

    monkeypatch.setattr(scheduler_main, "run_forever", _never)

    with pytest.raises(SystemExit) as exc_info:
        scheduler_main.main()

    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert "Bad-Name" in err
    assert "Traceback" not in err


def test_registry_enqueues_its_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    # Amended by PF-M6b (2026-12-14, FR-705, J7). PF-M1a's registry was empty.
    # Amended by DE-M1a (2026-12-25, sampling J1): `label_rounds` is the second job.
    # Amended by CM-M1 (2026-12-26, 020 Core D1): `channel_dispatch` is the third. Its mark in Redis
    # is tested in tests/communication/test_dispatch_inbound.py.
    # Amended by PF-M4b (2026-12-28, 022 Vault C1): `vault_upkeep` is the fourth, with a mark of its
    # own, tested in tests/communication/test_vault_upkeep.py.
    # Amended by CM-M2 (2026-12-30, 023 Panel S2): `channel_upkeep`, with a mark too, and
    # `channel_tidy`, on the queue of the files.
    jobs = scheduler_main.build_registry()
    assert [(job.name, job.interval_s) for job in jobs] == [
        ("retention_daily", 86_400),
        ("label_rounds", 60),
        ("channel_dispatch", 5),
        ("vault_upkeep", 30),
        ("channel_upkeep", 30),
        ("channel_tidy", 86_400),
    ]
    validate_registry(jobs, 5)

    from app.workers.tasks import channels
    from app.workers.tasks.labelling import draw_label_rounds
    from app.workers.tasks.retention import run_retention

    assert [job.send for job in jobs[2:5]] == [
        channels.request_dispatch, channels.request_upkeep, channels.request_channel_upkeep,
    ]  # fmt: skip
    actors = (
        (run_retention, (), "default"),
        (draw_label_rounds, (1,), "default"),
        (channels.tidy_files, (), "channel_media"),
    )
    for job, (actor, args, queue) in zip((*jobs[:2], jobs[5]), actors, strict=True):
        broker = StubBroker()
        broker.declare_actor(actor)
        monkeypatch.setattr(actor, "broker", broker)
        job.send()
        message = dramatiq.Message.decode(broker.queues[queue].get_nowait())
        assert (message.actor_name, message.queue_name) == (actor.actor_name, queue)
        assert message.args == args and message.kwargs == {}
        assert broker.get_actor(message.actor_name).options["max_retries"] == 0
        assert broker.queues[queue].empty()
