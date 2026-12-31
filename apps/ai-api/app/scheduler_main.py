"""The periodic-work scheduler — composition root, exempt from the reverse boundary check by
directory. Runs as its own `ai-scheduler` container (PF-M1a, contracts/scheduler.md): it holds a
Redis lease, writes a heartbeat and enqueues registered jobs once per interval. It runs no job
body, opens no database connection (S3) and needs no Telegram credentials or model runtime (N4).

The moderation tick stays in the Telegram poller until PF-M1b (FR-610).
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
from collections.abc import Coroutine
from typing import Any

import dramatiq

from app.application.scheduling import JobSpec, validate_registry
from app.application.scheduling.cycle import run_forever
from app.infrastructure.config import Settings, load_settings
from app.infrastructure.logging import configure_logging
from app.infrastructure.queue import make_broker
from app.infrastructure.redis import make_redis_client

logger = logging.getLogger(__name__)


def build_registry() -> tuple[JobSpec, ...]:
    """PF-M6b registers the daily retention job, DE-M1a the look for a requested label round, CM-M1
    the look for messages to process and to send, PF-M4b the look after the channels' secrets, and
    CM-M2 the look after the channels themselves and the daily clean-up of unfinished files.

    A function, not a module-level tuple: an entry's `send` is an actor's `.send`, and an actor
    binds to whichever broker is active when its module is imported. Importing it inside this
    function, after `main()` has called `dramatiq.set_broker`, binds it to `REDIS_URL`'s broker
    (the same reason `app/telegram_main.py` imports `ingest` late).
    """
    from app.workers.tasks.channels import (
        request_channel_upkeep,
        request_dispatch,
        request_upkeep,
        tidy_files,
    )
    from app.workers.tasks.retention import run_retention

    return (
        JobSpec("retention_daily", 86_400, run_retention.send),
        JobSpec("label_rounds", 60, _send_draw_label_rounds),
        JobSpec("channel_dispatch", 5, request_dispatch),
        JobSpec("vault_upkeep", 30, request_upkeep),
        JobSpec("channel_upkeep", 30, request_channel_upkeep),
        JobSpec("channel_tidy", 86_400, tidy_files.send),
    )


def _send_draw_label_rounds() -> None:
    """D-DE-02: organisation 1 until PF-M7. Labelling is InjazEdu's alone until then."""
    from app.workers.tasks.labelling import draw_label_rounds

    draw_label_rounds.send(1)


async def _run(settings: Settings, jobs: tuple[JobSpec, ...]) -> None:
    redis = make_redis_client(settings)
    try:
        await run_forever(
            redis,
            jobs,
            cycle_s=settings.scheduler_cycle_s,
            lease_ttl_ms=settings.scheduler_lease_ttl_s * 1000,
            heartbeat_ttl_s=settings.scheduler_heartbeat_stale_s,
            late_grace_s=settings.scheduler_late_grace_s,
        )
    finally:
        await redis.aclose()


async def _stop_on_sigterm(run: Coroutine[Any, Any, None]) -> None:
    """Runs `run` until it returns or SIGTERM arrives; SIGTERM cancels it, so every `finally` on
    the way out runs — `run_forever` releasing `ai:scheduler:lease` above all — and the process
    exits 0 (L3, research D-PF-07).

    Copied from `app/telegram_main.py`, not shared: extracting it would refactor a live module
    for no gain here. Without a handler `docker stop` never reaches the `finally`: Python as
    PID 1 ignores SIGTERM, Docker kills it after its grace period, and the lease outlives the
    process by its TTL.
    """
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    assert task is not None
    loop.add_signal_handler(signal.SIGTERM, task.cancel)
    try:
        await run
    except asyncio.CancelledError:
        logger.info("stopped on SIGTERM")
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


def main() -> None:
    settings = load_settings()
    configure_logging(settings.log_level)
    dramatiq.set_broker(make_broker(settings))

    jobs = build_registry()
    try:
        validate_registry(jobs, settings.scheduler_cycle_s)
    except ValueError as exc:
        # FR-609: name the bad entry and exit 1, the same shape as a settings error.
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)

    asyncio.run(_stop_on_sigterm(_run(settings, jobs)))


if __name__ == "__main__":
    main()
