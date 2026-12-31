"""PF-M4-A3: no "received" without a stored row, and an answer within 5 seconds, whatever Postgres
does (FR-1305, FR-1306, FR-1309, SC-1304, SC-1305; specs/021 contracts/ingress.md D3, N1).

Amended by PF-M4b (2026-12-28): the same for the list of open addresses (FR-1417, SC-1406; specs/022
contracts/webhook-addresses.md V2–V5, N7)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
from app import ingress_main
from app.application.communication import addresses
from app.application.communication.dispatch import PARTS_AT_ONCE, next_parts
from app.application.communication.inbox import record_inbound
from app.ingress_main import Ingress
from sqlalchemy import Connection, text

from tests.communication.conftest import World, role_url
from tests.support import channel_rows
from tests.support.fake_channel import delivery, message
from tests.support.ingress import (
    CHANNEL_PATH,
    OpenedAddress,
    client,
    new_address,
    signed,
)
from tests.support.ingress import service as make_service

BODY = b'{"entry":[{"id":"1"}]}'
SLOWEST_S = 5.0


class Database:
    """Stands between the service and Postgres, and can stop answering without closing."""

    def __init__(self) -> None:
        self.answers = asyncio.Event()
        self.answers.set()
        self.port = 0

    async def __aenter__(self) -> Database:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_: object) -> None:
        self.answers.set()
        self._server.close()

    async def _serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        url = role_url("ai_ingress")
        back_reader, back_writer = await asyncio.open_connection(url.host, url.port)

        async def copy(source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
            while data := await source.read(65_536):
                await self.answers.wait()
                target.write(data)
            target.close()

        await asyncio.gather(
            copy(reader, back_writer), copy(back_reader, writer), return_exceptions=True
        )


Make = Callable[[int | None], Ingress]


@pytest.fixture
def address(world: World) -> OpenedAddress:
    return new_address(world.migrator, world.meta_app)


@pytest.fixture
async def make(tmp_path: Path, address: OpenedAddress) -> AsyncIterator[Make]:
    made: list[Ingress] = []

    def service(port: int | None = None) -> Ingress:
        url = role_url("ai_ingress")
        url = url.set(host="127.0.0.1", port=port) if port else url
        made.append(make_service(url, tmp_path))
        return made[-1]

    yield service
    for each in made:
        await each.close()


@pytest.fixture
def timed(address: OpenedAddress) -> Callable[..., Coroutine[Any, Any, int]]:
    async def call(service: Ingress, body: bytes = BODY, path: str = address.path) -> int:
        return await _timed(service, body, path)

    return call


Timed = Callable[..., Coroutine[Any, Any, int]]


class Clock:
    """`time.monotonic`, moved forward by hand."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.ahead, real = 0.0, time.monotonic
        monkeypatch.setattr("time.monotonic", lambda: real() + self.ahead)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    return Clock(monkeypatch)


async def _timed(service: Ingress, body: bytes, path: str) -> int:
    start = time.perf_counter()
    async with client(service) as http:
        answer = await http.post(path, content=body, headers=signed(body), timeout=30)
    assert time.perf_counter() - start < SLOWEST_S
    assert answer.content == b""
    return answer.status_code


async def test_postgres_refuses_and_comes_back(world: World, make: Make, timed: Timed) -> None:
    async with Database() as database:
        port = database.port
    service = make(port)
    assert await timed(service) == 503
    await asyncio.sleep(addresses.PAUSE_S)
    server = await asyncio.start_server(database._serve, "127.0.0.1", port)
    async with server:
        assert [await timed(service), await timed(service)] == [200, 200]
        await service.close()
    assert world.count("inbound_events") == 1


async def test_postgres_accepts_and_never_answers(world: World, make: Make, timed: Timed) -> None:
    async with Database() as database:
        database.answers.clear()
        assert await timed(make(database.port)) == 503


async def test_postgres_freezes_in_use_and_thaws(world: World, make: Make, timed: Timed) -> None:
    """Eight deliveries wait for five connections, and still each gets its answer in time."""
    bodies = [b'{"n": %d}' % n for n in range(8)]
    async with Database() as database:
        service = make(database.port)
        assert await timed(service) == 200
        database.answers.clear()
        assert await asyncio.gather(*(timed(service, body) for body in bodies)) == [503] * 8
        async with client(service) as http:
            assert (await http.get("/health")).status_code == 503
        database.answers.set()
        for body in bodies:
            assert await timed(service, body) == 200
        assert (await _count(world)) == 1 + 8
        assert not service._late
        await service.close()


async def test_large_ones_do_not_pile_up_while_postgres_is_frozen(
    world: World, make: Make, timed: Timed
) -> None:
    """022 D5: what waits for a frozen database keeps its place, so the next ones are not read.
    Amended by CM-M2 (2026-12-30), 023 X3: they are all of one app, which has two places."""
    most = ingress_main.LARGE_FOR_ONE
    large = [b'"%d' % n + b"x" * ingress_main.LARGE_BYTES + b'"' for n in range(most + 3)]
    async with Database() as database:
        service = make(database.port)
        assert await timed(service) == 200
        database.answers.clear()
        assert await asyncio.gather(*(timed(service, body) for body in large)) == [503] * len(large)
        assert service._large_ones.total() == most
        database.answers.set()
        while service._late:
            await asyncio.sleep(0.05)
        assert service._large_ones.total() == 0
        assert [await timed(service, body) for body in large] == [200] * len(large)
        assert (await _count(world)) == 1 + len(large)
        await service.close()


async def _count(world: World) -> int:
    return await asyncio.to_thread(world.count, "inbound_events")


async def test_the_table_is_locked(world: World, make: Make, timed: Timed) -> None:
    service = make(None)
    assert await timed(service, b"[]") == 200  # The list is known from now on.
    with world.migrator.connect() as conn:
        conn.execute(text("LOCK TABLE inbound_events"))
        assert await timed(service) == 503
        conn.rollback()
    assert world.count("inbound_events") == 1
    assert await timed(service) == 200


async def test_the_commit_fails(
    world: World, make: Make, timed: Timed, monkeypatch: pytest.MonkeyPatch
) -> None:
    """N1: the row was added, and is gone. The answer must not come before the commit."""

    def added_and_lost(conn: Connection, *args: Any) -> bool:
        stored = record_inbound(conn, *args)
        keep.append(stored)
        conn.execute(text("SET LOCAL idle_in_transaction_session_timeout = '50ms'"))
        time.sleep(0.4)
        return stored

    keep: list[bool] = []
    service = make(None)
    monkeypatch.setattr(ingress_main, "record_inbound", added_and_lost)
    assert await timed(service) == 503
    assert keep == [True]
    assert world.count("inbound_events") == 0
    monkeypatch.undo()
    assert await timed(service) == 200
    assert world.count("inbound_events") == 1


async def test_many_copies_at_once_give_one_row(world: World, make: Make, timed: Timed) -> None:
    service = make(None)
    assert await asyncio.gather(*(timed(service) for _ in range(20))) == [200] * 20
    assert world.count("inbound_events") == 1


async def test_without_redis_and_workers_everything_waits(
    world: World, make: Make, timed: Timed, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SC-1305. The service has no Redis to lose. Afterwards the dispatcher finds all of it.
    Amended by CM-M2 (2026-12-30), 023 Receive X6: two parts at a time, and one brings the next."""
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    service = make(None)
    raws = [
        json.dumps(delivery(world.external_id, message(world.person, f"m{n}"))).encode()
        for n in range(100)
    ]
    assert [await timed(service, raw) for raw in raws] == [200] * 100

    def process_all() -> None:
        parts = [part for _tenant, part in world.dispatch()[0]]
        assert len(parts) == PARTS_AT_ONCE
        while parts:
            world.process_part(parts.pop(0))
            with world.app.connect() as conn:
                parts += next_parts(conn, world.tenant)

    await asyncio.to_thread(process_all)
    states = world.rows("SELECT state, count(*) n FROM inbound_events GROUP BY 1")
    assert [tuple(row) for row in states] == [("processed", 100)]
    assert world.count("messages") == 100


# --- PF-M4b: the list of open addresses ---


class Readings:
    """Counts how often the database is asked for the list, and can make it fail."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.count, self.fails = 0, False
        real = addresses.read_addresses

        def read(conn: Connection, keys: Any) -> Any:
            self.count += 1
            if self.fails:
                conn.execute(text("SELECT * FROM vault_sealed"))  # It has no right to.
            return real(conn, keys)

        monkeypatch.setattr(ingress_main, "read_addresses", read)


@pytest.fixture
def readings(monkeypatch: pytest.MonkeyPatch) -> Readings:
    return Readings(monkeypatch)


async def test_a_list_is_used_for_ten_seconds_and_in_need_for_thirty(
    world: World, make: Make, timed: Timed, clock: Clock, readings: Readings
) -> None:
    """V2, V3, N7."""
    service = make(None)
    assert [await timed(service), await timed(service)] == [200, 200]
    assert readings.count == 1
    clock.ahead = 9
    assert (await timed(service), readings.count) == (200, 1)
    clock.ahead = 10.1
    assert (await timed(service), readings.count) == (200, 2)

    readings.fails = True
    clock.ahead += 10.1
    assert (await timed(service), readings.count) == (200, 3)
    clock.ahead += 18
    assert (await timed(service), readings.count) == (200, 4)
    clock.ahead += 2
    assert (await timed(service), readings.count) == (503, 5)
    # Also for an address that never existed: the service does not know (V3).
    clock.ahead += 2
    assert await timed(service, path=f"{CHANNEL_PATH}/{'a' * 32}") == 503
    async with client(service) as http:
        health, status = await http.get("/health"), await http.get("/status")
    assert (health.status_code, health.json()["channels_open"]) == (503, 0)
    assert (status.status_code, status.content) == (503, b"")

    readings.fails = False
    clock.ahead += 1.1
    assert await timed(service) == 200


async def test_a_change_counts_after_ten_seconds(
    world: World, make: Make, timed: Timed, clock: Clock, address: OpenedAddress
) -> None:
    """SC-1406, and FR-1417 after a leak."""
    service = make(None)
    assert await timed(service) == 200
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, address.app_secret, "leaked")
        channel_rows.add_secret(conn, "app_secret", "a new one", app=address.app)
    clock.ahead = 10.1
    assert await timed(service) == 401


async def test_health_reads_the_list_without_traffic(
    make: Make, clock: Clock, readings: Readings
) -> None:
    """V5."""
    service = make(None)
    async with client(service) as http:
        for path in ("/health", "/status"):
            clock.ahead += 10.1
            before = readings.count
            assert (await http.get(path)).status_code == 200
            assert readings.count == before + 1


async def test_strangers_cause_no_queries(
    make: Make, timed: Timed, readings: Readings
) -> None:
    """V4: a thousand invented addresses, and twenty calls at the same moment."""
    service = make(None)
    paths = [f"{CHANNEL_PATH}/{n:032}" for n in range(1000)]
    first = await asyncio.gather(*(timed(service, path=path) for path in paths[:20]))
    async with client(service) as http:
        rest = [(await http.post(path)).status_code for path in paths[20:]]
    assert {*first, *rest} == {404}
    assert readings.count == 1


async def test_while_reading_fails_one_try_a_second_is_enough(
    make: Make, timed: Timed, readings: Readings, clock: Clock
) -> None:
    readings.fails = True
    service = make(None)
    assert {await timed(service) for _ in range(20)} == {503}
    assert readings.count == 1
    clock.ahead = 1.1
    assert (await timed(service), readings.count) == (503, 2)


async def test_the_list_is_kept_while_postgres_is_frozen(
    world: World, make: Make, timed: Timed, clock: Clock
) -> None:
    """The answer still comes in time, although the list is asked for first."""
    async with Database() as database:
        service = make(database.port)
        assert await timed(service) == 200
        database.answers.clear()
        clock.ahead = 10.1
        assert await timed(service) == 503  # The delivery cannot be stored.
        assert await timed(service, path=f"{CHANNEL_PATH}/{'a' * 32}") == 404
        database.answers.set()
        await asyncio.sleep(0.2)
        assert await timed(service) == 200
        await service.close()
