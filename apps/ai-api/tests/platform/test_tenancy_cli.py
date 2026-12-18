"""Run the CLI against PostgreSQL with each command inside a savepoint."""

import json
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from app.scripts import tenancy
from sqlalchemy import Connection, text

CREATE = ["create-tenant", "--slug", "cli-test", "--name", "CLI Test"]


@pytest.fixture(autouse=True)
def command_transaction(migrator: Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    @contextmanager
    def transaction() -> Iterator[Connection]:
        with migrator.begin_nested():
            yield migrator

    monkeypatch.setattr(tenancy, "_transaction", transaction)


def test_real_refusal(capsys: pytest.CaptureFixture[str]) -> None:
    assert tenancy.main(CREATE) == 1
    out, err = capsys.readouterr()
    assert not out
    assert "tenant_rls_missing:" in err and "tenant_memberships" in err
    assert "CLI Test" not in err


def test_create_repeat_and_status(migrator: Connection, capsys: pytest.CaptureFixture[str]) -> None:
    def run(args: list[str]) -> dict[str, int | None]:
        assert tenancy.main(args) == 0
        out, err = capsys.readouterr()
        assert "CLI Test" not in out + err and "cli-test" not in out + err
        return json.loads(out)

    created = run([*CREATE, "--synthetic"])
    assert run([*CREATE, "--synthetic"]) == created
    tenant = created["tenant_id"]
    assert migrator.execute(
        text("""
        SELECT id, action, metadata FROM audit_events WHERE tenant_id = :id
    """),
        {"id": tenant},
    ).one() == (created["audit_event_id"], "tenant.created", {"synthetic": True})

    for old, new in (("active", "suspended"), ("suspended", "active")):
        changed = run(["set-status", "--slug", "cli-test", "--status", new])
        assert changed["tenant_id"] == tenant
        assert run(["set-status", "--slug", "cli-test", "--status", new]) == {
            "tenant_id": tenant,
            "audit_event_id": None,
        }
        assert migrator.execute(
            text("""
            SELECT t.status, e.actor_kind, e.action, e.subject_type, e.subject_id, e.metadata
            FROM tenants t JOIN audit_events e ON t.id = e.tenant_id
            WHERE t.id = :tenant_id AND e.id = :audit_event_id
        """),
            changed,
        ).one() == (
            new,
            "system",
            "tenant.status_changed",
            "tenant",
            tenant,
            {"from": old, "to": new},
        )
    assert (
        migrator.scalar(
            text("SELECT count(*) FROM audit_events WHERE tenant_id = :id"), {"id": tenant}
        )
        == 3
    )
