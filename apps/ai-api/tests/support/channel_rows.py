"""Rows of PF-M4b, written with plain SQL as the migrator: apps, accounts, addresses, secrets
(specs/022-pf-m4b-channels-and-secrets/data-model.md).

The two key pairs are made from a fixed text, so PHP's tests can have the same ones. They protect
nothing: no real secret is ever sealed for them.

Amended by CM-M2 (2026-12-30): since `0022` only Meta's answer confirms an account, only a number of
Meta's list is taken, and an address receives only with secrets that the service can open. Most
tests need the result and not the way there, so `add_waba`, `confirm` and `add_address` set the one
new trigger aside. The real way is `connected`, and `tests/platform/test_whatsapp_constraints.py`
proves the triggers.
"""

from __future__ import annotations

import itertools
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from nacl.public import PrivateKey, SealedBox
from sqlalchemy import Connection, text

READERS = {
    "app_secret": ("ingress", "worker"),
    "verify_token": ("ingress",),
    "access_token": ("worker",),
}
TEST_READERS = ("ingress", "worker")
_numbers = itertools.count(1)


@dataclass(frozen=True)
class TestKey:
    """`text` other than the reader's own makes another pair for the same reader."""

    __test__ = False

    reader: str
    text: str = ""

    @property
    def private(self) -> PrivateKey:
        return PrivateKey(sha256(f"pf-m4b test {self.text or self.reader}".encode()).digest())

    @property
    def public(self) -> bytes:
        return bytes(self.private.public_key)

    @property
    def name(self) -> str:
        return sha256(self.public).hexdigest()[:16]

    def write(self, folder: Path) -> Path:
        """The private half as the service finds it (contracts/vault.md K2)."""
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = folder / f"{self.name}.key"
        path.write_text(bytes(self.private).hex())
        path.chmod(0o600)
        return path


def digits() -> str:
    """An ID of Meta's shape that no other test uses."""
    return f"{next(_numbers):05}{secrets.randbelow(10**10):010}"


def insert(conn: Connection, table: str, **values: object) -> int:
    names = ", ".join(values)
    marks = ", ".join(f":{name}" for name in values)
    return int(
        conn.execute(
            text(f"INSERT INTO {table} ({names}) VALUES ({marks}) RETURNING id"), values
        ).scalar_one()
    )


@contextmanager
def set_aside(conn: Connection, table: str, trigger: str) -> Iterator[None]:
    """One trigger does not run for one step. Before the revision that makes it, there is none."""
    there = conn.scalar(
        text("SELECT count(*) FROM pg_trigger WHERE tgname = :n AND tgrelid = to_regclass(:t)"),
        {"n": trigger, "t": table},
    )
    if there:
        conn.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}"))
    yield
    if there:
        conn.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}"))


def add_key(conn: Connection, key: TestKey) -> int:
    found = conn.scalar(text("SELECT id FROM vault_keys WHERE name = :n"), {"n": key.name})
    if found is not None:
        return int(found)
    return insert(conn, "vault_keys", reader=key.reader, name=key.name, public_key=key.public)


def add_app(
    conn: Connection, owner: int | None = None, *, enabled: bool = True, name: str = "App"
) -> int:
    """With the owner's access; `owner` None is a platform app, which `give` hands out."""
    app = insert(
        conn, "meta_apps", meta_app_id=digits(), name=name, owner_tenant_id=owner, enabled=enabled
    )
    if owner is not None:
        give(conn, owner, app)
    return app


def give(conn: Connection, tenant: int, app: int) -> int:
    return insert(conn, "meta_app_access", tenant_id=tenant, app_id=app)


def withdraw(conn: Connection, tenant: int, app: int) -> None:
    conn.execute(
        text("UPDATE meta_app_access SET ended_at = now() WHERE tenant_id = :t AND app_id = :a"),
        {"t": tenant, "a": app},
    )


def add_waba(
    conn: Connection, tenant: int, *, confirmed: bool = True, waba_id: str | None = None
) -> int:
    account = insert(
        conn, "whatsapp_accounts", tenant_id=tenant, waba_id=waba_id or digits(), name="Account"
    )
    if confirmed:
        confirm(conn, account)
    return account


CONFIRM = "UPDATE whatsapp_accounts SET confirmed_at = now(), confirmed_by = 'meta' WHERE id = :id"


def confirm(conn: Connection, account: int) -> None:
    """As Meta's answer and `ChannelService::connectAccount` leave it. It is for ever (D-PF-161)."""
    with set_aside(conn, "whatsapp_accounts", "whatsapp_account_confirmed"):
        conn.execute(text(CONFIRM), {"id": account})


@dataclass(frozen=True)
class Connected:
    """An account that is not confirmed yet, with all that its confirmation asks for."""

    tenant: int
    app: int
    token: int
    secret: int
    account: int
    waba_id: str
    connection: int


def connected(
    conn: Connection, tenant: int, *, app: int | None = None, waba_id: str | None = None
) -> Connected:
    app = app or add_app(conn, tenant)
    token = add_token(conn, tenant, app)
    secret = add_secret(conn, "access_token", f"token {token}", token=token, tenant=tenant)
    waba_id = waba_id or digits()
    account = add_waba(conn, tenant, confirmed=False, waba_id=waba_id)
    connection = connect(conn, tenant, account, app, token=token)
    return Connected(tenant, app, token, secret, account, waba_id, connection)


def answer(conn: Connection, to: Connected, **values: object) -> None:
    """What the worker writes when Meta has answered (asking-meta.md C4). `ago` in seconds."""
    ago = values.pop("ago", 0)
    row: dict[str, object] = {
        "secret_id": to.secret, "waba_id": to.waba_id, "code": "ok", "tried_code": "ok",
        "name": "Account", "subscribed": True, **values,
    }  # fmt: skip
    names = ", ".join(row)
    marks = ", ".join(f":{name}" for name in row)
    changes = ", ".join(f"{name} = excluded.{name}" for name in (*row, "answered_at", "tried_at"))
    at = "now() - make_interval(secs => :ago)"
    conn.execute(
        text(f"""
        INSERT INTO meta_connection_state (tenant_id, connection_id, answered_at, tried_at, {names})
        VALUES (:t, :c, {at}, {at}, {marks})
        ON CONFLICT ON CONSTRAINT uq_meta_connection_state DO UPDATE SET {changes}
        """),
        {"t": to.tenant, "c": to.connection, "ago": ago, **row},
    )


def list_number(
    conn: Connection, tenant: int, account: int, external_id: str, **values: object
) -> None:
    """Meta's list has it: registered, of good quality and without a limit."""
    row: dict[str, object] = {
        "display_phone": "+966 50 000 0000", "verified_name": "Support", "status": "CONNECTED",
        "host_platform": "CLOUD_API", "quality": "GREEN", "unlimited": True, "registered": True,
        **values,
    }  # fmt: skip
    names = ", ".join(row)
    marks = ", ".join(f":{name}" for name in row)
    changes = ", ".join(f"{name} = excluded.{name}" for name in row)
    conn.execute(
        text(f"""
        INSERT INTO meta_numbers (tenant_id, whatsapp_account_id, external_id, {names})
        VALUES (:t, :a, :e, {marks})
        ON CONFLICT ON CONSTRAINT uq_meta_number DO UPDATE SET {changes}
        """),
        {"t": tenant, "a": account, "e": external_id, **row},
    )


def suspend(conn: Connection, account: int, *, yes: bool = True) -> None:
    """As `ChannelService::suspendAccount` and `resumeAccount` do it."""
    conn.execute(
        text("""
        UPDATE whatsapp_accounts SET suspended_at = CASE WHEN :yes THEN now() END WHERE id = :id
        """),
        {"yes": yes, "id": account},
    )


# The database step of quickstart.md §8, word for word. It changes nothing once the organisation has
# received something for the account. Since CM-M2 it also lets go of the numbers: each exists once
# in the whole system.
UNDO_CONFIRMATION = (
    "ALTER TABLE whatsapp_accounts DISABLE TRIGGER whatsapp_account_fixed",
    """
    UPDATE whatsapp_accounts a
    SET confirmed_at = NULL, confirmed_by = NULL, confirmed_by_user_id = NULL, suspended_at = NULL
    WHERE a.id = :account AND a.suspended_at IS NOT NULL
      AND NOT EXISTS (
          SELECT FROM inbound_event_parts p
          WHERE p.tenant_id = a.tenant_id AND p.business_account = a.waba_id
            AND p.state <> 'released')
      AND NOT EXISTS (
          SELECT FROM channel_accounts n
          JOIN channel_threads t ON t.tenant_id = n.tenant_id AND t.channel_account_id = n.id
          WHERE n.tenant_id = a.tenant_id AND n.whatsapp_account_id = a.id)
    """,
    """
    UPDATE channel_accounts n SET status = 'disconnected', sending_enabled = false
    FROM whatsapp_accounts a
    WHERE a.id = :account AND a.confirmed_at IS NULL
      AND n.tenant_id = a.tenant_id AND n.whatsapp_account_id = a.id
    """,
    "ALTER TABLE whatsapp_accounts ENABLE TRIGGER whatsapp_account_fixed",
)


def undo_confirmation(conn: Connection, account: int) -> int:
    """After a mistake, by hand. Returns how many accounts were changed."""
    before, change, let_go, after = UNDO_CONFIRMATION
    conn.execute(text(before))
    changed = conn.execute(text(change), {"account": account}).rowcount
    conn.execute(text(let_go), {"account": account})
    conn.execute(text(after))
    return changed


def remove_accounts(conn: Connection) -> None:
    """What a test has committed. Nobody deletes a confirmed account otherwise."""
    with set_aside(conn, "whatsapp_accounts", "whatsapp_account_kept"):
        conn.execute(text("DELETE FROM whatsapp_accounts"))


def add_number(
    conn: Connection,
    tenant: int,
    account: int,
    *,
    external_id: str | None = None,
    status: str = "active",
    sending: bool = True,
) -> int:
    """Of Meta's list. It sends only once its account is in use."""
    external_id = external_id or digits()
    list_number(conn, tenant, account, external_id)
    return int(
        conn.execute(
            text("""
            INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name, status,
                                          sending_enabled, whatsapp_account_id, account_in_use)
            SELECT a.tenant_id, 'whatsapp_cloud', :e, 'Support', :s, :sending AND a.in_use, a.id,
                   a.in_use
            FROM whatsapp_accounts a WHERE a.tenant_id = :t AND a.id = :a RETURNING id
            """),
            {"t": tenant, "a": account, "e": external_id, "s": status, "sending": sending},
        ).scalar_one()
    )


def add_token(conn: Connection, tenant: int, app: int) -> int:
    return insert(conn, "channel_tokens", tenant_id=tenant, app_id=app)


def connect(
    conn: Connection,
    tenant: int,
    account: int,
    app: int,
    *,
    token: int | None = None,
    for_sending: bool = True,
    ended: bool = False,
) -> int:
    return insert(
        conn, "whatsapp_connections", tenant_id=tenant, whatsapp_account_id=account, app_id=app,
        token_id=token, for_sending=for_sending, ended_at="now" if ended else None,
    )  # fmt: skip


def add_address(
    conn: Connection,
    app: int,
    *,
    tenant: int | None = None,
    enabled: bool = True,
    receiving: bool = True,
) -> tuple[int, str]:
    """The id and the key in the path."""
    key = secrets.token_hex(16)
    with set_aside(conn, "webhook_addresses", "webhook_address_receives"):
        address = insert(
            conn, "webhook_addresses", app_id=app, tenant_id=tenant, path_key=key, enabled=enabled,
            receiving=receiving,
        )  # fmt: skip
    return address, key


def opens(conn: Connection, secret: int, *, reader: str = "ingress", yes: bool = True) -> None:
    """The service that reads it has tried the value."""
    conn.execute(
        text("""
        INSERT INTO vault_checks (secret_id, reader, opens, checked_at) VALUES (:s, :r, :o, now())
        ON CONFLICT (secret_id, reader) DO UPDATE SET opens = excluded.opens
        """),
        {"s": secret, "r": reader, "o": yes},
    )


def add_secret(
    conn: Connection,
    kind: str,
    value: str,
    *,
    app: int | None = None,
    address: int | None = None,
    token: int | None = None,
    tenant: int | None = None,
    keys: dict[str, TestKey] | None = None,
) -> int:
    """Sealed for each reader of its kind, as the panel does it."""
    secret = insert(
        conn, "vault_secrets", kind=kind, app_id=app, address_id=address, token_id=token,
        tenant_id=tenant, fingerprint=sha256(value.encode()).hexdigest()[:8],
    )  # fmt: skip
    for reader in READERS[kind]:
        key = (keys or {}).get(reader) or TestKey(reader)
        seal(conn, secret, key, value)
    return secret


def seal(conn: Connection, secret: int, key: TestKey, value: str) -> None:
    conn.execute(
        text("INSERT INTO vault_sealed (secret_id, key_id, sealed) VALUES (:s, :k, :v)"),
        {"s": secret, "k": add_key(conn, key),
         "v": SealedBox(key.private.public_key).encrypt(value.encode())},
    )  # fmt: skip


def end_secret(conn: Connection, secret: int, reason: str = "revoked") -> None:
    conn.execute(
        text("UPDATE vault_secrets SET ended_at = now(), end_reason = :r WHERE id = :id"),
        {"r": reason, "id": secret},
    )


def remove_tenant(conn: Connection, tenant: int) -> None:
    """A synthetic organisation of a test that commits. Older revisions refuse to go down beside
    one."""
    for table in (
        "audit_events", "tenant_role_permissions", "tenant_memberships",
        "tenant_role_capabilities", "tenant_roles", "tenant_features", "tenant_security_settings",
    ):  # fmt: skip
        conn.execute(text(f"DELETE FROM {table} WHERE tenant_id = :t"), {"t": tenant})
    conn.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tenant})
