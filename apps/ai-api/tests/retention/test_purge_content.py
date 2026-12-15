"""Audited, bounded and serialized calls through the application login (P4–P8)."""

import os
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from sqlalchemy import Connection, Engine, text

from tests.retention.conftest import SeedUpdate, dry_counts

PAYLOADS = "telegram_update_payloads"
EVENT_COLUMNS = {
    "id",
    "class_key",
    "table_name",
    "columns",
    "scope_sha256",
    "outcome",
    "reason",
    "batch_limit",
    "row_count",
    "min_row_id",
    "max_row_id",
    "occurred_at",
}


@pytest.fixture
def app_engine(role_engine: Callable[[str], Engine]) -> Engine:
    assert os.getenv("AI_APP_PASSWORD"), "Purge tests require the ai_app login"
    return role_engine("ai_app")


@pytest.fixture
def event_start(migrator_engine: Engine) -> Iterator[int]:
    with migrator_engine.connect() as conn:
        start = conn.execute(text("SELECT coalesce(max(id), 0) FROM purge_events")).scalar_one()
    yield start
    with migrator_engine.begin() as conn:
        conn.execute(
            text("DELETE FROM purge_events WHERE id > :start AND class_key = :key"),
            {"start": start, "key": PAYLOADS},
        )


def _purge(conn: Connection, limit: int) -> int:
    result = conn.execute(
        text("SELECT * FROM purge_content(:key, :limit)"), {"key": PAYLOADS, "limit": limit}
    )
    assert list(result.keys()) == ["outcome", "reason", "row_count"]
    row = result.one()
    assert (row.outcome, row.reason) == ("purged", None)
    return int(row.row_count)


def _assert_events(engine: Engine, start: int, limit: int, batches: list[list[int]]) -> None:
    with engine.connect() as conn:
        scope = conn.execute(
            text("SELECT scope_sha256 FROM retention_classes WHERE key = :key"), {"key": PAYLOADS}
        ).scalar_one()
        result = conn.execute(
            text("SELECT * FROM purge_events WHERE id > :start ORDER BY id"), {"start": start}
        )
        assert set(result.keys()) == EVENT_COLUMNS
        events = result.all()
    assert len(events) == len(batches)
    for event, ids in zip(events, batches, strict=True):
        assert event.class_key == PAYLOADS
        assert event.table_name == "telegram_updates"
        assert event.columns == ["payload"]
        assert event.scope_sha256 == scope
        assert (event.outcome, event.reason) == ("purged", None)
        assert event.occurred_at is not None
        assert event.batch_limit == limit
        assert event.row_count == len(ids)
        assert event.min_row_id == min(ids, default=None)
        assert event.max_row_id == max(ids, default=None)


def _snapshot(engine: Engine, ids: list[int]) -> dict[int, tuple[str, str | None, datetime | None]]:
    # Compare the whole row without bringing any captured content into assertion output.
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
                SELECT id, md5((to_jsonb(u) - 'payload' - 'payload_purged_at')::text),
                       md5(payload::text), payload_purged_at
                FROM telegram_updates u WHERE id = ANY(:ids)
            """),
            {"ids": ids},
        )
        return {i: (metadata, payload, stamp) for i, metadata, payload, stamp in rows}


async def test_only_due_in_id_order_then_zero(
    migrator_engine: Engine,
    app_engine: Engine,
    event_start: int,
    seed_update: SeedUpdate,
    make_runnable: Callable[[str], None],
) -> None:
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 0
    kept = [
        await seed_update(kind, age_days=200, cited_by="moderation_actions")
        for kind in ("chat_member", "my_chat_member")
    ]
    first = await seed_update("message_reaction", cited_by="moderation_actions")
    kept.extend(
        [
            await seed_update("message", cited_by="telegram_messages"),
            await seed_update("edited_message", cited_by="telegram_messages"),
            await seed_update("callback_query", age_days=5, cited_by="moderation_actions"),
            await seed_update("message_reaction", processed=False, cited_by="moderation_actions"),
            await seed_update("message_reaction", error="fixture", cited_by="moderation_actions"),
            await seed_update("unknown"),
        ]
    )
    second = await seed_update("callback_query", age_days=150, cited_by="moderation_actions")
    last = await seed_update("message_reaction", age_days=200, cited_by="moderation_actions")
    ids = [*kept, first, second, last]
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 3
    expected = _snapshot(app_engine, ids)
    assert set(expected) == set(ids)
    assert all(payload is not None and stamp is None for _, payload, stamp in expected.values())
    make_runnable(PAYLOADS)

    batches = [[first, second], [last], []]
    for index, batch in enumerate(batches, start=1):
        with app_engine.begin() as conn:
            now = conn.execute(text("SELECT now()")).scalar_one()
            assert _purge(conn, 2) == len(batch)
        for update_id in batch:
            expected[update_id] = (expected[update_id][0], None, now)
        assert _snapshot(app_engine, ids) == expected
        _assert_events(app_engine, event_start, 2, batches[:index])


async def test_concurrent_purges_count_each_row_once(
    migrator_engine: Engine,
    app_engine: Engine,
    event_start: int,
    seed_update: SeedUpdate,
    make_runnable: Callable[[str], None],
) -> None:
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 0
    ids = [await seed_update("message_reaction", cited_by="moderation_actions") for _ in range(5)]
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == len(ids)
    make_runnable(PAYLOADS)
    ready = Barrier(2)

    def call() -> int:
        with app_engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '10s'"))
            ready.wait(timeout=10)
            return _purge(conn, len(ids))

    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(call) for _ in range(2)]
        counts = [call.result() for call in calls]
    assert sorted(counts) == [0, len(ids)]
    after = _snapshot(app_engine, ids)
    assert set(after) == set(ids)
    assert all(payload is None and stamp is not None for _, payload, stamp in after.values())
    _assert_events(app_engine, event_start, len(ids), [ids, []])


async def test_class_lock_and_audit_share_the_purge_transaction(
    migrator_engine: Engine,
    app_engine: Engine,
    event_start: int,
    seed_update: SeedUpdate,
    make_runnable: Callable[[str], None],
) -> None:
    assert dry_counts(migrator_engine, PAYLOADS)["due"] == 0
    ids = [await seed_update("callback_query", cited_by="moderation_actions")]
    before = _snapshot(app_engine, ids)
    make_runnable(PAYLOADS)
    lock = text("SELECT pg_try_advisory_xact_lock(hashtext('retention:telegram_update_payloads'))")
    with app_engine.connect() as observer:
        with app_engine.connect() as writer:
            assert _purge(writer, 1) == 1
            assert observer.scalar(lock) is False
            writer.rollback()
        assert observer.scalar(lock) is True
    assert _snapshot(app_engine, ids) == before
    _assert_events(app_engine, event_start, 1, [])
    with app_engine.begin() as conn:
        assert _purge(conn, 1) == 1
    with app_engine.begin() as conn:
        assert _purge(conn, 1) == 0
    _assert_events(app_engine, event_start, 1, [ids, []])
