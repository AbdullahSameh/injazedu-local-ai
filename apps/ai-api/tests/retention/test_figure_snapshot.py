"""SC-706: removing old reaction captures must leave the figures they support intact."""

import inspect
import random
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from typing import Any

import pytest
from app.application.moderation import metrics
from app.application.retention.run import run_retention_once
from app.infrastructure.config import Settings
from app.infrastructure.db import worker_session_factory
from sqlalchemy import Engine, text

from tests.retention.conftest import SeedUpdate, dry_counts
from tests.support.figure_snapshot import snapshot
from tests.support.redis_db import REDIS_URL

PAYLOADS = "telegram_update_payloads"


@pytest.fixture
async def figure_chat(
    migrator_engine: Engine, seed_update: SeedUpdate
) -> AsyncIterator[tuple[dict[str, Any], list[int]]]:
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 0
    # seed_update uses each update's surrogate id as its cited message's message_id.
    question, violation, reply = [
        await seed_update("message", age_days=100, cited_by="telegram_messages") for _ in range(3)
    ]
    reactions = [await seed_update("message_reaction", age_days=100) for _ in range(2)]
    with migrator_engine.begin() as conn:
        start = conn.scalar(text("SELECT coalesce(max(id), 0) FROM purge_events"))
        chat, opened = conn.execute(
            text("""
                SELECT m.telegram_chat_id, u.received_at
                FROM telegram_messages m JOIN telegram_updates u ON u.id = m.source_update_id
                WHERE u.id = :id
            """),
            {"id": question},
        ).one()
        actor = conn.scalar(
            text("INSERT INTO telegram_users (tg_user_id) VALUES (:tg) RETURNING id"),
            {"tg": random.randint(10_000_000, 2_000_000_000)},
        )
        moderator = conn.scalar(
            text("""
                INSERT INTO moderators (telegram_user_id, display_name)
                VALUES (:actor, 'Fixture') RETURNING id
            """),
            {"actor": actor},
        )
        profile = conn.scalar(
            text("""
                INSERT INTO model_profiles (name, provider, model, role, is_active)
                VALUES (:name, 'fake', 'fixture', 'moderation', false) RETURNING id
            """),
            {"name": f"retention-figures-{chat}"},
        )
        params = {
            "chat": chat,
            "actor": actor,
            "moderator": moderator,
            "profile": profile,
            "question": question,
            "violation": violation,
            "reply": reply,
            "opened": opened,
            "detected": opened + timedelta(seconds=5),
            "answered": opened + timedelta(minutes=2),
        }
        conn.execute(
            text("""
                UPDATE telegram_messages SET sent_at = :opened, created_at = :opened
                WHERE telegram_chat_id = :chat
            """),
            params,
        )
        conn.execute(
            text("""
                UPDATE telegram_messages SET sent_at = :answered, reply_to_message_id = :question,
                    telegram_user_id = :actor, is_from_moderator = true
                WHERE telegram_chat_id = :chat AND message_id = :reply
            """),
            params,
        )
        item = conn.scalar(
            text("""
                INSERT INTO attention_items (telegram_chat_id, telegram_message_id, opened_at,
                    source, rule_version, status, first_response_message_id, first_response_at,
                    first_response_moderator_id, first_response_kind)
                VALUES (:chat, :question, :opened, 'rule', 1, 'answered', :reply, :answered,
                        :moderator, 'direct_reply') RETURNING id
            """),
            params,
        )
        conn.execute(
            text("""
                INSERT INTO message_classifications (telegram_chat_id, telegram_message_id,
                    model_profile_id, prompt_version, taxonomy_version, category, needs_response,
                    needs_moderation, severity, confidence, path, route, confidence_floor,
                    incident_threshold, created_at)
                VALUES (:chat, :question, :profile, 'classify_v1', 1, 'QUESTION_COURSE', true,
                        false, 'none', 0.95, 'live', 'none', 0.6, 0.85, :detected),
                       (:chat, :violation, :profile, 'classify_v1', 1, 'ABUSE', false,
                        true, 'high', 0.95, 'live', 'incident', 0.6, 0.85, :detected)
            """),
            params,
        )
        conn.execute(
            text("""
                INSERT INTO moderation_incidents (telegram_chat_id, telegram_message_id, opened_at,
                    detected_at, source, category, severity, message_classification_id)
                SELECT telegram_chat_id, telegram_message_id, :opened, :detected, 'ai',
                       category, severity, id FROM message_classifications
                WHERE telegram_chat_id = :chat AND telegram_message_id = :violation
            """),
            params,
        )
        for update, target in zip(reactions, (question, violation), strict=True):
            conn.execute(
                text("""
                    INSERT INTO moderation_actions (telegram_chat_id, action_type, action_strength,
                        occurred_at, actor_telegram_user_id, actor_moderator_id, target_message_id,
                        source_update_id)
                    VALUES (:chat, 'reaction', 'acknowledgement', :at, :actor, :moderator,
                            :target, :update)
                """),
                {**params, "at": opened + timedelta(minutes=1), "target": target, "update": update},
            )

    yield (
        {
            "period_from": opened - timedelta(hours=1),
            "period_to": opened + timedelta(hours=1),
            "chat_id": chat,
            "moderator_id": moderator,
            "item_ids": [item],
        },
        reactions,
    )

    # Remove the committed dependants before seed_update removes the captures and chat.
    with migrator_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM purge_events WHERE class_key = :key AND id > :start"),
            {"key": PAYLOADS, "start": start},
        )
        for table in (
            "moderation_actions",
            "moderation_incidents",
            "attention_items",
            "message_classifications",
            "telegram_messages",
        ):
            conn.execute(
                text(f"DELETE FROM {table} WHERE telegram_chat_id = :chat"), {"chat": chat}
            )
        conn.execute(text("DELETE FROM model_profiles WHERE id = :id"), {"id": profile})
        conn.execute(text("DELETE FROM moderators WHERE id = :id"), {"id": moderator})
        conn.execute(text("DELETE FROM telegram_users WHERE id = :id"), {"id": actor})


async def test_figures_survive_a_committed_purge(
    migrator_engine: Engine,
    role_engine: Callable[[str], Engine],
    figure_chat: tuple[dict[str, Any], list[int]],
    make_runnable: Callable[[str], None],
) -> None:
    scope, reactions = figure_chat
    settings = Settings(
        DATABASE_URL=role_engine("ai_app").url.render_as_string(hide_password=False),
        REDIS_URL=REDIS_URL,
    )
    async with worker_session_factory(settings) as factory:
        before = await snapshot(factory, **scope)
        # Discover names only. Every call and its scope belong in the explicit C-2 list.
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

        assert dry_counts(migrator_engine, PAYLOADS)["due"] == len(reactions)
        make_runnable(PAYLOADS)
        await run_retention_once(factory, settings)
        with migrator_engine.connect() as conn:
            purged = conn.scalars(
                text("""
                    SELECT id FROM telegram_updates WHERE id = ANY(:ids)
                    AND payload IS NULL AND payload_purged_at IS NOT NULL ORDER BY id
                """),
                {"ids": reactions},
            ).all()
        assert purged == reactions
        assert await snapshot(factory, **scope) == before
