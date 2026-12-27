"""PF-M4-A3: no "received" without a stored row, and an answer within 5 seconds, whatever Postgres
does (FR-1305, FR-1306, FR-1309, SC-1304, SC-1305; specs/021 contracts/ingress.md D3, N1)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import pytest
from app import ingress_main
from app.application.communication.inbox import record_inbound
from app.ingress_main import Ingress
from sqlalchemy import Connection, text

from tests.communication.conftest import World, role_url
from tests.support.fake_channel import delivery, message
from tests.support.ingress import PATH, client, open_channel, signed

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
async def make(tmp_path: Path, head: None) -> AsyncIterator[Make]:
    open_channel(tmp_path)
    made: list[Ingress] = []

    def service(port: int | None = None) -> Ingress:
        url = role_url("ai_ingress")
        url = url.set(host="127.0.0.1", port=port) if port else url
        made.append(Ingress(url.render_as_string(hide_password=False), tmp_path))
        return made[-1]

    yield service
    for each in made:
        await each.close()


async def _timed(service: Ingress, body: bytes = BODY) -> int:
    start = time.monotonic()
    async with client(service) as http:
        answer = await http.post(PATH, content=body, headers=signed(body), timeout=30)
    assert time.monotonic() - start < SLOWEST_S
    assert answer.content == b""
    return answer.status_code


async def test_postgres_refuses_and_comes_back(world: World, make: Make) -> None:
    async with Database() as database:
        port = database.port
    service = make(port)
    assert await _timed(service) == 503
    server = await asyncio.start_server(database._serve, "127.0.0.1", port)
    async with server:
        assert [await _timed(service), await _timed(service)] == [200, 200]
        await service.close()
    assert world.count("inbound_events") == 1


async def test_postgres_accepts_and_never_answers(world: World, make: Make) -> None:
    async with Database() as database:
        database.answers.clear()
        assert await _timed(make(database.port)) == 503


async def test_postgres_freezes_in_use_and_thaws(world: World, make: Make) -> None:
    """Eight deliveries wait for five connections, and still each gets its answer in time."""
    bodies = [b'{"n": %d}' % n for n in range(8)]
    async with Database() as database:
        service = make(database.port)
        assert await _timed(service) == 200
        database.answers.clear()
        assert await asyncio.gather(*(_timed(service, body) for body in bodies)) == [503] * 8
        async with client(service) as http:
            assert (await http.get("/health")).status_code == 503
        database.answers.set()
        for body in bodies:
            assert await _timed(service, body) == 200
        assert (await _count(world)) == 1 + 8
        assert not service._late
        await service.close()


async def _count(world: World) -> int:
    return await asyncio.to_thread(world.count, "inbound_events")


async def test_the_table_is_locked(world: World, make: Make) -> None:
    service = make(None)
    with world.migrator.connect() as conn:
        conn.execute(text("LOCK TABLE inbound_events"))
        assert await _timed(service) == 503
        conn.rollback()
    assert world.count("inbound_events") == 0
    assert await _timed(service) == 200


async def test_the_commit_fails(world: World, make: Make, monkeypatch: pytest.MonkeyPatch) -> None:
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
    assert await _timed(service) == 503
    assert keep == [True]
    assert world.count("inbound_events") == 0
    monkeypatch.undo()
    assert await _timed(service) == 200
    assert world.count("inbound_events") == 1


async def test_many_copies_at_once_give_one_row(world: World, make: Make) -> None:
    service = make(None)
    assert await asyncio.gather(*(_timed(service) for _ in range(20))) == [200] * 20
    assert world.count("inbound_events") == 1


async def test_without_redis_and_workers_everything_waits(
    world: World, make: Make, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SC-1305. The service has no Redis to lose. Afterwards the dispatcher finds all of it."""
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    service = make(None)
    raws = [
        json.dumps(delivery(world.external_id, message(world.person, f"m{n}"))).encode()
        for n in range(100)
    ]
    assert [await _timed(service, raw) for raw in raws] == [200] * 100

    def process_all() -> None:
        events, _ = world.dispatch()
        assert len(events) == 100
        for _tenant, event in events:
            world.process(event)

    await asyncio.to_thread(process_all)
    states = world.rows("SELECT state, count(*) n FROM inbound_events GROUP BY 1")
    assert [tuple(row) for row in states] == [("processed", 100)]
    assert world.count("messages") == 100
