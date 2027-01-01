"""Which access tokens are renewed, and what becomes of them (CM-M2, FR-1553…FR-1556; specs/023
contracts/asking-meta.md T). The question itself is one of `meta_questions.py`."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, text

from app.application.communication.credentials import (
    Held,
    NoCredential,
    Renewed,
    store_renewed_token,
)
from app.application.communication.history import record
from app.domain.platform.tenancy import TenantId
from app.providers.channels.whatsapp_cloud.renewal import Renewal

# T1. Twenty tries before the end, and the warning comes after six (FR-1551).
FROM_DAYS = 20


@dataclass(frozen=True)
class Renewing:
    """The accounts that use the token, with what Meta last blocked each for, and when it ends."""

    accounts: dict[str, str | None]
    ends: datetime


def begin(conn: Connection, tenant_id: TenantId, held: Held) -> Renewing | None:
    """T1: one try in a day, whatever becomes of it. None for a token that is not to be renewed any
    more: it is over, never ends, or a person has replaced it (T5)."""
    ids = {"t": tenant_id, "k": held.token_id, "s": held.token_secret_id}
    ends = conn.scalar(
        text("""
        UPDATE channel_tokens SET renewal_tried_at = now(), renewal_code = 'interrupted'
        WHERE tenant_id = :t AND id = :k AND checked_secret_id = :s AND expires_at > now()
        RETURNING expires_at
        """),
        ids,
    )
    if ends is None:
        return None
    rows = conn.execute(
        text("""
        SELECT w.waba_id, max(s.blocked_reason) AS blocked_reason
        FROM whatsapp_connections c
        JOIN whatsapp_accounts w ON w.tenant_id = c.tenant_id AND w.id = c.whatsapp_account_id
        LEFT JOIN meta_connection_state s ON s.tenant_id = c.tenant_id AND s.connection_id = c.id
             AND s.secret_id = :s AND s.waba_id = w.waba_id
        WHERE c.tenant_id = :t AND c.token_id = :k AND c.ended_at IS NULL
          AND w.suspended_at IS NULL
        GROUP BY w.waba_id ORDER BY w.waba_id
        """),
        ids,
    )
    return Renewing({row.waba_id: row.blocked_reason for row in rows}, ends)


def finish(
    conn: Connection, tenant_id: TenantId, held: Held, renewal: Renewal, *, current: bool
) -> str:
    """T3, in the caller's step. `current`: both secrets are still those that were asked with. The
    code says what became of it."""
    code = renewal.code if current else "changed"
    if current and renewal.token is not None:
        stored: Renewed | None = None
        try:
            with conn.begin_nested():
                stored = store_renewed_token(
                    conn, tenant_id, held.token_secret_id, renewal.token, renewal.expires_at
                )
            code = "ok" if stored else "changed"
        except NoCredential:
            code = "no_secret"
        if stored is not None:
            app_id = conn.scalar(
                text("SELECT app_id FROM channel_tokens WHERE tenant_id = :t AND id = :k"),
                {"t": tenant_id, "k": held.token_id},
            )
            record(
                conn, tenant_id, "access_token.renewed", "vault_secret", stored.secret_id,
                app_id=int(app_id or 0), fingerprint=stored.fingerprint, former=stored.former,
            )  # fmt: skip
    conn.execute(
        text("UPDATE channel_tokens SET renewal_code = :code WHERE tenant_id = :t AND id = :k"),
        {"t": tenant_id, "k": held.token_id, "code": code},
    )
    return code


def users_of(conn: Connection, tenant_id: TenantId, token_id: int) -> list[int]:
    """The open connections with this token."""
    return list(
        conn.scalars(
            text("""
            SELECT id FROM whatsapp_connections
            WHERE tenant_id = :t AND token_id = :k AND ended_at IS NULL ORDER BY id
            """),
            {"t": tenant_id, "k": token_id},
        )
    )
