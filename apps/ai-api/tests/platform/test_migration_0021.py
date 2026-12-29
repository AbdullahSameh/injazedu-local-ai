"""PF-M4b revision 0021: up beside a number and a delivery of `0020`'s shape, down to `0020`
exactly, up again, and never down over somebody's settings (FR-1441, SC-1413; specs/022
data-model.md §9)."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform.test_migration_0016 import _held
from tests.platform.test_migration_0019 import _state
from tests.support import channel_rows as rows

OLD_NUMBER = """
    INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name)
    VALUES (1, :p, '1', 'Old') RETURNING id
"""
OLD_DELIVERY = """
    INSERT INTO inbound_events (provider, body_sha256, body, signature_ok)
    VALUES ('whatsapp_cloud', repeat('a', 64), '{}', true) RETURNING id
"""
NEW_TABLES = (
    "meta_apps", "meta_app_access", "whatsapp_accounts", "channel_tokens", "whatsapp_connections",
    "webhook_addresses", "webhook_address_status", "vault_keys", "vault_secrets", "vault_sealed",
    "vault_checks", "inbound_event_parts",
)  # fmt: skip


def _version(conn: Connection) -> str | None:
    return conn.scalar(text("SELECT version_num FROM alembic_version"))


def test_up_down_and_up_again(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0020")
        with engine.begin() as conn:
            second = conn.scalar(
                text("SELECT create_tenant('second', 'Second', p_synthetic => true)")
            )
            conn.execute(text(OLD_NUMBER), {"p": "whatsapp_cloud"})
        with engine.connect() as conn:
            before = _state(conn)

        command.upgrade(migration_config, "0021")
        with engine.connect() as conn:
            for table in NEW_TABLES:
                assert conn.scalar(text(f"SELECT count(*) FROM {table}")) == 0
            for tenant in (1, second):
                assert "channels.manage" in _held(conn, tenant, "admin")
                assert "channels.manage" not in _held(conn, tenant, "agent")
            # On for InjazEdu only (FR-1438).
            assert conn.scalars(
                text("SELECT tenant_id FROM tenant_features WHERE feature_key = 'channels'")
            ).all() == [1]
            # The old number stays, and counts for nobody until it has a confirmed account.
            assert conn.execute(
                text("SELECT account_in_use, whatsapp_account_id FROM channel_accounts")
            ).all() == [(False, None)]
        # A key and a number alone are no reason to refuse: the files of the keys stay (§9).
        with engine.begin() as conn:
            rows.add_key(conn, rows.TestKey("ingress"))

        command.downgrade(migration_config, "0020")
        with engine.connect() as conn:
            assert _state(conn) == before
            assert _version(conn) == "0020"
        command.upgrade(migration_config, "0021")
        with engine.connect() as conn:
            assert _version(conn) == "0021"
    finally:
        engine.dispose()


def test_a_delivery_of_before_stays_valid(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0020")
        with engine.begin() as conn:
            event = conn.scalar(text(OLD_DELIVERY))
        command.upgrade(migration_config, "0021")
        with engine.begin() as conn:
            row = conn.execute(text("SELECT * FROM inbound_events WHERE id = :e"), {"e": event})
            old = row.one()
            assert (old.state, old.app_id, old.address_id, old.parts_expected) == (
                "pending", None, None, None,
            )  # fmt: skip
            assert old.unowned_reasons == []
            conn.execute(text("SELECT settle_inbound_event(:e)"), {"e": event})
            assert conn.scalar(text("SELECT state FROM inbound_events")) == "pending"
    finally:
        engine.dispose()


@pytest.mark.parametrize("kept", ["meta_apps", "whatsapp_accounts", "inbound_events"])
def test_down_is_refused_once_it_is_used(
    test_url: str, migration_config: Config, kept: str
) -> None:
    """One row is enough, and a refused downgrade changes nothing."""
    engine = create_engine(test_url)
    try:
        command.upgrade(migration_config, "0021")
        with engine.begin() as conn:
            match kept:
                case "meta_apps":
                    rows.add_app(conn)
                case "whatsapp_accounts":
                    rows.add_waba(conn, 1, confirmed=False)
                case _:
                    conn.execute(text(OLD_DELIVERY))
        with engine.connect() as conn:
            before = _state(conn)
        with pytest.raises(DBAPIError, match="channels_in_use:"):
            command.downgrade(migration_config, "0020")
        with engine.connect() as conn:
            assert _version(conn) == "0021"
            assert _state(conn) == before
    finally:
        engine.dispose()
