"""The drill's sender (FR-1326; specs/021 contracts/ingress.md T): its own parts, against a small
server that answers as a test wants. The real service is tried by the smoke (quickstart §1).

Amended by PF-M4b (2026-12-28): the address has a key, and there is a short form (specs/022
contracts/webhook-addresses.md G9, G10)."""

from __future__ import annotations

import itertools
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast

import pytest
from app.scripts import ingress_drill
from app.scripts.ingress_drill import (
    Crossed,
    Drill,
    Guard,
    Host,
    Report,
    load,
    pauses,
    percentile,
    sign,
)

Answers = Callable[[str, bytes, str], int]
PATH = f"/webhooks/whatsapp_cloud/{'k' * 32}"


class Target:
    def __init__(self) -> None:
        self.answer: Answers = lambda method, body, signature: 200
        self.seen: list[bytes] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self) -> None:
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.seen.append(body)
                signature = self.headers.get("X-Hub-Signature-256") or ""
                self.send_response(outer.answer(self.command, body, signature))
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_GET = do_POST = _reply  # noqa: N815

            def log_message(self, *_: object) -> None:
                pass

        class Server(ThreadingHTTPServer):
            request_queue_size = 100  # Its own 5 refuse some of 40 calls at once.

        self._server = Server(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def target() -> Iterator[Target]:
    target = Target()
    yield target
    target.stop()


@pytest.fixture
def drill(target: Target) -> Drill:
    # No tick runs, so nothing is crossed unless a test says so.
    guard = Guard(cast(Host, None), clock=lambda: 0.0)
    return Drill(target.url, PATH, "secret", "token", guard, Report())


def test_the_signature_against_a_known_value() -> None:
    # Computed with `openssl dgst -sha256 -hmac secret`.
    known = "88aab3ede8d3adf94d26ab90d3bafd4a2083070c3bcce9c014ee04a443847c0b"
    assert sign("secret", b"hello") == "sha256=" + known


def test_the_percentile_is_a_measured_value() -> None:
    values = [float(n) for n in range(1, 101)]
    assert [percentile(values, p) for p in (1, 50, 99, 100)] == [1, 50, 99, 100]
    assert percentile([3.0, 1.0, 2.0], 50) == 2.0
    assert percentile([7.0], 99) == 7.0


def test_the_pauses_grow_and_the_load_too() -> None:
    assert list(itertools.islice(pauses(), 8)) == [1, 2, 4, 8, 16, 30, 30, 30]
    assert load(10) == [(5, 30), (10, 30), (20, 600)]
    assert load(10, short=True) == [(20, 120)]


def test_every_body_is_another_one_and_has_its_size(drill: Drill) -> None:
    bodies = {drill.body() for _ in range(50)} | {drill.body(3_000_000)}
    assert len(bodies) == 51
    assert max(map(len, bodies)) == pytest.approx(3_000_000, abs=10)


def test_a_steady_load(
    drill: Drill,
    target: Target,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ingress_drill, "load", lambda minutes, short: [(10, 0.5), (50, minutes)])
    monkeypatch.setattr(ingress_drill, "pauses", lambda: itertools.repeat(0.0))
    drill.steady(1)
    assert len(set(target.seen)) == 55 == drill.stored
    assert not drill._report.failed
    out = capsys.readouterr().out
    assert "pass  nothing lost (A1): 50/50, 0 had to be sent again" in out

    # A refused delivery is sent again, as a provider does.
    refused = iter([200] * 20 + [503, 503])
    target.answer = lambda *_: next(refused, 200)
    drill.steady(1)
    assert not drill._report.failed
    assert "pass  nothing lost (A1): 50/50, 2 had to be sent again" in capsys.readouterr().out
    assert drill.stored == 2 * 55

    # Only the last step counts, and one that is never stored is enough.
    drill._numbers = itertools.count(1000)
    target.answer = lambda method, body, signature: 503 if b'"n": 1020,' in body else 200
    drill.steady(1)
    assert drill._report.failed
    assert "FAIL  nothing lost (A1): 49/50, 1 had to be sent again" in capsys.readouterr().out
    assert drill.stored == 3 * 55 - 1


@pytest.mark.parametrize(
    ("times", "failed"),
    [
        ([0.1] * 98 + [1.0, 5.0], []),
        ([0.1] * 98 + [1.1, 1.1], ["99 % within 1 second (A1)"]),
        ([0.1] * 99 + [5.1], ["every answer within 5 seconds (A1)"]),
    ],
)
def test_the_times_that_pass(
    drill: Drill,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    times: list[float],
    failed: list[str],
) -> None:
    monkeypatch.setattr(ingress_drill, "load", lambda *_: [(100, 1)])
    monkeypatch.setattr(drill, "_at_rate", lambda rate, seconds: (times, []))
    drill.steady(1)
    out = capsys.readouterr().out
    assert [line[8:].split(":")[0] for line in out.splitlines() if "  FAIL  " in line] == failed


def test_the_load_stops_at_once(
    drill: Drill, target: Target, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ingress_drill, "load", lambda *_: [(50, 60)])

    def answer(*_: object) -> int:
        if len(target.seen) == 20:
            drill._guard.crossed = "too much"
        return 200

    target.answer = answer
    with pytest.raises(Crossed, match="too much"):
        drill.steady(1)
    assert len(target.seen) < 25


def test_large_bodies_must_be_refused(
    drill: Drill,
    target: Target,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ingress_drill.time, "sleep", lambda _: None)
    # 40 times 4 MB at once is more than the network buffers of macOS always hold.
    monkeypatch.setattr(ingress_drill, "MAX_BODY_BYTES", 20_000)
    target.answer = lambda method, body, signature: 401 if len(body) > 9999 else 200
    drill.large()
    assert not drill._report.failed
    assert "40 times 401" in capsys.readouterr().out
    target.answer = lambda *_: 200
    drill.large()
    assert drill._report.failed


def test_a_stop_loses_nothing(
    drill: Drill,
    target: Target,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ingress_drill, "pauses", lambda: itertools.repeat(0.3))
    down = False

    def say(line: str) -> None:
        nonlocal down
        down = {"@stop": True, "@start": False}.get(line, down)
        print(line)

    monkeypatch.setattr(drill._report, "say", say)
    target.answer = lambda *_: 502 if down else 200
    drill.outage(before_s=1, stopped_s=2, after_s=1)
    out = capsys.readouterr().out
    assert out.index("@stop") < out.index("@start")
    assert "pass  all stored in the end: 4/4" in out
    assert "pass  the stop was felt: 2" in out
    assert drill.stored == 4 == len(set(target.seen))


def test_nobody_there_is_an_answer_too(drill: Drill, target: Target) -> None:
    target.stop()
    assert drill.deliver(b"{}") == 0
