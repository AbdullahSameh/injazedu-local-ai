"""telegram_update_preserved v1 assigns each update its first applicable verdict (FR-718)."""

import pytest
from sqlalchemy import Engine, text

from tests.retention.conftest import SeedUpdate, dry_counts

PAYLOADS = "telegram_update_payloads"


@pytest.mark.parametrize(
    "kind, days, processed, error, citation, expected",
    [
        ("message_reaction", 1, True, None, None, "purged"),
        ("message_reaction", 89, False, None, None, "within_period"),
        ("message_reaction", 91, False, None, None, "unprocessed"),
        ("callback_query", 91, True, "fixture", None, "failed"),
        ("message", 91, True, None, "telegram_messages", "only_copy"),
        ("edited_message", 91, True, None, "telegram_messages", "only_copy"),
        ("chat_member", 200, True, None, "moderation_actions", "only_copy"),
        ("my_chat_member", 200, True, None, "moderation_actions", "only_copy"),
        ("message_reaction", 91, True, None, None, "not_cited"),
        ("callback_query", 91, True, None, None, "not_cited"),
        ("unknown", 91, True, None, None, "not_cited"),
        ("message_reaction", 91, True, None, "moderation_actions", "due"),
        ("callback_query", 91, True, None, "moderation_actions", "due"),
        ("message", 100, False, None, None, "unprocessed"),
        ("message_reaction", 100, True, "fixture", "moderation_actions", "failed"),
    ],
)
async def test_verdict_and_dry_run(
    migrator_engine: Engine,
    seed_update: SeedUpdate,
    kind: str,
    days: int,
    processed: bool,
    error: str | None,
    citation: str | None,
    expected: str,
) -> None:
    counts = dry_counts(migrator_engine, PAYLOADS)
    update_id = await seed_update(
        kind, age_days=days, processed=processed, error=error, cited_by=citation
    )
    with migrator_engine.begin() as conn:
        if expected == "purged":
            conn.execute(
                text("""
                    UPDATE telegram_updates SET payload = NULL, payload_purged_at = now()
                    WHERE id = :id
                """),
                {"id": update_id},
            )
        verdict = conn.execute(
            text("SELECT verdict FROM retention_telegram_update_verdicts WHERE id = :id"),
            {"id": update_id},
        ).scalar_one()
        assert verdict == expected

    counts[expected] += 1
    assert dry_counts(migrator_engine, PAYLOADS) == counts
