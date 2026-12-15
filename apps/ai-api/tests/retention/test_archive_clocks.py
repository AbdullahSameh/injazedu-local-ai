"""FR-723. Existing coverage in tests/moderation/actors/:

* test_identities.py covers both directions of last_seen_at in
  test_replaying_an_older_observation_after_a_newer_one_does_not_clobber_the_name
  and test_a_newer_observation_after_an_older_one_advances_last_seen_and_the_name.
* test_idempotency.py::test_deriving_the_same_event_three_times_yields_one_byte_identical_row
  covers direct replay. The second backlog pass is counted in test_rederive.py by
  test_a_measured_chats_backlog_derives_with_original_send_times_and_reports_counts.

Here the archive clock must survive the full sequence, including the command's replay.
"""

import random

from app.application.moderation.messages import derive_message
from app.scripts.rederive_chat import rederive_chat
from sqlalchemy import Engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.moderation.actors.conftest import make_message_update
from tests.retention.conftest import SeedUpdate


async def test_message_archive_clock_survives_derivation_and_chat_replay(
    migrator_engine: Engine,
    actors_session_factory: async_sessionmaker[AsyncSession],
    insert_captured_update: SeedUpdate,
) -> None:
    bot_id = random.randint(10_000_000, 2_000_000_000)
    chat_id = -bot_id
    update_id = await insert_captured_update(
        bot_id=bot_id,
        chat_id=chat_id,
        update=make_message_update(1, chat_id=chat_id, from_user=None),
    )
    chat_pk = None
    try:
        with migrator_engine.begin() as conn:
            chat_pk = conn.execute(
                text("""
                    INSERT INTO telegram_chats (chat_id, chat_type, is_monitored)
                    VALUES (:chat, 'group', true) RETURNING id
                """),
                {"chat": chat_id},
            ).scalar_one()

        clock = text("SELECT created_at FROM telegram_messages WHERE source_update_id = :id")
        await derive_message(
            actors_session_factory, update_row_id=update_id, schedule_classification=False
        )
        with migrator_engine.connect() as conn:
            created_at = conn.execute(clock, {"id": update_id}).scalar_one()

        await derive_message(
            actors_session_factory, update_row_id=update_id, schedule_classification=False
        )
        report = await rederive_chat(actors_session_factory, chat_id=chat_id)
        assert report.examined == 1
        with migrator_engine.connect() as conn:
            assert conn.execute(clock, {"id": update_id}).scalar_one() == created_at
    finally:
        with migrator_engine.begin() as conn:
            conn.execute(
                text("DELETE FROM telegram_messages WHERE source_update_id = :id"),
                {"id": update_id},
            )
            conn.execute(text("DELETE FROM telegram_updates WHERE id = :id"), {"id": update_id})
            conn.execute(text("DELETE FROM telegram_chats WHERE id = :id"), {"id": chat_pk})
