"""P2–P3. Exercise the definer through the real runtime logins, even for refusals."""

from collections.abc import AsyncIterator, Callable, Iterator

import pytest
from app.infrastructure.models_retention import retention_classes as classes
from psycopg import errors
from sqlalchemy import Connection, Engine, select, text, update
from sqlalchemy.exc import DBAPIError

from tests.retention.conftest import SeedUpdate

PAYLOADS = "telegram_update_payloads"
ARCHIVE = "telegram_message_text"
PROBE = "test_retention_probe"
CALL = text("SELECT * FROM purge_content(:key, :limit)")
RoleEngine = Callable[[str], Engine]


@pytest.fixture
async def app(role_engine: RoleEngine, seed_update: SeedUpdate) -> AsyncIterator[Connection]:
    await seed_update("message_reaction", cited_by="moderation_actions")
    # Observe events before rolling the call back, including any unintended writes.
    with role_engine("ai_app").connect() as conn:
        yield conn


@pytest.fixture
def policy(migrator_engine: Engine, restore: Callable[[str], None]) -> Iterator[Engine]:
    # Policy changes have to commit to be visible to the separate ai_app connection.
    try:
        yield migrator_engine
    finally:
        restore(PAYLOADS)
        with migrator_engine.begin() as conn:
            conn.execute(classes.delete().where(classes.c.key == PROBE))


def _assert_refusal(conn: Connection, key: str, reason: str) -> None:
    last = conn.scalar(text("SELECT coalesce(max(id), 0) FROM purge_events"))
    contents = text("""
        SELECT md5(string_agg(jsonb_build_array(id, payload, payload_purged_at)::text,
                              ',' ORDER BY id)) FROM telegram_updates
    """)
    before = conn.scalar(contents)
    assert conn.execute(CALL, {"key": key, "limit": 1}).one() == ("refused", reason, 0)
    assert conn.scalar(contents) == before
    event = conn.execute(
        text("""
        SELECT class_key, outcome, reason, row_count, min_row_id, max_row_id
        FROM purge_events WHERE id > :last
    """),
        {"last": last},
    ).one()
    assert event == (key, "refused", reason, 0, None, None)


@pytest.mark.parametrize(
    "reason",
    [
        "not_purge_class",
        "not_enabled",
        "scope_not_approved",
        "first_run_not_confirmed",
        "unknown_precondition",
        "precondition_mismatch",
    ],
)
def test_first_failed_check_records_one_refusal(
    policy: Engine, app: Connection, reason: str
) -> None:
    key = ARCHIVE if reason == "not_purge_class" else PAYLOADS
    with policy.begin() as conn:
        if reason in ("unknown_precondition", "precondition_mismatch"):
            # Even with matching table and clock, another key cannot borrow PAYLOADS' period.
            key = PROBE
            conn.execute(
                text("""
                INSERT INTO retention_classes
                    (key, plan_row, category, action, table_name, columns, purged_at_column,
                     clock_column, period_days, precondition, precondition_version)
                SELECT :key, plan_row, category, action, table_name, columns, purged_at_column,
                       clock_column, period_days, :precondition, precondition_version
                FROM retention_classes WHERE key = :source
            """),
                {
                    "key": key,
                    "source": PAYLOADS,
                    "precondition": "unknown"
                    if reason == "unknown_precondition"
                    else "telegram_update_preserved",
                },
            )
        if reason not in ("not_purge_class", "not_enabled"):
            conn.execute(
                text("UPDATE retention_classes SET enabled_at = now() WHERE key = :key"),
                {"key": key},
            )
        if reason == "first_run_not_confirmed" or key == PROBE:
            conn.execute(
                text("""
                UPDATE retention_classes SET scope_approved_sha256 = scope_sha256,
                    scope_approved_by = 'fixture', scope_approved_at = now() WHERE key = :key
            """),
                {"key": key},
            )
        if key == PROBE:
            conn.execute(
                text("""
                UPDATE retention_classes SET first_run_confirmed_sha256 = scope_sha256,
                    first_run_confirmed_by = 'fixture', first_run_confirmed_at = now(),
                    first_run_confirmed_count = 0 WHERE key = :key
            """),
                {"key": key},
            )
    _assert_refusal(app, key, reason)
    if reason == "precondition_mismatch":
        with pytest.raises(DBAPIError, match="Unsupported precondition"):
            app.execute(text("SELECT * FROM retention_dry_run(:key)"), {"key": key})


@pytest.mark.parametrize(
    ("field", "replacement"),
    [
        ("table_name", "other_table"),
        ("columns", ["other_payload"]),
        ("purged_at_column", "other_purged_at"),
        ("clock_column", "processed_at"),
        ("period_days", 91),
        ("precondition", "other_precondition"),
        ("precondition_version", 2),
    ],
)
def test_changed_scope_invalidates_approval(
    migrator_engine: Engine,
    app: Connection,
    make_runnable: Callable[[str], None],
    field: str,
    replacement: object,
) -> None:
    make_runnable(PAYLOADS)
    target = classes.c.key == PAYLOADS
    with migrator_engine.begin() as conn:
        original = conn.scalar(select(classes.c[field]).where(target))
        changed = conn.execute(
            update(classes)
            .where(target)
            .values({field: replacement})
            .returning(classes.c.scope_sha256, classes.c.scope_approved_sha256)
        ).one()
    try:
        assert changed.scope_sha256 != changed.scope_approved_sha256
        _assert_refusal(app, PAYLOADS, "scope_not_approved")
    finally:
        # Release the event's foreign-key lock before restoring the committed scope.
        app.rollback()
        with migrator_engine.begin() as conn:
            conn.execute(update(classes).where(target).values({field: original}))


@pytest.mark.parametrize(
    ("key", "limit", "message"),
    [
        ("unknown_class", 1, "Unknown retention class"),
        (PAYLOADS, 0, "Invalid batch limit"),
        (PAYLOADS, 10_001, "Invalid batch limit"),
    ],
)
def test_invalid_call_raises_without_event(
    app: Connection, key: str, limit: int, message: str
) -> None:
    count = text("SELECT count(*) FROM purge_events")
    before = app.scalar(count)
    with pytest.raises(DBAPIError, match=message), app.begin_nested():
        app.execute(CALL, {"key": key, "limit": limit})
    assert app.scalar(count) == before


def test_control_cannot_execute_purge(role_engine: RoleEngine) -> None:
    with role_engine("ai_control").connect() as conn, pytest.raises(DBAPIError) as exc:
        conn.execute(CALL, {"key": PAYLOADS, "limit": 1})
    assert isinstance(exc.value.orig, errors.InsufficientPrivilege)
