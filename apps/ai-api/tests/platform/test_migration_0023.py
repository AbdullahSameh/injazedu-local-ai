"""CM-M3 revision 0023: up beside `0022`'s conversations, down to `0022` exactly, up again, and
never down over what a person decided in the inbox (FR-1657; specs/024 data-model.md §10)."""

from __future__ import annotations

from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform import inbox_rows as rows
from tests.platform.conftest import add_user
from tests.platform.messaging_rows import TABLES, one_of_each
from tests.platform.test_migration_0016 import _held
from tests.platform.test_migration_0019 import _state
from tests.platform.test_migration_0021 import _version
from tests.support.channel_rows import insert

ALL_SIX = {
    "inbox.view", "inbox.reply", "inbox.assign", "inbox.agreements", "inbox.marked_documents",
    "inbox.manage",
}  # fmt: skip


def _contents(conn: Connection) -> dict[str, list[Any]]:
    """Every row of CM-M1's tables, without the columns that `0023` adds."""
    new = "'sensitive_kind', 'marked_by_user_id', 'marked_at', 'stored_at'"
    return {
        table: list(
            conn.scalars(
                text(f"SELECT to_jsonb(t) - ARRAY[{new}] FROM {table} t ORDER BY id")
            )
        )
        for table in TABLES
    }


def _inbox(held: set[str]) -> set[str]:
    return {key for key in held if key.startswith("inbox.")}


def test_up_down_and_up_again(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0022")
        with engine.connect() as conn:
            empty = _state(conn)
        command.upgrade(migration_config, "0023")
        command.downgrade(migration_config, "0022")
        with engine.connect() as conn:
            assert _state(conn) == empty

        with engine.begin() as conn:
            user = add_user(conn, "inbox-mig")
            second = conn.scalar(
                text("SELECT create_tenant('second', 'Second', p_synthetic => true)")
            )
            one_of_each(conn, user)
            own = insert(conn, "tenant_roles", tenant_id=1, name="Made by hand")
            conn.execute(
                text("""
                INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
                VALUES (1, :r, 'alerts.view')
                """),
                {"r": own},
            )
        with engine.connect() as conn:
            before = _contents(conn)

        command.upgrade(migration_config, "0023")
        with engine.begin() as conn:
            assert _contents(conn) == before
            # D-CM-113: nobody knows when an old message was stored, and nothing pretends to.
            assert conn.scalars(text("SELECT DISTINCT stored_at FROM messages")).all() == [None]
            # The roles that come from a template, in every organisation, and no other.
            for tenant in (1, second):
                assert _inbox(_held(conn, tenant, "admin")) == ALL_SIX
                assert _inbox(_held(conn, tenant, "agent")) == {"inbox.view", "inbox.reply"}
                assert _inbox(_held(conn, tenant, "telegram_moderator")) == set()
            assert conn.scalars(
                text("SELECT capability_key FROM tenant_role_capabilities WHERE role_id = :r"),
                {"r": own},
            ).all() == ["alerts.view"]
            # On for InjazEdu only.
            assert conn.scalars(
                text("SELECT tenant_id FROM tenant_features WHERE feature_key = 'inbox'")
            ).all() == [1]
            # What one person was shown, and a question that the system took back, are no reason to
            # refuse: `0022` knows the second one itself.
            talk = rows.talk(conn, rows.add_number(conn), ago=600)
            message = rows.wrote(conn, talk)
            insert(
                conn, "conversation_reads", tenant_id=1, conversation_id=talk.conversation,
                user_id=user, last_message_id=message,
            )  # fmt: skip
            rows.replied(conn, talk, None, state="cancelled")
        with engine.connect() as conn:
            before = _contents(conn)

        command.downgrade(migration_config, "0022")
        with engine.connect() as conn:
            assert _state(conn) == empty
            assert _version(conn) == "0022"
            assert _contents(conn) == before
            assert not _inbox(_held(conn, 1, "admin"))
        command.upgrade(migration_config, "0023")
        with engine.connect() as conn:
            assert _version(conn) == "0023"
            assert _contents(conn) == before
    finally:
        engine.dispose()


def _mark(conn: Connection, talk: rows.Talk, user: int) -> None:
    conn.execute(
        text(
            "UPDATE message_attachments SET sensitive_kind = 'payment_receipt', marked_at = now(),"
            " marked_by_user_id = :u WHERE id = :a"
        ),
        {"u": user, "a": rows.sent_file(conn, talk)},
    )


USED = {
    "a marked document": _mark,
    # The mark is gone, and `0022` still does not know the word for what happened.
    "a mark taken away": lambda conn, talk, user: rows.happened(conn, talk, "mark_cleared"),
    "a reply that a person cancelled": lambda conn, talk, user: rows.replied(
        conn, talk, user, state="cancelled"
    ),
    # Asked for and refused, and yet the line about it names the class that would go.
    "a purge that was refused": lambda conn, talk, user: conn.execute(
        text("SELECT * FROM purge_content('channel_marked_files', 1)")
    ),
    "a stop taken back": lambda conn, talk, user: rows.said(
        conn, talk, "cleared", message=rows.wrote(conn, talk), recorded_by=user
    ),
}


@pytest.mark.parametrize("used", USED)
def test_down_is_refused_once_it_is_used(
    test_url: str, migration_config: Config, used: str
) -> None:
    """One row is enough, and a refused downgrade changes nothing."""
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0023")
        with engine.begin() as conn:
            talk = rows.talk(conn, rows.add_number(conn))
            USED[used](conn, talk, add_user(conn, "inbox-used"))
        with engine.connect() as conn:
            before = _state(conn), _contents(conn)
        with pytest.raises(DBAPIError, match="inbox_in_use:"):
            command.downgrade(migration_config, "0022")
        with engine.connect() as conn:
            assert _version(conn) == "0023"
            assert (_state(conn), _contents(conn)) == before
    finally:
        engine.dispose()
