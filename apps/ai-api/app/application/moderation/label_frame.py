"""The bursts of a period, each in its stratum, for the labelling sampler (DE-M1a FR-1105…FR-1108,
FR-1111; `specs/019-de-m1a-labelling/contracts/sampling.md` F, S and C).

It only reads. Rule set v1 is recomputed on the present text, with the mention and reply facts that
`attention.open_item` uses; no item, incident, action, classification or judgement is read (N2), so
the sampler cannot carry an outcome to the page.

`app/workers/tasks/labelling.py` hands these two functions to `app.application.labelling`, which
knows nothing of moderation (D-DE-03).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import groupby
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Connection

from app.application.moderation.attention import _MENTION_RE
from app.domain.moderation.alerting import ALERT_TIMEZONE as RIYADH
from app.domain.moderation.attention import RULE_VERSION, evaluate, is_acknowledgement
from app.domain.moderation.label_frame import BurstFacts, stratum_of
from app.infrastructure.models_moderation import (
    moderators,
    telegram_chats,
    telegram_messages,
    telegram_users,
)

# EC-10: a moderator's direct reply counts when it was sent this long after the first message.
REPLY_WITHIN = timedelta(hours=24)
# C3: `tg_ctx_v1`'s rule for what was said before (decision plan §6.3).
EARLIER_WITHIN = timedelta(minutes=10)
EARLIER_COUNT = 5

_team_intervals = sa.table(
    "moderation_team_intervals",
    sa.column("telegram_chat_id", sa.BigInteger),
    sa.column("moderator_id", sa.BigInteger),
    sa.column("valid_from", sa.DateTime(timezone=True)),
    sa.column("valid_to", sa.DateTime(timezone=True)),
)


@dataclass(frozen=True)
class FrameBurst:
    """One burst of the period. `subject_id` and `message_ids` are `telegram_messages.id`."""

    subject_id: int
    day: date
    stratum: str
    message_ids: tuple[int, ...]


@dataclass(frozen=True)
class Frame:
    rule_version: int
    burst_gap_s: int
    without_text: int
    acknowledgements: int
    bursts: tuple[FrameBurst, ...]


@dataclass(frozen=True)
class BurstContext:
    replied_to_ids: tuple[int, ...]
    earlier_ids: tuple[int, ...]


class _Team:
    """Who was on the group's team, and which moderator a username names (012 T3)."""

    def __init__(self, conn: Connection, group_id: int) -> None:
        self._by_username: dict[str, set[int]] = {}
        self._by_user: dict[int, set[int]] = {}
        identities = moderators.join(
            telegram_users, moderators.c.telegram_user_id == telegram_users.c.id
        )
        for moderator_id, user_id, username in conn.execute(
            sa.select(
                moderators.c.id, telegram_users.c.id, sa.func.lower(telegram_users.c.username)
            ).select_from(identities)
        ):
            self._by_user.setdefault(user_id, set()).add(moderator_id)
            if username:
                self._by_username.setdefault(username, set()).add(moderator_id)
        self._intervals = conn.execute(
            sa.select(
                _team_intervals.c.moderator_id,
                _team_intervals.c.valid_from,
                _team_intervals.c.valid_to,
            ).where(_team_intervals.c.telegram_chat_id == group_id)
        ).all()

    def named(self, handles: set[str]) -> set[int]:
        return {m for handle in handles for m in self._by_username.get(handle, ())}

    def any_on(self, moderator_ids: set[int], at: datetime) -> bool:
        return any(
            row.moderator_id in moderator_ids
            and row.valid_from <= at
            and (row.valid_to is None or at < row.valid_to)
            for row in self._intervals
        )

    def user_on(self, user_id: int, at: datetime) -> bool:
        return self.any_on(self._by_user.get(user_id, set()), at)


def _riyadh_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, RIYADH)


def _bursts(rows: Sequence[sa.Row[Any]], gap_s: int) -> Iterator[list[sa.Row[Any]]]:
    """F1: TG-M3's B1 in one pass. `rows` are in sender, thread, time order."""
    for _, same_key in groupby(rows, key=lambda r: (r.telegram_user_id, r.message_thread_id)):
        burst: list[sa.Row[Any]] = []
        for row in same_key:
            if burst and (row.sent_at - burst[-1].sent_at).total_seconds() > gap_s:
                yield burst
                burst = []
            burst.append(row)
        yield burst


def _replied_to(
    conn: Connection, group_id: int, message_numbers: set[int]
) -> dict[int, sa.Row[Any]]:
    """The moderators' messages among those replied to, whatever their age, each with the sender of
    the message it had itself replied to."""
    parent = telegram_messages.alias("parent")
    rows = conn.execute(
        sa.select(
            telegram_messages.c.message_id,
            telegram_messages.c.telegram_user_id,
            telegram_messages.c.sent_at,
            parent.c.telegram_user_id.label("answered_user_id"),
        )
        .select_from(
            telegram_messages.outerjoin(
                parent,
                sa.and_(
                    parent.c.telegram_chat_id == telegram_messages.c.telegram_chat_id,
                    parent.c.message_id == telegram_messages.c.reply_to_message_id,
                ),
            )
        )
        .where(
            telegram_messages.c.telegram_chat_id == group_id,
            telegram_messages.c.message_id
            == sa.any_(sa.cast(sorted(message_numbers), sa.ARRAY(sa.BigInteger))),
            telegram_messages.c.is_from_moderator.is_(True),
        )
    )
    return {row.message_id: row for row in rows}


def read_frame(
    conn: Connection, *, group_id: int, first_day: date, last_day: date, gap_s: int
) -> Frame:
    """Every burst of the group whose first message is on a Riyadh day of the period, and that F3
    and F4 keep, with its stratum."""
    exists = conn.scalar(sa.select(telegram_chats.c.id).where(telegram_chats.c.id == group_id))
    if exists is None:
        raise ValueError("the group does not exist")

    rows = conn.execute(
        sa.select(
            telegram_messages.c.id,
            telegram_messages.c.message_id,
            telegram_messages.c.telegram_user_id,
            telegram_messages.c.message_thread_id,
            telegram_messages.c.sent_at,
            telegram_messages.c.reply_to_message_id,
            telegram_messages.c.is_service,
            telegram_messages.c.is_from_moderator,
            telegram_messages.c.original_text,
            telegram_messages.c.normalized_text,
            telegram_users.c.is_bot,
        )
        .select_from(
            telegram_messages.join(
                telegram_users, telegram_users.c.id == telegram_messages.c.telegram_user_id
            )
        )
        .where(
            telegram_messages.c.telegram_chat_id == group_id,
            telegram_messages.c.sent_at >= _riyadh_midnight(first_day - timedelta(days=1)),
            telegram_messages.c.sent_at < _riyadh_midnight(last_day + timedelta(days=3)),
        )
        .order_by(
            telegram_messages.c.telegram_user_id,
            telegram_messages.c.message_thread_id.nulls_first(),
            telegram_messages.c.sent_at,
            telegram_messages.c.message_id,
        )
    ).all()

    answered_at: dict[int, list[datetime]] = {}
    for row in rows:
        if row.is_from_moderator and row.reply_to_message_id is not None:
            answered_at.setdefault(row.reply_to_message_id, []).append(row.sent_at)

    kept = [
        burst
        for burst in _bursts(rows, gap_s)
        if first_day <= burst[0].sent_at.astimezone(RIYADH).date() <= last_day
        and not any(row.is_from_moderator or row.is_bot or row.is_service for row in burst)
    ]
    replies = _replied_to(
        conn,
        group_id,
        {r.reply_to_message_id for b in kept for r in b if r.reply_to_message_id is not None},
    )
    team = _Team(conn, group_id)

    without_text = acknowledgements = 0
    bursts: list[FrameBurst] = []
    for burst in kept:
        facts = _facts(burst, replies, answered_at, team)
        if not any(row.normalized_text for row in burst):
            without_text += 1
        elif facts.only_acknowledgements and not facts.replies_to_moderator:
            acknowledgements += 1
        else:
            bursts.append(
                FrameBurst(
                    subject_id=burst[0].id,
                    day=burst[0].sent_at.astimezone(RIYADH).date(),
                    stratum=stratum_of(facts),
                    message_ids=tuple(row.id for row in burst),
                )
            )
    return Frame(
        rule_version=RULE_VERSION,
        burst_gap_s=gap_s,
        without_text=without_text,
        acknowledgements=acknowledgements,
        bursts=tuple(bursts),
    )


def _facts(
    burst: Sequence[sa.Row[Any]],
    replies: Mapping[int, sa.Row[Any]],
    answered_at: Mapping[int, Sequence[datetime]],
    team: _Team,
) -> BurstFacts:
    first_at = burst[0].sent_at
    texts = [row.normalized_text for row in burst]
    present = [text for text in texts if text]
    handles = {
        handle.lower() for row in burst for handle in _MENTION_RE.findall(row.original_text or "")
    }
    mentioned = team.named(handles)
    to_moderators = [
        replies[row.reply_to_message_id] for row in burst if row.reply_to_message_id in replies
    ]
    return BurstFacts(
        opens=evaluate(
            texts, mentions_moderator=bool(mentioned), replies_to_moderator=bool(to_moderators)
        ),
        mentions_team=team.any_on(mentioned, first_at),
        continues_exchange=any(
            reply.answered_user_id == burst[0].telegram_user_id
            and team.user_on(reply.telegram_user_id, reply.sent_at)
            for reply in to_moderators
        ),
        replies_to_moderator=bool(to_moderators),
        only_acknowledgements=bool(present) and all(is_acknowledgement(text) for text in present),
        moderator_replied=any(
            at - first_at <= REPLY_WITHIN
            for row in burst
            for at in answered_at.get(row.message_id, ())
        ),
    )


# C2 and C3 for many bursts at once. `members` holds one row for each message of each burst.
_CONTEXT = sa.text("""
    WITH members AS (
        SELECT b.subject_id, m.id, m.telegram_chat_id, m.reply_to_message_id
        FROM unnest(CAST(:subjects AS bigint[]), CAST(:members AS bigint[]))
             AS b (subject_id, member_id)
        JOIN telegram_messages m ON m.id = b.member_id
    ),
    replied AS (
        SELECT DISTINCT b.subject_id, t.id, t.sent_at, t.message_id
        FROM members b
        JOIN telegram_messages t ON t.telegram_chat_id = b.telegram_chat_id
                                AND t.message_id = b.reply_to_message_id
        WHERE NOT t.is_service
          AND NOT EXISTS (
              SELECT FROM members x WHERE x.subject_id = b.subject_id AND x.id = t.id)
    )
    SELECT f.id AS subject_id,
           ARRAY(SELECT r.id FROM replied r WHERE r.subject_id = f.id
                 ORDER BY r.sent_at, r.message_id) AS replied_to_ids,
           ARRAY(
               SELECT e.id FROM (
                   SELECT m.id, m.sent_at, m.message_id
                   FROM telegram_messages m
                   WHERE m.telegram_chat_id = f.telegram_chat_id
                     AND m.message_thread_id IS NOT DISTINCT FROM f.message_thread_id
                     AND m.sent_at >= f.sent_at - CAST(:earlier_within AS interval)
                     AND (m.sent_at, m.message_id) < (f.sent_at, f.message_id)
                     AND NOT m.is_service
                     AND NOT EXISTS (
                         SELECT FROM replied r WHERE r.subject_id = f.id AND r.id = m.id)
                   ORDER BY m.sent_at DESC, m.message_id DESC
                   LIMIT :earlier_count
               ) AS e
               ORDER BY e.sent_at, e.message_id
           ) AS earlier_ids
    FROM telegram_messages f
    WHERE f.id = ANY (CAST(:first_ids AS bigint[]))
""")


def read_context(conn: Connection, bursts: Mapping[int, Sequence[int]]) -> dict[int, BurstContext]:
    """What the page will show around each burst, keyed by its `subject_id`: the messages it
    replied to, and up to five of the ten minutes before it. Never a later message (C4)."""
    if not bursts:
        return {}
    pairs = [(subject, member) for subject, members in bursts.items() for member in members]
    rows = conn.execute(
        _CONTEXT,
        {
            "subjects": [subject for subject, _ in pairs],
            "members": [member for _, member in pairs],
            "first_ids": list(bursts),
            "earlier_within": EARLIER_WITHIN,
            "earlier_count": EARLIER_COUNT,
        },
    )
    return {
        row.subject_id: BurstContext(tuple(row.replied_to_ids), tuple(row.earlier_ids))
        for row in rows
    }
