"""Report all retention classes and run independently committed purge batches (J2–J7)."""

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.application.retention.registry import RetentionClass, read_classes
from app.infrastructure.config import Settings

logger = logging.getLogger(__name__)


def _count(key: str, verdict: str, count: int) -> None:
    logger.info(
        "retention count",
        extra={"retention_class": key, "verdict": verdict, "row_count": count},
    )


def _skipped(key: str, reason: str) -> None:
    logger.info(
        "retention skipped (%s)",
        reason,
        extra={"retention_class": key, "verdict": "not_runnable", "row_count": 0},
    )


async def _run_class(
    entry: RetentionClass, session_factory: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    async with session_factory() as session:
        counts = await session.execute(
            text("SELECT verdict, row_count FROM retention_dry_run(:key)"), {"key": entry.key}
        )
        for verdict, count in counts:
            _count(entry.key, verdict, count)

    if entry.action == "archive":
        return
    if reason := entry.not_runnable_reason:
        _skipped(entry.key, reason)
        return

    total = 0
    size = settings.retention_batch_size
    for _ in range(settings.retention_max_batches_per_run):
        async with session_factory() as session, session.begin():
            result = await session.execute(
                text("SELECT outcome, reason, row_count FROM purge_content(:key, :size)"),
                {"key": entry.key, "size": size},
            )
            outcome, reason, count = result.one()

        # Only count committed batches. Policy may have changed since the registry read.
        if outcome == "refused":
            _skipped(entry.key, reason)
            break
        total += count
        if count < size:
            break
    _count(entry.key, "purged_now", total)


async def run_retention_once(
    session_factory: async_sessionmaker[AsyncSession], settings: Settings
) -> None:
    async with session_factory() as session:
        entries = await read_classes(session)

    for entry in entries:
        try:
            await _run_class(entry, session_factory, settings)
        except Exception:
            # Database errors can contain row values. Keep the class key alone (N3).
            logger.error("retention class failed", extra={"retention_class": entry.key})
