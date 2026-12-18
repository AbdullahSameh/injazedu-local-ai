"""PF-M3 tenant commands. Run through the migrate container as ai_migrator."""

import argparse
import json
import logging
import os
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from psycopg.errors import RaiseException
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.infrastructure.logging import JsonFormatter


class Refusal(Exception):
    """Safe for the operator. Never include command arguments or driver details."""


@contextmanager
def _transaction() -> Iterator[Connection]:
    url = os.getenv("MIGRATOR_DATABASE_URL", "").strip()
    if not url:
        raise Refusal("MIGRATOR_DATABASE_URL is required")
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as conn:
            yield conn
    finally:
        engine.dispose()


def _create(conn: Connection, args: argparse.Namespace) -> tuple[int, int]:
    tenant_id = None
    if args.synthetic:
        # check.sh may run twice against the same schema. Only reuse an identical fixture.
        tenant_id = conn.scalar(
            text("""
            SELECT id FROM tenants WHERE slug = :slug AND is_synthetic AND name = :name
              AND default_locale = :locale AND timezone = :timezone
        """),
            vars(args),
        )
    if tenant_id is None:
        tenant_id = conn.execute(
            text("""
            SELECT create_tenant(:slug, :name, :locale, :timezone, :synthetic)
        """),
            vars(args),
        ).scalar_one()
    event_id = conn.execute(
        text("""
        SELECT id FROM audit_events WHERE tenant_id = :id AND subject_id = :id
          AND subject_type = 'tenant' AND action = 'tenant.created' AND actor_kind = 'system'
    """),
        {"id": tenant_id},
    ).scalar_one()
    return tenant_id, event_id


def _set_status(conn: Connection, args: argparse.Namespace) -> tuple[int, int | None]:
    tenant = conn.execute(
        text("SELECT id, status FROM tenants WHERE slug = :slug FOR UPDATE"), {"slug": args.slug}
    ).one_or_none()
    if tenant is None:
        raise Refusal("Tenant not found")
    if tenant.status == args.status:
        return tenant.id, None
    conn.execute(
        text("UPDATE tenants SET status = :status WHERE id = :id"),
        {"status": args.status, "id": tenant.id},
    )
    event_id = conn.execute(
        text("""
        INSERT INTO audit_events (tenant_id, actor_kind, action, subject_type, subject_id, metadata)
        VALUES (:id, 'system', 'tenant.status_changed', 'tenant', :id, CAST(:metadata AS jsonb))
        RETURNING id
    """),
        {"id": tenant.id, "metadata": json.dumps({"from": tenant.status, "to": args.status})},
    ).scalar_one()
    return tenant.id, event_id


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-tenant", allow_abbrev=False)
    create.add_argument("--slug", required=True)
    create.add_argument("--name", required=True)
    create.add_argument("--locale", choices=["ar", "en"], default="ar")
    create.add_argument("--timezone", default="Asia/Riyadh")
    create.add_argument("--synthetic", action="store_true")
    status = commands.add_parser("set-status", allow_abbrev=False)
    status.add_argument("--slug", required=True)
    status.add_argument("--status", choices=["active", "suspended"], required=True)
    args = parser.parse_args(argv)
    try:
        with _transaction() as conn:
            execute = _create if args.command == "create-tenant" else _set_status
            tenant_id, event_id = execute(conn, args)
    except Refusal as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (SQLAlchemyError, ValueError) as exc:
        # Driver diagnostics may contain row data. Only the RLS gate names safe schema objects.
        if isinstance(exc, DBAPIError) and isinstance(exc.orig, RaiseException):
            message = exc.orig.diag.message_primary or ""
            if message.startswith("tenant_rls_missing:"):
                print(message, file=sys.stderr)
                return 1
        print("Tenant command failed. Check the arguments and migrator access.", file=sys.stderr)
        return 1

    logger = logging.Logger("app.scripts.tenancy", logging.INFO)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.info("audit_event_id=%s", event_id, extra={"tenant_id": tenant_id})
    print(json.dumps({"tenant_id": tenant_id, "audit_event_id": event_id}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
