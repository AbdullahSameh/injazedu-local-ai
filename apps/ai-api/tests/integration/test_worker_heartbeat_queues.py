"""A real `dramatiq` process names the queues of its `--queues` in its heartbeat (PF-M3.2 FR-1020,
W1, F43).

The queue is one that nobody uses, so this worker takes no task of a development stack that shares
this Redis. Its key is found by this machine's host name: a container has its own.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import pytest
import redis
from app.infrastructure.queue import HEARTBEAT_KEY_PREFIX

from tests.integration.conftest import APP_DIR, WORKER_ENV, stop_worker

QUEUE = "heartbeat_probe"


@pytest.fixture
def probe_worker() -> Iterator[subprocess.Popen[bytes]]:
    process = subprocess.Popen(
        [
            sys.executable, "-m", "dramatiq", "app.workers.main",
            "--processes", "1", "--threads", "1", "--queues", QUEUE,
        ],
        cwd=APP_DIR,
        env={**WORKER_ENV, "WORKER_HEARTBEAT_INTERVAL_S": "1", "WORKER_HEARTBEAT_TTL_S": "3"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        yield process
    finally:
        stop_worker(process)


def test_a_worker_names_the_queues_it_was_started_with(
    probe_worker: subprocess.Popen[bytes], redis_client: redis.Redis
) -> None:
    deadline = time.monotonic() + 20
    seen: list[dict[str, object]] = []
    while time.monotonic() < deadline:
        assert probe_worker.poll() is None, "the worker process exited early"
        keys = list(redis_client.scan_iter(f"{HEARTBEAT_KEY_PREFIX}:{socket.gethostname()}:*"))
        seen = [json.loads(raw) for raw in redis_client.mget(keys) if raw] if keys else []
        if any(beat.get("queues") == [QUEUE] for beat in seen):
            return
        time.sleep(0.2)
    pytest.fail(f"no heartbeat named {QUEUE}; the keys seen were {[sorted(b) for b in seen]}")
