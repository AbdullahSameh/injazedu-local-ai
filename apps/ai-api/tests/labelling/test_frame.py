"""The sampler's reader against stored messages, as `ai_app` (DE-M1a FR-1105, FR-1106, FR-1108,
FR-1111, SC-1101; contracts/sampling.md F, S and C). One transaction, rolled back at the end."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import date, datetime, timedelta

import pytest_asyncio
import sqlalchemy as sa
from app.application.moderation import label_frame
from app.application.moderation.attention import assemble_burst, open_item
from app.application.moderation.label_frame import read_context, read_frame
from app.infrastructure.models_moderation import attention_items, telegram_messages
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession, create_async_engine

from tests.labelling.conftest import QUESTION, STATEMENT, THANKS, Planted, riyadh, role_url

GAP_S = 90
FIRST, LAST = date(2026, 12, 1), date(2026, 12, 7)
NOON = riyadh("2026-12-03 12:00")

Read = Callable[..., Awaitable[label_frame.Frame]]


@pytest_asyncio.fixture
async def conn(at_head: None) -> AsyncIterator[AsyncConnection]:
    engine = create_async_engine(role_url("ai_app"))
    try:
        async with engine.connect() as connection:
            await connection.execute(sa.text("SELECT 1"))
            yield connection
            await connection.rollback()
    finally:
        await engine.dispose()


async def _plant(conn: AsyncConnection, build: Callable[[Planted], None]) -> Planted:
    def run(sync_conn: sa.Connection) -> Planted:
        planted = Planted(sync_conn)
        build(planted)
        return planted

    return await conn.run_sync(run)


async def _read(
    conn: AsyncConnection, group_id: int, first: date = FIRST, last: date = LAST
) -> label_frame.Frame:
    return await conn.run_sync(
        lambda c: read_frame(c, group_id=group_id, first_day=first, last_day=last, gap_s=GAP_S)
    )


def _after(seconds: float, start: datetime = NOON) -> datetime:
    return start + timedelta(seconds=seconds)


async def test_each_burst_is_assemble_bursts_own(conn: AsyncConnection) -> None:
    """F1, SC-1103's twin on planted rows: the gap at 90 and 91 s, two threads, two members
    writing over each other, and equal times."""

    def build(p: Planted) -> None:
        one, two = p.member(), p.member()
        for sender, at, thread in (
            (one, 0, None), (two, 5, None), (one, 90, None), (one, 181, None), (two, 95, None),
            (one, 200, 7), (one, 205, 8), (one, 290, 7), (two, 400, None), (two, 400, None),
            (one, 5_000, None), (two, 5_091, None), (one, 5_091, None),
        ):  # fmt: skip
            p.message(sender, _after(at), QUESTION, message_thread_id=thread)

    planted = await _plant(conn, build)
    frame = await _read(conn, planted.group_id)
    by_member = {m: burst.message_ids for burst in frame.bursts for m in burst.message_ids}

    session = AsyncSession(bind=conn)
    rows = (await session.execute(
        sa.select(telegram_messages).where(
            telegram_messages.c.telegram_chat_id == planted.group_id
        )
    )).mappings().all()  # fmt: skip
    assert len(rows) == 13 == len(by_member)
    for row in rows:
        burst = await assemble_burst(
            session,
            telegram_chat_id=planted.group_id,
            telegram_user_id=row["telegram_user_id"],
            message_thread_id=row["message_thread_id"],
            around=row["sent_at"],
            gap_s=GAP_S,
        )
        assert by_member[row["id"]] == tuple(member["id"] for member in burst)
    assert all(burst.subject_id == burst.message_ids[0] for burst in frame.bursts)
    assert frame.burst_gap_s == GAP_S and frame.rule_version == 1


async def test_the_rules_open_exactly_the_bursts_open_item_opens(conn: AsyncConnection) -> None:
    """FR-1108: rules recomputed, with the facts resolved as the live path resolves them."""

    def build(p: Planted) -> None:
        current = p.moderator("Amal_Team")
        left = p.moderator(
            "old_team", on_team=(riyadh("2025-01-01 00:00"), riyadh("2025-06-01 00:00"))
        )
        said = p.message(current, NOON, "درس اليوم", by_moderator=True)
        long_ago = p.message(left, riyadh("2025-03-01 12:00"), "قديم", by_moderator=True)
        other = p.message(p.member(), NOON, STATEMENT)
        for text, reply_to in (
            (QUESTION, None), (STATEMENT, None), (THANKS, None), (None, None), (None, said),
            ("@amal_team", None), ("@AMAL_TEAM اهلا", None), ("@old_team اهلا", None),
            ("@nobody_here اهلا", None), (STATEMENT, said), (THANKS, said), (STATEMENT, long_ago),
            (STATEMENT, other), (f"{THANKS} @amal_team", None), ("🌹", said),
        ):  # fmt: skip
            p.message(p.member(), _after(600), text, reply_to=reply_to)

    planted = await _plant(conn, build)
    frame = await _read(conn, planted.group_id)
    session = AsyncSession(bind=conn)
    rows = (await session.execute(
        sa.select(telegram_messages).where(
            telegram_messages.c.telegram_chat_id == planted.group_id,
            telegram_messages.c.sent_at == _after(600),
        )
    )).mappings().all()  # fmt: skip
    opened = set()
    for row in rows:
        if await open_item(session, [row]) is not None:
            opened.add(row["id"])
    without_text = {row["id"] for row in rows if row["original_text"] is None}
    ours = {b.subject_id for b in frame.bursts if b.stratum.startswith("open_")}
    # The live rules open a photo that answers a moderator. It has nothing to label (F4).
    assert ours == opened - without_text
    assert len(ours) == 7 and len(opened & without_text) == 1
    assert (frame.without_text, frame.acknowledgements) == (2, 1)
    count = await session.scalar(
        sa.select(sa.func.count()).where(attention_items.c.telegram_chat_id == planted.group_id)
    )
    assert count == len(opened)


async def test_every_stratum_from_stored_rows(conn: AsyncConnection) -> None:
    expected: dict[int, str] = {}

    def build(p: Planted) -> None:
        amal = p.moderator("amal_team")
        left_at = riyadh("2026-12-02 00:00")
        former = p.moderator("former", on_team=(riyadh("2026-01-01 00:00"), left_at))
        never = p.moderator("never_here", on_team=None)
        asker = p.member()

        def burst(text: str, stratum: str, sender: int | None = None, at: float = 600, **kw):  # type: ignore[no-untyped-def]
            message = p.message(sender or p.member(), _after(at), text, **kw)
            expected[message.id] = stratum
            return message

        first = burst(QUESTION, "open_rest", asker, at=0)
        answer = p.message(amal, _after(60), "غدا", reply_to=first, by_moderator=True)
        burst("ما زال مغلقا", "open_exchange", asker, reply_to=answer)
        burst("حتى انا", "open_reply", reply_to=answer)
        # A mention wins over the exchange it is part of.
        burst("@amal_team ما زال", "open_mention", asker, at=1_200, reply_to=answer)
        # They were a moderator, but not on the team at that moment.
        burst("@former اهلا", "open_rest")
        burst("@former اهلا", "open_mention", at=-3 * 86_400 + 43_200)  # 1 December, 00:00
        burst("@never_here اهلا", "open_rest")
        late = p.message(former, _after(700), "نعم", reply_to=first, by_moderator=True)
        burst("ما زال مغلقا", "open_reply", asker, at=2_400, reply_to=late)
        alone = p.message(never, _after(700), "معلومة", by_moderator=True)
        burst("حتى انا", "open_reply", reply_to=alone)
        burst(THANKS, "declined_ack", reply_to=answer)

        # S6: a direct reply within 24 hours of the burst's first message.
        for seconds, stratum in ((86_400, "declined_replied"), (86_401, "declined_rest")):
            told = burst(STATEMENT, stratum)
            p.message(amal, _after(600 + seconds), "ممتاز", reply_to=told, by_moderator=True)
        # A member's reply is not a moderator's, and a moderator's message that replies to nobody
        # leaves the burst where it was (L3).
        told = burst(STATEMENT, "declined_rest")
        p.message(p.member(), _after(700), STATEMENT, reply_to=told, is_service=True)
        p.message(amal, _after(3_000), "ممتاز", by_moderator=True)

    planted = await _plant(conn, build)
    frame = await _read(conn, planted.group_id)
    assert {b.subject_id: b.stratum for b in frame.bursts} == expected


async def test_the_reply_may_answer_any_message_of_the_burst(conn: AsyncConnection) -> None:
    def build(p: Planted) -> None:
        amal, sender = p.moderator(), p.member()
        p.message(sender, NOON, STATEMENT)
        second = p.message(sender, _after(80), STATEMENT)
        # 24 hours count from the first message of the burst, not from the one replied to.
        p.message(amal, _after(86_400), "ممتاز", reply_to=second, by_moderator=True)
        sender = p.member()
        p.message(sender, NOON, STATEMENT)
        second = p.message(sender, _after(80), STATEMENT)
        p.message(amal, _after(86_430), "ممتاز", reply_to=second, by_moderator=True)

    planted = await _plant(conn, build)
    frame = await _read(conn, planted.group_id)
    assert sorted(b.stratum for b in frame.bursts) == ["declined_replied", "declined_rest"]


async def test_the_edges_of_the_period_are_riyadh_days(conn: AsyncConnection) -> None:
    """F2: a burst belongs to the Riyadh day of its first message, wherever it ends."""
    inside: list[int] = []

    def build(p: Planted) -> None:
        for at, kept in (
            ("2026-11-30 23:59:59", False),
            ("2026-12-01 00:00:00", True),
            ("2026-12-07 23:59:59", True),
            ("2026-12-08 00:00:00", False),
        ):
            sender = p.member()
            first = p.message(sender, riyadh(at), STATEMENT)
            p.message(sender, _after(60, riyadh(at)), STATEMENT)
            if kept:
                inside.append(first.id)

    planted = await _plant(conn, build)
    frame = await _read(conn, planted.group_id)
    assert [b.subject_id for b in sorted(frame.bursts, key=lambda b: b.day)] == inside
    assert [b.day for b in sorted(frame.bursts, key=lambda b: b.day)] == [FIRST, LAST]
    assert all(len(b.message_ids) == 2 for b in frame.bursts)


async def test_what_is_left_out_and_what_is_counted(conn: AsyncConnection) -> None:
    kept: list[int] = []

    def build(p: Planted) -> None:
        amal = p.moderator("amal_team")
        said = p.message(amal, NOON, QUESTION, by_moderator=True)
        # Left out without a count: a moderator, a bot, the group or its channel, a service message.
        p.message(p.member(is_bot=True), NOON, QUESTION)
        p.message(None, NOON, QUESTION, sender_chat_id=-100)
        joined = p.member()
        p.message(joined, NOON, None, is_service=True)
        p.message(joined, _after(30), QUESTION)
        # Counted: no text at all, text that was removed, and thanks to nobody in particular.
        p.message(p.member(), NOON, None, media_kind="photo")
        p.message(p.member(), NOON, None, text_purged_at=_after(60))
        thankful = p.member()
        p.message(thankful, NOON, THANKS)
        p.message(thankful, _after(20), "🌹")
        # Kept: a caption, a photo with a word beside it, and thanks to a moderator.
        kept.append(p.message(p.member(), NOON, QUESTION, media_kind="photo").id)
        sender = p.member()
        kept.append(p.message(sender, NOON, None, media_kind="photo").id)
        p.message(sender, _after(20), STATEMENT)
        kept.append(p.message(p.member(), NOON, THANKS, reply_to=said).id)
        # Another group's messages are nobody's business here.
        p.message(p.member(), NOON, QUESTION, group_id=p.group())

    planted = await _plant(conn, build)
    frame = await _read(conn, planted.group_id)
    assert sorted(b.subject_id for b in frame.bursts) == sorted(kept)
    assert (frame.without_text, frame.acknowledgements) == (2, 1)


async def test_the_context_is_what_was_said_before(conn: AsyncConnection) -> None:
    """C1–C4: five messages, ten minutes, the same thread, in order, and nothing later."""
    expected: dict[int, tuple[list[int], list[int]]] = {}
    bursts: dict[int, list[int]] = {}

    def build(p: Planted) -> None:
        amal = p.moderator()
        old = p.message(amal, _after(-5_000), "قديم", by_moderator=True)
        p.message(p.member(), _after(-601), STATEMENT)
        p.message(p.member(), _after(-590), STATEMENT)  # the sixth, so it is not shown
        shown = [
            p.message(p.member(), _after(-580), STATEMENT),
            p.message(None, _after(-500), "اعلان", sender_chat_id=-100),
            p.message(amal, _after(-300), "معلومة", by_moderator=True),
        ]
        replied = p.message(p.member(), _after(-200), STATEMENT)  # shown once, as the replied one
        p.message(p.member(), _after(-150), None, is_service=True)
        p.message(p.member(), _after(-140), STATEMENT, message_thread_id=9)
        shown.append(p.message(p.member(is_bot=True), _after(-100), "مرحبا"))
        shown.append(p.message(p.member(), _after(0), STATEMENT))  # the same second, but before

        sender = p.member()
        one = p.message(sender, _after(0), QUESTION, reply_to=old)
        p.message(amal, _after(10), "لحظة", by_moderator=True)  # between two members (C4)
        two = p.message(sender, _after(30), QUESTION, reply_to=replied)
        three = p.message(sender, _after(60), QUESTION, reply_to=one)  # inside the burst
        p.message(amal, _after(90), "الجواب", reply_to=three, by_moderator=True)
        bursts[one.id] = [one.id, two.id, three.id]
        expected[one.id] = ([old.id, replied.id], [m.id for m in shown])

        # A quiet moment, and a reply to a message that was never stored.
        quiet = p.message(p.member(), _after(50_000), QUESTION)
        p.conn.execute(
            telegram_messages.update()
            .where(telegram_messages.c.id == quiet.id)
            .values(reply_to_message_id=999_999)
        )
        bursts[quiet.id] = [quiet.id]
        expected[quiet.id] = ([], [])

        topic = p.message(p.member(), _after(60_000), None, is_service=True, message_thread_id=5)
        inside = p.message(p.member(), _after(60_001), STATEMENT, message_thread_id=5)
        last = p.message(p.member(), _after(60_002), QUESTION, message_thread_id=5, reply_to=topic)
        bursts[last.id] = [last.id]
        expected[last.id] = ([], [inside.id])

    await _plant(conn, build)
    context = await conn.run_sync(lambda c: read_context(c, bursts))
    assert {
        subject: (list(c.replied_to_ids), list(c.earlier_ids)) for subject, c in context.items()
    } == expected
    assert await conn.run_sync(lambda c: read_context(c, {})) == {}


async def test_an_unknown_group_is_an_error_and_an_empty_one_is_not(conn: AsyncConnection) -> None:
    planted = await _plant(conn, lambda p: None)
    assert (await _read(conn, planted.group_id)).bursts == ()
    try:
        await _read(conn, 0)
    except ValueError as error:
        assert "group" in str(error)
    else:
        raise AssertionError("an unknown group was read")
