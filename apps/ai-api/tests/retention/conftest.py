"""PF-M6b fixtures. Committed rows are visible across logins and removed before downgrade."""

from __future__ import annotations

import os
import random
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from tests.moderation.actors import conftest as actors

# Reuse the real capture fixture and its dependencies without importing unrelated fixtures.
actors_test_database_url = actors.actors_test_database_url
actors_session_factory = actors.actors_session_factory
insert_captured_update = actors.insert_captured_update

SeedUpdate = Callable[..., Awaitable[int]]
APP_DIR = Path(__file__).resolve().parents[2]


@pytest.fixture
def migration_config() -> Config:
    cfg = Config(str(APP_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(APP_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", os.environ["TEST_DATABASE_URL"].replace("%", "%%"))
    return cfg


@pytest.fixture
def migrator_engine(migration_config: Config) -> Iterator[Engine]:
    command.upgrade(migration_config, "head")
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def role_engine(migrator_engine: Engine) -> Iterator[Callable[[str], Engine]]:
    engines: dict[str, Engine] = {}

    def connect(role: str) -> Engine:
        variable = {"ai_app": "AI_APP_PASSWORD", "ai_control": "AI_CONTROL_PASSWORD"}[role]
        password = os.getenv(variable)
        if not password:
            pytest.skip(f"{variable} is not set — cannot connect as {role}")
        if role not in engines:
            url = make_url(os.environ["TEST_DATABASE_URL"]).set(username=role, password=password)
            engines[role] = create_engine(url)
        return engines[role]

    yield connect
    for engine in engines.values():
        engine.dispose()


@pytest.fixture
def seed_update(
    migrator_engine: Engine, insert_captured_update: SeedUpdate
) -> Iterator[SeedUpdate]:
    bot_id = random.randint(10_000_000, 2_000_000_000)
    ids: list[int] = []
    chat_id: int | None = None
    user_id: int | None = None

    async def seed(
        kind: str,
        *,
        age_days: int = 91,
        processed: bool = True,
        error: str | None = None,
        cited_by: str | None = None,
    ) -> int:
        nonlocal chat_id, user_id
        update_id = await insert_captured_update(
            bot_id=bot_id, chat_id=-bot_id, update=actors.make_update(len(ids) + 1, kind, {})
        )
        ids.append(update_id)
        with migrator_engine.begin() as conn:
            conn.execute(
                text("""
                UPDATE telegram_updates
                SET received_at = now() - make_interval(days => :days),
                    processed_at = CASE WHEN :processed THEN now() END, process_error = :error
                WHERE id = :id
            """),
                dict(days=age_days, processed=processed, error=error, id=update_id),
            )
            if cited_by is None:
                return update_id
            if chat_id is None:
                chat_id = conn.scalar(
                    text("""
                    INSERT INTO telegram_chats (chat_id, chat_type) VALUES (:chat, 'group')
                    RETURNING id
                """),
                    {"chat": -bot_id},
                )
            params = {"chat": chat_id, "id": update_id}
            if cited_by == "telegram_messages":
                conn.execute(
                    text("""
                    INSERT INTO telegram_messages
                        (telegram_chat_id, message_id, sent_at, source_update_id)
                    VALUES (:chat, :id, now(), :id)
                """),
                    params,
                )
            elif cited_by == "moderation_actions":
                if user_id is None:
                    user_id = conn.scalar(
                        text("""
                        INSERT INTO telegram_users (tg_user_id) VALUES (:user_id) RETURNING id
                    """),
                        {"user_id": bot_id},
                    )
                conn.execute(
                    text("""
                    INSERT INTO moderation_actions (telegram_chat_id, action_type, occurred_at,
                                                    subject_telegram_user_id, source_update_id)
                    VALUES (:chat, 'reversal', now(), :user_id, :id)
                """),
                    {**params, "user_id": user_id},
                )
            else:
                raise ValueError(f"Unknown citation table: {cited_by}")
        return update_id

    yield seed
    with migrator_engine.begin() as conn:
        for table in ("moderation_actions", "telegram_messages"):
            conn.execute(
                text(f"DELETE FROM {table} WHERE source_update_id = ANY(:ids)"), {"ids": ids}
            )
        conn.execute(text("DELETE FROM telegram_updates WHERE id = ANY(:ids)"), {"ids": ids})
        conn.execute(text("DELETE FROM telegram_chats WHERE id = :id"), {"id": chat_id})
        conn.execute(text("DELETE FROM telegram_users WHERE id = :id"), {"id": user_id})


@pytest.fixture
def restore(migrator_engine: Engine) -> Callable[[str], None]:
    def reset(class_key: str) -> None:
        with migrator_engine.begin() as conn:
            conn.execute(
                text("""
                UPDATE retention_classes SET
                    scope_approved_sha256 = NULL, scope_approved_by = NULL,
                    scope_approved_at = NULL,
                    first_run_confirmed_sha256 = NULL, first_run_confirmed_by = NULL,
                    first_run_confirmed_at = NULL, first_run_confirmed_count = NULL,
                    enabled_at = CASE WHEN action = 'archive' THEN created_at END
                WHERE key = :key
            """),
                {"key": class_key},
            )

    return reset


@pytest.fixture
def make_runnable(
    migrator_engine: Engine, restore: Callable[[str], None]
) -> Iterator[Callable[[str], None]]:
    changed: set[str] = set()

    def enable(class_key: str) -> None:
        with migrator_engine.begin() as conn:
            conn.execute(
                text("""
                UPDATE retention_classes SET
                    scope_approved_sha256 = scope_sha256, scope_approved_by = 'fixture',
                    scope_approved_at = now(), first_run_confirmed_sha256 = scope_sha256,
                    first_run_confirmed_by = 'fixture', first_run_confirmed_at = now(),
                    first_run_confirmed_count = coalesce((
                        SELECT row_count FROM retention_dry_run(:key) WHERE verdict = 'due'
                    ), 0), enabled_at = now()
                WHERE key = :key AND action = 'purge' RETURNING key
            """),
                {"key": class_key},
            ).scalar_one()
        changed.add(class_key)

    yield enable
    for key in changed:
        restore(key)


def content_checksums(engine: Engine) -> tuple[str | None, ...]:
    """Include row identity, NULLs and field boundaries without returning content to pytest."""
    with engine.connect() as conn:
        return tuple(
            conn.execute(
                text("""
            SELECT
              (SELECT md5(string_agg(jsonb_build_array(id, original_text, normalized_text)::text,
                                     ',' ORDER BY id)) FROM telegram_messages),
              (SELECT md5(string_agg(jsonb_build_array(id, username, display_name)::text,
                                     ',' ORDER BY id)) FROM telegram_users),
              (SELECT md5(string_agg(jsonb_build_array(id, payload, payload_purged_at)::text,
                                     ',' ORDER BY id)) FROM telegram_updates)
        """)
            ).one()
        )


def dry_counts(engine: Engine, key: str) -> dict[str, int]:
    with engine.connect() as conn:
        return dict(
            conn.execute(
                text("SELECT verdict, row_count FROM retention_dry_run(:key)"), {"key": key}
            )
            .tuples()
            .all()
        )


@pytest.fixture
async def archive_samples(
    migrator_engine: Engine, seed_update: SeedUpdate
) -> AsyncIterator[dict[str, dict[str, int]]]:
    """Seed both clocks against a baseline, since other suites can leave unrelated rows."""
    # The action citation also inserts a user. Include it in the names baseline.
    await seed_update("message_reaction", cited_by="moderation_actions")
    before = {
        key: dry_counts(migrator_engine, key)
        for key in ("telegram_message_text", "telegram_member_names")
    }
    for days in (100, 10):
        update_id = await seed_update("message", age_days=days, cited_by="telegram_messages")
        with migrator_engine.begin() as conn:
            conn.execute(
                text("""
                UPDATE telegram_messages SET created_at = now() - make_interval(days => :days),
                    original_text = 'fixture text', normalized_text = 'fixture text'
                WHERE source_update_id = :id
            """),
                {"id": update_id, "days": days},
            )

    with migrator_engine.begin() as conn:
        users = [
            conn.execute(
                text("""
                INSERT INTO telegram_users (tg_user_id, username, display_name, last_seen_at)
                VALUES (:user_id, 'fixture_user', 'Fixture', now() - make_interval(days => :days))
                RETURNING id
            """),
                {"user_id": random.randint(10_000_000, 2_000_000_000), "days": days},
            ).scalar_one()
            for days in (100, 10, 100)
        ]
        conn.execute(
            text("""
            INSERT INTO moderators (telegram_user_id, display_name) VALUES (:id, 'Fixture')
        """),
            {"id": users[-1]},
        )
    yield before
    with migrator_engine.begin() as conn:
        conn.execute(text("DELETE FROM moderators WHERE telegram_user_id = :id"), {"id": users[-1]})
        conn.execute(text("DELETE FROM telegram_users WHERE id = ANY(:ids)"), {"ids": users})
