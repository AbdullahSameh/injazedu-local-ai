"""SC-801 and C-2: the moderation figures read the same before and after `0015`.

The fixtures are written at `0014`, so `0015` runs over existing moderation rows. Both snapshots
go through the runtime login `ai_app`, which is the login `0015`'s REVOKEs could have affected.

Amended by PF-M3.1 (2026-12-20), FR-953: it steps to `0015` itself, not to head, so it still
compares exactly 0014 with 0015. `test_figure_snapshot_0016.py` does the same for 0016.
"""

import inspect
import os
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from app.application.moderation import metrics
from app.infrastructure.config import Settings
from app.infrastructure.db import worker_session_factory
from sqlalchemy import Engine, create_engine, text

# PF-M6b's C-2 fixture and its dependencies, reused unchanged (C-1). Overriding migrator_engine
# below puts every one of them at 0014, because they all depend on it.
from tests.retention.conftest import actors_session_factory as actors_session_factory
from tests.retention.conftest import actors_test_database_url as actors_test_database_url
from tests.retention.conftest import insert_captured_update as insert_captured_update
from tests.retention.conftest import role_engine as role_engine
from tests.retention.conftest import seed_update as seed_update
from tests.retention.test_figure_snapshot import figure_chat as figure_chat
from tests.support.figure_snapshot import snapshot
from tests.support.redis_db import REDIS_URL


@pytest.fixture
def migrator_engine(migration_config: Config, without_php_tenant: None) -> Iterator[Engine]:
    command.upgrade(migration_config, "head")
    command.downgrade(migration_config, "0014")
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    try:
        yield engine
    finally:
        engine.dispose()
        command.upgrade(migration_config, "head")


def _state(engine: Engine) -> tuple[str | None, bool]:
    with engine.connect() as conn:
        return (
            conn.scalar(text("SELECT version_num FROM alembic_version")),
            conn.scalar(text("SELECT to_regclass('public.tenants') IS NOT NULL")),
        )


async def test_the_figures_are_identical_across_0015(
    migrator_engine: Engine,
    migration_config: Config,
    role_engine: Any,
    figure_chat: tuple[dict[str, Any], list[int]],
) -> None:
    scope, _ = figure_chat
    assert _state(migrator_engine) == ("0014", False)
    settings = Settings(
        DATABASE_URL=role_engine("ai_app").url.render_as_string(hide_password=False),
        REDIS_URL=REDIS_URL,
    )
    async with worker_session_factory(settings) as factory:
        before = await snapshot(factory, **scope)

    # Every public figure is in the snapshot, and the fixtures make them non-trivial.
    assert set(before) == {
        name
        for name, fn in inspect.getmembers(metrics, inspect.iscoroutinefunction)
        if not name.startswith("_") and fn.__module__ == metrics.__name__
    }
    assert before["first_response_time_stats"]["answered"] == 1
    assert before["incident_outcome_stats"]["flagged"] == 1
    assert before["incident_timing_stats"]["acknowledgement"]["samples"] == 1
    assert before["classification_volume_stats"]["classified"] == 2
    assert set(before["classification_labels_for_items"]) == set(scope["item_ids"])

    command.upgrade(migration_config, "0015")
    assert _state(migrator_engine) == ("0015", True)

    async with worker_session_factory(settings) as factory:
        after = await snapshot(factory, **scope)
    assert after == before
