"""CM-M2 revision 0022: up beside the apps and numbers of `0021`, down to `0021` exactly, up again,
and never down over what Meta has confirmed or a customer has written (FR-1560, SC-1516; specs/023
data-model.md §9)."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform.conftest import add_user
from tests.platform.messaging_rows import one_of_each
from tests.platform.test_migration_0019 import _state
from tests.platform.test_migration_0021 import _version
from tests.support import channel_rows as rows
from tests.support.channel_rows import insert

NEW_TABLES = ("meta_questions", "meta_connection_state", "meta_numbers", "meta_app_load")
CLASSES = {"channel_message_files", "channel_reply_files"}


def _old_account(conn: Connection, user: int) -> tuple[int, int]:
    """What `0021` leaves behind in development: an account that a super admin confirmed, connected
    to an own app, with a number."""
    app = rows.add_app(conn, 1)
    rows.add_address(conn, app, receiving=False)
    account = insert(
        conn, "whatsapp_accounts", tenant_id=1, waba_id="1234567", name="A", confirmed_at="now",
        confirmed_by="super_admin", confirmed_by_user_id=user,
    )  # fmt: skip
    rows.connect(conn, 1, account, app)
    number = insert(
        conn, "channel_accounts", tenant_id=1, provider="whatsapp_cloud", external_id="7654321",
        display_name="N", whatsapp_account_id=account, account_in_use=True,
    )  # fmt: skip
    return account, number


def test_up_down_and_up_again(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0021")
        with engine.connect() as conn:
            empty = _state(conn)
        command.upgrade(migration_config, "0022")
        command.downgrade(migration_config, "0021")
        with engine.connect() as conn:
            assert _state(conn) == empty

        with engine.begin() as conn:
            account, number = _old_account(conn, add_user(conn, "wa-mig"))
        command.upgrade(migration_config, "0022")
        with engine.begin() as conn:
            for table in NEW_TABLES:
                assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0
            # It stays, and gets no message any more (§9).
            assert conn.execute(
                text("SELECT confirmed_by, in_use FROM whatsapp_accounts")
            ).one() == ("super_admin", True)
            assert conn.execute(
                text("SELECT id, confirmed_at, sending_enabled FROM channel_accounts")
            ).one() == (number, None, False)
            assert conn.scalar(
                text(
                    "SELECT reason FROM resolve_delivery_part('whatsapp_cloud',"
                    " (SELECT id FROM meta_apps), '1234567', '7654321')"
                )
            ) == "unknown_account"
            classes = conn.execute(
                text("SELECT * FROM retention_classes WHERE key = ANY (:k)"), {"k": [*CLASSES]}
            ).all()
            assert {row.key for row in classes} == CLASSES
            # They count, and nothing is approved.
            assert {(row.action, row.scope_approved_at) for row in classes} == {("archive", None)}
            # A question, a list and a state alone are no reason to refuse.
            rows.list_number(conn, 1, account, "7654321")
            insert(
                conn, "meta_questions", tenant_id=1, kind="connection",
                connection_id=conn.scalar(text("SELECT id FROM whatsapp_connections")),
            )  # fmt: skip

        command.downgrade(migration_config, "0021")
        with engine.connect() as conn:
            assert _state(conn) == empty
            assert _version(conn) == "0021"
            assert conn.scalar(text("SELECT id FROM channel_accounts")) == number
        command.upgrade(migration_config, "0022")
        with engine.connect() as conn:
            assert _version(conn) == "0022"
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "kept", ["whatsapp_accounts", "messages", "outbound_messages", "contact_consents"]
)
def test_down_is_refused_once_it_is_used(
    test_url: str, migration_config: Config, kept: str
) -> None:
    """One row is enough, and a refused downgrade changes nothing."""
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0022")
        with engine.begin() as conn:
            if kept == "whatsapp_accounts":
                rows.add_waba(conn, 1)
            else:
                one_of_each(conn, add_user(conn, "agent"))
                conn.execute(text("UPDATE outbound_messages SET reply_to_message_id = NULL"))
                for table in ("message_attachments", "message_status_events", "policy_decisions"):
                    conn.execute(text(f"DELETE FROM {table}"))
                for table in {"messages", "outbound_messages"} - {kept}:
                    conn.execute(text(f"DELETE FROM {table}"))
                if kept == "contact_consents":  # The one source that `0021` does not know.
                    conn.execute(text("UPDATE contact_consents SET source = 'channel_setting'"))
            assert conn.scalar(text(f"SELECT count(*) FROM {kept}")) == 1
        with engine.connect() as conn:
            before = _state(conn)
        with pytest.raises(DBAPIError, match="channel_in_use:"):
            command.downgrade(migration_config, "0021")
        with engine.connect() as conn:
            assert _version(conn) == "0022"
            assert _state(conn) == before
    finally:
        engine.dispose()
