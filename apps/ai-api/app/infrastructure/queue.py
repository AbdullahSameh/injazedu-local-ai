"""Dramatiq Redis broker plus the worker liveness heartbeat (research D-09).

The heartbeat runs on a daemon thread — Dramatiq exposes no liveness signal of its own, and the
health check's worker probe (app/application/probes/worker.py) reads what this writes.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time

import dramatiq
import redis
from dramatiq.brokers.redis import RedisBroker
from dramatiq.middleware import Middleware

from app.infrastructure.config import Settings

logger = logging.getLogger(__name__)

HEARTBEAT_KEY_PREFIX = "ai:worker:heartbeat"

# Every queue a worker service consumes (PF-M1a D-PF-10): `ai-worker` takes `default` and CM-M1's
# two channel queues, `ai-media` takes CM-M2's files, and `ai-classifier` the two model queues.
# `/health`'s `queues` component reports exactly these. `tests/health/test_declared_queues.py` fails
# when an actor uses a queue not listed here.
DECLARED_QUEUES: tuple[str, ...] = (
    "default",
    "channel_inbound",
    "channel_outbound",
    "channel_media",
    "moderation_attention",
    "moderation_classify",
)


class HeartbeatMiddleware(Middleware):
    def __init__(self, redis_url: str, interval_s: int, ttl_s: int) -> None:
        self._redis_url = redis_url
        self._interval_s = interval_s
        self._ttl_s = ttl_s
        self._stop = threading.Event()
        self._queues: list[str] | None = None

    def after_process_boot(self, broker: dramatiq.Broker) -> None:
        threading.Thread(target=self._beat, daemon=True).start()

    def after_worker_boot(self, broker: dramatiq.Broker, worker: dramatiq.Worker) -> None:
        """PF-M3.2 (D-PF-89): from here on each beat names the queues this process serves. No
        whitelist means all of them."""
        self._queues = sorted(worker.consumer_whitelist or DECLARED_QUEUES)

    def stop(self) -> None:
        self._stop.set()

    def payload(self) -> str:
        beat: dict[str, object] = {
            "pid": os.getpid(),
            "host": socket.gethostname(),
            "ts": time.time(),
        }
        # This thread starts before the worker boots, so the first beat has no `queues` (W1).
        if self._queues is not None:
            beat["queues"] = self._queues
        return json.dumps(beat)

    def _beat(self) -> None:
        client = redis.Redis.from_url(self._redis_url, decode_responses=True)
        key = f"{HEARTBEAT_KEY_PREFIX}:{socket.gethostname()}:{os.getpid()}"
        while not self._stop.is_set():
            try:
                client.setex(key, self._ttl_s, self.payload())
            except redis.RedisError as exc:
                # PF-M3.2 (research F50): the thread must outlive a Redis that is away, or a running
                # worker looks stopped until it is restarted.
                logger.warning("worker heartbeat not written: %s", type(exc).__name__)
            self._stop.wait(self._interval_s)


def make_broker(settings: Settings) -> RedisBroker:
    broker = RedisBroker(url=settings.redis_url)  # type: ignore[no-untyped-call]
    broker.add_middleware(
        HeartbeatMiddleware(
            settings.redis_url,
            settings.worker_heartbeat_interval_s,
            settings.worker_heartbeat_ttl_s,
        )
    )
    return broker
