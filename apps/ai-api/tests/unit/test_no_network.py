"""CM-M2: the net under every test (FR-1559). A test that calls somebody fails, whatever the code
under test does with the error."""

from __future__ import annotations

import asyncio
import contextlib
import socket
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from app.providers.channels.base import Credentials, Secret
from app.providers.channels.whatsapp_cloud.graph import Graph

from tests.support import no_network


@pytest.fixture(autouse=True)
def tried(_nobody_else_is_called: None) -> Iterator[list[str]]:
    yield no_network.attempts
    no_network.attempts.clear()  # They were wanted here.


async def _the_real_meta() -> None:
    async with Graph(Credentials("1", Secret("invented"), Secret("invented"))) as graph:
        await graph.get("1", {})


@pytest.mark.parametrize(
    ("call", "host"),
    [
        (lambda: asyncio.run(_the_real_meta()), "graph.facebook.com"),
        (lambda: httpx.get("https://api.telegram.org/"), "api.telegram.org"),
        (lambda: socket.create_connection(("192.0.2.1", 443), timeout=1), "192.0.2.1"),
        (lambda: socket.socket().connect(("192.0.2.1", 443)), "192.0.2.1"),
        (lambda: socket.socket().connect_ex(("192.0.2.1", 443)), "192.0.2.1"),
    ],
)
def test_nobody_is_reached(call: Callable[[], Any], host: str, tried: list[str]) -> None:
    with pytest.raises(Exception):  # noqa: B017  Each client has its own.
        call()
    assert set(tried) == {host}


def test_this_computer_is(tried: list[str]) -> None:
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        for host in ("127.0.0.1", "localhost"):
            socket.create_connection((host, port), timeout=5).close()
    assert tried == []


@pytest.mark.parametrize("name", ["ai-ingress", "no-such-service.invalid"])
def test_a_name_that_nobody_has_is_no_attempt(name: str, tried: list[str]) -> None:
    """Our own services under their names in Docker: not asked about outside, and no fault."""
    with pytest.raises(socket.gaierror):
        socket.create_connection((name, 8080), timeout=1)
    assert tried == []


def test_a_swallowed_attempt_fails_the_test() -> None:
    test = no_network.watched()
    next(test)
    with contextlib.suppress(OSError):
        socket.getaddrinfo("graph.facebook.com", 443)
    with pytest.raises(AssertionError, match="graph.facebook.com"):
        next(test)
