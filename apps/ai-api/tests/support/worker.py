"""In a parallel run (`pytest -n 4`) each process has a Postgres and a Redis database of its own
(docs/plan/side/test-issue.md, D2): the tests commit, and the migration tests empty theirs.

`scripts/test_databases.sh` makes the Postgres ones. Both addresses go into the environment, for the
processes that a test starts."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy.engine import make_url

# "gw0", "gw1", …; nothing in a run with one process.
NAME = os.environ.get("PYTEST_XDIST_WORKER", "")

TESTS = Path(__file__).resolve().parents[1]


def part(file: Path) -> str:
    """One of four parts of about the same length, a process for each. Inside a part the files keep
    the order of a run with one process, because some build on the state that others leave. With a
    part for each file the order would change each time, and a test would fail only sometimes."""
    area = file.relative_to(TESTS).parts[0]
    if area == "communication":
        return "communication-1" if file.name < "test_m" else "communication-2"
    return "moderation" if area in {"gateway", "health", "moderation", "unit"} else "others"


def take_own_postgres() -> None:
    address = os.environ.get("TEST_DATABASE_URL")
    if not NAME or not address:
        return
    url = make_url(address)
    # A pytest that a test starts has its parent's database already.
    if url.database and not url.database.endswith(f"_{NAME}"):
        own = url.set(database=f"{url.database}_{NAME}")
        os.environ["TEST_DATABASE_URL"] = own.render_as_string(hide_password=False)


def redis_url() -> str:
    address = os.environ.setdefault("REDIS_URL", "redis://localhost:6379/1")
    if NAME:
        number = 2 + int(NAME.removeprefix("gw"))  # 0 is development's, 1 that of one process
        address = os.environ["REDIS_URL"] = f"{address.rsplit('/', 1)[0]}/{number}"
    return address
