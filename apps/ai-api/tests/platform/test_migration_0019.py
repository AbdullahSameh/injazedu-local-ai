"""CM-M1 revision 0019: up beside real-shaped data, down to 0018, up again, and never down over a
customer's data (FR-1236, SC-1212; specs/020 data-model.md §10)."""

from __future__ import annotations

from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform.conftest import add_user
from tests.platform.messaging_rows import TABLES, insert, one_of_each
from tests.platform.test_migration_0016 import _signature


def _state(conn: Connection) -> tuple[Any, ...]:
    """The schema with its rights and functions, and the registry."""
    classes = conn.execute(
        text(
            "SELECT to_jsonb(c) - 'created_at' - 'enabled_at' FROM retention_classes c ORDER BY key"
        )
    )
    return _signature(conn), [row[0] for row in classes]


def test_up_down_and_up_again(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0018")
        with engine.begin() as conn:
            user = add_user(conn, "agent")
            second = conn.scalar(
                text("SELECT create_tenant('second', 'Second', p_synthetic => true)")
            )
        with engine.connect() as conn:
            before = _state(conn)

        command.upgrade(migration_config, "0019")
        with engine.connect() as conn:
            for table in TABLES:
                assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0
            # Nothing is approved, and the bodies are not even switched on (EC-9).
            rows = conn.execute(text("SELECT * FROM retention_classes")).all()
            assert len(rows) == 9
            assert all(row.scope_approved_at is None for row in rows)
            assert {row.key for row in rows if row.enabled_at is None} == {
                "inbound_event_bodies", "telegram_update_payloads",
            }  # fmt: skip
        # Everything but a customer's data may go: an account, a label, a saved answer.
        with engine.begin() as conn:
            for tenant in (1, second):
                insert(
                    conn, "channel_accounts", tenant_id=tenant, provider="messenger",
                    external_id=str(tenant), display_name="A",
                )  # fmt: skip
                insert(conn, "labels", tenant_id=tenant, name="L", color="red")

        command.downgrade(migration_config, "0018")
        with engine.connect() as conn:
            assert _state(conn) == before
        command.upgrade(migration_config, "0019")
        with engine.begin() as conn:
            one_of_each(conn, user, tenant=second)
            for table in ("policy_decisions", "message_status_events", "conversation_labels"):
                assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize("kept", ["messages", "contact_consents", "inbound_events", "purge_events"])
def test_a_customers_data_keeps_the_revision_in_place(
    test_url: str, migration_config: Config, kept: str
) -> None:
    """EC-13. One row is enough, and a refused downgrade changes nothing."""
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0019")
        with engine.begin() as conn:
            if kept == "purge_events":
                conn.execute(text("SELECT * FROM purge_content('inbound_event_bodies', 1)"))
            else:
                one_of_each(conn, add_user(conn, "agent"))
                conn.execute(text("UPDATE outbound_messages SET reply_to_message_id = NULL"))
                conn.execute(text("DELETE FROM message_attachments"))
                conn.execute(text("UPDATE messages SET inbound_event_id = NULL"))
                for table in {"messages", "contact_consents", "inbound_events"} - {kept}:
                    conn.execute(text(f"DELETE FROM {table}"))
            assert conn.scalar(text(f"SELECT count(*) FROM {kept}")) == 1
        with engine.connect() as conn:
            before = _state(conn)
        with pytest.raises(DBAPIError, match="customer_data_exist:"):
            command.downgrade(migration_config, "0018")
        with engine.connect() as conn:
            assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0019"
            assert _state(conn) == before
    finally:
        engine.dispose()
