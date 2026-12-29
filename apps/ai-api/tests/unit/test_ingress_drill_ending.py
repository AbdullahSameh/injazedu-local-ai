"""The ending of scripts/prod/ingress-drill.sh, whatever ends it (PF-M4a contract T6). Docker, its
Compose and the service are small stand-ins here; the real ones are in quickstart.md §1.

Amended by PF-M4b (2026-12-28): the drill has a key of its own, and refuses while an address
receives (specs/022 contracts/webhook-addresses.md G8, G9)."""

from __future__ import annotations

import contextlib
import fcntl
import os
import select
import shutil
import signal
import subprocess
import termios
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[4] / "scripts/prod/ingress-drill.sh"
OWN = "postgresql+psycopg://ai_ingress:x@postgres:5432/injaz_ai"

# `db` is the drill's database, `settings` what the service was started with.
COMPOSE = f"""#!/usr/bin/env bash
cd "$(dirname "$0")"
[[ "$*" != *$'\\n'* ]] || exit 1  # A real Postgres has no role or database of such a name.
case "$*" in
  *"CREATE DATABASE"*) touch db ;;
  *"DROP DATABASE"*) rm -f db ;;
  *"FROM pg_database"*) [ -e db ] && echo 1 || echo 0 ;;
  *"FROM inbound_events"*) cat in-use 2>/dev/null || echo 0 ;;
  "ps -q"*) echo service ;;
  "up -d"*)
    echo "DATABASE_URL=${{INGRESS_DATABASE_URL:-{OWN}}}" > settings
    echo "${{VAULT_DIR:-own}}" >> settings ;;
esac
"""
DOCKER = """#!/usr/bin/env bash
cd "$(dirname "$0")"
case "$1 $*" in
  run*ingress_drill_setup*)
    for part in "$@"; do [[ "$part" != *:/drill ]] || work="${part%:/drill}"; done
    mkdir "$work/address" && echo planted > "$work/address/verify_token" ;;
  run*) echo "$*" > arguments; echo $$ > running; echo "== part 1"; exec sleep 60 ;;
  rm*) kill "$(cat running)"; rm running ;;
  inspect*Config.Env*) cat settings ;;
  inspect*) echo x ;;
esac
"""
GETENT = """#!/usr/bin/env bash
[ -e "$(dirname "$0")/no-lookup" ] && exit 2
echo "192.0.2.7       STREAM $2"
"""
CURL = """#!/usr/bin/env bash
cd "$(dirname "$0")"
grep -q drill settings && open=1 || open=0
echo "{\\"can_store\\":true,\\"channels_open\\":$open}"
"""


class Terminal:
    """Reads what the script writes until it is closed; unread, the script could not even end."""

    def __init__(self) -> None:
        self.ours, self.its = os.openpty()
        self._closed = threading.Event()
        self._reader = threading.Thread(target=self._read)
        self._reader.start()

    def _read(self) -> None:
        with contextlib.suppress(OSError):
            while not self._closed.is_set():
                if select.select([self.ours], [], [], 0.05)[0]:
                    os.read(self.ours, 4096)
        os.close(self.ours)

    def close(self) -> None:
        self._closed.set()
        self._reader.join()


def _ctrl_c(_: int, terminal: Terminal) -> None:
    os.write(terminal.ours, b"\x03")


def _close(_: int, terminal: Terminal) -> None:
    terminal.close()


def _kill(pid: int, _: Terminal) -> None:
    os.kill(pid, signal.SIGTERM)


def _own_terminal() -> None:
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    # A test run started with `&` ignores Ctrl-C, and bash cannot change that for itself.
    signal.signal(signal.SIGINT, signal.SIG_DFL)


@pytest.fixture
def terminal() -> Iterator[Terminal]:
    terminal = Terminal()
    yield terminal
    terminal.close()


@pytest.fixture
def server(tmp_path: Path) -> Path:
    (tmp_path / "scripts/prod").mkdir(parents=True)
    shutil.copy(SCRIPT, tmp_path / "scripts/prod")
    (tmp_path / "work").mkdir()
    (tmp_path / ".env").write_text(
        f"POSTGRES_USER=postgres\nPOSTGRES_DB=injaz_ai\nINGRESS_DATABASE_URL={OWN}\n"
    )
    (tmp_path / "settings").write_text(f"DATABASE_URL={OWN}\nown\n")
    commands = {"compose": COMPOSE, "docker": DOCKER, "curl": CURL, "getent": GETENT}
    for name, text in commands.items():
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)
    return tmp_path


def _start(server: Path, terminal: Terminal, *arguments: str) -> subprocess.Popen[bytes]:
    drill = subprocess.Popen(
        ["bash", server / "scripts/prod/ingress-drill.sh", *arguments],
        env={
            "PATH": f"{server}:{os.environ['PATH']}",
            "DC": str(server / "compose"),
            "TMPDIR": str(server / "work"),
        },
        stdin=terminal.its,
        stdout=terminal.its,
        stderr=terminal.its,
        start_new_session=True,
        preexec_fn=_own_terminal,
    )
    os.close(terminal.its)
    return drill


def _wait_until_it_runs(server: Path) -> None:
    for _ in range(100):
        if (server / "running").exists():
            break
        time.sleep(0.1)
    assert (server / "db").exists()
    assert "drill" in (server / "settings").read_text()
    # Its own key folder, and not the real one.
    assert (server / "settings").read_text().endswith("/vault\n")
    time.sleep(0.2)


@pytest.mark.parametrize(
    ("end", "status"),
    [
        pytest.param(_close, 129, id="the terminal is closed"),
        pytest.param(_ctrl_c, 130, id="Ctrl-C"),
        pytest.param(_kill, 143, id="kill"),
    ],
)
def test_everything_is_as_before(
    server: Path, terminal: Terminal, end: Callable[[int, Terminal], None], status: int
) -> None:
    drill = _start(server, terminal)
    try:
        _wait_until_it_runs(server)
        end(drill.pid, terminal)
        assert drill.wait(timeout=20) == status
    finally:
        drill.kill()

    assert (server / "settings").read_text() == f"DATABASE_URL={OWN}\nown\n"
    assert not (server / "db").exists()
    assert not list((server / "work").iterdir())


@pytest.mark.parametrize(
    ("arguments", "known"),
    [
        pytest.param((), True, id="the public address"),
        pytest.param(("--url", "http://ai-ingress:8080"), False, id="another address"),
    ],
)
def test_the_name_is_looked_up_once(
    server: Path, terminal: Terminal, arguments: tuple[str, ...], known: bool
) -> None:
    """T3: a slow name service is not a slow answer of ours (research F89)."""
    drill = _start(server, terminal, *arguments)
    try:
        _wait_until_it_runs(server)
        given = (server / "arguments").read_text()
        assert ("--add-host hooks.injazedu.co:192.0.2.7 " in given) is known
        assert ("--add-host" in given) is known
        _kill(drill.pid, terminal)
        drill.wait(timeout=20)
    finally:
        drill.kill()


@pytest.mark.parametrize("answer", ["1", ""], ids=["in use", "no answer"])
def test_an_address_in_use_changes_nothing(server: Path, terminal: Terminal, answer: str) -> None:
    """G8: a delivery, a number, an address that receives; or a database that does not say."""
    (server / "in-use").write_text(answer)
    drill = _start(server, terminal)
    assert drill.wait(timeout=20) == 2
    assert not (server / "db").exists()
    assert not (server / "running").exists()


def test_a_name_that_is_not_found_changes_nothing(server: Path, terminal: Terminal) -> None:
    (server / "no-lookup").touch()
    drill = _start(server, terminal)
    assert drill.wait(timeout=20) == 2
    assert not (server / "db").exists()
    assert not (server / "running").exists()
