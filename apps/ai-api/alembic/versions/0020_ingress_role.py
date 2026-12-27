"""PF-M4a: what the login of the public webhook service may do.

One GRANT, and nothing else (specs/021-pf-m4a-public-ingress/data-model.md §2). The grant to a new
login is a dated exception in docs/plan/platform/multi-tenant-architecture.md §5 rule 3.

`ai_ingress` may add a delivery's four content columns. It cannot read, so it can use neither
RETURNING nor a conflict target (research F75), and it cannot set a row's state or time.

The downgrade never refuses: stored deliveries stay.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | Sequence[str] | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RIGHT = "INSERT (provider, body_sha256, body, signature_ok) ON inbound_events"


def _check_role(conn: sa.Connection, role: str = "ai_ingress") -> None:
    ready = conn.scalar(
        sa.text("""
            SELECT r.rolcanlogin
               AND NOT (r.rolsuper OR r.rolcreatedb OR r.rolcreaterole OR r.rolreplication
                        OR r.rolbypassrls)
               AND NOT EXISTS (SELECT FROM pg_auth_members m WHERE m.member = r.oid)
               AND NOT has_schema_privilege(r.oid, 'public', 'CREATE')
               AND has_schema_privilege(r.oid, 'public', 'USAGE')
            FROM pg_roles r WHERE r.rolname = :role
        """),
        {"role": role},
    )
    if not ready:
        raise RuntimeError(
            f"0020 requires the login {role}, with no attribute, no membership and no right to "
            "create. Run make ingress-role in development or scripts/prod/ingress-role.sh in "
            "production (PF-M4a quickstart §0, §2). Postgres keeps running."
        )


def upgrade() -> None:
    _check_role(op.get_bind())
    op.execute(f"GRANT {_RIGHT} TO ai_ingress")


def downgrade() -> None:
    op.execute(f"REVOKE {_RIGHT} FROM ai_ingress")
