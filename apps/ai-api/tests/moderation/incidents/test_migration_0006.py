"""Migration lifecycle for revision 0006 — moderation_incidents, moderation_actions, and the two
derived-state views (Principle I: migrations that transform schema; data-model.md §1-§3).

Runs against `injaz_ai_test` only. TEST_DATABASE_URL already carries the ai_migrator identity.
Column types are not asserted here — exempt under `plan.md`'s Constitution Check.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from tests.support.schema import drop_retention_objects, drop_tenancy_objects

APP_DIR = Path(__file__).resolve().parents[3]
BASELINE_REVISION = "0005"
HEAD_REVISION = "0006"

_NEW_TABLES = ("moderation_incidents", "moderation_actions")
_NEW_VIEWS = ("moderation_incident_evidence", "moderation_incident_state")
_PRIOR_TABLES = (
    "telegram_updates",
    "ingestion_state",
    "ingestion_gaps",
    "telegram_chats",
    "telegram_users",
    "moderators",
    "telegram_messages",
    "moderator_group_assignments",
    "attention_items",
    "model_runs",
    "model_profiles",
    "users",
)
_NEW_INDEXES = (
    "ix_incidents_detected",
    "ix_incidents_chat",
    "ix_incidents_moderator",
    "ix_actions_reaction_target",
    "ix_actions_subject",
    "ix_actions_incident",
)
# TG-M5's `message_classifications`/`_attempts` (revision 0007) FK into telegram_chats/
# telegram_messages, and `moderation_incidents` itself gains a column and two FKs to
# `message_classifications` in that revision — this file's own tests never migrate past 0006,
# but a leftover row from whatever ran before this file must still be dropped, or the next lazy
# re-migration to "head" collides with a table `CASCADE`-detaching from, rather than dropping,
# its referenced tables (mirrors `tests/moderation/actors/test_migration_0004.py`'s
# `_LATER_TABLES`).
_LATER_TABLES = (
    # TG-M5.3's revision 0008, for the same reason.
    "message_attention_attempts",
    "message_attention_judgements",
    "message_classification_attempts",
    "message_classifications",
)


def _alembic_config(sqlalchemy_url: str) -> Config:
    cfg = Config(str(APP_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(APP_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", sqlalchemy_url)
    return cfg


def _current_revision(sqlalchemy_url: str) -> str | None:
    engine = create_engine(sqlalchemy_url)
    try:
        with engine.connect() as conn:
            table_exists = conn.execute(text("SELECT to_regclass('alembic_version')")).scalar_one()
            if table_exists is None:
                return None
            return conn.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    finally:
        engine.dispose()


@pytest.fixture
def test_url() -> str:
    return os.environ["TEST_DATABASE_URL"]


@pytest.fixture(autouse=True)
def _empty_schema(test_url: str) -> Iterator[None]:
    """Every test in this file starts from, and ends at, an empty schema."""

    def _drop_all() -> None:
        engine = create_engine(test_url)
        try:
            with engine.begin() as conn:
                drop_tenancy_objects(conn)  # PF-M3 (0015)
                drop_retention_objects(conn)  # PF-M6b (0014)
                # TG-M6's alerts/alert_rules (revision 0013) hold FKs into telegram_chats, never
                # the other way, so a CASCADE from telegram_chats would leave them behind.
                conn.execute(text("DROP TABLE IF EXISTS alerts CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS alert_rules CASCADE"))
                for view in _NEW_VIEWS:
                    conn.execute(text(f"DROP VIEW IF EXISTS {view} CASCADE"))
                for table in (*_LATER_TABLES, *_NEW_TABLES, *_PRIOR_TABLES):
                    conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        finally:
            engine.dispose()

    _drop_all()
    yield
    _drop_all()


def _relation_exists(test_url: str, name: str) -> bool:
    """`to_regclass` resolves both tables and views."""
    engine = create_engine(test_url)
    try:
        with engine.connect() as conn:
            return conn.execute(text(f"SELECT to_regclass('{name}')")).scalar_one() is not None
    finally:
        engine.dispose()


def _index_exists(test_url: str, name: str) -> bool:
    engine = create_engine(test_url)
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT 1 FROM pg_indexes WHERE indexname = :name"), {"name": name}
            ).first()
            return row is not None
    finally:
        engine.dispose()


def test_empty_to_0006(test_url: str) -> None:
    assert _current_revision(test_url) is None

    command.upgrade(_alembic_config(test_url), HEAD_REVISION)

    assert _current_revision(test_url) == HEAD_REVISION
    for table in _NEW_TABLES:
        assert _relation_exists(test_url, table), (
            f"{table} missing after upgrade to {HEAD_REVISION}"
        )
    for view in _NEW_VIEWS:
        assert _relation_exists(test_url, view), (
            f"{view} missing after upgrade to {HEAD_REVISION}"
        )


def test_new_indexes_exist(test_url: str) -> None:
    command.upgrade(_alembic_config(test_url), HEAD_REVISION)

    for index_name in _NEW_INDEXES:
        assert _index_exists(test_url, index_name), f"{index_name} missing after upgrade"


def test_head_down_to_0005_up_returns_to_the_identical_version_with_no_manual_repair(
    test_url: str,
) -> None:
    cfg = _alembic_config(test_url)
    command.upgrade(cfg, HEAD_REVISION)
    head_revision = _current_revision(test_url)
    assert head_revision == HEAD_REVISION

    command.downgrade(cfg, BASELINE_REVISION)
    assert _current_revision(test_url) == BASELINE_REVISION

    for view in _NEW_VIEWS:
        assert not _relation_exists(
            test_url, view
        ), f"{view} still present after downgrade to {BASELINE_REVISION}"
    for table in _NEW_TABLES:
        assert not _relation_exists(
            test_url, table
        ), f"{table} still present after downgrade to {BASELINE_REVISION}"

    command.upgrade(cfg, HEAD_REVISION)
    assert _current_revision(test_url) == head_revision
