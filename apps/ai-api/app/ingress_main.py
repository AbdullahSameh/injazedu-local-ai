"""The public webhook service (PF-M4a and PF-M4b; specs/021 contracts/ingress.md W, D, B and
specs/022 contracts/webhook-addresses.md W, V, T; CM-M2's limits per app, specs/023
contracts/receiving.md X).

It proves that a delivery comes from the channel, stores it, and only then says "received". The key
in the address says which app's secret signs. It needs Postgres and nothing else, may only read the
open addresses and add deliveries, and answers 503 whenever it could not do either, because the
provider then sends the delivery again.

Strangers can call it. So it does not load the application's `Settings`, which know the bot's token;
its log never holds an error's text; and check 6 (B7, B8) limits what this file and the modules it
loads may import and log.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import sys
import time
from collections import Counter, defaultdict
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

from app.application.communication.addresses import (
    AddressList,
    Listing,
    OpenAddress,
    read_addresses,
)
from app.application.communication.inbox import record_inbound
from app.domain.communication.events import Provider, UnreadableBody
from app.infrastructure.logging import JsonFormatter, configure_logging
from app.infrastructure.vault import FOLDER, KeyRing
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
# 022 D5: so many deliveries of this size may be in the service at once, being read, waiting or
# being stored, and they are stored one after the other. Twenty would not fit into its memory. The
# next one gets 503. Meta's are a few kB.
LARGE_BYTES = 256 * 1024
LARGE_AT_ONCE = 4
# 023 X3: whoever has apps of their own cannot take all of them.
LARGE_FOR_ONE = 2

# D3: every answer comes within 5 seconds. The database gives up first where it can.
CONNECT_TIMEOUT_S = 2
STATEMENT_TIMEOUT_MS = 2000
DEADLINE_S = 4.0
# Of these four seconds, a call waits this long for the list of addresses.
LIST_WAIT_S = 1.5
POOL_SIZE = 5

_PATH = re.compile(r"/webhooks/([a-z_]+)/([A-Za-z0-9]{32})")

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


class Seen:
    """022 T1: what one address met since the service started."""

    def __init__(self) -> None:
        self.verified_at: float | None = None
        self.wrong_signatures = LastHour()
        self.unreadable = LastHour()


class Ingress:
    """The application. `database_url` is the login that reads the open addresses and may only add
    (022 D1); `keys` is the folder of the key that opens their secrets."""

    def __init__(self, database_url: str, keys: Path) -> None:
        self._large_ones: Counter[int] = Counter()  # Per app, or per organisation.
        self._one_large = asyncio.Semaphore(1)
        self._keys = KeyRing(keys)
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
        self._addresses = AddressList(self._read_addresses)
        self._seen: defaultdict[int, Seen] = defaultdict(Seen)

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
        if request.method == "GET" and path in ("/health", "/status"):
            return await (self._health() if path == "/health" else self._status())
        found = _PATH.fullmatch(path)
        channel = CHANNELS.get(found[1]) if found else None
        if found is None or channel is None:
            return Response(status_code=404)
        began = time.monotonic()
        listing = await self._addresses.current(LIST_WAIT_S)
        if listing is None:
            return Response(status_code=503)
        address = listing.by_path.get(found[2])
        if address is None:
            return Response(status_code=404)
        if request.method == "GET":
            return self._handshake(request, address)
        if request.method != "POST":
            return Response(status_code=405)
        if not address.receives:
            return Response(status_code=404)
        left_s = DEADLINE_S - (time.monotonic() - began)
        return Response(status_code=await self._receive(request, channel, address, left_s))

    def _handshake(self, request: Request, address: OpenAddress) -> Response:
        """022 W2: also while the address does not receive yet (EC-11)."""
        challenge = answer_handshake(request.query_params, address.verify_token)
        if challenge is None:
            return Response(status_code=403)
        self._seen[address.id].verified_at = time.monotonic()
        return PlainTextResponse(challenge, headers={"X-Content-Type-Options": "nosniff"})

    async def _receive(
        self, request: Request, channel: Provider, address: OpenAddress, left_s: float
    ) -> int:
        """022 W1, in its order."""
        seen = self._seen[address.id]
        claimed = claimed_signature(request.headers.getlist(SIGNATURE_HEADER))
        if claimed is None:
            seen.wrong_signatures.add()
            return 401
        declared = request.headers.get("content-length", "0")
        if not declared.isdecimal() or int(declared) > MAX_BODY_BYTES:
            return 413
        if address.over_limit:  # 023 X1: it is sent again for up to 7 days.
            return 503
        body, macs = bytearray(), [signer(secret) for secret in address.app_secrets]
        large = False
        try:
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY_BYTES:
                    return 413
                if not large and len(body) + len(chunk) > LARGE_BYTES:
                    if not self._takes_a_large_one(address.party):
                        return 503
                    self._large_ones[address.party] += 1
                    large = True
                body += chunk
                for mac in macs:
                    mac.update(chunk)
            if not any([signature_matches(mac, claimed) for mac in macs]):  # W5: each is compared.
                seen.wrong_signatures.add()
                return 401
            raw = bytes(body)
            body.clear()
            work = self._store(channel, raw, address, large)
            large = False  # From here on the work gives the place back, also when it is late.
        finally:
            self._large_ones[address.party] -= large
        try:
            await self._in_time(work, left_s)
        except UnreadableBody:
            seen.unreadable.add()
            logger.warning("a delivery with a right signature was not readable")
            return 400
        except Exception as exc:  # Whatever it is, the provider sends the delivery again.
            logger.error("a delivery was not stored (%s)", type(exc).__name__)
            return 503
        return 200

    async def _store(
        self, channel: Provider, body: bytes, address: OpenAddress, large: bool
    ) -> None:
        """N1: returns after the commit."""
        try:
            alone = self._one_large if large else contextlib.nullcontext()
            async with alone, self._engine.connect() as conn:
                try:
                    async with conn.begin():
                        await conn.run_sync(
                            record_inbound, channel, body, address.app_id, address.id
                        )
                finally:
                    if large:  # It keeps a buffer as large as the largest body that it sent.
                        await conn.invalidate()
        finally:
            self._large_ones[address.party] -= large

    def _takes_a_large_one(self, party: int) -> bool:
        """022 D5, 023 X3."""
        return (
            self._large_ones.total() < LARGE_AT_ONCE
            and self._large_ones[party] < LARGE_FOR_ONE
        )

    async def _read_addresses(self) -> Listing:
        async def read() -> Listing:
            async with self._engine.connect() as conn:
                return await conn.run_sync(read_addresses, self._keys)

        return await self._in_time(read(), DEADLINE_S)

    async def _health(self) -> Response:
        """021 W6, 022 H1."""
        began = time.monotonic()
        listing = await self._addresses.current(LIST_WAIT_S)
        try:
            left_s = DEADLINE_S - (time.monotonic() - began)
            can_store = await self._in_time(self._may_store(), left_s) and listing is not None
        except Exception as exc:
            logger.warning("the database does not answer (%s)", type(exc).__name__)
            can_store = False
        seen = self._seen.values()
        report = {
            "can_store": can_store,
            "channels_open": sum(a.receives for a in listing.by_path.values()) if listing else 0,
            "signatures_refused_1h": sum(each.wrong_signatures.total() for each in seen),
            "unreadable_1h": sum(each.unreadable.total() for each in seen),
        }
        return JSONResponse(report, status_code=200 if can_store else 503)

    async def _status(self) -> Response:
        """022 T1. nginx does not forward it. Ids, ages and counts only."""
        listing = await self._addresses.current(LIST_WAIT_S)
        if listing is None:
            return Response(status_code=503)
        addresses = []
        for address_id in listing.ids:
            seen = self._seen[address_id]
            addresses.append(
                {
                    "id": address_id,
                    "verified_age_s": None
                    if seen.verified_at is None
                    else int(time.monotonic() - seen.verified_at),
                    "signatures_refused_1h": seen.wrong_signatures.total(),
                    "unreadable_1h": seen.unreadable.total(),
                }
            )
        opened = [{"id": id_, "opens": opens} for id_, opens in listing.opens.items()]
        return JSONResponse({"addresses": addresses, "secrets": opened})

    async def _may_store(self) -> bool:
        async with self._engine.connect() as conn:
            right = text("SELECT has_column_privilege('inbound_events', 'body', 'INSERT')")
            return bool(await conn.scalar(right))

    async def _in_time[T](self, work: Coroutine[Any, Any, T], seconds: float) -> T:
        """D3. A database that does not even refuse cannot be cancelled either, so late work is
        left behind: it ends when the database is back, and it holds one of the pool's places."""
        task = asyncio.create_task(work)
        done, _ = await asyncio.wait({task}, timeout=seconds)
        if not done:
            self._late.add(task)
            task.add_done_callback(self._forget)
            raise TimeoutError
        try:
            return task.result()
        finally:  # An error holds this frame. If the frame held the task, the body would stay too.
            del task, done

    def _forget(self, task: asyncio.Task[Any]) -> None:
        self._late.discard(task)
        if not task.cancelled():
            task.exception()  # Taken, so that asyncio does not log it.


def _last_words(
    kind: type[BaseException], value: BaseException, traceback: TracebackType | None
) -> None:
    logger.critical("stopped by an error (%s)", kind.__name__)


def _unraisable(problem: sys.UnraisableHookArgs) -> None:
    logger.error("an error had nowhere to go (%s)", problem.exc_type.__name__)


def main(port: int = 8080, keys: Path = FOLDER) -> None:
    configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
    logging.getLogger().handlers[0].setFormatter(QuietFormatter())
    sys.excepthook, sys.unraisablehook = _last_words, _unraisable
    uvicorn.run(
        Ingress(os.environ["DATABASE_URL"], keys),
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
