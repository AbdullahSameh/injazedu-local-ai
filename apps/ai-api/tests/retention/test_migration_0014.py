"""PF-M6b registry, payload guard and reversible privileges (FR-701–704, FR-715–716, SC-711)."""

from __future__ import annotations

import hashlib
import importlib.util
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.retention.conftest import APP_DIR, SeedUpdate

PAYLOADS = "telegram_update_payloads"
ROLES = {"ai_app", "ai_control"}
PROTECTED = {"payload", "payload_purged_at"}
CLASSES = {
    "telegram_message_text": (
        "4",
        "conversation_history",
        "archive",
        "telegram_messages",
        ["normalized_text", "original_text"],
        None,
        None,
        "created_at",
        90,
        None,
        None,
    ),
    "telegram_member_names": (
        "4",
        "conversation_history",
        "archive",
        "telegram_users",
        ["display_name", "username"],
        None,
        None,
        "last_seen_at",
        90,
        "telegram_non_moderator",
        1,
    ),
    PAYLOADS: (
        "6",
        "raw_payloads",
        "purge",
        "telegram_updates",
        ["payload"],
        "payload_purged_at",
        None,
        "received_at",
        90,
        "telegram_update_preserved",
        1,
    ),
    # Amended by CM-M1 (2026-12-26), 020 FR-1233: `0019` registers six more, and approves none.
    "inbound_event_bodies": (
        "5",
        "raw_payloads",
        "purge",
        "inbound_events",
        ["body"],
        "body_purged_at",
        None,
        "received_at",
        30,
        "inbound_event_preserved",
        1,
    ),
    "channel_message_text": (
        "3",
        "conversation_history",
        "archive",
        "messages",
        ["text"],
        None,
        None,
        "received_at",
        365,
        "conversation_closed",
        1,
    ),
    "channel_reply_text": (
        "3",
        "conversation_history",
        "archive",
        "outbound_messages",
        ["body", "template_params"],
        None,
        None,
        "created_at",
        365,
        "conversation_closed",
        1,
    ),
    "conversation_note_text": (
        "3",
        "conversation_history",
        "archive",
        "conversation_notes",
        ["body"],
        None,
        None,
        "created_at",
        365,
        "conversation_closed",
        1,
    ),
    "contact_profiles": (
        "1",
        "customer_data",
        "archive",
        "contacts",
        ["display_name", "locale"],
        None,
        None,
        "created_at",
        730,
        "contact_inactive",
        1,
    ),
    "contact_addresses": (
        "1",
        "customer_data",
        "archive",
        "contact_identities",
        ["value"],
        None,
        None,
        "first_seen_at",
        730,
        "contact_inactive",
        1,
    ),
    # Amended by CM-M2 (2026-12-30), 023 FR-1535: `0022` registers two more. They only count.
    "channel_message_files": (
        "7",
        "media",
        "archive",
        "message_attachments",
        ["storage_key", "file_name"],
        None,
        None,
        "created_at",
        365,
        "message_conversation_closed",
        # Amended by CM-M3 (2027-01-01), 024 FR-1639: without marked files, which are a class of
        # their own since `0023`.
        2,
    ),
    "channel_marked_files": (
        "7a",
        "media",
        "archive",
        "message_attachments",
        ["storage_key", "file_name"],
        None,
        None,
        "created_at",
        365,
        "marked_message_conversation_closed",
        1,
    ),
    "channel_reply_files": (
        "7",
        "media",
        "archive",
        "outbound_messages",
        ["media_storage_key", "media_file_name"],
        None,
        None,
        "created_at",
        365,
        "conversation_closed",
        1,
    ),
}
SCOPE = (
    "action",
    "table_name",
    "columns",
    "purged_at_column",
    "marker_column",
    "clock_column",
    "period_days",
    "precondition",
    "precondition_version",
)
APPROVAL = {
    "scope_approved_sha256",
    "scope_approved_by",
    "scope_approved_at",
    "first_run_confirmed_sha256",
    "first_run_confirmed_by",
    "first_run_confirmed_at",
    "first_run_confirmed_count",
}


def test_tables_constraints_and_indexes(migrator_engine: Engine) -> None:
    db = inspect(migrator_engine)
    registry = {c["name"]: c for c in db.get_columns("retention_classes")}
    assert set(registry) == {
        "key",
        "plan_row",
        "category",
        *SCOPE,
        *APPROVAL,
        "scope_sha256",
        "enabled_at",
        "created_at",
    }
    assert registry["scope_sha256"]["computed"]["persisted"]
    assert db.get_pk_constraint("retention_classes")["constrained_columns"] == ["key"]
    events = {c["name"]: c for c in db.get_columns("purge_events")}
    assert set(events) == {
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
    assert events["id"]["identity"]["always"]
    assert db.get_pk_constraint("purge_events")["constrained_columns"] == ["id"]
    (fk,) = db.get_foreign_keys("purge_events")
    assert fk["constrained_columns"] == ["class_key"]
    assert (fk["referred_table"], fk["referred_columns"]) == ("retention_classes", ["key"])
    for table, expected in {
        "retention_classes": {
            "ck_retention_key",
            "ck_retention_category",
            "ck_retention_action",
            "ck_retention_columns",
            "ck_retention_period",
            "ck_retention_precondition",
            "ck_retention_action_shape",
            "ck_retention_approval",
            "ck_retention_confirmation",
            "ck_retention_confirm_needs_purge",
        },
        "purge_events": {
            "ck_purge_outcome",
            "ck_purge_reason",
            "ck_purge_limit",
            "ck_purge_count",
            "ck_purge_range",
        },
        "telegram_updates": {"ck_telegram_updates_payload_purged"},
    }.items():
        assert expected <= {c["name"] for c in db.get_check_constraints(table)}
    for table, index, columns in [
        ("telegram_messages", "ix_telegram_messages_source_update", ["source_update_id"]),
        ("purge_events", "ix_purge_events_class_time", ["class_key", "occurred_at"]),
    ]:
        indexes = {i["name"]: i["column_names"] for i in db.get_indexes(table)}
        assert indexes[index] == columns
    assert not _payload_not_null(migrator_engine)


def test_the_classes_arrive_without_approval_or_confirmation(migrator_engine: Engine) -> None:
    with migrator_engine.connect() as conn:
        rows = conn.execute(text("SELECT * FROM retention_classes")).mappings().all()
        assert {row["key"] for row in rows} == CLASSES.keys()
        for row in rows:
            assert tuple(row[k] for k in ("plan_row", "category", *SCOPE)) == CLASSES[row["key"]]
            assert (row["enabled_at"] is not None) == (row["action"] == "archive")
            assert all(row[field] is None for field in APPROVAL)
            assert row["created_at"] is not None
            columns = {c["name"] for c in inspect(conn).get_columns(row["table_name"])}
            assert {*row["columns"], row["clock_column"]} <= columns
            if row["purged_at_column"]:
                assert row["purged_at_column"] in columns

            fields = [row[field] for field in SCOPE]
            fields[2] = ",".join(sorted(row["columns"]))
            canonical = "v1|" + "|".join("" if v is None else str(v) for v in fields)
            assert row["scope_sha256"] == hashlib.sha256(canonical.encode()).hexdigest()

        # Both multi-column seeds are sorted. Reverse one to exercise canonical ordering.
        before = conn.scalar(
            text("SELECT scope_sha256 FROM retention_classes WHERE key = 'telegram_member_names'")
        )
        assert (
            conn.scalar(
                text("""
            UPDATE retention_classes SET columns = ARRAY['username','display_name']
            WHERE key = 'telegram_member_names' RETURNING scope_sha256
        """)
            )
            == before
        )


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("scope_approved_by = 'fixture'", "ck_retention_approval"),
        ("first_run_confirmed_count = 0", "ck_retention_confirmation"),
        ("purged_at_column = NULL", "ck_retention_action_shape"),
        ("marker_column = 'marker'", "ck_retention_action_shape"),
        ("action = 'archive'", "ck_retention_action_shape"),
        (
            "action = 'archive', purged_at_column = NULL, "
            "first_run_confirmed_sha256 = scope_sha256, "
            "first_run_confirmed_at = now(), first_run_confirmed_by = 'fixture', "
            "first_run_confirmed_count = 0",
            "ck_retention_confirm_needs_purge",
        ),
    ],
)
def test_invalid_registry_changes_fail(
    migrator_engine: Engine, change: str, constraint: str
) -> None:
    with migrator_engine.connect() as conn, pytest.raises(IntegrityError, match=constraint):
        conn.execute(
            text(f"UPDATE retention_classes SET {change} WHERE key = :key"), {"key": PAYLOADS}
        )


async def test_payload_requires_purge_time(
    migrator_engine: Engine, seed_update: SeedUpdate
) -> None:
    row_id = await seed_update("message", cited_by="telegram_messages")
    with (
        migrator_engine.connect() as conn,
        pytest.raises(IntegrityError, match="ck_telegram_updates_payload_purged"),
    ):
        conn.execute(
            text("UPDATE telegram_updates SET payload = NULL WHERE id = :id"), {"id": row_id}
        )


def test_missing_role_names_setup_step(migrator_engine: Engine) -> None:
    spec = importlib.util.spec_from_file_location(
        "revision_0014", APP_DIR / "alembic/versions/0014_retention_engine.py"
    )
    assert spec and spec.loader
    revision = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(revision)
    with (
        migrator_engine.connect() as conn,
        pytest.raises(RuntimeError, match="make retention-role"),
    ):
        revision._check_role(conn, "pf_m6b_nonexistent_role")


@pytest.mark.usefixtures("without_php_tenant")
async def test_downgrade_refusal_is_atomic(
    migrator_engine: Engine, migration_config: Config, seed_update: SeedUpdate
) -> None:
    row_id = await seed_update("message_reaction", cited_by="moderation_actions")
    with migrator_engine.begin() as conn:
        conn.execute(
            text("""
            UPDATE telegram_updates SET payload = NULL, payload_purged_at = now() WHERE id = :id
        """),
            {"id": row_id},
        )
        count = conn.scalar(text("SELECT count(*) FROM telegram_updates WHERE payload IS NULL"))
    before = _acls(migrator_engine)
    with pytest.raises(RuntimeError, match=rf"\b{count}\b"):
        command.downgrade(migration_config, "0013")
    assert _acls(migrator_engine) == before
    with migrator_engine.connect() as conn:
        # PF-M3: a refusal rolls back the entire downgrade, including later revisions.
        head = ScriptDirectory.from_config(migration_config).get_current_head()
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == head
        assert conn.scalar(text("SELECT count(*) FROM retention_classes")) == len(CLASSES)
        assert (
            conn.scalar(
                text("""
            SELECT verdict FROM retention_telegram_update_verdicts WHERE id = :id
        """),
                {"id": row_id},
            )
            == "purged"
        )


def _payload_not_null(engine: Engine) -> bool:
    return next(
        not c["nullable"]
        for c in inspect(engine).get_columns("telegram_updates")
        if c["name"] == "payload"
    )


def _acls(engine: Engine) -> set[tuple[Any, ...]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text("""
            WITH grants AS (
                SELECT NULL::text AS col, acl.*
                  FROM pg_class c CROSS JOIN LATERAL aclexplode(c.relacl) acl
                 WHERE c.oid = 'telegram_updates'::regclass
                UNION ALL
                SELECT a.attname::text, acl.*
                  FROM pg_attribute a CROSS JOIN LATERAL aclexplode(a.attacl) acl
                 WHERE a.attrelid = 'telegram_updates'::regclass
            )
            SELECT r.rolname, col, privilege_type, grantor, is_grantable
              FROM grants JOIN pg_roles r ON r.oid = grantee
             WHERE r.rolname IN ('ai_app','ai_control','ai_retention')
        """)
        )
        return {tuple(row) for row in rows}


@pytest.mark.usefixtures("without_php_tenant")
def test_forward_and_rollback(migrator_engine: Engine, migration_config: Config) -> None:
    engine = migrator_engine
    try:
        command.downgrade(migration_config, "0013")
        original = _acls(engine)
        assert _payload_not_null(engine)
        assert {(r, col, priv) for r, col, priv, *_ in original} == {
            (role, None, priv)
            for role in ROLES
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE")
        }
        command.upgrade(migration_config, "head")
        columns = {c["name"] for c in inspect(engine).get_columns("telegram_updates")}
        narrowed = _acls(engine)
        assert not _payload_not_null(engine)
        assert {g for g in narrowed if g[0] in ROLES and g[2] != "UPDATE"} == {
            g for g in original if g[0] in ROLES and g[2] != "UPDATE"
        }
        assert {(r, col) for r, col, priv, *_ in narrowed if priv == "UPDATE"} == {
            (role, col) for role in ROLES for col in columns - PROTECTED
        } | {("ai_retention", col) for col in PROTECTED}

        command.downgrade(migration_config, "0013")
        assert _acls(engine) == original
        assert _payload_not_null(engine)
        with engine.connect() as conn:
            for name in (
                "retention_classes",
                "purge_events",
                "retention_telegram_update_verdicts",
                "ix_telegram_messages_source_update",
            ):
                assert conn.scalar(text("SELECT to_regclass(:name)"), {"name": name}) is None
            assert not conn.scalar(
                text("""
                SELECT count(*) FROM pg_proc WHERE pronamespace = 'public'::regnamespace
                AND proname IN ('purge_content', 'retention_dry_run', 'retention_scope_sha256')
            """)
            )
            assert not conn.scalar(
                text("""
                SELECT count(*) FROM (
                    SELECT acl.grantee FROM pg_class c, aclexplode(c.relacl) acl
                    UNION ALL
                    SELECT acl.grantee FROM pg_attribute a, aclexplode(a.attacl) acl
                ) acl WHERE grantee = 'ai_retention'::regrole
            """)
            )
            assert not conn.scalar(
                text("""
                SELECT count(*) FROM pg_constraint WHERE conrelid = 'telegram_updates'::regclass
                  AND conname = 'ck_telegram_updates_payload_purged'
            """)
            )
    finally:
        command.upgrade(migration_config, "head")
    assert _acls(engine) == narrowed
