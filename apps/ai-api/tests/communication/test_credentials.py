"""PF-M4b T1425: which access token a number sends with, and when there is none (FR-1407, FR-1417;
specs/022 contracts/vault.md O5, D-PF-150)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

import pytest
from app.application.communication.credentials import NoCredential, access_token_for
from app.application.communication.sending import send_reply
from app.domain.platform.tenancy import TenantId
from app.infrastructure.vault import KeyRing
from sqlalchemy import Connection, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.communication.conftest import World, role_url
from tests.support import channel_rows
from tests.support.channel_rows import TestKey

VALUE = "planted-access-token"


@pytest.fixture
def keys(tmp_path: Path) -> KeyRing:
    TestKey("worker").write(tmp_path)
    return KeyRing(tmp_path)


def _give_token(world: World, value: str = VALUE) -> int:
    """The account of this organisation sends with it. Returns the secret."""
    with world.migrator.begin() as conn:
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
        return access_token_for(
            conn, tenant or world.tenant, account or world.account, keys
        ).reveal()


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
    ],
    ids=[
        "suspended", "connection ended", "access withdrawn", "app off", "no token chosen",
        "revoked", "damaged", "erased",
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
        secret = access_token_for(conn, world.tenant, world.account, keys)
    assert VALUE not in f"{secret} {secret!r}"


def _send(world: World, outbound: int, keys: KeyRing) -> None:
    async def run() -> None:
        engine = create_async_engine(role_url("ai_app"), poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                await send_reply(
                    conn, world.tenant, outbound, world.channels,
                    lambda c, tenant, account: access_token_for(c, tenant, account, keys),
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
