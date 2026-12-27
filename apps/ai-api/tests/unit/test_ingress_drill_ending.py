"""The ending of scripts/prod/ingress-drill.sh, whatever ends it (PF-M4a contract T6). Docker, its
Compose and the service are small stand-ins here; the real ones are in quickstart.md §1."""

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
  *"FROM inbound_events"*) echo 0 ;;
  "ps -q"*) echo service ;;
  "up -d"*)
    echo "DATABASE_URL=${{INGRESS_DATABASE_URL:-{OWN}}}" > settings
    echo "${{INGRESS_SECRETS_DIR:-own}}" >> settings ;;
esac
"""
DOCKER = """#!/usr/bin/env bash
cd "$(dirname "$0")"
case "$1 $*" in
  run*) echo $$ > running; echo "== part 1"; exec sleep 60 ;;
  rm*) kill "$(cat running)"; rm running ;;
  inspect*Config.Env*) cat settings ;;
  inspect*) echo x ;;
esac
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


@pytest.fixture
def terminal() -> Iterator[Terminal]:
    terminal = Terminal()
    yield terminal
    terminal.close()


@pytest.mark.parametrize(
    ("end", "status"),
    [
        pytest.param(_close, 129, id="the terminal is closed"),
        pytest.param(_ctrl_c, 130, id="Ctrl-C"),
        pytest.param(_kill, 143, id="kill"),
    ],
)
def test_everything_is_as_before(
    tmp_path: Path, terminal: Terminal, end: Callable[[int, Terminal], None], status: int
) -> None:
    (tmp_path / "scripts/prod").mkdir(parents=True)
    shutil.copy(SCRIPT, tmp_path / "scripts/prod")
    (tmp_path / ".secrets").mkdir()
    (tmp_path / "work").mkdir()
    (tmp_path / ".env").write_text(
        f"POSTGRES_USER=postgres\nPOSTGRES_DB=injaz_ai\nINGRESS_DATABASE_URL={OWN}\n"
    )
    (tmp_path / "settings").write_text(f"DATABASE_URL={OWN}\nown\n")
    for name, text in {"compose": COMPOSE, "docker": DOCKER, "curl": CURL}.items():
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)

    drill = subprocess.Popen(
        ["bash", tmp_path / "scripts/prod/ingress-drill.sh"],
        env={
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "DC": str(tmp_path / "compose"),
            "TMPDIR": str(tmp_path / "work"),
        },
        stdin=terminal.its,
        stdout=terminal.its,
        stderr=terminal.its,
        start_new_session=True,
        preexec_fn=_own_terminal,
    )
    os.close(terminal.its)
    try:
        for _ in range(100):
            if (tmp_path / "running").exists():
                break
            time.sleep(0.1)
        assert (tmp_path / "db").exists()
        assert "drill" in (tmp_path / "settings").read_text()
        time.sleep(0.2)
        end(drill.pid, terminal)
        assert drill.wait(timeout=20) == status
    finally:
        drill.kill()

    assert (tmp_path / "settings").read_text() == f"DATABASE_URL={OWN}\nown\n"
    assert not (tmp_path / "db").exists()
    assert not list((tmp_path / "work").iterdir())
