"""Migration lifecycle against `injaz_ai_test` only (Principle II, FR-011, FR-012, SC-006).

TEST_DATABASE_URL already carries the ai_migrator identity (environment.md), so it can drive
Alembic directly — no separate migrator connection is needed for this test.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from tests.support.schema import drop_retention_objects, drop_tenancy_objects

APP_DIR = Path(__file__).resolve().parents[2]


def _alembic_config(sqlalchemy_url: str) -> Config:
    cfg = Config(str(APP_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(APP_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", sqlalchemy_url)
    return cfg


def _head_revision(cfg: Config) -> str:
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None
    return head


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
                # TG-M3's attention_items FKs into telegram_chats/telegram_messages/moderators
                # (revision 0005), and telegram_messages FKs back into it (attention_item_id) —
                # a genuine cycle, so this one drop alone needs CASCADE (it only detaches that
                # one reverse constraint, leaving telegram_messages itself intact). TG-M4's
                # moderation_incidents/moderation_actions (revision 0006) and the two views built
                # on them are later still and must drop before the tables they reference; every
                # other drop below stays plain. TG-M5's message_classifications/_attempts
                # (revision 0007) are referenced *by* moderation_incidents/attention_items, never
                # the other way — a CASCADE from a table they reference only detaches the FK
                # constraint, not the table, so they must be named here too.
                # TG-M2.1's three views (revision 0011) read moderator_group_assignments,
                # which drops plain below, so they go first.
                # TG-M6's alerts/alert_rules (revision 0013) hold FKs into telegram_chats, never
                # the other way, so a CASCADE from telegram_chats would leave them behind.
                conn.execute(text("DROP TABLE IF EXISTS alerts CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS alert_rules CASCADE"))
                conn.execute(text("DROP VIEW IF EXISTS moderation_incident_assignee CASCADE"))
                conn.execute(text("DROP VIEW IF EXISTS attention_item_assignee CASCADE"))
                conn.execute(text("DROP VIEW IF EXISTS moderation_team_intervals CASCADE"))
                conn.execute(text("DROP VIEW IF EXISTS moderation_incident_state CASCADE"))
                conn.execute(text("DROP VIEW IF EXISTS moderation_incident_evidence CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS moderation_actions CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS moderation_incidents CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS attention_items CASCADE"))
                # TG-M5.3's message_attention_judgements/_attempts (revision 0008), like 0007's
                # tables, are referenced *by* attention_items and must be named too.
                conn.execute(text("DROP TABLE IF EXISTS message_attention_attempts CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS message_attention_judgements CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS message_classification_attempts CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS message_classifications CASCADE"))
                conn.execute(text("DROP TABLE IF EXISTS moderator_group_assignments"))
                conn.execute(text("DROP TABLE IF EXISTS telegram_messages"))
                conn.execute(text("DROP TABLE IF EXISTS moderators"))
                conn.execute(text("DROP TABLE IF EXISTS telegram_users"))
                conn.execute(text("DROP TABLE IF EXISTS telegram_chats"))
                conn.execute(text("DROP TABLE IF EXISTS ingestion_gaps"))
                conn.execute(text("DROP TABLE IF EXISTS ingestion_state"))
                conn.execute(text("DROP TABLE IF EXISTS telegram_updates"))
                conn.execute(text("DROP TABLE IF EXISTS model_runs"))
                conn.execute(text("DROP TABLE IF EXISTS model_profiles"))
                conn.execute(text("DROP TABLE IF EXISTS users"))
                conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
        finally:
            engine.dispose()

    _drop_all()
    yield
    _drop_all()


def test_empty_to_head(test_url: str) -> None:
    assert _current_revision(test_url) is None

    cfg = _alembic_config(test_url)
    command.upgrade(cfg, "head")

    assert _current_revision(test_url) == _head_revision(cfg)


def test_reapplying_head_is_a_no_op(test_url: str) -> None:
    cfg = _alembic_config(test_url)
    command.upgrade(cfg, "head")

    command.upgrade(cfg, "head")  # must not raise

    assert _current_revision(test_url) == _head_revision(cfg)


def test_head_down_to_empty_up_returns_to_the_identical_version_with_no_manual_repair(
    test_url: str,
) -> None:
    cfg = _alembic_config(test_url)
    command.upgrade(cfg, "head")
    head_revision = _current_revision(test_url)
    assert head_revision is not None

    command.downgrade(cfg, "base")
    assert _current_revision(test_url) is None

    command.upgrade(cfg, "head")
    assert _current_revision(test_url) == head_revision
