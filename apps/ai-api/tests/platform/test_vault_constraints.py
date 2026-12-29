"""What the vault's tables refuse (FR-1412, FR-1418, SC-1408; specs/022 data-model.md §3,
contracts/vault.md N4), as the migrator, whom no privilege stops."""

from __future__ import annotations

import os
from collections.abc import Iterator
from threading import Thread
from typing import Any

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.support import channel_rows as rows
from tests.support.channel_rows import TestKey

NEW = """
    INSERT INTO vault_secrets (tenant_id, kind, app_id, address_id, token_id, fingerprint)
    VALUES (:tenant, :kind, :app, :address, :token, 'aaaaaaaa') RETURNING id
"""


@pytest.fixture
def mine(migrator: Connection) -> dict[str, int]:
    """An own app of organisation 1 with its address and a token's place."""
    app = rows.add_app(migrator, 1)
    return {
        "app": app,
        "address": rows.add_address(migrator, app)[0],
        "token": rows.add_token(migrator, 1, app),
    }


def _refused(
    conn: Connection, error_type: type[Exception], name: str, sql: str, **values: Any
) -> None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql), values)
    assert isinstance(error.value.orig, error_type), error.value.orig
    assert name in str(error.value.orig)


def _set(conn: Connection, secret: int, change: str) -> None:
    conn.execute(text(f"UPDATE vault_secrets SET {change} WHERE id = :id"), {"id": secret})


# --- What a secret belongs to ---


@pytest.mark.parametrize("kind", ["app_secret", "verify_token", "access_token"])
def test_the_subject_fits_the_kind(migrator: Connection, mine: dict[str, int], kind: str) -> None:
    right = {"app_secret": "app", "verify_token": "address", "access_token": "token"}[kind]
    empty = {"tenant": 1, "kind": kind, "app": None, "address": None, "token": None}
    others = [name for name in mine if name != right]
    for subjects in ([], *([one] for one in others), *([right, one] for one in others), list(mine)):
        values = empty | {name: mine[name] for name in subjects}
        _refused(migrator, CheckViolation, "vault_secret", NEW, **values)
    migrator.execute(text(NEW), empty | {right: mine[right]})


def test_a_secret_belongs_to_the_owner_of_its_subject(
    migrator: Connection, mine: dict[str, int]
) -> None:
    """Otherwise two values could be current for one app."""
    two = migrator.scalar(text("SELECT create_tenant('va-two', 'Two', 'ar', 'UTC', true)"))
    shared = rows.add_app(migrator)
    rows.give(migrator, 1, shared)
    dedicated, _ = rows.add_address(migrator, shared, tenant=1)
    main, _ = rows.add_address(migrator, shared)
    subject = {"kind": "app_secret", "app": None, "address": None, "token": None}
    for tenant, values in (
        (None, {"app": mine["app"]}),
        (two, {"app": mine["app"]}),
        (1, {"app": shared}),
        (1, {"kind": "verify_token", "address": main}),
        (None, {"kind": "verify_token", "address": dedicated}),
    ):
        _refused(
            migrator, CheckViolation, "vault_secret_owner", NEW,
            **(subject | values | {"tenant": tenant}),
        )  # fmt: skip
    _refused(
        migrator, ForeignKeyViolation, "channel_tokens", NEW,
        **(subject | {"kind": "access_token", "token": mine["token"], "tenant": two}),
    )  # fmt: skip
    rows.add_secret(migrator, "app_secret", "s", app=shared)
    rows.add_secret(migrator, "verify_token", "v", address=main)
    rows.add_secret(migrator, "verify_token", "v", address=dedicated, tenant=1)


@pytest.mark.parametrize(
    "change",
    [
        "fingerprint = 'secret!!'",
        "fingerprint = 'AAAAAAAA'",
        "expires_on = '2027-01-01'",  # Access tokens only.
        "ended_at = now()",  # Without a reason.
        "end_reason = 'revoked'",
        "end_reason = 'tired', ended_at = now()",
    ],
)
def test_a_bad_value_is_refused(migrator: Connection, mine: dict[str, int], change: str) -> None:
    secret = rows.add_secret(migrator, "app_secret", "s", app=mine["app"], tenant=1)
    _refused(
        migrator, CheckViolation, "vault_secret",
        f"UPDATE vault_secrets SET {change} WHERE id = :id", id=secret,
    )  # fmt: skip


def test_only_an_app_secret_has_a_former_value(migrator: Connection, mine: dict[str, int]) -> None:
    secret = rows.add_secret(migrator, "access_token", "t", token=mine["token"], tenant=1)
    _refused(
        migrator, CheckViolation, "ck_vault_secret_former",
        "UPDATE vault_secrets SET valid_until = now() WHERE id = :id", id=secret,
    )  # fmt: skip


# --- One current, one former, and only towards the end ---


def test_one_current_and_one_former(migrator: Connection) -> None:
    """FR-1418. A platform app has no organisation, and the rule holds all the same."""
    app = rows.add_app(migrator)
    first = rows.add_secret(migrator, "app_secret", "one", app=app)
    values = {"tenant": None, "kind": "app_secret", "app": app, "address": None, "token": None}
    _refused(migrator, UniqueViolation, "uq_vault_secret_current", NEW, **values)
    _set(migrator, first, "valid_until = now() + interval '7 days'")
    second = rows.add_secret(migrator, "app_secret", "two", app=app)
    _refused(
        migrator, UniqueViolation, "uq_vault_secret_former",
        "UPDATE vault_secrets SET valid_until = now() + interval '7 days' WHERE id = :id",
        id=second,
    )  # fmt: skip
    rows.end_secret(migrator, first, "replaced")
    _set(migrator, second, "valid_until = now() + interval '7 days'")


def test_it_can_only_end_and_only_earlier(migrator: Connection) -> None:
    secret = rows.add_secret(migrator, "app_secret", "s", app=rows.add_app(migrator))
    change = "UPDATE vault_secrets SET {} WHERE id = :id"
    late = change.format("valid_until = now() + interval '7 days 1 minute'")
    _refused(migrator, CheckViolation, "vault_secret_only_ends", late, id=secret)
    _set(migrator, secret, "valid_until = now() + interval '3 days'")
    for back in ("valid_until = NULL", "valid_until = now() + interval '4 days'"):
        _refused(
            migrator, CheckViolation, "vault_secret_only_ends", change.format(back), id=secret
        )
    _set(migrator, secret, "valid_until = now()")
    rows.end_secret(migrator, secret)
    for again in (
        "ended_at = NULL, end_reason = NULL",
        "end_reason = 'leaked'",
        "fingerprint = 'bbbbbbbb'",
    ):
        _refused(migrator, CheckViolation, "vault_secret_is_over", change.format(again), id=secret)


@pytest.mark.parametrize("values", ["now(), NULL, NULL", "NULL, now(), 'revoked'"])
def test_a_new_one_is_current(migrator: Connection, values: str) -> None:
    app = rows.add_app(migrator)
    _refused(
        migrator, CheckViolation, "vault_secret_starts_current",
        "INSERT INTO vault_secrets (kind, app_id, fingerprint, valid_until, ended_at, end_reason)"
        f" VALUES ('app_secret', :a, 'aaaaaaaa', {values})", a=app,
    )  # fmt: skip


# --- The sealed values ---

SEAL = "INSERT INTO vault_sealed (secret_id, key_id, sealed) VALUES (:s, :k, :v)"
BOX = b"x" * 60


@pytest.fixture
def keys(migrator: Connection) -> dict[str, int]:
    return {reader: rows.add_key(migrator, TestKey(reader)) for reader in rows.TEST_READERS}


def test_only_a_reader_of_the_kind_gets_a_value(
    migrator: Connection, mine: dict[str, int], keys: dict[str, int]
) -> None:
    """D-PF-137, N4: above all, no access token for the public service."""
    subjects = {"app_secret": "app", "verify_token": "address", "access_token": "token"}
    for kind, subject in subjects.items():
        secret = migrator.scalar(
            text(NEW),
            {"tenant": 1, "kind": kind, "app": None, "address": None, "token": None}
            | {subject: mine[subject]},
        )
        for reader, key in keys.items():
            if reader in rows.READERS[kind]:
                migrator.execute(text(SEAL), {"s": secret, "k": key, "v": BOX})
            else:
                _refused(
                    migrator, CheckViolation, "vault_wrong_reader", SEAL, s=secret, k=key, v=BOX
                )


def test_nothing_is_sealed_for_a_retired_key_or_a_secret_that_is_over(
    migrator: Connection, keys: dict[str, int]
) -> None:
    app = rows.add_app(migrator)
    secret = migrator.scalar(
        text(NEW),
        {"tenant": None, "kind": "app_secret", "app": app, "address": None, "token": None},
    )
    migrator.execute(
        text("UPDATE vault_keys SET retired_at = now() WHERE id = :k"), {"k": keys["ingress"]}
    )
    _refused(
        migrator, CheckViolation, "vault_key_retired", SEAL, s=secret, k=keys["ingress"], v=BOX
    )
    rows.end_secret(migrator, secret)
    _refused(
        migrator, CheckViolation, "vault_secret_is_over", SEAL, s=secret, k=keys["worker"], v=BOX
    )


@pytest.mark.parametrize("size", [0, 48, 8193])
def test_the_size_of_a_sealed_value(migrator: Connection, keys: dict[str, int], size: int) -> None:
    """An empty value would be 48 bytes long."""
    secret = rows.add_secret(migrator, "app_secret", "s", app=rows.add_app(migrator))
    migrator.execute(text("DELETE FROM vault_sealed"))
    _refused(
        migrator, CheckViolation, "vault_sealed", SEAL, s=secret, k=keys["worker"], v=b"x" * size
    )


# --- Keys ---


def test_one_current_key_per_reader_named_after_itself(
    migrator: Connection, keys: dict[str, int]
) -> None:
    other = TestKey("ingress", "another")
    sql = "INSERT INTO vault_keys (reader, name, public_key) VALUES (:r, :n, :p)"
    _refused(
        migrator, UniqueViolation, "uq_vault_key_current", sql,
        r="ingress", n=other.name, p=other.public,
    )  # fmt: skip
    migrator.execute(text("UPDATE vault_keys SET retired_at = now()"))
    _refused(
        migrator, CheckViolation, "ck_vault_key_name", sql, r="ingress", n="0" * 16, p=other.public
    )
    _refused(migrator, CheckViolation, "", sql, r="panel", n=other.name, p=other.public)
    rows.add_key(migrator, other)


# --- Two at once ---


@pytest.fixture
def engine(at_head: None) -> Iterator[Engine]:
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    yield engine
    engine.dispose()


def test_two_people_who_replace_at_once(engine: Engine) -> None:
    """A9: the second waits for the first, and both are in the history. Committed, then removed."""
    with engine.begin() as conn:
        app = rows.add_app(conn)
        rows.add_secret(conn, "app_secret", "zero", app=app)

    def replace(conn: Connection, value: str) -> None:
        conn.execute(text("SELECT id FROM meta_apps WHERE id = :a FOR UPDATE"), {"a": app})
        conn.execute(
            text("""
            UPDATE vault_secrets SET ended_at = now(), end_reason = 'replaced'
            WHERE app_id = :a AND ended_at IS NULL
            """),
            {"a": app},
        )
        rows.add_secret(conn, "app_secret", value, app=app)

    def other() -> None:
        with engine.begin() as conn:
            replace(conn, "two")

    try:
        with engine.begin() as conn:
            replace(conn, "one")
            thread = Thread(target=other)
            thread.start()
            thread.join(0.5)
            assert thread.is_alive()
        thread.join(5)
        with engine.connect() as conn:
            found = conn.execute(
                text("SELECT ended_at IS NULL, end_reason FROM vault_secrets ORDER BY id")
            ).all()
        assert [tuple(row) for row in found] == [
            (False, "replaced"), (False, "replaced"), (True, None),
        ]  # fmt: skip
    finally:
        with engine.begin() as conn:
            for table in ("vault_sealed", "vault_secrets", "vault_keys", "meta_apps"):
                conn.execute(text(f"DELETE FROM {table}"))
