"""`DECLARED_QUEUES` names every queue a worker consumes (PF-M1a D-PF-10, contracts/health.md).

`/health`'s `queues` component reports exactly these queues. A new actor on a new queue that is not
added here would be invisible to it, so this test fails until the list is updated.
"""

from __future__ import annotations

import importlib
import pkgutil

import dramatiq
import pytest
from app.infrastructure.queue import DECLARED_QUEUES

from tests.support.redis_db import REDIS_URL

_SUFFIXES = (".DQ", ".XQ")  # Dramatiq's delay and dead-letter companions of a queue.


def _base_name(queue: str) -> str:
    for suffix in _SUFFIXES:
        if queue.endswith(suffix):
            return queue[: -len(suffix)]
    return queue


def _every_actor_queue() -> set[str]:
    """Every actor's queue across `app.workers.tasks`, imported by name, so the check does not
    depend on which modules other tests imported first."""
    import app.workers.tasks as tasks_package

    queues: set[str] = set()
    for module_info in pkgutil.walk_packages(tasks_package.__path__, f"{tasks_package.__name__}."):
        module = importlib.import_module(module_info.name)
        for value in vars(module).values():
            if isinstance(value, dramatiq.Actor):
                queues.add(value.queue_name)
    return queues


@pytest.fixture
def worker_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://ai_app:x@localhost:5432/injaz_ai")
    monkeypatch.setenv("REDIS_URL", REDIS_URL)


def test_the_worker_brokers_declared_queues_are_all_listed(worker_env: None) -> None:
    import app.workers.main  # noqa: F401 — sets the broker and declares every actor's queue

    declared = {_base_name(q) for q in dramatiq.get_broker().get_declared_queues()}

    assert declared <= set(DECLARED_QUEUES), sorted(declared - set(DECLARED_QUEUES))


def test_every_actor_queue_is_listed_and_nothing_else(worker_env: None) -> None:
    assert _every_actor_queue() == set(DECLARED_QUEUES)


def test_no_duplicates() -> None:
    assert len(DECLARED_QUEUES) == len(set(DECLARED_QUEUES))
