"""What the worker writes into an organisation's history (CM-M2, FR-1556; specs/023
contracts/channels-panel.md H). The panel has a sentence for each of these actions, and knows which
facts it may have (`App\\Support\\Audit`): never a name, a number or a text of somebody."""

from __future__ import annotations

import json

from sqlalchemy import Connection, text

from app.domain.platform.tenancy import TenantId


def record(
    conn: Connection,
    tenant_id: TenantId,
    action: str,
    subject: str,
    subject_id: int,
    **metadata: str | int,
) -> None:
    """By the system, in the caller's step: a change without its entry is not stored."""
    conn.execute(
        text("""
        INSERT INTO audit_events (tenant_id, actor_kind, action, subject_type, subject_id, metadata)
        VALUES (:t, 'system', :action, :subject, :id, CAST(:metadata AS jsonb))
        """),
        {"t": tenant_id, "action": action, "subject": subject, "id": subject_id,
         "metadata": json.dumps(metadata)},
    )  # fmt: skip
