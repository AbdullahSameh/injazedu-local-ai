"""Transaction-local tenant context and actor subject checks (PF-M3 C1–C2)."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Connection, RowMapping, text

from app.domain.platform.tenancy import TenantId

TENANT_SETTING = "app.tenant_id"
_SUBJECT_TABLES = frozenset(
    {
        "tenant_memberships",
        "tenant_role_permissions",
        "audit_events",
        "outbound_messages",
        "inbound_event_parts",
        "meta_questions",
        "message_attachments",
    }
)
_logger = logging.getLogger(__name__)


class TenantSubjectMismatch(Exception):
    """The requested subject does not exist within this tenant."""


@contextmanager
def tenant_transaction(conn: Connection, tenant_id: TenantId) -> Iterator[Connection]:
    """Own the transaction on an idle connection. Never replace an inherited context."""
    with conn.begin():
        # Guard and set in one statement, before any tenant data can be read.
        configured = conn.scalar(
            text("""
                SELECT set_config('app.tenant_id', :t, true)
                WHERE NULLIF(current_setting(:setting, true), '') IS NULL
            """),
            {"t": str(tenant_id), "setting": TENANT_SETTING},
        )
        if configured is None:
            raise RuntimeError("Inherited tenant context")
        yield conn


def load_tenant_subject(
    conn: Connection, table: str, tenant_id: TenantId, subject_id: int
) -> RowMapping:
    if table not in _SUBJECT_TABLES:
        raise ValueError("Unknown tenant subject table")

    row = (
        conn.execute(
            text(f"SELECT * FROM {table} WHERE tenant_id = :t AND id = :id"),
            {"t": tenant_id, "id": subject_id},
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        _logger.warning(
            "tenant_subject_mismatch", extra={"tenant_id": tenant_id, "item_id": subject_id}
        )
        raise TenantSubjectMismatch
    return row
