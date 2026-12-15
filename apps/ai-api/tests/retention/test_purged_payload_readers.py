"""FR-724. Exercise the public readers with SQL NULL, independently of the U4 age limit."""

from datetime import UTC, datetime

import pytest
from app.application.moderation.alerting import AlertRef, RenderSettings, build_render_input
from app.application.moderation.classification import load_facts
from app.domain.moderation.alerting import SubjectType, Trigger
from app.domain.moderation.classification import eligibility
from app.scripts.rederive_chat import (
    EvidenceRederiveReport,
    RederiveReport,
    rederive_chat,
    rederive_chat_evidence,
)
from sqlalchemy import Engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.retention.conftest import SeedUpdate


@pytest.fixture
async def purged_message(migrator_engine: Engine, seed_update: SeedUpdate) -> tuple[int, int]:
    # v1 keeps messages. Simulate a removed capture while the derived text is still held.
    update_id = await seed_update("message", age_days=1, cited_by="telegram_messages")
    with migrator_engine.begin() as conn:
        conn.execute(
            text("""
                UPDATE telegram_updates SET payload = NULL, payload_purged_at = now()
                WHERE id = :id
            """),
            {"id": update_id},
        )
        row = conn.execute(
            text("""
                UPDATE telegram_messages SET original_text = 'fixture', normalized_text = 'fixture'
                WHERE source_update_id = :id RETURNING telegram_chat_id, message_id
            """),
            {"id": update_id},
        ).one()
        return row.telegram_chat_id, row.message_id


async def test_classifier_excludes_removed_input(
    actors_session_factory: async_sessionmaker[AsyncSession], purged_message: tuple[int, int]
) -> None:
    async with actors_session_factory() as session:
        facts, words = await load_facts(session, *purged_message)
    assert facts.text_removed
    assert facts.text is None and words is None
    assert eligibility(facts) == "text_removed"


async def test_alert_reports_removal_before_the_age_limit(
    actors_session_factory: async_sessionmaker[AsyncSession], purged_message: tuple[int, int]
) -> None:
    chat, message = purged_message
    async with actors_session_factory() as session:
        # Only this session needs the item. Closing it rolls the insert back.
        item = await session.scalar(
            text("""
                INSERT INTO attention_items
                    (telegram_chat_id, telegram_message_id, opened_at, source, rule_version)
                VALUES (:chat, :message, now(), 'rule', 1) RETURNING id
            """),
            {"chat": chat, "message": message},
        )
        assert item is not None
        alert = AlertRef(
            id=1,
            alert_rule_id=1,
            trigger=Trigger.QUESTION_WAITING,
            telegram_chat_id=chat,
            subject_type=SubjectType.ATTENTION_ITEM,
            subject_id=item,
            episode_at=None,
            repeat_index=0,
            rule_values={},
            fired_at=datetime.now(UTC),
            delivery_status="pending",
        )
        rendered = await build_render_input(
            session, alert, RenderSettings(panel_base_url=None, retention_days=90)
        )
    assert rendered.anchor_message_id == message
    assert rendered.text_removed and not rendered.text_aged_out
    assert rendered.anchor_text is None


async def test_rederive_skips_and_counts_removed_captures(
    actors_session_factory: async_sessionmaker[AsyncSession],
    migrator_engine: Engine,
    seed_update: SeedUpdate,
    purged_message: tuple[int, int],
) -> None:
    reaction = await seed_update("message_reaction")
    with migrator_engine.begin() as conn:
        chat_id = conn.execute(
            text("UPDATE telegram_chats SET is_monitored = true WHERE id = :id RETURNING chat_id"),
            {"id": purged_message[0]},
        ).scalar_one()
        conn.execute(
            text(
                "UPDATE telegram_updates SET payload = NULL, payload_purged_at = now() "
                "WHERE id = :id"
            ),
            {"id": reaction},
        )

    report = await rederive_chat(actors_session_factory, chat_id=chat_id)
    assert report == RederiveReport(examined=1, derived=0, skipped=1)
    evidence = await rederive_chat_evidence(actors_session_factory, chat_id=chat_id)
    assert evidence == EvidenceRederiveReport(recorded=0, incidents_changed=0)
