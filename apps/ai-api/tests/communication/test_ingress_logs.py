"""No body, token, secret, signature or password in any line the service writes, whatever fails
(PF-M4-A5, EC-8; FR-1314, SC-1307; specs/021 contracts/ingress.md D4, W7, W8, Q4–Q6).

The service runs as production starts it, in a process of its own, and everything it writes is read.
`scripts/check_ingress_logs.sh` repeats this with the real image, nginx and Postgres's own log.

Amended by PF-M4b (2026-12-28): the key, the sealed values, a former secret and the key in the
address are planted too, and the vault's own errors (specs/022 contracts/webhook-addresses.md Q7,
Q8).
"""

from __future__ import annotations

import contextlib
import json
import os
import socket
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from tests.communication.conftest import World, role_url
from tests.support import channel_rows
from tests.support.channel_rows import TestKey
from tests.support.ingress import APP_SECRET, VERIFY_TOKEN, OpenedAddress, new_address, signed

WORDS = "planted-words-of-a-customer"
BODY = json.dumps({"text": WORDS}).encode()
PASSWORD = "planted-password"
SIGNATURE = signed(BODY)["X-Hub-Signature-256"].removeprefix("sha256=")
FORMER = "planted-former-secret"
KEY = TestKey("ingress")
PLANTED = (
    WORDS, APP_SECRET, VERIFY_TOKEN, SIGNATURE, PASSWORD, os.environ["AI_INGRESS_PASSWORD"], FORMER,
    bytes(KEY.private).hex(),
)  # fmt: skip


class Service:
    def __init__(
        self, folder: Path, database_url: str | None, before: str, address: OpenedAddress,
        planted: tuple[str, ...],
    ) -> None:  # fmt: skip
        self.path, self._planted = address.path, (*PLANTED, *planted, address.path[-32:])
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._log = folder / "log"
        environment = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME")}
        if database_url:
            environment["DATABASE_URL"] = database_url
        code = f"""
            import pathlib
            from app import ingress_main
            {before}
            ingress_main.main({self.port}, pathlib.Path({str(folder)!r}))
        """
        with self._log.open("wb") as log:
            self._process = subprocess.Popen(
                [sys.executable, "-c", textwrap.dedent(code)],
                stdout=log, stderr=log, env=environment, cwd=Path(__file__).parents[2],
            )  # fmt: skip

    def ready(self) -> Service:
        for _ in range(100):
            with contextlib.suppress(httpx.TransportError):
                httpx.get(self.url + "/health", timeout=10)
                return self
            time.sleep(0.1)
        raise AssertionError(self._log.read_text())

    def post(self, body: bytes = BODY, headers: dict[str, str] | None = None) -> int:
        headers = signed(body) if headers is None else headers
        url = self.url + self.path
        return httpx.post(url, content=body, headers=headers, timeout=20).status_code

    def raw(self, data: bytes, *, wait: bool = True) -> bytes:
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as connection:
            connection.sendall(data)
            return connection.recv(4096) if wait else b""

    def end(self) -> list[dict[str, str]]:
        """Every line it wrote, each of them ours, and none of them with a planted word."""
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._process.wait(0.1)
        self._process.terminate()
        self._process.wait(15)
        written = self._log.read_text()
        assert not [word for word in self._planted if word in written], written
        assert "Traceback" not in written
        assert "/webhooks/" not in written and "hub." not in written
        return [json.loads(line) for line in written.splitlines()]


def _said(lines: list[dict[str, str]], words: str) -> bool:
    return any(words in line["message"] for line in lines)


Start = Callable[..., Service]


@pytest.fixture
def address(world: World) -> OpenedAddress:
    opened = new_address(world.migrator, world.meta_app, app_secret=FORMER)
    with world.migrator.begin() as conn:
        conn.execute(
            text("UPDATE vault_secrets SET valid_until = now() + interval '7 days' WHERE id = :s"),
            {"s": opened.app_secret},
        )
        channel_rows.add_secret(conn, "app_secret", APP_SECRET, app=opened.app)
    return opened


@pytest.fixture
def start(tmp_path: Path, world: World, address: OpenedAddress) -> Iterator[Start]:
    KEY.write(tmp_path)
    sealed = tuple(row.sealed.hex() for row in world.rows("SELECT sealed FROM vault_sealed"))
    started: list[Service] = []
    good = role_url("ai_ingress").render_as_string(hide_password=False)

    def run(database_url: str | None = good, before: str = "") -> Service:
        started.append(Service(tmp_path, database_url, before, address, sealed))
        return started[-1]

    yield run
    for service in started:
        service._process.kill()


def test_all_that_can_be_sent(start: Start) -> None:
    service = start().ready()
    handshake = f"{service.url}{service.path}?hub.mode=subscribe&hub.challenge={WORDS}"
    handshake += "&hub.verify_token="
    assert httpx.get(handshake + VERIFY_TOKEN).text == WORDS
    assert httpx.get(f"{handshake}{VERIFY_TOKEN}x").status_code == 403
    assert service.post() == 200
    assert service.post(headers={}) == 401
    assert service.post(headers=signed(BODY, "wrong")) == 401
    assert service.post(BODY + b"]") == 400
    assert service.post(b'"' + b"x" * 5_000_000 + b'"') == 413
    # Not HTTP; a caller who leaves in the middle; a header too long; an upgrade.
    assert b"400" in service.raw(f"{WORDS} {VERIFY_TOKEN}\r\n\r\n".encode())
    head = f"POST {service.path} HTTP/1.1\r\nHost: x\r\nX-Hub-Signature-256: sha256={SIGNATURE}\r\n"
    service.raw(f"{head}Content-Length: 9000\r\n\r\n{WORDS}".encode(), wait=False)
    service.raw(f"{head}X-Long: {VERIFY_TOKEN * 9000}\r\n\r\n".encode(), wait=False)
    upgrade = f"GET {service.path}?hub.verify_token={VERIFY_TOKEN} HTTP/1.1\r\nHost: x\r\n"
    service.raw(f"{upgrade}Connection: Upgrade\r\nUpgrade: websocket\r\n\r\n".encode())
    assert service.post() == 200
    lines = service.end()
    assert _said(lines, "a delivery with a right signature was not readable")
    assert _said(lines, "Shutting down")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"password": PASSWORD}, "OperationalError"),
        ({"port": 1}, "OperationalError"),
        ({"database": "planted-words-of-a-customer"}, "OperationalError"),
        # The panel's login may read a little and may not add.
        ({"username": "ai_control", "password": "AI_CONTROL_PASSWORD"}, "ProgrammingError"),
    ],
    ids=["wrong password", "nobody listens", "no such database", "no right"],
)
def test_postgres_refuses(start: Start, change: dict[str, object], reason: str) -> None:
    if change.get("username"):
        change = {**change, "password": os.environ[str(change["password"])]}
    url = role_url("ai_ingress").set(**change)  # type: ignore[arg-type]
    service = start(url.render_as_string(hide_password=False)).ready()
    assert service.post() == 503
    assert _said(service.end(), f"the open addresses could not be read ({reason})")


def test_postgres_refuses_to_store(start: Start, world: World) -> None:
    """The list is known already, and the delivery meets an error that quotes the statement."""
    service = start().ready()
    assert service.post() == 200
    world.rows("REVOKE INSERT (body) ON inbound_events FROM ai_ingress")
    try:
        assert service.post(BODY + b" ") == 503
    finally:
        world.rows("GRANT INSERT (body) ON inbound_events TO ai_ingress")
    assert _said(service.end(), "a delivery was not stored (ProgrammingError)")


@pytest.mark.parametrize("written", ["", "ff", f"{bytes(KEY.private).hex()}00", None, "other"])
def test_a_key_that_is_missing_or_wrong(start: Start, tmp_path: Path, written: str | None) -> None:
    """Q7: the address is closed, and nothing says what was in the file."""
    file = tmp_path / f"{KEY.name}.key"
    if written is None:
        file.unlink()
    else:
        other = bytes(TestKey("ingress", "another").private).hex()
        file.write_text(other if written == "other" else written)
    service = start().ready()
    assert service.post() == 404
    service.end()


def test_a_damaged_value_and_a_view_without_rights(start: Start, world: World) -> None:
    """Q8."""
    world.rows("UPDATE vault_sealed SET sealed = sealed || '\\x00'::bytea")
    service = start().ready()
    assert service.post() == 404
    service.end()
    world.rows("REVOKE SELECT ON open_webhook_addresses FROM ai_ingress")
    try:
        service = start().ready()
        assert service.post() == 503
        assert _said(service.end(), "the open addresses could not be read (ProgrammingError)")
    finally:
        world.rows("GRANT SELECT ON open_webhook_addresses TO ai_ingress")


def test_postgres_refuses_the_row(start: Start) -> None:
    """Its error quotes the row, and the JSON it could not read."""
    service = start(before="""
            from sqlalchemy import text
            def refused(conn, channel, body, app, address):
                conn.execute(
                    text("INSERT INTO inbound_events (provider, body_sha256, body, signature_ok)"
                         " VALUES (:p, 'short', CAST(:b AS jsonb), true)"),
                    {"p": channel, "b": body.decode()})
            ingress_main.record_inbound = refused
    """).ready()  # fmt: skip
    assert service.post() == 503
    assert service.post(BODY[:-1]) == 503
    lines = service.end()
    assert _said(lines, "a delivery was not stored (IntegrityError)")
    assert _said(lines, "a delivery was not stored (DataError)")


def test_errors_nobody_foresaw(start: Start) -> None:
    """In the handler; in a task nobody waits for; in a place Python can only report."""
    service = start(before=f"""
            import asyncio
            class Falls:
                def __del__(self):
                    raise ValueError({WORDS!r})
            async def alone():
                raise RuntimeError({WORDS!r})
            def broken(*args):
                asyncio.get_running_loop().create_task(alone())
                Falls()
                raise LookupError({WORDS!r} + {VERIFY_TOKEN!r})
            ingress_main.answer_handshake = broken
            ingress_main.claimed_signature = broken
    """).ready()  # fmt: skip
    query = f"?hub.verify_token={VERIFY_TOKEN}"
    assert httpx.get(service.url + service.path + query).status_code == 503
    assert service.post() == 503
    lines = service.end()
    assert _said(lines, "no answer could be made (LookupError)")
    assert _said(lines, "an error had nowhere to go (ValueError)")
    assert _said(lines, "a message of a library was left out (RuntimeError)")


BROKEN_START = f"""
            def broken(*args):
                raise RuntimeError({PASSWORD!r})
            ingress_main.Ingress = broken
"""


@pytest.mark.parametrize(
    ("url", "before", "reason"),
    [
        (None, "", "KeyError"),
        (f"postgresql+psycopg://ai_ingress:{PASSWORD}@db:notaport/x", "", "ValueError"),
        ("postgresql+psycopg://nobody@localhost/x", BROKEN_START, "RuntimeError"),
    ],
    ids=["no address", "a broken address", "an error at the start"],
)
def test_it_cannot_start(start: Start, url: str | None, before: str, reason: str) -> None:
    service = start(url, before)
    assert service._process.wait(20) == 1
    assert _said(service.end(), f"stopped by an error ({reason})")
