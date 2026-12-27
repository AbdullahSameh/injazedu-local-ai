"""The guard of the drill (EC-5; FR-1331, SC-1315; specs/021 contracts/ingress.md G): each limit
just under and just over, read from planted files, and a signal that cannot be read."""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from app.scripts import ingress_drill
from app.scripts.ingress_drill import LIMITS, Crossed, Guard, Host, Limit

CPUS = 6
TICKS_A_SECOND = 100


class Server:
    """A planted server. `run()` lets time pass with a given use of its processors and disk."""

    def __init__(self, folder: Path) -> None:
        self.proc, self.cgroups = folder / "proc", folder / "cgroup"
        self.service = self.cgroups / "system.slice/docker-service1.scope"
        self.model = self.cgroups / "docker/model1"
        for path in (self.proc, self.service, self.model):
            path.mkdir(parents=True)
        self.now = 1000.0
        self._busy = self._idle = self._model_us = self._disk_ms = 0
        self.memory(4.7)
        self.service_memory(60)
        self.run(0, 0, 0, 0)

    def memory(self, gb: float) -> None:
        kb = round(gb * 1024 * 1024)
        (self.proc / "meminfo").write_text(f"MemTotal: 12000000 kB\nMemAvailable:   {kb} kB\n")

    def service_memory(self, mb: float, cache_mb: float = 0, killed: int = 0) -> None:
        def size(value: float) -> int:
            return round(value * 1024 * 1024)

        (self.service / "memory.current").write_text(f"{size(mb + cache_mb)}\n")
        (self.service / "memory.stat").write_text(f"anon 1\ninactive_file {size(cache_mb)}\n")
        (self.service / "memory.events").write_text(f"oom 0\noom_kill {killed}\n")

    def run(self, seconds: float, others: float, model: float, disk: float) -> None:
        """Percentages: of all processors, of all processors, and of the time."""
        self.now += seconds
        total = seconds * CPUS * TICKS_A_SECOND
        busy = total * (others + model) / 100
        self._busy += round(busy)
        self._idle += round(total - busy)
        self._model_us += round(seconds * CPUS * model / 100 * 1e6)
        self._disk_ms += round(seconds * 1000 * disk / 100)
        # user nice system idle iowait irq softirq steal
        line = f"cpu  {self._busy} 0 0 {self._idle - self._idle // 3} {self._idle // 3} 0 0 0 0 0\n"
        cpus = "".join(f"cpu{n} 1 1 1 1 1 1 1 1 0 0\n" for n in range(CPUS))
        (self.proc / "stat").write_text(line + cpus + "intr 5\n")
        (self.proc / "diskstats").write_text(
            f" 7 0 loop0 1 1 1 1 1 1 1 1 0 99999999 1\n"
            f" 8 0 sda 1 1 1 1 1 1 1 1 0 {self._disk_ms} 1\n"
            f" 8 1 sda1 1 1 1 1 1 1 1 1 0 99999999 1\n"
            f" 8 16 sdb 1 1 1 1 1 1 1 1 0 0 1\n"
        )
        (self.model / "cpu.stat").write_text(f"usage_usec {self._model_us}\nuser_usec 1\n")


class Services:
    """The API's `/health` and the panel's `/up`."""

    def __init__(self) -> None:
        self.health: dict[str, Any] = {"status": "ok", "components": {}}
        self.panel = 200
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                api = self.path == "/health"
                body = json.dumps(outer.health).encode() if api else b""
                self.send_response(200 if api and outer.health["status"] == "ok" else outer.panel)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_: object) -> None:
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def updates(self, age_s: int | None) -> None:
        ingestion = {"oldest_pending_update_age_s": age_s}
        self.health["components"] = {"telegram_ingestion": {"ingestion": ingestion}}

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path)


@pytest.fixture
def services() -> Iterator[Services]:
    services = Services()
    yield services
    services.stop()


@pytest.fixture
def guard(server: Server, services: Services) -> Guard:
    host = Host(
        service_id="service1", model_id="model1", proc=server.proc, cgroups=server.cgroups,
        api_url=services.url + "/health", panel_url=services.url + "/up", clock=lambda: server.now,
    )  # fmt: skip
    return Guard(host, clock=lambda: server.now)


def _watch(
    guard: Guard,
    server: Server,
    seconds: int,
    others: float = 15,
    model: float = 0,
    disk: float = 5,
) -> None:
    for _ in range(seconds // 5):
        server.run(5, others, model, disk)
        guard.tick()


def _stopped(guard: Guard, words: str) -> None:
    assert guard.crossed is not None and words in guard.crossed, guard.crossed
    with pytest.raises(Crossed):
        guard.check()


def test_a_quiet_server_lets_the_drill_run(guard: Guard, server: Server) -> None:
    _watch(guard, server, 60)
    guard.may_start(100)
    guard.phase = "during"
    _watch(guard, server, 300)
    guard.check()
    history = guard.history["during", "cpu"]
    assert min(history) == pytest.approx(15, abs=0.1) == max(history)
    assert guard.history["during", "disk"][-1] == pytest.approx(5, abs=0.1)
    assert guard.history["during", "service"][-1] == pytest.approx(60)
    assert guard.history["during", "memory"][-1] == pytest.approx(4.7, abs=0.01)


def test_memory_stops_at_once(guard: Guard, server: Server) -> None:
    server.memory(2.01)
    guard.tick()
    guard.check()
    server.memory(1.99)
    guard.tick()
    _stopped(guard, "memory available on the server: 2.0 GB, under 2")


@pytest.mark.parametrize(("signal", "under", "over"), [("others", 44, 46), ("disk", 59, 61)])
def test_a_mean_over_30_seconds(
    guard: Guard, server: Server, signal: str, under: float, over: float
) -> None:
    _watch(guard, server, 120, **{signal: under})
    guard.check()
    _watch(guard, server, 30, **{signal: over})
    _stopped(guard, "processor used" if signal == "others" else "disk busy")


def test_a_short_peak_is_not_a_mean(guard: Guard, server: Server) -> None:
    _watch(guard, server, 60)
    _watch(guard, server, 5, others=100, disk=100)
    _watch(guard, server, 60)
    guard.check()
    # The same peak for longer.
    _watch(guard, server, 15, others=100)
    _stopped(guard, "processor used")


def test_the_model_may_use_its_processors(guard: Guard, server: Server) -> None:
    """G2: five of six processors, and the others stay at their 15 %."""
    _watch(guard, server, 120, model=83)
    guard.check()
    assert guard.history["before", "cpu"][-1] == pytest.approx(15, abs=0.1)


def test_a_server_without_the_models_container(server: Server, services: Services) -> None:
    host = Host(service_id="service1", proc=server.proc, clock=lambda: server.now)
    host.mark()
    server.run(30, 10, 10, 0)
    host.mark()
    assert host.cpu_percent() == pytest.approx(20, abs=0.1)


def test_health_and_panel_need_two_bad_answers(
    guard: Guard, server: Server, services: Services
) -> None:
    for break_, repair, words in (
        (
            lambda: services.health.update(status="down"),
            lambda: services.health.update(status="ok"), "/health",
        ),
        (
            lambda: setattr(services, "panel", 500), lambda: setattr(services, "panel", 200),
            "/up",
        ),
    ):  # fmt: skip
        break_()
        guard.tick()
        repair()
        guard.tick()
        break_()
        guard.tick()
        guard.check()
        guard.tick()
        _stopped(guard, words)
        repair()
        guard.tick()
        guard.crossed = None


def test_services_that_do_not_answer(guard: Guard, services: Services) -> None:
    services.stop()
    guard.tick()
    guard.check()
    guard.tick()
    _stopped(guard, "twice in a row")


def test_the_oldest_telegram_update(guard: Guard, services: Services) -> None:
    for age in (60, 61, None, 61, 60, 61):
        services.updates(age)
        guard.tick()
        guard.check()
    guard.tick()
    _stopped(guard, "oldest Telegram update not yet processed: 61.0 s, over 60 twice in a row")


def test_the_memory_of_the_service(guard: Guard, server: Server) -> None:
    server.service_memory(179, cache_mb=50)
    guard.tick()
    guard.check()
    server.service_memory(181)
    guard.tick()
    _stopped(guard, "memory of the webhook service: 181.0 MB")


def test_a_service_that_the_kernel_ended(guard: Guard, server: Server) -> None:
    server.service_memory(20, killed=1)
    guard.tick()
    _stopped(guard, "memory of the webhook service")
    assert guard.history["before", "service"] == [math.inf]


def test_deliveries_count_only_when_they_should(guard: Guard, server: Server) -> None:
    guard.add(False, 9)  # Not counted: part 1.
    guard.count(True)
    for n in range(100):
        guard.add(n >= 5, 0.1)
    guard.tick()
    guard.check()
    guard.count(False)
    guard.add(False, 9)
    guard.tick()
    guard.check()
    guard.count(True)
    for n in range(100):
        guard.add(n >= 6, 0.1)
    guard.tick()
    _stopped(guard, "deliveries not stored: 6.0 %")


def test_slow_answers(guard: Guard, server: Server) -> None:
    guard.count(True)
    for n in range(200):
        guard.add(True, 2.5 if n < 2 else 0.1)
    guard.tick()
    guard.check()
    guard.add(True, 2.5)
    guard.tick()
    _stopped(guard, "99th percentile of the answers: 2.5 s")


def test_old_deliveries_are_forgotten(guard: Guard, server: Server) -> None:
    guard.count(True)
    for _ in range(100):
        guard.add(False, 0.1)
    server.run(31, 15, 0, 5)
    for _ in range(100):
        guard.add(True, 0.1)
    guard.tick()
    guard.check()


@pytest.mark.parametrize(
    ("file", "words"),
    [
        ("proc/meminfo", "memory available"), ("proc/stat", "processor"),
        ("proc/diskstats", "processor"),  # Read together, and the first of the two is named.
        ("cgroup/docker/model1/cpu.stat", "processor"),
        ("cgroup/system.slice/docker-service1.scope/memory.current", "webhook service"),
    ],
)  # fmt: skip
def test_a_signal_that_cannot_be_read_counts_as_crossed(
    guard: Guard, server: Server, tmp_path: Path, file: str, words: str
) -> None:
    text = (tmp_path / file).read_text()
    (tmp_path / file).unlink()
    guard.tick()
    guard.check()
    (tmp_path / file).write_text(text)
    guard.tick()
    (tmp_path / file).write_text("something else")
    guard.tick()
    guard.check()
    guard.tick()
    _stopped(guard, words)
    assert guard.crossed is not None and "could not be read twice in a row" in guard.crossed


def test_a_stopped_service_has_no_memory_to_read(guard: Guard, server: Server) -> None:
    (server.service / "memory.current").unlink()
    guard.service_is_stopped = True
    guard.tick()
    guard.tick()
    guard.check()


def test_a_guard_that_stands_still_or_fails(guard: Guard, server: Server) -> None:
    guard.tick()
    server.now += 30
    guard.check()
    server.now += 1
    with pytest.raises(Crossed, match="the guard itself does not answer"):
        guard.check()
    guard.crossed = None
    guard.limits = {}
    guard._read = lambda: 1 / 0  # type: ignore[method-assign,assignment,return-value]
    guard.tick()
    _stopped(guard, "the guard failed (ZeroDivisionError)")


@pytest.mark.parametrize(
    ("others", "free_gb", "words"),
    [(29, 11, None), (31, 11, "the server is busy"), (15, 9, "free disk: 9.0 GB")],
)
def test_the_start(
    guard: Guard, server: Server, others: float, free_gb: float, words: str | None
) -> None:
    _watch(guard, server, 60, others=others)
    if words is None:
        guard.may_start(free_gb)
        return
    with pytest.raises(Crossed, match=words):
        guard.may_start(free_gb)


def test_no_start_when_the_watch_read_nothing(guard: Guard) -> None:
    guard.tick()
    with pytest.raises(Crossed, match="the server is busy"):
        guard.may_start(100)


def test_the_limits_of_the_contract_and_only_stricter_ones() -> None:
    assert {name: (limit.limit, limit.times) for name, limit in LIMITS.items()} == {
        "memory": (2.0, 1), "cpu": (45, 1), "disk": (60, 1), "health": (0, 2), "panel": (0, 2),
        "updates": (60, 2), "service": (180, 1), "lost": (5, 1), "slow": (2.0, 1),
    }  # fmt: skip
    assert (ingress_drill.TICK_S, ingress_drill.MEAN_S, ingress_drill.WATCH_S) == (5, 30, 60)
    assert LIMITS["cpu"].stricter(10).limit == 10
    assert LIMITS["memory"].stricter(99).crossed_by(4.7)
    for limit, value in ((LIMITS["cpu"], 46), (LIMITS["memory"], 1.9)):
        with pytest.raises(ValueError):
            Limit.stricter(limit, value)
