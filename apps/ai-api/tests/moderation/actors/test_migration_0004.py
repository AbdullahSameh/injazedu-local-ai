"""Migration lifecycle for revision 0004 — telegram_users, moderators, telegram_messages,
moderator_group_assignments (Principle I: migrations that transform schema; FR-068, SC-030).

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
BASELINE_REVISION = "0003"
HEAD_REVISION = "0004"

_NEW_TABLES = (
    "telegram_users",
    "moderators",
    "telegram_messages",
    "moderator_group_assignments",
)
_PRIOR_TABLES = (
    "telegram_updates",
    "ingestion_state",
    "ingestion_gaps",
    "telegram_chats",
    "model_runs",
    "model_profiles",
    "users",
)
# TG-M3's `attention_items` FKs into telegram_chats/telegram_messages/moderators (revision
# 0005), TG-M4's `moderation_incidents`/`moderation_actions` (revision 0006) FK into all
# four of this file's own tables, and TG-M5's `message_classifications`/`_attempts` (revision
# 0007) FK into telegram_chats/telegram_messages too — this file's own tests never migrate past
# 0004, but a leftover row from whatever ran before this file must still be dropped, or the next
# lazy re-migration to "head" collides with a table `CASCADE`-detaching from, rather than
# dropping, its referenced tables.
_LATER_TABLES = (
    "attention_items",
    "moderation_actions",
    "moderation_incidents",
    # TG-M5.3's revision 0008, for the same reason.
    "message_attention_attempts",
    "message_attention_judgements",
    "message_classification_attempts",
    "message_classifications",
)
_LATER_VIEWS = ("moderation_incident_state", "moderation_incident_evidence")
_NEW_INDEXES = (
    "ix_messages_chat_sent",
    "ix_messages_chat_moderator_sent",
    "ix_messages_reply",
    "ix_assignment_chat_from",
    "ix_assignment_moderator",
    "uq_assignment_one_current_primary",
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
                for view in _LATER_VIEWS:
                    conn.execute(text(f"DROP VIEW IF EXISTS {view} CASCADE"))
                for table in (*_LATER_TABLES, *_NEW_TABLES, *_PRIOR_TABLES):
                    conn.execute(text(f"DROP TABLE IF EXISTS {table} CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        finally:
            engine.dispose()

    _drop_all()
    yield
    _drop_all()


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


def test_empty_to_0004(test_url: str) -> None:
    assert _current_revision(test_url) is None

    command.upgrade(_alembic_config(test_url), HEAD_REVISION)

    assert _current_revision(test_url) == HEAD_REVISION
    engine = create_engine(test_url)
    try:
        with engine.connect() as conn:
            for table in _NEW_TABLES:
                assert (
                    conn.execute(text(f"SELECT to_regclass('{table}')")).scalar_one() is not None
                ), f"{table} missing after upgrade to {HEAD_REVISION}"
    finally:
        engine.dispose()


def test_new_indexes_exist(test_url: str) -> None:
    command.upgrade(_alembic_config(test_url), HEAD_REVISION)

    for index_name in _NEW_INDEXES:
        assert _index_exists(test_url, index_name), f"{index_name} missing after upgrade"


def test_head_down_to_0003_up_returns_to_the_identical_version_with_no_manual_repair(
    test_url: str,
) -> None:
    cfg = _alembic_config(test_url)
    command.upgrade(cfg, HEAD_REVISION)
    head_revision = _current_revision(test_url)
    assert head_revision == HEAD_REVISION

    command.downgrade(cfg, BASELINE_REVISION)
    assert _current_revision(test_url) == BASELINE_REVISION

    engine = create_engine(test_url)
    try:
        with engine.connect() as conn:
            for table in _NEW_TABLES:
                assert (
                    conn.execute(text(f"SELECT to_regclass('{table}')")).scalar_one() is None
                ), f"{table} still present after downgrade to {BASELINE_REVISION}"
    finally:
        engine.dispose()

    command.upgrade(cfg, HEAD_REVISION)
    assert _current_revision(test_url) == head_revision
