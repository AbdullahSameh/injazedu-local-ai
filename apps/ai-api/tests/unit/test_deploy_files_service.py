"""CM-M2 T1575: `scripts/prod/deploy.sh` tells when the service for files does not stay up, and the
others are deployed all the same. git, docker, curl and Compose are small stand-ins here."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]
STAND_INS = {
    "bin/git": """
        case "$1" in rev-parse) echo 0123456789abcdef ;; status) ;; esac
    """,
    "bin/sleep": "true",
    "bin/curl": 'echo "curl ${@: -1}" >> "$LOG"',
    # One line of `states` for each look at the service.
    "bin/docker": """
        case "$*" in
          *Health.Status*) echo healthy ;;
          *files-id) line="$(head -n 1 states)"; sed -i.bak 1d states; echo "${line:-gone 0}" ;;
        esac
    """,
    "scripts/prod/dc": """
        echo "dc $*" >> "$LOG"
        case "$*" in
          "config --services") cat services ;;
          "ps -aq ai-media") echo files-id ;;
          *"alembic current") echo "0022 (head)" ;;
        esac
    """,
}


def _deploy(folder: Path, states: list[str], services: str = "ai-api\nai-media\n") -> tuple[
    subprocess.CompletedProcess[str], list[str]
]:  # fmt: skip
    for name, body in STAND_INS.items():
        file = folder / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(f"#!/usr/bin/env bash\n{body}\n")
        file.chmod(0o755)
    shutil.copy(ROOT / "scripts/prod/deploy.sh", folder / "scripts/prod/deploy.sh")
    (folder / ".env").write_text("API_HOST_PORT=1\nCONTROL_HOST_PORT=2\n")
    (folder / "states").write_text("".join(f"{state}\n" for state in states))
    (folder / "services").write_text(services)
    done = subprocess.run(
        ["bash", str(folder / "scripts/prod/deploy.sh"), "0123456"],
        capture_output=True, text=True, timeout=30,
        env={"PATH": f"{folder / 'bin'}:{os.environ['PATH']}", "LOG": str(folder / "log")},
    )  # fmt: skip
    return done, (folder / "log").read_text().splitlines()


def test_everything_runs(tmp_path: Path) -> None:
    # It was started again long ago, by a restart of the server: that says nothing about now.
    done, log = _deploy(tmp_path, ["running 3"] * 5)
    assert done.returncode == 0, done.stderr
    assert "ai-media: running" in done.stdout and "== deployed 0123456789ab" in done.stdout
    assert "dc up -d --remove-orphans" in log


@pytest.mark.parametrize(
    "states",
    [
        ["exited 0"],
        ["restarting 4"],
        ["running 1", "running 1", "restarting 2"],
        ["running 1", "running 2"],
        [],
    ],
    ids=["ended", "between two starts", "ends later", "started again", "not there"],
)
def test_it_does_not_stay_up(tmp_path: Path, states: list[str]) -> None:
    done, log = _deploy(tmp_path, states)
    assert done.returncode == 1 and "== deployed" not in done.stdout
    assert "ai-media does not stay up: files wait, messages do not." in done.stderr
    assert "Rollback: scripts/prod/deploy.sh" in done.stderr
    # All the others were started and asked before.
    assert [line for line in log if line.startswith("curl")] == [
        "curl http://127.0.0.1:1/health", "curl http://127.0.0.1:2/up",
    ]  # fmt: skip
    assert log[-1] == "dc ps"


def test_a_revision_from_before_it(tmp_path: Path) -> None:
    """A rollback."""
    done, log = _deploy(tmp_path, [], services="ai-api\n")
    assert done.returncode == 0 and "ai-media" not in done.stdout + done.stderr
    assert "dc ps -aq ai-media" not in log
