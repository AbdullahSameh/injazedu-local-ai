"""The access token that a number sends with (PF-M4b; specs/022 contracts/vault.md O5, D-PF-150).

It is opened for one message and kept nowhere.
"""

from __future__ import annotations

from sqlalchemy import Connection, text

from app.application.platform.tenancy import tenant_transaction
from app.domain.platform.tenancy import TenantId
from app.infrastructure.vault import CannotOpen, KeyRing
from app.providers.channels.base import Secret


class NoCredential(Exception):
    """Nothing gives this number an access token now. The reply is refused, and not sent."""

    def __init__(self) -> None:
        super().__init__("no access token for this number")


def access_token_for(
    conn: Connection, tenant_id: TenantId, channel_account_id: int, keys: KeyRing
) -> Secret:
    """Of the account's connection for sending. The account must be confirmed and not suspended, and
    the organisation must still be allowed to use the app, which must be on (FR-1407)."""
    with tenant_transaction(conn, tenant_id):
        row = conn.execute(
            text("""
            SELECT k.name, v.sealed FROM channel_readiness r
            JOIN vault_sealed v ON v.secret_id = r.token_secret_id
            JOIN vault_keys k ON k.id = v.key_id AND k.reader = 'worker'
            WHERE r.tenant_id = :t AND r.channel_account_id = :a
              AND r.account_in_use AND r.app_in_use
            """),
            {"t": tenant_id, "a": channel_account_id},
        ).one_or_none()
    if row is None:
        raise NoCredential
    try:
        return Secret(keys.open(row.name, bytes(row.sealed)).decode())
    except (CannotOpen, UnicodeDecodeError):
        pass
    # Outside the handler: the error of a decoder holds the value.
    raise NoCredential
