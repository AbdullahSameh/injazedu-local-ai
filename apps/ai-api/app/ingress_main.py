"""The public webhook service (PF-M4a; specs/021 contracts/ingress.md W, S, D, B).

It proves that a delivery comes from the channel, stores it, and only then says "received". It needs
Postgres and nothing else, may only add deliveries, and answers 503 whenever it could not store,
because the provider then sends the delivery again.

Strangers can call it. So it does not load the application's `Settings`, which know the bot's token;
its log never holds an error's text; and check 6 (B7, B8) limits what this file and the modules it
loads may import and log.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Coroutine
from pathlib import Path
from types import TracebackType
from typing import Any

import uvicorn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, PlainTextResponse, Response
from starlette.types import Receive, Scope, Send

from app.application.communication.inbox import record_inbound
from app.domain.communication.events import Provider, UnreadableBody
from app.infrastructure.logging import JsonFormatter, configure_logging
from app.providers.channels.meta_webhook import (
    SIGNATURE_HEADER,
    answer_handshake,
    claimed_signature,
    signature_matches,
    signer,
)

# W4. CM-M5 adds Messenger and Instagram, here and in infra/nginx/hooks.injazedu.co.conf.
CHANNELS: dict[str, Provider] = {"whatsapp_cloud": "whatsapp_cloud"}
MAX_BODY_BYTES = 4 * 1024 * 1024
MAX_AT_ONCE = 20
SECRETS_DIR = Path("/run/secrets/ingress")

# D3: every answer comes within 5 seconds. The database gives up first where it can.
CONNECT_TIMEOUT_S = 2
STATEMENT_TIMEOUT_MS = 2000
DEADLINE_S = 4.0
POOL_SIZE = 5

_PATH = re.compile(r"/webhooks/([a-z_]+)")

logger = logging.getLogger("app.ingress")


class QuietFormatter(JsonFormatter):
    """W8: an error is its class. Its text and traceback can hold a customer's words, a secret or
    the database's password, and so can the message of a library that quotes an error."""

    def format(self, record: logging.LogRecord) -> str:
        quiet = logging.makeLogRecord(record.__dict__)
        quiet.exc_info = quiet.exc_text = quiet.stack_info = None
        if not record.name.startswith(("app.", "uvicorn")):  # Uvicorn's messages are fixed texts.
            quiet.msg, quiet.args = "a message of a library was left out", None
        if record.exc_info and record.exc_info[0]:
            quiet.msg = f"{quiet.getMessage().strip()} ({record.exc_info[0].__name__})"
            quiet.args = None
        return super().format(quiet)


class LastHour:
    """W6: how often something happened in the last hour, in memory."""

    def __init__(self) -> None:
        self._minutes: Counter[int] = Counter()

    def add(self) -> None:
        self._minutes[self._now()] += 1
        self.total()

    def total(self) -> int:
        for minute in [m for m in self._minutes if m <= self._now() - 60]:
            del self._minutes[minute]
        return self._minutes.total()

    @staticmethod
    def _now() -> int:
        return int(time.monotonic() // 60)


class Ingress:
    """The application. `database_url` is the login that may only add (D1)."""

    def __init__(self, database_url: str, secrets_dir: Path) -> None:
        self._secrets_dir = secrets_dir
        self._engine = create_async_engine(
            database_url,
            pool_size=POOL_SIZE,
            max_overflow=0,
            pool_timeout=CONNECT_TIMEOUT_S,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={
                "connect_timeout": CONNECT_TIMEOUT_S,
                "options": f"-c statement_timeout={STATEMENT_TIMEOUT_MS} "
                f"-c lock_timeout={STATEMENT_TIMEOUT_MS}",
            },
        )
        self._late: set[asyncio.Task[Any]] = set()
        self._wrong_signatures = LastHour()
        self._unreadable = LastHour()

    async def close(self) -> None:
        await self._engine.dispose()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            response = await self._answer(Request(scope, receive))
        except ClientDisconnect:
            return
        except Exception as exc:  # W7: nothing leaves here with its text.
            logger.error("no answer could be made (%s)", type(exc).__name__)
            response = Response(status_code=503)
        await response(scope, receive, send)

    async def _answer(self, request: Request) -> Response:
        path = request.scope["path"]
        if path == "/health" and request.method == "GET":
            return await self._health()
        found = _PATH.fullmatch(path)
        channel = CHANNELS.get(found[1]) if found else None
        secrets = self._secrets(channel) if channel else None
        if channel is None or secrets is None:
            return Response(status_code=404)
        app_secret, verify_token = secrets
        if request.method == "GET":
            challenge = answer_handshake(request.query_params, verify_token)
            if challenge is None:
                return Response(status_code=403)
            return PlainTextResponse(challenge, headers={"X-Content-Type-Options": "nosniff"})
        if request.method != "POST":
            return Response(status_code=405)
        return Response(status_code=await self._receive(request, channel, app_secret))

    async def _receive(self, request: Request, channel: Provider, app_secret: str) -> int:
        """W1, in its order."""
        claimed = claimed_signature(request.headers.getlist(SIGNATURE_HEADER))
        if claimed is None:
            self._wrong_signatures.add()
            return 401
        declared = request.headers.get("content-length", "0")
        if not declared.isdecimal() or int(declared) > MAX_BODY_BYTES:
            return 413
        body, mac = bytearray(), signer(app_secret.encode())
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY_BYTES:
                return 413
            body += chunk
            mac.update(chunk)
        if not signature_matches(mac, claimed):
            self._wrong_signatures.add()
            return 401
        try:
            await self._in_time(self._store(channel, bytes(body)))
        except UnreadableBody:
            self._unreadable.add()
            logger.warning("a delivery with a right signature was not readable")
            return 400
        except Exception as exc:  # Whatever it is, the provider sends the delivery again.
            logger.error("a delivery was not stored (%s)", type(exc).__name__)
            return 503
        return 200

    async def _store(self, channel: Provider, body: bytes) -> None:
        """N1: returns after the commit."""
        async with self._engine.begin() as conn:
            await conn.run_sync(record_inbound, channel, body)

    async def _health(self) -> Response:
        try:
            can_store = await self._in_time(self._may_store())
        except Exception as exc:
            logger.warning("the database does not answer (%s)", type(exc).__name__)
            can_store = False
        report = {
            "can_store": can_store,
            "channels_open": sum(self._secrets(channel) is not None for channel in CHANNELS),
            "signatures_refused_1h": self._wrong_signatures.total(),
            "unreadable_1h": self._unreadable.total(),
        }
        return JSONResponse(report, status_code=200 if can_store else 503)

    async def _may_store(self) -> bool:
        async with self._engine.connect() as conn:
            right = text("SELECT has_column_privilege('inbound_events', 'body', 'INSERT')")
            return bool(await conn.scalar(right))

    async def _in_time[T](self, work: Coroutine[Any, Any, T]) -> T:
        """D3. A database that does not even refuse cannot be cancelled either, so late work is
        left behind: it ends when the database is back, and it holds one of the pool's places."""
        task = asyncio.create_task(work)
        done, _ = await asyncio.wait({task}, timeout=DEADLINE_S)
        if not done:
            self._late.add(task)
            task.add_done_callback(self._forget)
            raise TimeoutError
        return task.result()

    def _forget(self, task: asyncio.Task[Any]) -> None:
        self._late.discard(task)
        if not task.cancelled():
            task.exception()  # Taken, so that asyncio does not log it.

    def _secrets(self, channel: str) -> tuple[str, str] | None:
        """S2, S3: read at every call. None while the channel is closed."""
        folder = self._secrets_dir / channel
        try:
            signs = (folder / "app_secret").read_text().strip()
            verifies = (folder / "verify_token").read_text().strip()
        except (OSError, ValueError):
            return None
        return (signs, verifies) if signs and verifies else None


def _last_words(
    kind: type[BaseException], value: BaseException, traceback: TracebackType | None
) -> None:
    logger.critical("stopped by an error (%s)", kind.__name__)


def _unraisable(problem: sys.UnraisableHookArgs) -> None:
    logger.error("an error had nowhere to go (%s)", problem.exc_type.__name__)


def main(port: int = 8080, secrets_dir: Path = SECRETS_DIR) -> None:
    configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
    logging.getLogger().handlers[0].setFormatter(QuietFormatter())
    sys.excepthook, sys.unraisablehook = _last_words, _unraisable
    uvicorn.run(
        Ingress(os.environ["DATABASE_URL"], secrets_dir),
        host="0.0.0.0",
        port=port,
        log_config=None,
        access_log=False,
        server_header=False,
        proxy_headers=False,
        lifespan="off",
        ws="none",
        limit_concurrency=MAX_AT_ONCE,
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    main()
