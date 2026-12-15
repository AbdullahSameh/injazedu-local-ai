"""Reusable C-2 helper for comparing moderation figures across retention and schema changes.

The caller fixes the window and supplies a chat, its item ids and a moderator for work figures.
Use closed items for exact comparisons across transactions: oldest_waiting measures time elapsed.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from app.application.moderation import metrics
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


def _plain(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, timedelta):
        return value.total_seconds()
    return value


async def snapshot(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    period_from: datetime,
    period_to: datetime,
    chat_id: int,
    moderator_id: int,
    item_ids: list[int],
    min_samples: int = 1,
    max_age_s: int = 86400,
    gap_s: int = 300,
) -> dict[str, Any]:
    window = {"period_from": period_from, "period_to": period_to}
    group: dict[str, Any] = {**window, "chat_id": chat_id}
    work: dict[str, Any] = {**window, "moderator_id": moderator_id, "min_samples": min_samples}
    async with session_factory() as session:
        figures = {
            "first_response_time_stats": await metrics.first_response_time_stats(
                session, **group, min_samples=min_samples
            ),
            "unanswered_stats": await metrics.unanswered_stats(session, **group),
            "oldest_waiting": await metrics.oldest_waiting(session, chat_id=chat_id),
            "incident_outcome_stats": await metrics.incident_outcome_stats(
                session, **group, max_age_s=max_age_s
            ),
            "incident_timing_stats": await metrics.incident_timing_stats(
                session, **group, min_samples=min_samples
            ),
            "detection_latency_stats": await metrics.detection_latency_stats(
                session, **group, min_samples=min_samples
            ),
            "attention_work_stats": await metrics.attention_work_stats(session, **work),
            "incident_work_stats": await metrics.incident_work_stats(session, **work),
            "accuracy_by_rule_version": await metrics.accuracy_by_rule_version(session, **group),
            "classification_question_stats": await metrics.classification_question_stats(
                session, **group
            ),
            "classification_unverified_stats": await metrics.classification_unverified_stats(
                session, **group
            ),
            "classification_violation_stats": await metrics.classification_violation_stats(
                session, **group
            ),
            "possible_violations": await metrics.possible_violations(session, **group),
            "classification_volume_stats": await metrics.classification_volume_stats(
                session, **group
            ),
            "classification_labels_for_items": await metrics.classification_labels_for_items(
                session, item_ids=item_ids
            ),
            "model_opened_question_stats": await metrics.model_opened_question_stats(
                session, **group
            ),
            "attention_judgement_volume_stats": await metrics.attention_judgement_volume_stats(
                session, **group
            ),
            "attention_judgement_intent_stats": await metrics.attention_judgement_intent_stats(
                session, **group, gap_s=gap_s
            ),
            "attention_operator_added_stats": await metrics.attention_operator_added_stats(
                session, **group, gap_s=gap_s
            ),
        }
    return {name: _plain(value) for name, value in figures.items()}
