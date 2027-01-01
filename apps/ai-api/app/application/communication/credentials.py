"""What a call to a channel needs, opened for that call and kept nowhere (PF-M4b; specs/022
contracts/vault.md O5, D-PF-150).

Amended by CM-M2 (2026-12-30), specs/023 asking-meta.md G2, R2, T3 and sending.md O4: a call needs
the app secret too; the PIN of a question; and the one value that the worker may store, a token in
the place of the one it renewed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text

from app.application.platform.tenancy import tenant_transaction
from app.domain.platform.tenancy import TenantId
from app.infrastructure.vault import CannotOpen, KeyRing, fingerprint, seal
from app.providers.channels.base import Credentials, Secret


class NoCredential(Exception):
    """A value is missing or cannot be opened. The reply is refused, and not sent."""

    def __init__(self) -> None:
        super().__init__("no credential for this account")


@dataclass(frozen=True)
class Held:
    """What a question asks with, and which values that was, so that an answer for a former one can
    be told (asking-meta.md Q3)."""

    credentials: Credentials
    app_secret_id: int
    token_id: int
    token_secret_id: int


def credentials_for(
    conn: Connection, tenant_id: TenantId, channel_account_id: int, keys: KeyRing
) -> Credentials:
    """Of the number's connection for sending. The account must be confirmed and not suspended, and
    the organisation must still be allowed to use the app, which must be on (FR-1407)."""
    with tenant_transaction(conn, tenant_id):
        connection_id = conn.scalar(
            text("""
            SELECT connection_id FROM channel_readiness
            WHERE tenant_id = :t AND channel_account_id = :a AND account_in_use AND app_in_use
            """),
            {"t": tenant_id, "a": channel_account_id},
        )
        if connection_id is None:
            raise NoCredential
        return held_by(conn, tenant_id, connection_id, keys).credentials


def held_by(conn: Connection, tenant_id: TenantId, connection_id: int, keys: KeyRing) -> Held:
    """Of one connection, whether it sends or not. The caller holds the organisation's context, and
    has asked whether the connection may be used at all."""
    row = conn.execute(
        text("""
        SELECT a.meta_app_id, c.token_id, t.id AS token_secret_id, s.id AS app_secret_id,
               ts.sealed AS token_box, tk.name AS token_key,
               ss.sealed AS app_box, sk.name AS app_key
        FROM whatsapp_connections c
        JOIN meta_apps a ON a.id = c.app_id
        JOIN vault_secrets t ON t.tenant_id = c.tenant_id AND t.token_id = c.token_id
             AND t.kind = 'access_token' AND t.ended_at IS NULL
        JOIN vault_secrets s ON s.app_id = c.app_id AND s.kind = 'app_secret'
             AND s.ended_at IS NULL AND s.valid_until IS NULL
        JOIN vault_sealed ts ON ts.secret_id = t.id
        JOIN vault_keys tk ON tk.id = ts.key_id AND tk.reader = 'worker'
        JOIN vault_sealed ss ON ss.secret_id = s.id
        JOIN vault_keys sk ON sk.id = ss.key_id AND sk.reader = 'worker'
        WHERE c.tenant_id = :t AND c.id = :c AND c.ended_at IS NULL
        """),
        {"t": tenant_id, "c": connection_id},
    ).one_or_none()
    if row is None:
        raise NoCredential
    return Held(
        Credentials(
            row.meta_app_id,
            _opened(keys, row.app_key, bytes(row.app_box)),
            _opened(keys, row.token_key, bytes(row.token_box)),
        ),
        row.app_secret_id,
        row.token_id,
        row.token_secret_id,
    )


def pin_of(conn: Connection, tenant_id: TenantId, question_id: int, keys: KeyRing) -> Secret:
    """The six digits of a question `register`. The caller erases them in the same step, before the
    call (asking-meta.md R2)."""
    row = conn.execute(
        text("""
        SELECT k.name, q.sealed_pin FROM meta_questions q
        JOIN vault_keys k ON k.id = q.pin_key_id AND k.reader = 'worker'
        WHERE q.tenant_id = :t AND q.id = :q
        """),
        {"t": tenant_id, "q": question_id},
    ).one_or_none()
    if row is None:
        raise NoCredential
    return _opened(keys, row.name, bytes(row.sealed_pin))


@dataclass(frozen=True)
class Renewed:
    secret_id: int
    fingerprint: str
    former: str


def store_renewed_token(
    conn: Connection,
    tenant_id: TenantId,
    former_secret_id: int,
    token: Secret,
    expires_at: datetime | None,
) -> Renewed | None:
    """asking-meta.md T3: the former value ends, and the new one takes its place, in the caller's
    step. None if somebody else has ended the former one meanwhile: theirs counts. The vault's
    triggers allow the worker nothing else (D-CM-62), and know this step by `now()`."""
    former = conn.execute(
        text("""
        UPDATE vault_secrets SET ended_at = now(), end_reason = 'replaced'
        WHERE tenant_id = :t AND id = :s AND kind = 'access_token' AND ended_at IS NULL
        RETURNING token_id, fingerprint
        """),
        {"t": tenant_id, "s": former_secret_id},
    ).one_or_none()
    if former is None:
        return None
    key = conn.execute(
        text("SELECT id, public_key FROM vault_keys WHERE reader = 'worker' AND retired_at IS NULL")
    ).one_or_none()
    if key is None:
        raise NoCredential
    value = token.reveal().encode()
    secret_id = conn.execute(
        text("""
        INSERT INTO vault_secrets (tenant_id, kind, token_id, fingerprint)
        VALUES (:t, 'access_token', :k, :f) RETURNING id
        """),
        {"t": tenant_id, "k": former.token_id, "f": fingerprint(value)},
    ).scalar_one()
    conn.execute(
        text("INSERT INTO vault_sealed (secret_id, key_id, sealed) VALUES (:s, :k, :v)"),
        {"s": secret_id, "k": key.id, "v": seal(bytes(key.public_key), value)},
    )
    conn.execute(
        text("""
        UPDATE channel_tokens SET checked_secret_id = :s, checked_at = now(), expires_at = :until,
                                  never_ends = CAST(:until AS timestamptz) IS NULL,
                                  renewal_tried_at = now(), renewal_code = 'ok'
        WHERE tenant_id = :t AND id = :k
        """),
        {"t": tenant_id, "s": secret_id, "k": former.token_id, "until": expires_at},
    )
    return Renewed(secret_id, fingerprint(value), former.fingerprint)


def _opened(keys: KeyRing, name: str, sealed: bytes) -> Secret:
    try:
        return Secret(keys.open(name, sealed).decode())
    except (CannotOpen, UnicodeDecodeError):
        pass
    # Outside the handler: the error of a decoder holds the value.
    raise NoCredential
