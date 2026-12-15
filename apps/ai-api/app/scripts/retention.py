"""PF-M6b operator commands. Run through the migrate container as ai_migrator."""

import argparse
import json
import logging
import os
import sys
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, create_engine
from sqlalchemy.exc import SQLAlchemyError

from app.application.retention import operator
from app.infrastructure.logging import JsonFormatter


def _nonempty(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be blank")
    return value.strip()


def _count(value: str) -> int:
    result = int(value)
    if result < 0:
        raise argparse.ArgumentTypeError("must be a non-negative count")
    return result


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="show registered scopes, approvals and runnable state")
    for name in ("dry-run", "approve", "confirm", "enable", "pause"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("key", metavar="CLASS", type=_nonempty)
        if name in ("approve", "confirm"):
            command.add_argument("--by", metavar="NAME", type=_nonempty, required=True)
        if name == "confirm":
            command.add_argument("--expect", metavar="N", type=_count, required=True)
    return parser.parse_args(argv)


def _execute(conn: Connection, args: argparse.Namespace) -> list[dict[str, Any]] | dict[str, Any]:
    match args.command:
        case "status":
            return operator.status(conn)
        case "dry-run":
            return operator.dry_run(conn, args.key)
        case "approve":
            return operator.approve(conn, args.key, by=args.by)
        case "confirm":
            return operator.confirm(conn, args.key, by=args.by, expect=args.expect)
        case "enable":
            return operator.enable(conn, args.key)
        case "pause":
            return operator.pause(conn, args.key)
        case _:
            raise AssertionError("unsupported command")


def _log_write(command: str, result: dict[str, Any]) -> None:
    # Keep stdout machine-readable. The hash goes in the message, never a new extra key.
    logger = logging.Logger("app.scripts.retention", logging.INFO)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.info(
        "retention %s scope_sha256=%s",
        command,
        result["scope_sha256"],
        extra={
            "retention_class": result["key"],
            "verdict": "runnable" if result["runnable"] else "not_runnable",
        },
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    url = os.getenv("MIGRATOR_DATABASE_URL", "").strip()
    if not url:
        print("MIGRATOR_DATABASE_URL is required", file=sys.stderr)
        return 1

    try:
        engine = create_engine(url, hide_parameters=True)
        try:
            with engine.begin() as conn:
                result = _execute(conn, args)
        finally:
            engine.dispose()
    except operator.Refusal as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (SQLAlchemyError, ValueError):
        # Driver errors may contain credentials, SQL parameters or row data.
        print(
            "Retention command failed. Check MIGRATOR_DATABASE_URL and database access.",
            file=sys.stderr,
        )
        return 1

    # Only report a write after its transaction has committed.
    if args.command not in ("status", "dry-run"):
        assert isinstance(result, dict)
        _log_write(args.command, result)
    print(json.dumps(result, ensure_ascii=False, default=str, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
