"""Daily retention as ai_app, with real transactions across runs and worker threads (J2–J7)."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest
from app.application.retention.run import run_retention_once
from app.infrastructure.config import Settings
from app.infrastructure.db import run_with_worker_session, worker_session_factory
from app.infrastructure.logging import JsonFormatter
from sqlalchemy import Engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.retention.conftest import SeedUpdate, content_checksums, dry_counts
from tests.retention.test_migration_0014 import CLASSES
from tests.support.redis_db import REDIS_URL

Capture = Callable[[], list[dict[str, Any]]]
Events = Callable[[], list[tuple[str, int]]]
PAYLOADS = "telegram_update_payloads"


@pytest.fixture
def settings(role_engine: Callable[[str], Engine]) -> Settings:
    return Settings(
        DATABASE_URL=role_engine("ai_app").url.render_as_string(hide_password=False),
        REDIS_URL=REDIS_URL,
        RETENTION_BATCH_SIZE=2,
        RETENTION_MAX_BATCHES_PER_RUN=10,
    )


@pytest.fixture
def capture(
    settings: Settings, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> Capture:
    # Alembic's fileConfig can disable existing loggers and replace pytest's root handler.
    log = logging.getLogger(run_retention_once.__module__)
    monkeypatch.setattr(log, "disabled", False)
    monkeypatch.setattr(log, "propagate", False)
    monkeypatch.setattr(log, "handlers", [caplog.handler])
    caplog.set_level(logging.INFO, logger=log.name)
    formatter = JsonFormatter()

    def read() -> list[dict[str, Any]]:
        return [json.loads(formatter.format(r)) for r in caplog.records if r.name == log.name]

    return read


@pytest.fixture
def events(migrator_engine: Engine) -> Iterator[Events]:
    with migrator_engine.connect() as conn:
        start = conn.scalar(text("SELECT coalesce(max(id), 0) FROM purge_events"))

    def read() -> list[tuple[str, int]]:
        with migrator_engine.connect() as conn:
            return [
                (row.outcome, row.row_count)
                for row in conn.execute(
                    text(
                        "SELECT outcome, row_count FROM purge_events WHERE id > :start ORDER BY id"
                    ),
                    {"start": start},
                )
            ]

    yield read
    with migrator_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM purge_events WHERE id > :start AND class_key = :key"),
            {"start": start, "key": PAYLOADS},
        )


@pytest.fixture
async def backlog(
    migrator_engine: Engine, seed_update: SeedUpdate, make_runnable: Callable[[str], None]
) -> list[int]:
    # Never approve a run over another test's due rows.
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 0
    ids = [await seed_update("message_reaction", cited_by="moderation_actions") for _ in range(5)]
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == len(ids)
    make_runnable(PAYLOADS)
    return ids


def _purged(engine: Engine, ids: list[int]) -> list[int]:
    with engine.connect() as conn:
        return list(
            conn.scalars(
                text("""
            SELECT id FROM telegram_updates WHERE id = ANY(:ids)
              AND payload IS NULL AND payload_purged_at IS NOT NULL ORDER BY id
        """),
                {"ids": ids},
            )
        )


def _run(settings: Settings) -> None:
    run_with_worker_session(lambda factory: run_retention_once(factory, settings), settings)


def test_default_run_only_reports_counts(
    migrator_engine: Engine,
    settings: Settings,
    archive_samples: dict[str, dict[str, int]],
    events: Events,
    capture: Capture,
) -> None:
    before = content_checksums(migrator_engine)
    expected = {key: dry_counts(migrator_engine, key) for key in CLASSES}
    assert expected[PAYLOADS]["due"] >= 1
    _run(settings)

    assert content_checksums(migrator_engine) == before
    assert events() == []
    lines = capture()
    keys = [r["retention_class"] for r in lines]
    assert keys == sorted(keys)
    # Amended by CM-M1 (2026-12-26), 020 FR-1233: a second purge class, and it is off too.
    assert len(lines) == sum(map(len, expected.values())) + 2
    for key, counts in expected.items():
        assert {
            r["verdict"]: r["row_count"]
            for r in lines
            if r["retention_class"] == key and r["verdict"] != "not_runnable"
        } == counts
    skipped = [r for r in lines if r["verdict"] == "not_runnable"]
    assert [r["retention_class"] for r in skipped] == ["inbound_event_bodies", PAYLOADS]
    assert all("not_enabled" in r["message"] for r in skipped)
    assert "fixture" not in json.dumps(lines).lower()


def test_batch_cap_leaves_work_for_the_next_run(
    migrator_engine: Engine,
    settings: Settings,
    backlog: list[int],
    events: Events,
    capture: Capture,
) -> None:
    settings.retention_max_batches_per_run = 1
    for run, remaining in enumerate((3, 1, 0), start=1):
        _run(settings)
        assert dry_counts(migrator_engine, PAYLOADS)["due"] == remaining
        assert _purged(migrator_engine, backlog) == backlog[: run * 2]
    assert events() == [("purged", 2), ("purged", 2), ("purged", 1)]
    assert [r["row_count"] for r in capture() if r["verdict"] == "purged_now"] == [2, 2, 1]


def test_failed_class_does_not_stop_later_classes(
    migrator_engine: Engine, settings: Settings, capture: Capture
) -> None:
    with migrator_engine.begin() as conn:
        conn.execute(
            text("""
            INSERT INTO retention_classes
                (key, plan_row, category, action, table_name, columns, clock_column, period_days)
            VALUES ('a_broken', '4', 'conversation_history', 'archive', 'missing_table',
                    ARRAY['missing_column'], 'created_at', 90)
        """)
        )
    try:
        _run(settings)
        error, *later = capture()
        assert error["level"] == "ERROR"
        assert error["retention_class"] == "a_broken"
        assert "exc_info" not in error and "missing_table" not in error["message"]
        assert {r["retention_class"] for r in later if r["level"] == "INFO"} == set(CLASSES)
    finally:
        with migrator_engine.begin() as conn:
            conn.execute(text("DELETE FROM retention_classes WHERE key = 'a_broken'"))


@pytest.mark.parametrize("concurrent", [False, True])
def test_duplicate_runs_count_each_row_once(
    migrator_engine: Engine,
    settings: Settings,
    backlog: list[int],
    events: Events,
    concurrent: bool,
) -> None:
    if concurrent:
        start = Barrier(2, timeout=10)

        def worker() -> None:
            start.wait()
            _run(settings)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            for future in futures:
                future.result(timeout=30)
    else:
        _run(settings)
        assert _purged(migrator_engine, backlog) == backlog
        after_one = content_checksums(migrator_engine)
        _run(settings)
        assert content_checksums(migrator_engine) == after_one

    assert _purged(migrator_engine, backlog) == backlog
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 0
    assert sum(n for outcome, n in events() if outcome == "purged") == len(backlog)


async def test_interrupted_batch_rolls_back_its_rows_and_event(
    migrator_engine: Engine,
    settings: Settings,
    backlog: list[int],
    events: Events,
    capture: Capture,
) -> None:
    calls = 0

    class InterruptSecondBatch(AsyncSession):
        async def execute(self, statement: Any, *args: Any, **kwargs: Any) -> Any:
            nonlocal calls
            result = await super().execute(statement, *args, **kwargs)
            if "purge_content" in str(statement):
                calls += 1
                if calls == 2:
                    # The UPDATE and audit INSERT have executed, but neither has committed.
                    raise RuntimeError("sensitive failure detail")
            return result

    async with worker_session_factory(settings) as factory:
        failing = async_sessionmaker(class_=InterruptSecondBatch, **factory.kw)
        await run_retention_once(failing, settings)
        assert calls == 2
        assert _purged(migrator_engine, backlog) == backlog[:2]
        assert events() == [("purged", 2)]
        (error,) = [r for r in capture() if r["level"] == "ERROR"]
        assert error["retention_class"] == PAYLOADS
        assert "exc_info" not in error and "sensitive" not in error["message"]

        await run_retention_once(factory, settings)
    assert _purged(migrator_engine, backlog) == backlog
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 0
    assert events() == [("purged", 2), ("purged", 2), ("purged", 1)]
