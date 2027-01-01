"""The leakage suite's application layer, Python side (PF-M3 FR-831, SC-807, G3; multi-tenant §13
items 2, 4, 6, 7 and 8). Tenant 1 never reaches a synthetic tenant 2.

Database fixtures live in the migrator's open transaction and roll back when the fixture closes the
connection. Item 3 (panel addresses and Livewire actions) is in
`tests/Feature/LeakageApplicationTest.php`.

G3: each later milestone that adds an actor, a Redis key or a file path adds its case here.
"""

import json
import logging
import posixpath
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import pytest
from app.application.platform.tenancy import TenantSubjectMismatch, load_tenant_subject
from app.domain.platform.media import media_key, upload_key
from app.domain.platform.tenancy import TenantId, tenant_key, tenant_path
from app.infrastructure.logging import JsonFormatter
from app.infrastructure.media_store import LocalMediaStore, LocalUploads
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

from tests.platform.conftest import add_user
from tests.platform.labelling_rows import LABEL, SAMPLE, STRATUM, insert, ready_round
from tests.platform.messaging_rows import one_of_each
from tests.support import channel_rows

ONE = TenantId(1)


@dataclass(frozen=True)
class Mirror:
    """One subject of each allowlisted table per tenant, keyed by tenant id."""

    two: TenantId
    membership: dict[int, int]
    role_permission: dict[int, int]
    audit_event: dict[int, int]


@pytest.fixture
def mirror(migrator: Connection) -> Mirror:
    two = TenantId(
        migrator.scalar(text("SELECT create_tenant('leak-app-two', 'Two', 'ar', 'UTC', true)"))
    )
    membership, role_permission, audit_event = {}, {}, {}
    for tenant in (ONE, two):
        user = add_user(migrator, f"leak-app-{tenant}")
        membership[tenant] = migrator.scalar(
            text("""
                -- Amended by PF-M3.1 (2026-12-20), FR-953 and B1: a membership carries role_id.
                INSERT INTO tenant_memberships (tenant_id, user_id, role_id)
                SELECT :t, :u, id FROM tenant_roles WHERE tenant_id = :t AND template = 'agent'
                RETURNING id
            """),
            {"t": tenant, "u": user},
        )
        # Amended by PF-M3.1 (2026-12-20), FR-953: create_tenant() no longer writes the legacy
        # table, so this fixture gives the new tenant its own row.
        role_permission[tenant] = migrator.scalar(
            text("""
                INSERT INTO tenant_role_permissions (tenant_id, capability_key, role, granted)
                VALUES (:t, 'members.manage', 'admin', true)
                ON CONFLICT (tenant_id, capability_key, role) DO UPDATE SET granted = true
                RETURNING id
            """),
            {"t": tenant},
        )
        audit_event[tenant] = migrator.scalar(
            text("""
                INSERT INTO audit_events (tenant_id, actor_kind, action, subject_type, subject_id)
                VALUES (:t, 'system', 'membership.created', 'membership', :m) RETURNING id
            """),
            {"t": tenant, "m": membership[tenant]},
        )
    assert all(None not in ids.values() for ids in (role_permission, audit_event))
    return Mirror(two, membership, role_permission, audit_event)


# Item 2 — composite foreign keys.


def test_a_composite_foreign_key_refuses_the_other_tenants_parent(
    migrator: Connection, mirror: Mirror
) -> None:
    migrator.execute(
        text("""
            CREATE TABLE leak_parent (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                tenant_id bigint NOT NULL REFERENCES tenants(id),
                UNIQUE (tenant_id, id)
            )
        """)
    )
    migrator.execute(
        text("""
            CREATE TABLE leak_child (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                tenant_id bigint NOT NULL REFERENCES tenants(id),
                parent_id bigint NOT NULL,
                UNIQUE (tenant_id, id),
                FOREIGN KEY (tenant_id, parent_id) REFERENCES leak_parent (tenant_id, id)
            )
        """)
    )
    parent_two = migrator.scalar(
        text("INSERT INTO leak_parent (tenant_id) VALUES (:t) RETURNING id"), {"t": mirror.two}
    )
    insert_child = text("INSERT INTO leak_child (tenant_id, parent_id) VALUES (:t, :p)")

    with pytest.raises(IntegrityError, match="leak_child_tenant_id_parent_id_fkey"):
        with migrator.begin_nested():
            migrator.execute(insert_child, {"t": ONE, "p": parent_two})

    migrator.execute(insert_child, {"t": mirror.two, "p": parent_two})


def test_a_label_round_never_holds_the_other_tenants_rows(
    migrator: Connection, mirror: Mirror
) -> None:
    """Added by DE-M1a (2026-12-25), G3. The actor's own case, `draw_label_rounds` for another
    tenant, is in `tests/labelling/test_rounds.py`, because the draw commits."""
    user = add_user(migrator, "leak-labels")
    round_one, stratum_one = ready_round(migrator, user, tenant=ONE)
    round_two, stratum_two = ready_round(migrator, user, tenant=mirror.two)
    sample_two = insert(
        migrator, "label_samples", SAMPLE, tenant_id=mirror.two, round_id=round_two,
        stratum_id=stratum_two,
    )  # fmt: skip

    for table, base, parents in (
        ("label_strata", {**STRATUM, "week": "2"}, {"round_id": round_two}),
        ("label_samples", SAMPLE, {"round_id": round_two, "stratum_id": stratum_two}),
        ("label_samples", SAMPLE, {"round_id": round_one, "stratum_id": stratum_two}),
        ("label_samples", SAMPLE, {"round_id": round_two, "stratum_id": stratum_one}),
        ("decision_labels", LABEL, {"sample_id": sample_two, "labeller_user_id": user}),
    ):
        with pytest.raises(IntegrityError, match="_fkey"):
            with migrator.begin_nested():
                insert(migrator, table, base, tenant_id=ONE, **parents)


def test_the_messaging_views_keep_the_organisations_apart(
    migrator: Connection, mirror: Mirror
) -> None:
    """Added by CM-M1 (2026-12-26), G3. Its foreign keys, functions and tasks have their own cases:
    `tests/platform/test_messaging_constraints.py` (every key), and in `tests/communication/`
    `test_functions.py`, `test_processing.py`, `test_sending.py`, `test_statuses.py` and
    `test_dispatch_outbound.py`, because the tasks commit."""
    rows = {
        tenant: one_of_each(
            migrator, add_user(migrator, f"leak-cm-{tenant}"), tenant=tenant, tag=f"leak{tenant}"
        )
        for tenant in (ONE, mirror.two)
    }
    for view, column, table in (
        ("channel_thread_window", "thread_id", "channel_threads"),
        ("contact_consent_current", "contact_id", "contacts"),
        ("conversation_timing", "conversation_id", "conversations"),
    ):
        found = migrator.execute(text(f"SELECT tenant_id, {column} FROM {view}")).tuples().all()
        assert sorted(found) == sorted((t, row.ids[table]) for t, row in rows.items()), view


def test_a_delivery_and_its_app_keep_the_organisations_apart(
    migrator: Connection, mirror: Mirror
) -> None:
    """Added by PF-M4b (2026-12-28), G3. The actor `process_inbound_part` commits, so its forged
    pairs are in `tests/communication/test_processing.py`, a shared delivery in
    `test_resolve_delivery_part.py` and `test_unowned_deliveries.py` there, and every foreign key in
    `tests/platform/test_channel_constraints.py`."""
    app = channel_rows.add_app(migrator)
    event = migrator.scalar(
        text("""
        INSERT INTO inbound_events (provider, app_id, signature_ok, body, body_sha256)
        VALUES ('whatsapp_cloud', :a, true, '{}', repeat('ab', 32)) RETURNING id
        """),
        {"a": app},
    )
    numbers: dict[int, int] = {}
    parts: dict[int, int] = {}
    tokens: dict[int, int] = {}
    for tenant in (ONE, mirror.two):
        channel_rows.give(migrator, tenant, app)
        waba = channel_rows.add_waba(migrator, tenant)
        numbers[tenant] = channel_rows.add_number(migrator, tenant, waba)
        token = channel_rows.add_token(migrator, tenant, app)
        tokens[tenant] = insert_secret(migrator, tenant, token)
        channel_rows.connect(migrator, tenant, waba, app, token=token)
        parts[tenant] = channel_rows.insert(
            migrator, "inbound_event_parts", tenant_id=tenant, event_id=event,
            business_account=str(tenant), account=str(tenant),
        )  # fmt: skip

    ready = migrator.execute(
        text("""
        SELECT tenant_id, channel_account_id, token_secret_id FROM channel_readiness
        WHERE channel_account_id = ANY(:ids)
        """),
        {"ids": list(numbers.values())},
    ).tuples()
    assert sorted(ready) == sorted((t, numbers[t], tokens[t]) for t in numbers)
    for tenant, other in ((ONE, mirror.two), (mirror.two, ONE)):
        assert _actor_loads(migrator, "inbound_event_parts", tenant, parts[tenant]) == parts[tenant]
        with pytest.raises(TenantSubjectMismatch):
            _actor_loads(migrator, "inbound_event_parts", tenant, parts[other])
        # One place of a delivery belongs to one organisation, in the whole system (Delivery N4).
        with (
            pytest.raises(IntegrityError, match="uq_inbound_event_part"),
            migrator.begin_nested(),
        ):
            channel_rows.insert(
                migrator, "inbound_event_parts", tenant_id=tenant, event_id=event,
                business_account=str(other), account=str(other),
            )  # fmt: skip


def test_what_meta_says_and_every_file_keep_the_organisations_apart(
    migrator: Connection, mirror: Mirror, tmp_path: Path
) -> None:
    """Added by CM-M2 (2026-12-30), G3. The actors commit, so their forged pairs are in
    `tests/communication/`: `ask_meta` in `test_meta_questions.py`, `fetch_file` in
    `test_files_in.py`, `upload_reply_file` in `test_reply_files.py`; two organisations with one
    app or one person in `test_blocked_by_meta.py`, `test_token_renewal.py`,
    `test_templates_sync.py` and `test_stop_and_start.py`; every foreign key in
    `tests/platform/test_whatsapp_constraints.py`."""
    app = channel_rows.add_app(migrator)
    questions: dict[int, int] = {}
    blocked: dict[int, bool] = {}
    for tenant in (ONE, mirror.two):
        channel_rows.give(migrator, tenant, app)
        to = channel_rows.connected(migrator, tenant, app=app)
        channel_rows.confirm(migrator, to.account)
        number = channel_rows.add_number(migrator, tenant, to.account)
        questions[tenant] = channel_rows.insert(
            migrator, "meta_questions", tenant_id=tenant, connection_id=to.connection,
            kind="templates",
        )  # fmt: skip
        # Meta blocks the second one only.
        reason = None if tenant == ONE else "account_restricted"
        channel_rows.answer(
            migrator, to, blocked_reason=reason, blocked_since=reason and datetime.now(UTC)
        )
        blocked[tenant] = migrator.scalar(
            text("SELECT account_blocked FROM channel_readiness WHERE channel_account_id = :n"),
            {"n": number},
        )
    assert blocked == {ONE: False, mirror.two: True}
    for tenant, other in ((ONE, mirror.two), (mirror.two, ONE)):
        load = partial(_actor_loads, migrator, "meta_questions", tenant)
        assert load(questions[tenant]) == questions[tenant]
        with pytest.raises(TenantSubjectMismatch):
            load(questions[other])

    # The same content of two organisations is two files, and neither store opens the other's.
    sha256 = "ab" * 32
    assert len({key(t, sha256) for key in (media_key, upload_key) for t in (ONE, mirror.two)}) == 4
    for key in (media_key, upload_key):
        path = tmp_path / key(mirror.two, sha256)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"theirs")
    assert LocalUploads(tmp_path).open(mirror.two, sha256).read() == b"theirs"
    with pytest.raises(FileNotFoundError):
        LocalUploads(tmp_path).open(ONE, sha256)
    with pytest.raises((FileNotFoundError, ValueError)):
        LocalMediaStore(tmp_path).open(ONE, media_key(mirror.two, sha256))


def insert_secret(conn: Connection, tenant: int, token: int) -> int:
    for reader in channel_rows.TEST_READERS:
        channel_rows.add_key(conn, channel_rows.TestKey(reader))
    return channel_rows.add_secret(conn, "access_token", "t", token=token, tenant=tenant)


# Item 4 — an actor given a mismatched (tenant_id, id) pair.


def _actor_loads(conn: Connection, table: str, tenant_id: TenantId, subject_id: int) -> int:
    """The shape every tenant-scoped actor takes (C2): load by the pair, then act."""
    return load_tenant_subject(conn, table, tenant_id, subject_id)["id"]


@pytest.mark.parametrize("table", ["tenant_memberships", "tenant_role_permissions", "audit_events"])
def test_an_actor_given_a_forged_pair_is_refused(
    migrator: Connection, mirror: Mirror, table: str
) -> None:
    subjects = {
        "tenant_memberships": mirror.membership,
        "tenant_role_permissions": mirror.role_permission,
        "audit_events": mirror.audit_event,
    }[table]

    for tenant, other in ((ONE, mirror.two), (mirror.two, ONE)):
        assert _actor_loads(migrator, table, tenant, subjects[tenant]) == subjects[tenant]
        with pytest.raises(TenantSubjectMismatch):
            _actor_loads(migrator, table, tenant, subjects[other])


# Item 6 — Redis key names.


@pytest.mark.parametrize("parts", [("queue",), ("conversation", "42"), ("rate", "send", "7")])
def test_keys_never_collide_across_tenants(parts: tuple[str, ...]) -> None:
    keys = {tenant: tenant_key(TenantId(tenant), *parts) for tenant in (1, 2, 12)}
    assert len(set(keys.values())) == 3
    for tenant, key in keys.items():
        assert key.startswith(f"t:{tenant}:")
        assert not any(key.startswith(f"t:{other}:") for other in keys if other != tenant)


@pytest.mark.parametrize("tenant_id", [None, 0, -2, "1", True, 1.0])
def test_no_key_or_path_without_a_tenant(tenant_id: object) -> None:
    for build in (tenant_key, tenant_path):
        with pytest.raises(ValueError):
            build(tenant_id, "x")  # type: ignore[arg-type]


@pytest.mark.parametrize("forged", ["2:queue", "t:2:queue", ""])
def test_a_part_cannot_forge_another_tenants_key(forged: str) -> None:
    with pytest.raises(ValueError):
        tenant_key(ONE, forged)


# Item 7 — file paths.


@pytest.mark.parametrize("parts", [("..", "2", "f.pdf"), ("../2/f.pdf",), ("a/../../2",), ("/2",)])
def test_a_path_cannot_climb_into_another_tenant(parts: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        tenant_path(ONE, *parts)


@pytest.mark.parametrize("parts", [("f.pdf",), ("2", "f.pdf"), (".", "x"), ("v1.2", "x")])
def test_tenant_ones_paths_resolve_inside_its_own_prefix(
    tmp_path: Path, parts: tuple[str, ...]
) -> None:
    built = tenant_path(ONE, *parts)
    assert posixpath.normpath(built).startswith("tenants/1/")
    resolved = (tmp_path / built).resolve()
    assert resolved.is_relative_to((tmp_path / "tenants" / "1").resolve())
    for other in (2, 12):
        assert not resolved.is_relative_to((tmp_path / "tenants" / str(other)).resolve())


# Item 8 — log lines.


@pytest.fixture
def helper_log(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> Iterator[pytest.LogCaptureFixture]:
    # Alembic's fileConfig disables existing loggers and replaces pytest's root handler.
    log = logging.getLogger(load_tenant_subject.__module__)
    monkeypatch.setattr(log, "disabled", False)
    monkeypatch.setattr(log, "propagate", False)
    monkeypatch.setattr(log, "handlers", [caplog.handler])
    caplog.set_level(logging.DEBUG, logger=log.name)
    yield caplog


def test_log_lines_carry_the_tenant_and_nothing_of_the_other(
    migrator: Connection, mirror: Mirror, helper_log: pytest.LogCaptureFixture
) -> None:
    forged = mirror.membership[mirror.two]
    _actor_loads(migrator, "tenant_memberships", ONE, mirror.membership[ONE])
    with pytest.raises(TenantSubjectMismatch):
        _actor_loads(migrator, "tenant_memberships", ONE, forged)

    # The formatter's whitelist drops any other key, so tenant 2's row cannot reach the line.
    (record,) = helper_log.records
    payload = json.loads(JsonFormatter().format(record))
    assert {k: v for k, v in payload.items() if k != "timestamp"} == {
        "level": "WARNING",
        "logger": load_tenant_subject.__module__,
        "message": "tenant_subject_mismatch",
        "tenant_id": ONE,
        "item_id": forged,
    }
