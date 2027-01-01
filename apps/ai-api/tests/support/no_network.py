"""No test reaches another computer (CM-M2, FR-1559): neither Meta, nor Telegram, nor anybody else.

A forgotten stand-in would otherwise call the real one, and nobody would see it: the code under test
takes the refusal for one of the answers it can get. So the attempt is refused below every client,
and the test fails at its end, also when the code has swallowed the error. Postgres is not concerned
(`libpq` opens its own line); its address is checked by `app.infrastructure.test_safety`."""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterator
from typing import Any

attempts: list[str] = []

_resolve = socket.getaddrinfo
_connect = socket.socket.connect
_connect_ex = socket.socket.connect_ex


def _is_here(host: Any) -> bool:
    name = host.decode() if isinstance(host, bytes) else host
    if name in (None, "", "localhost"):
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def _is_nobody(name: str) -> bool:
    """A service of our own (`ai-ingress`), which only Docker's network knows, or a name that no
    computer can have (RFC 2606). Outside there is nobody to reach, so the test is not at fault."""
    return ("." not in name and ":" not in name) or name.endswith(".invalid")


def _check(host: Any) -> None:
    if _is_here(host):
        return
    name = host.decode() if isinstance(host, bytes) else str(host)
    if _is_nobody(name):
        raise socket.gaierror(socket.EAI_NONAME, "nobody has this name")
    attempts.append(name)
    raise OSError(f"a test must not reach {name}")


def _of(line: socket.socket, address: Any) -> None:
    if line.family in (socket.AF_INET, socket.AF_INET6):
        _check(address[0])


def _guarded_resolve(host: Any, *args: Any, **kwargs: Any) -> Any:
    _check(host)
    return _resolve(host, *args, **kwargs)


def _guarded_connect(self: socket.socket, address: Any) -> None:
    _of(self, address)
    _connect(self, address)


def _guarded_connect_ex(self: socket.socket, address: Any) -> int:
    _of(self, address)
    return _connect_ex(self, address)


def watched() -> Iterator[None]:
    """Around each test."""
    attempts.clear()
    yield
    assert not attempts, f"a test called {attempts}"


def install() -> None:
    socket.getaddrinfo = _guarded_resolve
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign, assignment]
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign, assignment]
