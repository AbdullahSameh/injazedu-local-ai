"""The drill of the public webhook address: it sends synthetic signed deliveries, measures the
answers, and watches the server all the time (PF-M4a; specs/021 contracts/ingress.md T and G).

`scripts/prod/ingress-drill.sh` starts it in a container of its own, after it gave the service a
database, a key and an address that exist for the drill only. Do not start it by hand.

Amended by PF-M4b (2026-12-28): the address has a key, and `--short` (specs/022
contracts/webhook-addresses.md G9, G10).

The guard protects what already runs on the server. It reads the signals every 5 seconds, and at a
limit the drill sends nothing more and ends with status 3. The limits are our choice (G7).

Standard library only, and it signs with code of its own: it tests the service from outside.
Two lines are for the shell script: `@stop` and `@start`, for the service.
"""

from __future__ import annotations

import argparse
import hashlib
import heapq
import hmac
import http.client
import itertools
import json
import math
import os
import re
import secrets
import shutil
import ssl
import sys
import threading
import time
import urllib.request
from collections import defaultdict, deque
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

# What `ingress_drill_setup` wrote: the address in the path, and its two secrets.
ADDRESS = Path("/drill")
MAX_BODY_BYTES = 4 * 1024 * 1024

# --- The guard (contract G) ---

TICK_S = 5.0
MEAN_S = 30.0
WATCH_S = 60.0
START_CPU_PERCENT = 30.0
START_DISK_FREE_GB = 10.0


@dataclass(frozen=True)
class Limit:
    words: str
    limit: float
    unit: str
    times: int = 1  # How often in a row it must be over.
    below: bool = False  # The one limit that is a minimum.

    def crossed_by(self, value: float) -> bool:
        return value < self.limit if self.below else value > self.limit

    def stricter(self, value: float) -> Limit:
        if value < self.limit if self.below else value > self.limit:
            raise ValueError("a limit can only be made stricter")
        return Limit(self.words, value, self.unit, self.times, self.below)


# G1. `health` and `panel` are 1 for a bad answer and 0 for a good one.
LIMITS: dict[str, Limit] = {
    "memory": Limit("memory available on the server", 2.0, "GB", below=True),
    "cpu": Limit("processor used by everything except the model", 45, "%"),
    "disk": Limit("disk busy", 60, "%"),
    "health": Limit("bad answers of the API's /health", 0, "", times=2),
    "panel": Limit("bad answers of the panel's /up", 0, "", times=2),
    "updates": Limit("oldest Telegram update not yet processed", 60, "s", times=2),
    "service": Limit("memory of the webhook service", 180, "MB"),
    "lost": Limit("deliveries not stored", 5, "%"),
    "slow": Limit("99th percentile of the answers", 2.0, "s"),
}
_DISK = re.compile(r"(sd|vd|xvd)[a-z]+|nvme\d+n\d+")

Reading = float | None | Exception


@dataclass(frozen=True)
class _Mark:
    at: float
    busy: int
    total: int
    model_us: int
    disks: dict[str, int]


class Host:
    """What the kernel and the existing services say. Inside a container `/proc` counts for the
    whole server; `cgroups` is the server's own folder, mounted read-only."""

    def __init__(
        self,
        *,
        service_id: str,
        model_id: str = "",
        api_url: str = "http://ai-api:8000/health",
        panel_url: str = "http://ai-control:8080/up",
        proc: Path = Path("/proc"),
        cgroups: Path = Path("/host/cgroup"),
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._service_id, self._model_id = service_id, model_id
        self._api_url, self._panel_url = api_url, panel_url
        self._proc, self._cgroups, self._clock = proc, cgroups, clock
        self._marks: deque[_Mark] = deque()
        self._cpus = 1

    def memory_gb(self) -> float:
        found = re.search(r"^MemAvailable:\s+(\d+) kB", self._text("meminfo"), re.M)
        if found is None:
            raise ValueError("no MemAvailable")
        return int(found[1]) / 1024 / 1024

    def mark(self) -> None:
        """One reading of the counters. The two means are taken between the marks."""
        stat = self._text("stat")
        fields = [int(n) for n in stat.split("\n", 1)[0].split()[1:9]]
        disks = {}
        for line in self._text("diskstats").splitlines():
            columns = line.split()
            if len(columns) > 12 and _DISK.fullmatch(columns[2]):
                disks[columns[2]] = int(columns[12])  # Milliseconds with work in progress.
        if not disks:
            raise ValueError("no disk")
        model_us = 0
        if self._model_id:
            usage = re.search(r"^usage_usec (\d+)", self._cgroup(self._model_id, "cpu.stat"), re.M)
            if usage is None:
                raise ValueError("no usage_usec")
            model_us = int(usage[1])
        # Idle is `idle` and `iowait`.
        busy = sum(fields) - fields[3] - fields[4]
        self._cpus = len(re.findall(r"^cpu\d+ ", stat, re.M))
        self._marks.append(_Mark(self._clock(), busy, sum(fields), model_us, disks))
        while len(self._marks) > 2 and self._marks[-1].at - self._marks[1].at >= MEAN_S:
            self._marks.popleft()

    def _span(self) -> tuple[_Mark, _Mark] | None:
        if not self._marks or self._marks[-1].at - self._marks[0].at < MEAN_S - TICK_S:
            return None
        return self._marks[0], self._marks[-1]

    def cpu_percent(self) -> float | None:
        """Of all processors. G2: without the model's container."""
        if (span := self._span()) is None:
            return None
        first, last = span
        busy = 100 * (last.busy - first.busy) / (last.total - first.total)
        model = (last.model_us - first.model_us) / 1e6 / (last.at - first.at) / self._cpus * 100
        return max(busy - model, 0.0)

    def disk_percent(self) -> float | None:
        if (span := self._span()) is None:
            return None
        first, last = span
        ms = max(last.disks[name] - first.disks.get(name, 0) for name in last.disks)
        return ms / 10 / (last.at - first.at)

    def service_mb(self) -> float:
        """As `docker stats` counts it: without the file cache that can be dropped."""
        events = self._cgroup(self._service_id, "memory.events")
        if re.search(r"^oom_kill [1-9]", events, re.M):
            return math.inf
        used = int(self._cgroup(self._service_id, "memory.current"))
        cache = re.search(
            r"^inactive_file (\d+)", self._cgroup(self._service_id, "memory.stat"), re.M
        )
        return (used - (int(cache[1]) if cache else 0)) / 1024 / 1024

    def api(self) -> tuple[float, float | None]:
        """Whether `/health` is not ok, and the age of the oldest Telegram update. The second is
        None when that part was not read in time, which `/health` itself allows."""
        try:
            with urllib.request.urlopen(self._api_url, timeout=5) as answer:
                told = json.load(answer)
        except (OSError, ValueError):
            return 1.0, None
        part = (told["components"].get("telegram_ingestion") or {}).get("ingestion") or {}
        age = part.get("oldest_pending_update_age_s")
        return float(told["status"] != "ok"), None if age is None else float(age)

    def panel(self) -> float:
        try:
            with urllib.request.urlopen(self._panel_url, timeout=5):
                return 0.0
        except OSError:
            return 1.0

    def _text(self, name: str) -> str:
        return (self._proc / name).read_text()

    def _cgroup(self, container: str, name: str) -> str:
        # The first form is systemd's, as on the server. The second is Docker Desktop's.
        for folder in (f"system.slice/docker-{container}.scope", f"docker/{container}"):
            with suppress(FileNotFoundError):
                return (self._cgroups / folder / name).read_text()
        raise FileNotFoundError(name)


class Crossed(Exception):
    """A limit of the guard. The drill ends here."""


@dataclass
class Guard:
    host: Host
    limits: dict[str, Limit] = field(default_factory=lambda: dict(LIMITS))
    clock: Callable[[], float] = time.monotonic

    crossed: str | None = None
    phase: str = "before"
    # What the drill itself does right now.
    counts_deliveries: bool = False
    service_is_stopped: bool = False

    def __post_init__(self) -> None:
        self._over: defaultdict[str, int] = defaultdict(int)
        self._unread: defaultdict[str, int] = defaultdict(int)
        self.history: defaultdict[tuple[str, str], list[float]] = defaultdict(list)
        self._answers: deque[tuple[float, bool, float]] = deque()
        self._lock = threading.Lock()
        self._end = threading.Event()
        self._ticked = self.clock()
        self._most_mb = 0.0

    # The sender's side.

    def check(self) -> None:
        if self.crossed is None and self.clock() - self._ticked > 6 * TICK_S:
            self.crossed = "the guard itself does not answer"
        if self.crossed is not None:
            raise Crossed(self.crossed)

    def add(self, stored: bool, seconds: float) -> None:
        with self._lock:
            if self.counts_deliveries:
                self._answers.append((self.clock(), stored, seconds))

    def count(self, on: bool) -> None:
        with self._lock:
            self.counts_deliveries = on
            self._answers.clear()

    # The guard's side.

    def run(self) -> None:
        for second in itertools.count():
            with suppress(OSError, ValueError):
                # Between two ticks too: 40 large bodies are gone within five seconds.
                self._most_mb = max(self._most_mb, self.host.service_mb())
            if second % int(TICK_S) == 0:
                self.tick()
            if self.crossed is not None or self._end.wait(1):
                return

    def end(self) -> None:
        self._end.set()

    def tick(self) -> None:
        try:
            readings = self._read()
        except Exception as exc:  # Never go on without a guard.
            self.crossed = f"the guard failed ({type(exc).__name__})"
            return
        for name, value in readings.items():
            if (reason := self._judge(name, value)) is not None and self.crossed is None:
                self.crossed = reason
        self._ticked = self.clock()

    def _judge(self, name: str, value: Reading) -> str | None:
        limit = self.limits[name]
        if value is None:
            self._over[name] = self._unread[name] = 0
            return None
        if isinstance(value, Exception):
            self._unread[name] += 1  # G5
            if self._unread[name] < 2:
                return None
            return f"{limit.words}: could not be read twice in a row ({type(value).__name__})"
        self._unread[name] = 0
        self.history[self.phase, name].append(value)
        self._over[name] = self._over[name] + 1 if limit.crossed_by(value) else 0
        if self._over[name] < limit.times:
            return None
        side = "under" if limit.below else "over"
        often = " twice in a row" if limit.times == 2 else ""
        found = f"{value:.1f} {limit.unit}".rstrip()
        return f"{limit.words}: {found}, {side} {limit.limit:g}{often}"

    def _read(self) -> dict[str, Reading]:
        marked = _attempt(self.host.mark)
        with ThreadPoolExecutor(2) as pool:
            api, panel = pool.submit(_attempt, self.host.api), pool.submit(self.host.panel)
        told = api.result()
        health, updates = told if isinstance(told, tuple) else (told, None)
        lost, slow = self._deliveries()
        return {
            "memory": _attempt(self.host.memory_gb),
            "cpu": marked if isinstance(marked, Exception) else _attempt(self.host.cpu_percent),
            "disk": marked if isinstance(marked, Exception) else _attempt(self.host.disk_percent),
            "health": health,
            "panel": panel.result(),
            "updates": updates,
            "service": None if self.service_is_stopped else _attempt(self._service_mb),
            "lost": lost,
            "slow": slow,
        }

    def _service_mb(self) -> float:
        now = max(self.host.service_mb(), self._most_mb)
        self._most_mb = 0.0
        return now

    def _deliveries(self) -> tuple[float | None, float | None]:
        with self._lock:
            while self._answers and self.clock() - self._answers[0][0] > MEAN_S:
                self._answers.popleft()
            recent = list(self._answers)
        # One slow or lost delivery among a few says nothing yet.
        if len(recent) < 20:
            return None, None
        lost = 100 * sum(not stored for _, stored, _ in recent) / len(recent)
        return lost, percentile([seconds for *_, seconds in recent], 99)

    def may_start(self, disk_free_gb: float) -> None:
        """G3, after the watch without any load."""
        self.check()
        busy = self.history["before", "cpu"]
        if not busy or max(busy) > START_CPU_PERCENT:
            found = f"{max(busy):.1f} %" if busy else "not read"
            raise Crossed(f"the server is busy: processor {found}, over {START_CPU_PERCENT:g}")
        if disk_free_gb < START_DISK_FREE_GB:
            raise Crossed(f"free disk: {disk_free_gb:.1f} GB, under {START_DISK_FREE_GB:g}")


def _attempt[T](read: Callable[[], T]) -> T | Exception:
    try:
        return read()
    except Exception as exc:
        return exc


# --- The sender (contract T) ---


def percentile(values: Sequence[float], percent: float) -> float:
    """The nearest rank, so it is always a value that was measured."""
    return sorted(values)[max(math.ceil(len(values) * percent / 100), 1) - 1]


def sign(app_secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()


def pauses() -> Iterator[float]:
    """Between the tries of one delivery: 1, 2, 4, 8, 16 and then always 30 seconds."""
    return itertools.chain((1.0, 2.0, 4.0, 8.0, 16.0), itertools.repeat(30.0))


def load(minutes: float, short: bool = False) -> list[tuple[int, float]]:
    """T3.2: deliveries a second, and for how many seconds. Only the last step counts for A1."""
    return [(20, 120)] if short else [(5, 30), (10, 30), (20, minutes * 60)]


@dataclass(frozen=True)
class Answer:
    status: int  # 0 when there was none.
    body: bytes = b""
    location: str = ""


@dataclass
class Report:
    failed: bool = False

    def say(self, line: str) -> None:
        print(line, flush=True)

    def criterion(self, words: str, passed: bool, found: str) -> None:
        self.failed |= not passed
        self.say(f"  {'pass' if passed else 'FAIL'}  {words}: {found}")


class Drill:
    def __init__(
        self, url: str, path: str, app_secret: str, verify_token: str, guard: Guard, report: Report
    ) -> None:
        self._path = path
        parts = urlsplit(url)
        self._tls = parts.scheme == "https"
        self._host, self._port = parts.hostname or "", parts.port
        self._app_secret, self._verify_token = app_secret, verify_token
        self._guard, self._report = guard, report
        self._context = ssl.create_default_context()
        self._run = secrets.token_hex(4)
        self._numbers = itertools.count(1)
        self.stored = 0  # Different deliveries that got 200.

    # One call.

    def call(
        self, method: str, path: str, body: bytes = b"", signature: str = "", *, tls: bool = True
    ) -> Answer:
        connection: http.client.HTTPConnection
        if self._tls and tls:
            connection = http.client.HTTPSConnection(
                self._host, self._port, timeout=20, context=self._context
            )
        else:
            port = None if self._tls else self._port
            connection = http.client.HTTPConnection(self._host, port, timeout=20)
        headers = {"X-Hub-Signature-256": signature} if signature else {}
        try:
            # A refusal can come before the whole body was sent. Then it is still there to be read.
            with suppress(BrokenPipeError, ConnectionResetError):
                connection.request(method, path, body=body or None, headers=headers)
            answer = connection.getresponse()
            return Answer(answer.status, answer.read(), answer.getheader("Location") or "")
        except (OSError, http.client.HTTPException):
            return Answer(0)
        finally:
            connection.close()

    def body(self, size: int = 0) -> bytes:
        text = json.dumps({"drill": self._run, "n": next(self._numbers), "fill": ""})
        return text.replace('""', f'"{"x" * max(size - len(text), 0)}"').encode()

    def deliver(self, body: bytes) -> int:
        return self.call("POST", self._path, body, sign(self._app_secret, body)).status

    # T3.1

    def answers(self) -> None:
        self._report.say("== part 1: one call of each kind")
        secret, body = self._app_secret, self.body()
        query = "?hub.mode=subscribe&hub.challenge=4711&hub.verify_token="
        path, unknown = self._path, self._path[:-32] + secrets.token_hex(16)
        good, bad = path + query + self._verify_token, path + query + "x"
        unreadable, large = b'{"half', b'"' + b"x" * MAX_BODY_BYTES + b'"'
        wrong = sign("wrong", body)
        cases: list[tuple[str, int, Answer]] = [
            ("the first call, with the right token", 200, self.call("GET", good)),
            ("with a wrong token", 403, self.call("GET", bad)),
            ("a delivery without a signature", 401, self.call("POST", path, body)),
            ("with a wrong signature", 401, self.call("POST", path, body, wrong)),
            (
                "one byte changed after signing", 401,
                self.call("POST", path, body + b" ", sign(secret, body)),
            ),
            (
                "signed, and not readable", 400,
                self.call("POST", path, unreadable, sign(secret, unreadable)),
            ),
            (
                "over 4 MB", 413,
                self.call("POST", path, large, sign(secret, large)),
            ),
            (
                "an address with an invented key", 404,
                self.call("POST", unknown, body, sign(secret, body)),
            ),
            ("the address without a key", 404, self.call("GET", path[:-33] + query + "x")),
            ("a good delivery", 200, Answer(self.deliver(body))),
            ("the same again", 200, Answer(self.deliver(body))),
        ]  # fmt: skip
        self.stored += 1
        if self._tls:
            cases += [
                ("another path", 404, self.call("GET", "/health")),
                ("plain HTTP", 301, self.call("GET", good, tls=False)),
            ]
        for words, wanted, answer in cases:
            self._report.criterion(words, answer.status == wanted, str(answer.status or "none"))
        self._report.criterion("the challenge comes back", cases[0][2].body == b"4711", "read")
        if self._tls:
            clean = "?" not in cases[-1][2].location
            self._report.criterion("plain HTTP repeats no query", clean, cases[-1][2].location)
        self._guard.check()

    # T3.2

    def steady(self, minutes: float, short: bool = False) -> None:
        for rate, seconds in load(minutes, short):
            self._report.say(f"== part 2: {rate} a second for {seconds:g} seconds")
            self._guard.count(True)
            times, refused = self._at_rate(rate, seconds)
            self._guard.count(False)
            lost = self._send_again(refused)
        # Only the last step counts.
        sent = int(rate * seconds)
        p50, p99, longest = (percentile(times, percent) * 1000 for percent in (50, 99, 100))
        self._report.say(
            f"  answers: 50 % within {p50:.0f} ms, 99 % within {p99:.0f} ms,"
            f" longest {longest:.0f} ms"
        )
        found = f"{sent - lost}/{sent}, {len(refused)} had to be sent again"
        self._report.criterion("nothing lost (A1)", lost == 0, found)
        # Our choice (D-PF-117). Meta names no time for WhatsApp, and 5 seconds for Messenger.
        self._report.criterion("99 % within 1 second (A1)", p99 <= 1000, f"{p99:.0f} ms")
        self._report.criterion(
            "every answer within 5 seconds (A1)", longest <= 5000, f"{longest:.0f} ms"
        )

    def _send_again(self, bodies: list[bytes]) -> int:
        """As a provider does. How many were never stored."""
        for pause in itertools.islice(pauses(), 5):
            if not bodies:
                break
            time.sleep(pause)
            self._guard.check()
            still = [body for body in bodies if self.deliver(body) != 200]
            self.stored += len(bodies) - len(still)
            bodies = still
        return len(bodies)

    def _at_rate(self, rate: int, seconds: float) -> tuple[list[float], list[bytes]]:
        """How long each answer took, and the deliveries that did not get 200."""
        times: list[float] = []
        refused: list[bytes] = []

        def one(due: float, body: bytes) -> None:
            status = self.deliver(body)
            # From the moment it was due, so waiting behind a slow answer counts too.
            took = time.monotonic() - due
            self._guard.add(status == 200, took)
            times.append(took)
            if status != 200:
                refused.append(body)

        start, total = time.monotonic(), int(rate * seconds)
        with ThreadPoolExecutor(40) as pool:
            for n in range(total):
                due = start + n / rate
                time.sleep(max(due - time.monotonic(), 0))
                self._guard.check()
                pool.submit(one, due, self.body(3_000_000 if n == total // 2 else 0))
        self.stored += total - len(refused)
        self._guard.check()
        return times, refused

    # T3.3

    def large(self) -> None:
        self._report.say("== part 3: 40 calls at once with 4 MB and a wrong signature")
        body, wrong = b"x" * MAX_BODY_BYTES, sign("wrong", b"x")
        with ThreadPoolExecutor(40) as pool:
            found = list(
                pool.map(lambda _: self.call("POST", self._path, body, wrong).status, range(40))
            )
        counts = ", ".join(f"{found.count(s)} times {s or 'none'}" for s in sorted(set(found)))
        # 503: more than 20 at once (W5).
        self._report.criterion("all refused", set(found) <= {401, 503}, counts)
        after = self.deliver(self.body())
        self.stored += after == 200
        self._report.criterion("a good delivery right after", after == 200, str(after))
        time.sleep(TICK_S + 1)  # One more look of the guard, at the most memory of this part.
        self._guard.check()

    # T3.4

    def outage(self, before_s: int = 60, stopped_s: int = 180, after_s: int = 60) -> None:
        self._report.say(f"== part 4: 1 a second, with the service stopped for {stopped_s} seconds")
        guard, start = self._guard, time.monotonic()
        total = before_s + stopped_s + after_s
        # When the shell script acts, and when the guard counts again.
        events = deque([
            (0, "count"), (before_s, "@stop"), (before_s + stopped_s, "@start"),
            (before_s + stopped_s + 35, "count"),
        ])  # fmt: skip
        waiting = [(float(n), n, self.body(), pauses(), 0) for n in range(total)]
        most_tries, late = 0, 0
        with ThreadPoolExecutor(20) as pool:
            while waiting:
                guard.check()
                now = time.monotonic() - start
                if events and events[0][0] <= now:
                    action = events.popleft()[1]
                    if action == "count":
                        guard.service_is_stopped = False
                        guard.count(True)
                    else:
                        guard.count(False)
                        guard.service_is_stopped = True
                        self._report.say(action)
                if now > total + 180:
                    break
                due = []
                while waiting and waiting[0][0] <= now:
                    due.append(heapq.heappop(waiting))
                sent = pool.map(lambda item: self._timed(item[2]), due)
                for (_, n, body, rest, tries), status in zip(due, list(sent), strict=True):
                    most_tries = max(most_tries, tries + 1)
                    if status == 200:
                        self.stored += 1
                        late += tries > 0
                        continue
                    again = time.monotonic() - start + next(rest)
                    heapq.heappush(waiting, (again, n, body, rest, tries + 1))
                time.sleep(0.1)
        guard.count(False)
        found = f"{total - len(waiting)}/{total}, after at most {most_tries} tries"
        self._report.criterion("all stored in the end", not waiting, found)
        self._report.criterion("the stop was felt", late > 0, f"{late} had to be sent again")

    def _timed(self, body: bytes) -> int:
        start = time.monotonic()
        status = self.deliver(body)
        self._guard.add(status == 200, time.monotonic() - start)
        return status


def signals(guard: Guard, report: Report) -> None:
    """T4: each signal before and during the drill."""
    report.say("== the server, before and during the drill: lowest / mean / highest")
    for name, limit in LIMITS.items():
        columns = []
        for phase in ("before", "during"):
            values = guard.history[phase, name]
            mean = sum(values) / len(values) if values else 0
            columns.append(
                f"{min(values):.1f} / {mean:.1f} / {max(values):.1f}" if values else "not read"
            )
        unit = f" ({limit.unit})" if limit.unit else ""
        report.say(f"  {limit.words + unit:<52} {columns[0]:<22} {columns[1]}")


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Started by scripts/prod/ingress-drill.sh.")
    parser.add_argument("--url", required=True)
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--short", action="store_true", help="4 minutes, without the stop")
    parser.add_argument("--stricter", action="append", default=[], metavar="SIGNAL=LIMIT")
    parser.add_argument("--from-part", type=int, default=1, choices=(1, 2, 3, 4))
    given = parser.parse_args(arguments)
    # To see the guard work: a limit can be made stricter from one part on, and never looser.
    strict = dict(LIMITS)
    for setting in given.stricter:
        name, _, value = setting.partition("=")
        strict[name] = LIMITS[name].stricter(float(value))

    path, app_secret, token = (
        (ADDRESS / name).read_text() for name in ("path", "app_secret", "verify_token")
    )
    guard = Guard(Host(service_id=os.environ["INGRESS_ID"], model_id=os.environ["MODEL_ID"]))
    report = Report()
    drill = Drill(given.url, path, app_secret, token, guard, report)
    threading.Thread(target=guard.run, daemon=True).start()
    parts: list[Callable[[], None]] = [
        drill.answers, lambda: drill.steady(given.minutes, given.short), drill.large, drill.outage,
    ]  # fmt: skip
    if given.short:
        parts.pop()  # G10
    try:
        report.say(f"== watching the server for {WATCH_S:g} seconds, without any load")
        until = time.monotonic() + WATCH_S
        while time.monotonic() < until:
            time.sleep(1)
            guard.check()
        guard.may_start(shutil.disk_usage("/").free / 1e9)
        guard.phase = "during"
        for number, part in enumerate(parts, 1):
            if number >= given.from_part:
                guard.limits = strict
            part()
    except Crossed as reason:
        signals(guard, report)
        report.say(f"STOPPED by the guard: {reason}")
        return 3
    finally:
        guard.end()
    signals(guard, report)
    most = max(guard.history["during", "service"], default=math.inf)
    report.criterion("the service stays under 192 MB (A7)", most < 192, f"{most:.0f} MB")
    least = min(guard.history["during", "memory"], default=0)
    report.criterion("the server keeps 2.0 GB (A7)", least >= 2, f"{least:.1f} GB")
    report.say(f"@stored {drill.stored}")
    return int(report.failed)


if __name__ == "__main__":
    sys.exit(main())
