"""Who has a conversation, since when a customer waits, and everything of a conversation in one
order (FR-1606, FR-1611, FR-1620, EC-7; specs/024 data-model.md §3, contracts/working-together.md
H)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import Connection, text

from tests.platform import inbox_rows as rows
from tests.platform.conftest import add_user
from tests.platform.inbox_rows import Talk
from tests.support.channel_rows import insert


@pytest.fixture
def agent(migrator: Connection) -> int:
    return _member(migrator, "inbox-agent")


@pytest.fixture
def number(migrator: Connection) -> int:
    return rows.add_number(migrator)


def _member(conn: Connection, name: str, role: str = "agent") -> int:
    user = add_user(conn, name)
    conn.execute(
        text("""
        INSERT INTO tenant_memberships (tenant_id, user_id, role_id)
        SELECT 1, :u, id FROM tenant_roles WHERE tenant_id = 1 AND template = :r
        """),
        {"u": user, "r": role},
    )
    return user


# --- conversation_holder ---


def _holder(conn: Connection, talk: Talk) -> int | None:
    """Always one row, also for a conversation that nobody has."""
    return conn.execute(
        text(
            "SELECT holder_user_id FROM conversation_holder"
            " WHERE tenant_id = :t AND conversation_id = :c"
        ),
        {"t": talk.tenant, "c": talk.conversation},
    ).scalar_one()


@pytest.mark.parametrize("status", ["open", "pending", "resolved"])
def test_a_resolved_conversation_has_nobody(
    migrator: Connection, agent: int, number: int, status: str
) -> None:
    """D-CM-100. The column stays, so that the page can still say whose it was."""
    talk = rows.talk(migrator, number, holder=agent, status=status)
    assert _holder(migrator, talk) == (None if status == "resolved" else agent)
    assert _holder(migrator, rows.talk(migrator, number, status=status)) is None


@pytest.mark.parametrize(
    "what",
    [
        "UPDATE tenant_memberships SET status = 'ended', ended_at = now() WHERE user_id = :u",
        "DELETE FROM tenant_role_capabilities g USING tenant_memberships m WHERE m.user_id = :u"
        " AND g.role_id = m.role_id AND g.capability_key = 'inbox.reply'",
        "UPDATE tenant_memberships SET role_id = (SELECT id FROM tenant_roles WHERE tenant_id = 1"
        " AND template = 'telegram_moderator') WHERE user_id = :u",
        "UPDATE tenants SET status = 'suspended' WHERE id = 1",
    ],
    ids=["left", "the role lost it", "another role", "the organisation is suspended"],
)
def test_who_may_not_reply_has_nothing(
    migrator: Connection, agent: int, number: int, what: str
) -> None:
    """FR-1620, H2. Nothing is written for it, so it comes back with the permission."""
    talk = rows.talk(migrator, number, holder=agent)
    with migrator.begin_nested() as savepoint:
        migrator.execute(text(what), {"u": agent})
        assert _holder(migrator, talk) is None
        savepoint.rollback()
    assert _holder(migrator, talk) == agent


def test_looking_alone_is_not_having(migrator: Connection, number: int) -> None:
    viewer = _member(migrator, "inbox-viewer", "telegram_moderator")
    migrator.execute(
        text("""
        INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
        SELECT 1, role_id, 'inbox.view' FROM tenant_memberships WHERE user_id = :u
        """),
        {"u": viewer},
    )
    assert _holder(migrator, rows.talk(migrator, number, holder=viewer)) is None


def test_a_super_admin_has_what_they_took(migrator: Connection, number: int) -> None:
    """H4: without a membership."""
    boss = add_user(migrator, "inbox-boss")
    talk = rows.talk(migrator, number, holder=boss)
    assert _holder(migrator, talk) is None
    migrator.execute(text("UPDATE users SET is_super_admin = true WHERE id = :u"), {"u": boss})
    assert _holder(migrator, talk) == boss


# --- conversation_waiting ---


def _waits(conn: Connection, talk: Talk) -> int | None:
    """Seconds, or None for nobody."""
    seconds = conn.execute(
        text("""
        SELECT extract(epoch FROM now() - waits_since) FROM conversation_waiting
        WHERE tenant_id = :t AND conversation_id = :c
        """),
        {"t": talk.tenant, "c": talk.conversation},
    ).scalar_one()
    return None if seconds is None else round(seconds)


Step = Callable[[Connection, Talk, int], object]
QUESTION: Step = lambda conn, talk, agent: rows.wrote(conn, talk, ago=600)  # noqa: E731


def _answer(**more: object) -> Step:
    return lambda conn, talk, agent: rows.replied(conn, talk, agent, **{"ago": 300, **more})  # type: ignore[arg-type]


def _message(**more: object) -> Step:
    return lambda conn, talk, agent: rows.wrote(conn, talk, **more)  # type: ignore[arg-type]


def _of_the_system(conn: Connection, talk: Talk, agent: int) -> int:
    return rows.replied(conn, talk, None, ago=300)


WAITING: dict[str, tuple[list[Step], int | None]] = {
    "nothing was written": ([], None),
    "one message": ([QUESTION], 600),
    "the first of three": ([QUESTION, _message(ago=500), _message(ago=400)], 600),
    "a reaction is no question": ([_message(ago=600, kind="reaction")], None),
    "a picture is one": ([_message(ago=600, kind="image")], 600),
    # EC-7: on its way or sent, also if we do not know whether it arrived.
    **{
        f"answered: {state}": ([QUESTION, _answer(state=state)], None)
        for state in ("queued", "sending", "accepted", "unknown")
    },
    **{
        f"answered: accepted and {delivery}": ([QUESTION, _answer(delivery=delivery)], None)
        for delivery in ("sent", "delivered", "read")
    },
    **{
        f"no answer: {state}": ([QUESTION, _answer(state=state)], 600)
        for state in ("rejected", "blocked", "cancelled")
    },
    "no answer: it was not delivered": ([QUESTION, _answer(delivery="failed")], 600),
    "the system's words are none": ([QUESTION, _of_the_system], 600),
    "asked again after the answer": (
        [QUESTION, _answer(), _message(ago=200), _message(ago=100)], 200,
    ),
    "a second answer failed": ([QUESTION, _answer(), _answer(ago=100, state="rejected")], None),
    # Written before the answer, and nobody could have seen it: Meta was late.
    "Meta delivered it late": ([QUESTION, _answer(), _message(ago=500, received=100)], 500),
    # F191, D-CM-113: it had arrived, and our worker stored it only after the answer.
    "it arrived a moment before the answer": (
        [QUESTION, _answer(), _message(ago=302, received=301, stored=299)], 302,
    ),
    "it was stored a moment before the answer": (
        [QUESTION, _answer(), _message(ago=304, received=303, stored=301)], None,
    ),
    # Of before `0023`, without a time when it was stored: its arrival counts, as before.
    "an old one from before the answer": (
        [_message(ago=600, old=True), _answer(), _message(ago=302, received=301, old=True)], None,
    ),
    "an old one from after it": ([_answer(), _message(ago=302, received=299, old=True)], 302),
}  # fmt: skip


@pytest.mark.parametrize("case", WAITING)
def test_since_when_a_customer_waits(
    migrator: Connection, agent: int, number: int, case: str
) -> None:
    steps, expected = WAITING[case]
    talk = rows.talk(migrator, number, ago=600, holder=agent)
    other = rows.talk(migrator, number, ago=600)
    rows.wrote(migrator, other, ago=50)
    for step in steps:
        step(migrator, talk, agent)
    assert _waits(migrator, talk) == expected
    assert _waits(migrator, other) == 50


@pytest.mark.parametrize("status", ["pending", "resolved"])
def test_nobody_waits_in_a_conversation_that_is_not_open(
    migrator: Connection, number: int, status: str
) -> None:
    talk = rows.talk(migrator, number, status=status)
    rows.wrote(migrator, talk)
    assert not migrator.scalar(
        text("SELECT count(*) FROM conversation_waiting WHERE conversation_id = :c"),
        {"c": talk.conversation},
    )


# --- conversation_timeline ---


def _items(conn: Connection, talk: Talk) -> list[tuple[str, int]]:
    return [
        (row.item, row.item_id)
        for row in conn.execute(
            text("""
            SELECT item, item_id FROM conversation_timeline
            WHERE tenant_id = :t AND conversation_id = :c ORDER BY at, item, item_id
            """),
            {"t": talk.tenant, "c": talk.conversation},
        )
    ]


def test_everything_in_one_order_and_nothing_twice(
    migrator: Connection, agent: int, number: int
) -> None:
    talk, other = (rows.talk(migrator, number, ago=600) for _ in range(2))
    rows.wrote(migrator, other)
    opened = rows.happened(migrator, talk, "opened", ago=600)
    first = rows.wrote(migrator, talk, ago=599)
    # Received last, and shown where the customer wrote it.
    replies = [
        rows.replied(migrator, talk, agent, ago=500, state="accepted"),
        rows.replied(migrator, talk, None, ago=450, state="accepted"),
        rows.replied(migrator, talk, agent, ago=400, state="rejected"),
        rows.replied(migrator, talk, agent, ago=350, state="queued"),
    ]
    late = rows.wrote(migrator, talk, ago=550, received=5)
    note = rows.noted(migrator, talk, agent, ago=300)
    # The same moment: by the word, then by the ID.
    same = [rows.happened(migrator, talk, kind, ago=200) for kind in ("assigned", "label_applied")]
    question = rows.wrote(migrator, talk, ago=200)
    reaction = rows.wrote(migrator, talk, ago=100, kind="reaction")
    for hidden in ("message_received", "message_sent", "note_added"):
        rows.happened(migrator, talk, hidden, ago=50)
    # What went out through another program has no reply of ours behind it.
    echo = insert(
        migrator, "messages", **talk.here, channel_account_id=number, direction="out",
        origin="external_echo", kind="text", text="x", provider_message_id="planted-echo",
        provider_ts=migrator.scalar(text("SELECT now()")),
    )  # fmt: skip

    assert _items(migrator, talk) == [
        ("event", opened),
        ("message", first),
        ("message", late),
        *(("reply", reply) for reply in replies),
        ("note", note),
        *(("event", event) for event in same),
        ("message", question),
        ("message", reaction),
        ("message", echo),
    ]
