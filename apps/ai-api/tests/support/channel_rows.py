"""Rows of PF-M4b, written with plain SQL as the migrator: apps, accounts, addresses, secrets
(specs/022-pf-m4b-channels-and-secrets/data-model.md).

The two key pairs are made from a fixed text, so PHP's tests can have the same ones. They protect
nothing: no real secret is ever sealed for them.
"""

from __future__ import annotations

import itertools
import secrets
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
    return insert(
        conn, "whatsapp_accounts", tenant_id=tenant, waba_id=waba_id or digits(), name="Account",
        confirmed_at="now" if confirmed else None, confirmed_by="meta" if confirmed else None,
    )  # fmt: skip


def confirm(conn: Connection, account: int) -> None:
    """As `ChannelService::confirmAccount` does it. It is for ever (D-PF-161)."""
    conn.execute(
        text("""
        UPDATE whatsapp_accounts SET confirmed_at = now(), confirmed_by = 'meta' WHERE id = :id
        """),
        {"id": account},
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
# received something for the account.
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
    "ALTER TABLE whatsapp_accounts ENABLE TRIGGER whatsapp_account_fixed",
)


def undo_confirmation(conn: Connection, account: int) -> int:
    """After a mistake, by hand. Returns how many accounts were changed."""
    before, change, after = UNDO_CONFIRMATION
    conn.execute(text(before))
    changed = conn.execute(text(change), {"account": account}).rowcount
    conn.execute(text(after))
    return changed


def remove_accounts(conn: Connection) -> None:
    """What a test has committed. Nobody deletes a confirmed account otherwise."""
    trigger = "TRIGGER whatsapp_account_kept"
    conn.execute(text(f"ALTER TABLE whatsapp_accounts DISABLE {trigger}"))
    conn.execute(text("DELETE FROM whatsapp_accounts"))
    conn.execute(text(f"ALTER TABLE whatsapp_accounts ENABLE {trigger}"))


def add_number(
    conn: Connection,
    tenant: int,
    account: int,
    *,
    external_id: str | None = None,
    status: str = "active",
    sending: bool = True,
) -> int:
    return int(
        conn.execute(
            text("""
            INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name, status,
                                          sending_enabled, whatsapp_account_id, account_in_use)
            SELECT a.tenant_id, 'whatsapp_cloud', :e, 'Support', :s, :sending, a.id, a.in_use
            FROM whatsapp_accounts a WHERE a.tenant_id = :t AND a.id = :a RETURNING id
            """),
            {"t": tenant, "a": account, "e": external_id or digits(), "s": status,
             "sending": sending},
        ).scalar_one()
    )  # fmt: skip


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
    return insert(
        conn, "webhook_addresses", app_id=app, tenant_id=tenant, path_key=key, enabled=enabled,
        receiving=receiving,
    ), key  # fmt: skip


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
