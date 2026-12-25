"""DE-M1a sampler fixtures: a planted Telegram group on `injaz_ai_test`.

`Planted` writes the stored rows of a group directly, as `tests/moderation/attention/conftest.py`
does, over whatever connection it is given: inside a transaction that is rolled back
(`test_frame.py`), or committed and removed afterwards (`test_rounds.py`).
"""

from __future__ import annotations

import os
import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from alembic import command
from alembic.config import Config
from app.application.moderation.text import normalize
from app.infrastructure.models_moderation import (
    moderator_group_assignments,
    moderators,
    telegram_chats,
    telegram_messages,
    telegram_updates,
    telegram_users,
)
from sqlalchemy import Connection
from sqlalchemy.engine import make_url

from tests.retention.conftest import migration_config as migration_config

RIYADH = ZoneInfo("Asia/Riyadh")
QUESTION = "متى يبدأ الدرس؟"
STATEMENT = "حضرت الدرس اليوم"
THANKS = "شكرا"


def riyadh(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=RIYADH)


def role_url(role: str) -> Any:
    return make_url(os.environ["TEST_DATABASE_URL"]).set(
        username=role, password=os.environ[f"{role.upper()}_PASSWORD"]
    )


@dataclass(frozen=True)
class Message:
    id: int  # telegram_messages.id
    number: int  # the message's number in its group


@dataclass
class Planted:
    conn: Connection
    group_id: int = 0
    _number: int = 0
    _ids: Iterator[int] = field(
        default_factory=lambda: iter(random.sample(range(10_000_000, 2_000_000_000), 5_000))
    )

    def __post_init__(self) -> None:
        self.group_id = self.group()

    def group(self, title: str | None = None) -> int:
        return self._insert(
            telegram_chats,
            chat_id=-next(self._ids),
            chat_type="supergroup",
            title=title,
            is_monitored=True,
        )

    def member(self, username: str | None = None, *, is_bot: bool = False, **names: str) -> int:
        return self._insert(
            telegram_users, tg_user_id=next(self._ids), username=username, is_bot=is_bot, **names
        )

    def moderator(
        self,
        username: str | None = None,
        *,
        on_team: tuple[datetime, datetime | None] | None = (datetime(2020, 1, 1, tzinfo=UTC), None),
    ) -> int:
        """A mapped moderator; `on_team` is their time on this group's team, or None."""
        user_id = self.member(username)
        moderator_id = self._insert(moderators, telegram_user_id=user_id, display_name="Moderator")
        if on_team is not None:
            self._insert(
                moderator_group_assignments,
                telegram_chat_id=self.group_id,
                moderator_id=moderator_id,
                assignment_role="primary",
                valid_from=on_team[0],
                valid_to=on_team[1],
            )
        return user_id

    def message(
        self,
        sender: int | None,
        at: datetime,
        text: str | None = STATEMENT,
        *,
        reply_to: Message | None = None,
        by_moderator: bool = False,
        group_id: int | None = None,
        **values: Any,
    ) -> Message:
        self._number += 1
        update_id = self._insert(
            telegram_updates,
            bot_id=1,
            update_id=next(self._ids),
            update_type="message",
            chat_id=1,
            payload={},
        )
        message_id = self._insert(
            telegram_messages,
            telegram_chat_id=group_id or self.group_id,
            message_id=self._number,
            telegram_user_id=sender,
            sent_at=at,
            original_text=text,
            normalized_text=None if text is None else normalize(text),
            is_from_moderator=by_moderator,
            reply_to_message_id=reply_to.number if reply_to else None,
            source_update_id=update_id,
            **values,
        )
        return Message(message_id, self._number)

    def busy_period(self, first: datetime, *, weeks: int, a_day: int) -> dict[str, int]:
        """Bursts of every kind on every day, and how many each stratum gets for the period."""
        amal = self.moderator("amal_team")
        expected = dict.fromkeys(
            (
                "open_mention",
                "open_exchange",
                "open_reply",
                "open_rest",
                "declined_ack",
                "declined_replied",
                "declined_rest",
            ),
            0,
        )
        for day in range(weeks * 7):
            at = first + timedelta(days=day)
            for _ in range(a_day):
                at += timedelta(minutes=20)
                self._one_of_each(amal, at)
                for stratum in expected:
                    expected[stratum] += 1
        return expected

    def _one_of_each(self, amal: int, at: datetime) -> None:
        def later(minutes: float) -> datetime:
            return at + timedelta(minutes=minutes)

        asker = self.member()
        first = self.message(asker, at, QUESTION)  # open_rest
        answer = self.message(amal, later(2), "اليوم", reply_to=first, by_moderator=True)
        self.message(asker, later(4), "ما زال مغلقا", reply_to=answer)  # open_exchange
        self.message(self.member(), later(5), "حتى انا", reply_to=answer)  # open_reply
        self.message(self.member(), later(6), "@amal_team الرابط مغلق")  # open_mention
        self.message(self.member(), later(7), THANKS, reply_to=answer)  # declined_ack
        told = self.message(self.member(), later(8), STATEMENT)  # declined_replied
        self.message(amal, later(9), "ممتاز", reply_to=told, by_moderator=True)
        self.message(self.member(), later(10), STATEMENT)  # declined_rest

    def _insert(self, table: Any, **values: Any) -> int:
        return self.conn.execute(table.insert().values(**values).returning(table.c.id)).scalar_one()


@pytest.fixture
def at_head(migration_config: Config) -> None:
    command.upgrade(migration_config, "head")
