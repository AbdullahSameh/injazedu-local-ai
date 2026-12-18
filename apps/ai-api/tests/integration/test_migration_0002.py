"""Migration lifecycle for revision 0002 — model_profiles, model_runs (Principle II, FR-009,
FR-011, FR-021, data-model.md §1).

Runs against `injaz_ai_test` only. TEST_DATABASE_URL already carries the ai_migrator identity
(environment.md), so it can drive Alembic directly.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.support.schema import drop_retention_objects, drop_tenancy_objects

APP_DIR = Path(__file__).resolve().parents[2]
BASELINE_REVISION = "0001"
HEAD_REVISION = "0002"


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
                # TG-M6's alerts/alert_rules (revision 0013) reference telegram_chats and are
                # referenced by moderation_actions, so they go first.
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


def _insert_profile(conn: object, **overrides: object) -> int:
    values: dict[str, object] = {
        "name": "test-profile",
        "provider": "fake",
        "base_url": None,
        "model": "test-model",
        "role": "llm",
        "params": "{}",
        "dim": None,
        "api_key_env": None,
        "is_active": False,
    }
    values.update(overrides)
    result = conn.execute(  # type: ignore[attr-defined]
        text(
            "INSERT INTO model_profiles "
            "(name, provider, base_url, model, role, params, dim, api_key_env, is_active) "
            "VALUES (:name, :provider, :base_url, :model, :role, CAST(:params AS JSONB), :dim, "
            ":api_key_env, :is_active) RETURNING id"
        ),
        values,
    )
    return result.scalar_one()  # type: ignore[no-any-return]


def test_empty_to_head(test_url: str) -> None:
    assert _current_revision(test_url) is None

    command.upgrade(_alembic_config(test_url), HEAD_REVISION)

    assert _current_revision(test_url) == HEAD_REVISION


def test_head_down_one_up_returns_to_the_identical_version_with_no_manual_repair(
    test_url: str,
) -> None:
    cfg = _alembic_config(test_url)
    command.upgrade(cfg, HEAD_REVISION)
    head_revision = _current_revision(test_url)
    assert head_revision is not None

    command.downgrade(cfg, "-1")
    assert _current_revision(test_url) == BASELINE_REVISION

    command.upgrade(cfg, HEAD_REVISION)
    assert _current_revision(test_url) == head_revision


def test_partial_unique_index_refuses_a_second_active_profile_for_one_role(
    test_url: str,
) -> None:
    command.upgrade(_alembic_config(test_url), HEAD_REVISION)

    engine = create_engine(test_url)
    try:
        with engine.begin() as conn:
            _insert_profile(conn, name="llm-a", role="llm", is_active=True)

        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                _insert_profile(conn, name="llm-b", role="llm", is_active=True)

        # A second active profile for the *other* role is unaffected.
        with engine.begin() as conn:
            _insert_profile(
                conn, name="embed-a", role="embedding", dim=768, is_active=True
            )
    finally:
        engine.dispose()


def test_ck_model_profiles_dim_refuses_an_embedding_profile_with_a_null_dim(
    test_url: str,
) -> None:
    command.upgrade(_alembic_config(test_url), HEAD_REVISION)

    engine = create_engine(test_url)
    try:
        with pytest.raises(IntegrityError):
            with engine.begin() as conn:
                _insert_profile(conn, name="embed-bad", role="embedding", dim=None)
    finally:
        engine.dispose()
