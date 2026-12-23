"""PF-M3 C1–C3. The commit test changes no rows. All fixture data rolls back."""

import json
import logging

import pytest
from app.application.platform.tenancy import (
    TENANT_SETTING,
    TenantSubjectMismatch,
    load_tenant_subject,
    tenant_transaction,
)
from app.domain.platform.tenancy import TenantId, tenant_key, tenant_path
from app.infrastructure.logging import JsonFormatter
from sqlalchemy import Connection, event, text

from tests.platform.conftest import add_user


def test_tenant_key() -> None:
    assert tenant_key(TenantId(1), "x", "y") == "t:1:x:y"


def test_tenant_path() -> None:
    assert tenant_path(TenantId(1), "a", "b.pdf") == "tenants/1/a/b.pdf"


@pytest.mark.parametrize("build", [tenant_key, tenant_path])
@pytest.mark.parametrize("parts", [(), ("",), ("a", ""), ("..",), ("a/b",), ("a:b",)])
def test_invalid_parts(build, parts: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        build(TenantId(1), *parts)


@pytest.mark.parametrize("build", [tenant_key, tenant_path])
@pytest.mark.parametrize("tenant_id", [0, -1])
def test_invalid_tenant_id(build, tenant_id: int) -> None:
    with pytest.raises(ValueError):
        build(TenantId(tenant_id), "x")


def _context(conn: Connection) -> str | None:
    return conn.scalar(text("SELECT current_setting(:key, true)"), {"key": TENANT_SETTING})


def test_context_after_commit(migrator: Connection) -> None:
    migrator.rollback()  # End the fixture's login probe. No row changes in this transaction.
    with tenant_transaction(migrator, TenantId(1)):
        assert _context(migrator) == "1"
    assert not migrator.in_transaction()
    assert _context(migrator) in (None, "")


def test_context_after_rollback(migrator: Connection) -> None:
    migrator.rollback()
    with pytest.raises(ValueError, match="rollback"):
        with tenant_transaction(migrator, TenantId(1)):
            assert _context(migrator) == "1"
            raise ValueError("rollback")
    assert not migrator.in_transaction()
    assert _context(migrator) in (None, "")


def test_inherited_context_is_refused(migrator: Connection) -> None:
    migrator.rollback()

    # Start dirty without committing a session setting on the fixture connection.
    @event.listens_for(migrator, "begin", once=True)
    def inherit_context(conn: Connection) -> None:
        conn.execute(text("SELECT set_config(:key, '2', false)"), {"key": TENANT_SETTING})

    with pytest.raises(RuntimeError, match="context"):
        with tenant_transaction(migrator, TenantId(1)):
            pytest.fail("ran work with an inherited tenant context")
    assert _context(migrator) in (None, "")


def test_subject_pair_and_ids_only_log(
    migrator: Connection, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = migrator.scalar(text("SELECT create_tenant('subject-test', 'Test', 'ar', 'UTC', true)"))
    user = add_user(migrator, "subject-test")
    membership = migrator.scalar(
        text("""
            INSERT INTO tenant_memberships (tenant_id, user_id, role_id)
            SELECT 1, :user, id FROM tenant_roles WHERE tenant_id = 1 AND template = 'agent'
            RETURNING id
        """),
        {"user": user},
    )
    row = load_tenant_subject(migrator, "tenant_memberships", TenantId(1), membership)
    assert (row["id"], row["tenant_id"], row["user_id"]) == (membership, 1, user)

    # Alembic's fileConfig disables existing loggers and replaces pytest's root handler.
    log = logging.getLogger(load_tenant_subject.__module__)
    monkeypatch.setattr(log, "disabled", False)
    monkeypatch.setattr(log, "propagate", False)
    monkeypatch.setattr(log, "handlers", [caplog.handler])
    caplog.set_level(logging.WARNING, logger=log.name)
    for subject in (membership, -1):
        caplog.clear()
        with pytest.raises(TenantSubjectMismatch):
            load_tenant_subject(migrator, "tenant_memberships", other, subject)
        (record,) = caplog.records
        payload = json.loads(JsonFormatter().format(record))
        assert payload["tenant_id"] == other and payload["item_id"] == subject
        assert payload["message"] == "tenant_subject_mismatch"
        assert set(payload) == {"timestamp", "level", "logger", "message", "tenant_id", "item_id"}


@pytest.mark.parametrize("table", ["users", "tenant_memberships WHERE true --"])
def test_subject_table_must_be_allowlisted(migrator: Connection, table: str) -> None:
    with pytest.raises(ValueError):
        load_tenant_subject(migrator, table, TenantId(1), 1)
