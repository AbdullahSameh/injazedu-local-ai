"""PF-M4b T1425: which access token a number sends with, and when there is none (FR-1407, FR-1417;
specs/022 contracts/vault.md O5, D-PF-150).

Amended by CM-M2 (2026-12-30), 023 asking-meta.md G2, R2, T3 and sending.md O4: a call has the app
secret too; the PIN of a question; storing a token that Meta renewed.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from app.application.communication.credentials import (
    NoCredential,
    credentials_for,
    held_by,
    pin_of,
    store_renewed_token,
)
from app.application.communication.sending import send_reply
from app.application.platform.tenancy import tenant_transaction
from app.domain.platform.tenancy import TenantId
from app.infrastructure.vault import KeyRing, fingerprint, seal
from app.providers.channels.base import Secret
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.communication.conftest import World, role_url
from tests.support import channel_rows
from tests.support.channel_rows import TestKey

VALUE = "planted-access-token"
APP_VALUE = "planted-app-secret"


@pytest.fixture
def keys(tmp_path: Path) -> KeyRing:
    TestKey("worker").write(tmp_path)
    return KeyRing(tmp_path)


def _give_token(world: World, value: str = VALUE) -> int:
    """The account of this organisation sends with it. Returns the secret. The app gets its own the
    first time."""
    with world.migrator.begin() as conn:
        if not conn.scalar(
            text("SELECT count(*) FROM vault_secrets WHERE app_id = :a"), {"a": world.meta_app}
        ):
            channel_rows.add_secret(conn, "app_secret", APP_VALUE, app=world.meta_app)
        token = channel_rows.add_token(conn, world.tenant, world.meta_app)
        conn.execute(
            text("UPDATE whatsapp_connections SET token_id = :k WHERE tenant_id = :t"),
            {"k": token, "t": world.tenant},
        )
        return channel_rows.add_secret(
            conn, "access_token", value, token=token, tenant=world.tenant
        )


def _token(world: World, keys: KeyRing, tenant: TenantId | None = None, account: int = 0) -> str:
    with world.app.connect() as conn:
        found = credentials_for(conn, tenant or world.tenant, account or world.account, keys)
    assert found.app_secret.reveal() == APP_VALUE
    assert found.app_id == world.one("SELECT meta_app_id FROM meta_apps")
    return found.token.reveal()


def test_each_number_gets_its_own_organisations_token(
    world: World, second: World, keys: KeyRing
) -> None:
    """One app, two organisations: each has a token of its own (FR-1412)."""
    _give_token(world)
    with pytest.raises(NoCredential):
        _token(second, keys)
    _give_token(second, "another-token")
    assert (_token(world, keys), _token(second, keys)) == (VALUE, "another-token")
    for tenant, account in ((world.tenant, second.account), (second.tenant, world.account)):
        with pytest.raises(NoCredential):
            _token(world, keys, tenant, account)


Change = Callable[[Connection, World, int], object]


def _run(sql: str) -> Change:
    return lambda conn, world, secret: conn.execute(
        text(sql), {"t": world.tenant, "app": world.meta_app}
    )


@pytest.mark.parametrize(
    "change",
    [
        _run("UPDATE whatsapp_accounts SET suspended_at = now() WHERE tenant_id = :t AND :app > 0"),
        _run("UPDATE whatsapp_connections SET ended_at = now(), for_sending = false"
             " WHERE tenant_id = :t AND app_id = :app"),
        _run("UPDATE meta_app_access SET ended_at = now() WHERE tenant_id = :t AND app_id = :app"),
        _run("UPDATE meta_apps SET enabled = false WHERE id = :app AND :t > 0"),
        _run("UPDATE whatsapp_connections SET token_id = NULL"
             " WHERE tenant_id = :t AND app_id = :app"),
        lambda conn, world, secret: channel_rows.end_secret(conn, secret),
        _run("UPDATE vault_sealed SET sealed = sealed || '\\x00' WHERE :t > 0 AND :app > 0"),
        _run("DELETE FROM vault_sealed WHERE :t > 0 AND :app > 0"),
        _run("UPDATE vault_secrets SET ended_at = now(), end_reason = 'revoked'"
             " WHERE app_id = :app AND :t > 0"),
        # The former one counts for receiving only.
        _run("UPDATE vault_secrets SET valid_until = now() + interval '1 day'"
             " WHERE app_id = :app AND :t > 0"),
    ],
    ids=[
        "suspended", "connection ended", "access withdrawn", "app off", "no token chosen",
        "revoked", "damaged", "erased", "no app secret", "a former app secret",
    ],
)  # fmt: skip
def test_when_there_is_none(world: World, keys: KeyRing, change: Change) -> None:
    secret = _give_token(world)
    assert _token(world, keys) == VALUE
    with world.migrator.begin() as conn:
        change(conn, world, secret)
    with pytest.raises(NoCredential) as error:
        _token(world, keys)
    assert error.value.__cause__ is None and error.value.__context__ is None
    assert VALUE not in str(error.value)


def test_without_a_key_there_is_none(world: World, tmp_path: Path) -> None:
    _give_token(world)
    with pytest.raises(NoCredential):
        _token(world, KeyRing(tmp_path))


def test_the_token_is_never_shown(world: World, keys: KeyRing) -> None:
    _give_token(world)
    with world.app.connect() as conn:
        found = credentials_for(conn, world.tenant, world.account, keys)
    for planted in (VALUE, APP_VALUE):
        assert planted not in f"{found} {found!r}"


def _send(world: World, outbound: int, keys: KeyRing) -> None:
    async def run() -> None:
        engine = create_async_engine(role_url("ai_app"), poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                await send_reply(
                    conn, world.tenant, outbound, world.channels,
                    lambda c, tenant, account: credentials_for(c, tenant, account, keys),
                )  # fmt: skip
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_a_reply_without_a_token_is_refused_and_not_sent(world: World, keys: KeyRing) -> None:
    world.write()
    outbound = world.reply()
    _send(world, outbound, keys)
    row = world.outbound(outbound)
    # It is provable that nothing left, so it is tried again after a pause (specs/020 O4).
    assert (row.send_state, row.error_code, row.attempts) == ("queued", "no_secret", 1)
    assert world.channel.calls == []

    _give_token(world)
    world.rows("UPDATE outbound_messages SET send_state = 'queued', not_before = now()")
    _send(world, outbound, keys)
    assert world.outbound(outbound).send_state == "accepted"
    (sent,) = world.channel.calls
    assert VALUE not in repr(sent)
    (used,) = world.channel.asked_with
    assert (used.token.reveal(), used.app_secret.reveal()) == (VALUE, APP_VALUE)


# --- CM-M2: a question, its PIN, and a renewed token ---


def _in_context(world: World, act: Callable[[Connection], Any]) -> Any:
    """As the worker, in one step of this organisation."""
    with world.app.connect() as conn, tenant_transaction(conn, world.tenant):
        return act(conn)


def _connection(world: World) -> int:
    return int(
        world.one("SELECT id FROM whatsapp_connections WHERE tenant_id = :t", t=world.tenant)
    )


def test_a_question_asks_with_its_own_connection(
    world: World, second: World, keys: KeyRing
) -> None:
    """asking-meta.md N4. Also for one that only receives."""
    secret = _give_token(world)
    world.rows("UPDATE whatsapp_connections SET for_sending = false WHERE tenant_id = 1")
    held = _in_context(world, lambda conn: held_by(conn, world.tenant, _connection(world), keys))
    assert held.credentials.token.reveal() == VALUE
    assert held.token_secret_id == secret
    assert held.token_id == world.one("SELECT token_id FROM vault_secrets WHERE id = :s", s=secret)
    with pytest.raises(NoCredential):
        _in_context(second, lambda conn: held_by(conn, second.tenant, _connection(world), keys))


def test_the_pin_of_a_question(world: World, second: World, keys: KeyRing) -> None:
    with world.migrator.begin() as conn:
        key = TestKey("worker")
        question = channel_rows.insert(
            conn, "meta_questions", tenant_id=world.tenant, connection_id=_connection(world),
            channel_account_id=world.account, kind="register", asked_by_user_id=world.agent,
            sealed_pin=seal(key.public, b"471147"), pin_key_id=channel_rows.add_key(conn, key),
        )  # fmt: skip
    pin = _in_context(world, lambda conn: pin_of(conn, world.tenant, question, keys))
    assert pin.reveal() == "471147" and "471147" not in repr(pin)
    with pytest.raises(NoCredential):
        _in_context(second, lambda conn: pin_of(conn, second.tenant, question, keys))
    world.rows("UPDATE meta_questions SET sealed_pin = NULL, pin_key_id = NULL")
    with pytest.raises(NoCredential):
        _in_context(world, lambda conn: pin_of(conn, world.tenant, question, keys))


@pytest.mark.parametrize("ends", [datetime(2027, 3, 1, 12, tzinfo=UTC), None])
def test_a_renewed_token_takes_the_place_of_the_former(
    world: World, keys: KeyRing, ends: datetime | None
) -> None:
    """T3: one step, and the next call has the new one."""
    former = _give_token(world)
    stored = _in_context(
        world,
        lambda conn: store_renewed_token(conn, world.tenant, former, Secret("renewed"), ends),
    )
    assert stored is not None and _token(world, keys) == "renewed"
    rows = world.rows("SELECT * FROM vault_secrets WHERE kind = 'access_token' ORDER BY id")
    old, new = rows
    assert (old.id, old.end_reason, old.ended_at) == (former, "replaced", new.set_at)
    assert (new.id, new.fingerprint, new.set_by_user_id) == (
        stored.secret_id, fingerprint(b"renewed"), None,
    )  # fmt: skip
    assert (stored.fingerprint, stored.former) == (new.fingerprint, old.fingerprint)
    token = world.one("SELECT * FROM channel_tokens")
    assert (token.checked_secret_id, token.expires_at, token.never_ends) == (
        new.id, ends, ends is None,
    )  # fmt: skip


def test_a_token_that_somebody_replaced_meanwhile_stays(world: World, keys: KeyRing) -> None:
    former = _give_token(world)
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, former, "replaced")
        token = conn.scalar(text("SELECT token_id FROM vault_secrets WHERE id = :s"), {"s": former})
        channel_rows.add_secret(
            conn, "access_token", "a person's", token=token, tenant=world.tenant
        )
    act = lambda conn: store_renewed_token(  # noqa: E731
        conn, world.tenant, former, Secret("renewed"), None
    )
    assert _in_context(world, act) is None
    assert _token(world, keys) == "a person's"


def test_without_a_key_of_the_worker_the_former_token_stays(world: World, keys: KeyRing) -> None:
    former = _give_token(world)
    world.rows("UPDATE vault_keys SET retired_at = now() WHERE reader = 'worker'")
    with pytest.raises(NoCredential):
        _in_context(
            world,
            lambda conn: store_renewed_token(conn, world.tenant, former, Secret("new"), None),
        )
    assert _token(world, keys) == VALUE
