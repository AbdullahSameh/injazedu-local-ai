"""PF-M4a: what `ai-api` learns from the public webhook service, and what System health makes of it
(FR-1323…FR-1325, SC-1311; specs/021 contracts/ingress.md H1, H2)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from app.application.health_parts import STOPPED, UNKNOWN, WORKING, Verdict, _ingress, note
from app.application.health_service import ComponentState, ProbeSpec, run_health_check
from app.application.probes import ingress as probe
from app.ingress_main import Ingress
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from tests.communication.conftest import World, role_url
from tests.support.ingress import client

TOLD = {"can_store": True, "channels_open": 0, "signatures_refused_1h": 0, "unreadable_1h": 0}


@pytest.fixture
async def engine(head: None) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(role_url("ai_app"))
    yield engine
    await engine.dispose()


@asynccontextmanager
async def _service(body: bytes, status: int = 200, delay_s: float = 0) -> AsyncIterator[str]:
    async def answer(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await reader.readuntil(b"\r\n\r\n")
        await asyncio.sleep(delay_s)
        head = f"HTTP/1.1 {status} X\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n"
        writer.write(head.encode() + body)
        writer.close()

    server = await asyncio.start_server(answer, "127.0.0.1", 0)
    try:
        yield f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/health"
    finally:
        server.close()


async def _word(engine: AsyncEngine, url: str) -> Verdict:
    """As `/health` runs it, with a required part beside it that works."""
    report = await run_health_check(
        [ProbeSpec("ingress", probe.REQUIRED, lambda: probe.check(engine, url=url))]
    )
    assert report.status == ComponentState.OK, "H2: it never changes the overall answer"
    return _ingress(report.components["ingress"])


async def test_nobody_answers(engine: AsyncEngine) -> None:
    gone = Verdict(STOPPED, (note("ingress_gone"),))
    assert await _word(engine, "http://127.0.0.1:1/health") == gone
    assert await _word(engine, "http://no-such-service.invalid:8080/health") == gone


async def test_an_answer_that_is_too_late(engine: AsyncEngine) -> None:
    async with _service(json.dumps(TOLD).encode(), delay_s=3) as url:
        assert await _word(engine, url) == Verdict(STOPPED, (note("ingress_gone"),))


async def test_it_cannot_store(engine: AsyncEngine) -> None:
    told = {**TOLD, "can_store": False, "channels_open": 1, "signatures_refused_1h": 9}
    async with _service(json.dumps(told).encode(), 503) as url:
        assert await _word(engine, url) == Verdict(STOPPED, (note("ingress_cannot_store"),))


@pytest.mark.parametrize(
    "body", [b"Service Unavailable", b"{}", b"[]", b'{"can_store": true}', b""]
)
async def test_another_answer_is_not_a_report(engine: AsyncEngine, body: bytes) -> None:
    async with _service(body, 503) as url:
        assert await _word(engine, url) == Verdict(UNKNOWN, (note("check_failed"),))


async def test_it_works(engine: AsyncEngine, world: World) -> None:
    async with _service(json.dumps(TOLD).encode()) as url:
        assert await _word(engine, url) == Verdict(WORKING, (note("no_channel_open"),))
    with world.migrator.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO inbound_events (provider, body_sha256, body, signature_ok, received_at)
                VALUES ('whatsapp_cloud', repeat('a', 64), '{}', true, now() - interval '2 hours'),
                    ('whatsapp_cloud', repeat('b', 64), '{}', true, now() - interval '90 seconds')
            """)
        )
    told = {**TOLD, "channels_open": 1, "signatures_refused_1h": 3, "unreadable_1h": 2}
    async with _service(json.dumps(told).encode()) as url:
        word = await _word(engine, url)
    assert word.state == WORKING
    assert word.notes[:3] == (
        note("channels_open", count=1),
        note("signatures_refused", count=3),
        note("unreadable_refused", count=2),
    )
    (last,) = word.notes[3:]
    assert last["code"] == "last_delivery" and 90 <= last["age_s"] <= 95


async def test_the_real_service_gives_the_report_that_is_read(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    service = Ingress(role_url("ai_ingress").render_as_string(hide_password=False), tmp_path)
    async with client(service) as http:
        told = (await http.get("/health")).json()
    await service.close()
    assert told == TOLD
