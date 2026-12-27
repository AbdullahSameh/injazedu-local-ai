"""PF-M4a revision 0020: one right for one login, up, down and up again beside stored deliveries
(FR-1328, SC-1312; specs/021 data-model.md §2)."""

from __future__ import annotations

import importlib.util
import os
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, create_engine, text

from tests.integration.test_migrations import _empty_schema as _empty_schema
from tests.integration.test_migrations import test_url as test_url
from tests.platform.test_migration_0016 import _signature

REVISION = Path(__file__).parents[2] / "alembic/versions/0020_ingress_role.py"
COLUMNS = {"provider", "body_sha256", "body", "signature_ok"}
DELIVERY = """
    INSERT INTO inbound_events (provider, body_sha256, body, signature_ok)
    VALUES ('whatsapp_cloud', repeat('a', 64), '{}', true)
"""


def _rights(conn: Connection) -> set[tuple[str, str, str]]:
    """Everything the login holds in its own name, tables and columns."""
    return {
        tuple(row)
        for row in conn.execute(
            text("""
            SELECT c.relname, a.attname, x.privilege_type FROM pg_class c
              JOIN pg_attribute a ON a.attrelid = c.oid, aclexplode(a.attacl) x
             WHERE x.grantee = 'ai_ingress'::regrole
            UNION ALL
            SELECT c.relname, '', x.privilege_type FROM pg_class c, aclexplode(c.relacl) x
             WHERE x.grantee = 'ai_ingress'::regrole
            """)
        )
    }


def test_up_down_and_up_again_beside_a_delivery(test_url: str, migration_config: Config) -> None:
    engine = create_engine(test_url)
    expected = {("inbound_events", column, "INSERT") for column in COLUMNS}
    try:
        command.upgrade(migration_config, "0019")
        with engine.begin() as conn:
            conn.execute(text(DELIVERY))
        with engine.connect() as conn:
            before = _signature(conn)
            assert _rights(conn) == set()

        command.upgrade(migration_config, "0020")
        with engine.connect() as conn:
            assert _rights(conn) == expected
            after = _signature(conn)
            # A right and nothing else: no table, column, function, trigger or permission.
            assert {name for name in before if after[name] != before[name]} == {"column_privileges"}

        command.downgrade(migration_config, "0019")
        with engine.connect() as conn:
            assert _signature(conn) == before
            assert conn.scalar(text("SELECT count(*) FROM inbound_events")) == 1
        command.upgrade(migration_config, "0020")
        with engine.connect() as conn:
            assert _rights(conn) == expected
    finally:
        engine.dispose()


@pytest.fixture
def revision() -> ModuleType:
    spec = importlib.util.spec_from_file_location("revision_0020", REVISION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def conn() -> Iterator[Connection]:
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    with engine.connect() as conn:
        yield conn
    engine.dispose()


def test_the_login_is_ready(conn: Connection, revision: ModuleType) -> None:
    revision._check_role(conn)


@pytest.mark.parametrize(
    "role",
    ["nobody_like_this", "ai_retention", "ai_migrator"],
    ids=["missing", "cannot sign in and may create", "a member and may create"],
)
def test_a_role_that_may_more_is_refused(conn: Connection, revision: ModuleType, role: str) -> None:
    """The migrator cannot make roles, so the roles that exist stand in for a wrong one."""
    with pytest.raises(RuntimeError, match=r"scripts/prod/ingress-role\.sh"):
        revision._check_role(conn, role)
