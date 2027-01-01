"""The Redis database of this test run, never development's (docs/plan/side/test-issue.md, P6).

Development's workers take every task that lies in theirs. They took the tests' tasks too, looked
for the rows in the wrong Postgres, and left thousands of failed tasks behind."""

from __future__ import annotations

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from redis import Redis
from redis.exceptions import ConnectionError

from tests.support import worker

REDIS_URL = worker.redis_url()


def install() -> None:
    """Before any task is imported: a task keeps the broker that it finds then. Without one,
    Dramatiq makes its own on `localhost`, database 0."""
    dramatiq.set_broker(RedisBroker(url=REDIS_URL))  # type: ignore[no-untyped-call]


def empty() -> None:
    """What the last run left would be done by the real worker of `tests/integration`."""
    client = Redis.from_url(REDIS_URL)
    try:
        client.flushdb()
    except ConnectionError:
        pass  # Without Redis only the tests that need none can run.
    finally:
        client.close()
