"""Who may do what with what CM-M3 adds, through each real login, with a statement for every cell,
and the one thing that the panel may do to a reply (FR-1630, FR-1650; specs/024 data-model.md §5,
§8, D-CM-98)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World
from tests.communication.conftest import app_engine as app_engine
from tests.communication.conftest import control_engine as control_engine
from tests.communication.conftest import head as head
from tests.communication.conftest import migrator_engine as migrator_engine
from tests.communication.conftest import world as world
from tests.platform.test_privileges_0021 import ALL, NOTHING, check_cells
from tests.platform.test_privileges_0021 import login as login
from tests.platform.test_privileges_0022 import RIGHTS as RIGHTS_0022

MARK = {"sensitive_kind", "marked_by_user_id", "marked_at"}
FILE = {
    "tenant_id", "message_id", "provider_media_id", "mime_type", "size_bytes", "sha256",
    "storage_key", "download_state", "attempts", "last_error", "file_name", "created_at",
    "not_before", "claimed_at",
}  # fmt: skip
VIEWS = ("conversation_holder", "conversation_waiting", "conversation_timeline")
READ = (True, set(), set(), False)
RIGHTS: dict[str, dict[str, tuple[bool, object, object, bool]]] = {
    "ai_control": {
        "conversation_reads": (True, ALL, {"last_message_id", "seen_at"}, False),
        "message_attachments": (True, set(), MARK, False),
        "outbound_messages": (
            True, ALL, {"send_state", "finished_at", "waiting_rule", "waiting_since"}, False,
        ),
        **dict.fromkeys(VIEWS, READ),
    },
    "ai_app": {
        "conversation_reads": READ,
        "message_attachments": (True, FILE, FILE, False),
        "outbound_messages": RIGHTS_0022["ai_app"]["outbound_messages"],
        **dict.fromkeys(VIEWS, READ),
    },
    "ai_ingress": {},
}  # fmt: skip

STATES = ("queued", "sending", "accepted", "rejected", "blocked", "unknown", "cancelled")
CANCEL = "send_state = 'cancelled', finished_at = now(), waiting_rule = NULL, waiting_since = NULL"


@pytest.mark.parametrize("table", RIGHTS["ai_control"])
def test_each_cell(login: tuple[str, Connection], table: str) -> None:
    role, conn = login
    check_cells(conn, table, RIGHTS[role].get(table, NOTHING))


@pytest.fixture
def reply(world: World) -> Iterator[int]:
    """A reply that waits because a rule says so."""
    world.write()
    outbound = world.reply()
    world.rows(
        "UPDATE outbound_messages SET waiting_rule = 'number_busy', waiting_since = now()"
        " WHERE id = :o",
        o=outbound,
    )
    yield outbound


def _bring_to(world: World, reply: int, state: str) -> None:
    """Without the trigger, because a table of all states has also those that nobody can reach."""
    with world.migrator.begin() as conn:
        conn.execute(text("ALTER TABLE outbound_messages DISABLE TRIGGER cancelled_is_the_end"))
        conn.execute(
            text(
                "UPDATE outbound_messages SET send_state = :s, provider_message_id = 'planted'"
                " WHERE id = :o"
            ),
            {"s": state, "o": reply},
        )
        conn.execute(text("ALTER TABLE outbound_messages ENABLE TRIGGER cancelled_is_the_end"))


def _change(engine: Engine, reply: int, change: str) -> str | None:
    """The code of the refusal, or None if it went through. Nothing of it stays."""
    with engine.connect() as conn:
        try:
            done = conn.execute(
                text(f"UPDATE outbound_messages SET {change} WHERE id = :o"), {"o": reply}
            )
        except DBAPIError as error:
            return str(error.orig).splitlines()[0]
        assert done.rowcount == 1
        conn.rollback()
    return None


def test_the_panel_only_cancels_what_waits(
    world: World, control_engine: Engine, reply: int
) -> None:
    """From every state to every other, and to itself. F182: `queued` after `unknown` would send a
    message twice."""
    through = set()
    for before in STATES:
        _bring_to(world, reply, before)
        for after in STATES:
            change = CANCEL.replace("'cancelled'", f"'{after}'")
            refusal = _change(control_engine, reply, change)
            if refusal is None:
                through.add((before, after))
            else:
                assert refusal in (
                    "panel_may_only_cancel", "only_a_waiting_reply_is_cancelled",
                )  # fmt: skip
    assert through == {("queued", "cancelled")}


@pytest.mark.parametrize(
    "change",
    [
        "send_state = 'cancelled'",
        "send_state = 'cancelled', finished_at = now()",
        "send_state = 'cancelled', waiting_rule = NULL, waiting_since = NULL",
        "waiting_rule = NULL, waiting_since = NULL",
        "waiting_rule = 'another', waiting_since = now()",
        "finished_at = now()",
        "send_state = send_state",
    ],
)
def test_the_panel_cancels_completely_or_not(
    control_engine: Engine, reply: int, change: str
) -> None:
    assert _change(control_engine, reply, change) == "panel_may_only_cancel"
    assert _change(control_engine, reply, CANCEL) is None


def test_the_panel_changes_nothing_else_with_it(control_engine: Engine, reply: int) -> None:
    """The word, the author, the person who gets it: not its columns, also in the same statement."""
    for column in ("body", "author_user_id", "conversation_id", "error_code", "delivery_state"):
        refusal = _change(control_engine, reply, f"{CANCEL}, {column} = {column}")
        assert refusal is not None and refusal.startswith("permission denied"), column


@pytest.mark.parametrize("role", ["app", "migrator"])
def test_nobody_brings_a_cancelled_reply_back(world: World, reply: int, role: str) -> None:
    """And nobody calls a reply cancelled that has left, or may have."""
    engine: Engine = getattr(world, role)
    allowed = {
        (before, after)
        for before in STATES
        for after in STATES
        if before == after or before != "cancelled" and (after != "cancelled" or before == "queued")
    }
    through = set()
    for before in STATES:
        _bring_to(world, reply, before)
        for after in STATES:
            refusal = _change(engine, reply, f"send_state = '{after}'")
            if refusal is None:
                through.add((before, after))
            else:
                assert refusal == "only_a_waiting_reply_is_cancelled"
    assert through == allowed


def test_the_worker_still_writes_the_rest_of_a_cancelled_reply(world: World, reply: int) -> None:
    """Retention may empty its text one day, and the worker its hand-out."""
    _bring_to(world, reply, "cancelled")
    assert _change(world.app, reply, "dispatched_at = now()") is None
