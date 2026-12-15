"""PF-M6b D1–D4. Each runtime login can count all classes without changing content."""

from collections.abc import Callable

import pytest
from sqlalchemy import Engine, text

from tests.retention.conftest import content_checksums, dry_counts


@pytest.mark.parametrize("role", ["ai_app", "ai_control"])
def test_dry_run_counts_and_preserves_content(
    migrator_engine: Engine,
    role_engine: Callable[[str], Engine],
    role: str,
    archive_samples: dict[str, dict[str, int]],
) -> None:
    runtime = role_engine(role)
    before = content_checksums(migrator_engine)
    for key, expected in (
        ("telegram_message_text", {"archived": 1, "within_period": 1}),
        ("telegram_member_names", {"archived": 1, "within_period": 1, "moderator": 1}),
    ):
        counts = dry_counts(runtime, key)
        assert counts == {v: archive_samples[key][v] + n for v, n in expected.items()}
        assert content_checksums(migrator_engine) == before

    counts = dry_counts(runtime, "telegram_update_payloads")
    assert counts["due"] >= 1
    assert counts["only_copy"] >= 1
    assert counts["within_period"] >= 1
    with migrator_engine.connect() as conn:
        assert sum(counts.values()) == conn.scalar(text("SELECT count(*) FROM telegram_updates"))
    assert content_checksums(migrator_engine) == before
