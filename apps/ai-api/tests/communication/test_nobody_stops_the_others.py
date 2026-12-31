"""What one organisation sends costs no other one its deliveries (specs/022 contracts/deliveries.md
D9, contracts/webhook-addresses.md D4, research §8.4: R1, R2). Until PF-M4b only Meta could sign a
delivery. Whoever has a Meta app of their own can sign what they like."""

from __future__ import annotations

import json
import time
import tracemalloc
from collections.abc import Callable
from threading import Timer
from typing import Any

import pytest
from app.application.communication import dispatch as dispatching
from app.application.communication import inbox
from app.domain.communication.events import UnreadableBody
from sqlalchemy import event as events

from tests.communication.conftest import World
from tests.support import channel_rows
from tests.support.fake_channel import delivery, message


@pytest.fixture
def theirs(world: World, second: World) -> int:
    """The second organisation's own app."""
    with world.migrator.begin() as conn:
        return channel_rows.add_app(conn, second.tenant)


def _good(world: World, words: str = "hello") -> int:
    return world.record(delivery(world.external_id, message(world.person, words)))


def _again(world: World, event: int) -> None:
    world.age("inbound_events", event, dispatched_at=61)
    world.split()


# --- The dispatcher ---


def test_a_delivery_that_the_database_refuses(world: World, theirs: int) -> None:
    """Its adapter should have refused it: an account's ID is a text. The dispatcher does not
    depend on that."""
    body = {"entries": [{"business": n, "account": None, "items": []} for n in (12345, "a")]}
    odd = world.record(body, meta_app=theirs)
    good = _good(world)
    world.split()
    assert len(world.parts(good)) == 1
    assert (world.event(odd).state, world.event(odd).attempts) == ("pending", 1)
    # A minute between two tries, and five of them.
    world.split()
    assert world.event(odd).attempts == 1
    for tried in (2, 3, 4, 5):
        _again(world, odd)
        assert (world.event(odd).state, world.event(odd).attempts) == ("pending", tried)
    _again(world, odd)
    row = world.event(odd)
    assert (row.state, row.process_error, row.attempts) == ("failed", "error", 0)


def test_the_try_is_counted_before_the_body_is_read(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A body that ends the worker's process leaves its trace, so it does not come back for ever."""

    class Killed(BaseException):
        pass

    def killed(*args: Any) -> None:
        raise Killed

    event = _good(world)
    monkeypatch.setattr(dispatching, "_owned", killed)
    with pytest.raises(Killed):
        world.split()
    row = world.event(event)
    assert (row.state, row.attempts, row.dispatched_at is not None) == ("pending", 1, True)
    monkeypatch.undo()
    _again(world, event)
    assert (len(world.parts(event)), world.event(event).attempts) == (1, 0)


def test_a_kept_delivery_that_fails_stays_kept(
    world: World, theirs: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After five tries it leaves the queue until the next hour, and keeps its state."""
    event = world.record(delivery("77777", message(world.person)))
    world.split()
    world.age("inbound_events", event, dispatched_at=3601)
    fails: Callable[..., Any] = lambda *args: 1 / 0  # noqa: E731
    monkeypatch.setattr(dispatching, "_owned", fails)
    looked = world.event(event).dispatched_at
    for tried in (1, 2, 3, 4, 5):
        world.split()
        row = world.event(event)
        assert (row.attempts, row.dispatched_at) == (tried, looked)
    world.split()
    row = world.event(event)
    assert (row.state, row.attempts, row.dispatched_at > looked) == ("unroutable", 0, True)


def test_somebody_who_looks_at_the_same_moment_costs_no_minute(world: World) -> None:
    """Between the two steps another dispatcher holds the row for a moment, and lets it go."""
    event = _good(world)
    with world.migrator.connect() as other:

        def between(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
            if "SELECT id, provider, app_id, body" in statement:
                other.exec_driver_sql(f"SELECT FROM inbound_events WHERE id = {event} FOR UPDATE")
                Timer(0.3, other.rollback).start()

        events.listen(world.app, "before_cursor_execute", between)
        try:
            world.split()
        finally:
            events.remove(world.app, "before_cursor_execute", between)
    assert (len(world.parts(event)), world.event(event).attempts) == (1, 0)


def test_the_apps_take_turns(world: World, theirs: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dispatching, "BATCH", 6)
    for n in range(30):
        world.record({"entries": [], "n": n}, meta_app=theirs)
    good = [_good(world, f"message {n}") for n in range(3)]
    unsigned = world.record({"entries": [], "n": 99}, meta_app=0)
    world.split()
    assert [len(world.parts(event)) for event in good] == [1, 1, 0]
    assert world.event(unsigned).dispatched_at is not None
    world.split()
    assert len(world.parts(good[2])) == 1


def test_what_only_waits_for_its_parts_is_not_read_again(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Otherwise a hundred of them would come before what is new, every minute."""
    monkeypatch.setattr(dispatching, "BATCH", 3)
    waiting = [_good(world, f"waiting {n}") for n in range(3)]
    world.split()
    for event in waiting:
        world.age("inbound_events", event, dispatched_at=61)
    new = _good(world, "new")
    looked = world.event(waiting[0]).dispatched_at
    world.split()
    assert len(world.parts(new)) == 1
    assert world.event(waiting[0]).dispatched_at == looked
    # A part that was added by nobody, or given back, is a reason to look.
    given_back = "UPDATE inbound_event_parts SET state = 'released' WHERE event_id = :e"
    world.rows(given_back, e=waiting[0])
    world.split()
    assert [part.state for part in world.parts(waiting[0])] == ["released", "pending"]


def test_the_parts_of_one_organisation(
    world: World, second: World, theirs: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D6. Nobody checks a number's ID, so an organisation can have many (D-PF-159). A pass hands
    out no more than its limit for each organisation, whatever plan the database chooses: a
    subquery with a limit ran again for every row, and one pass handed out 3,000. And the parts of
    all its deliveries are added in one statement: 10,000 took 21 seconds, one by one.
    Amended by CM-M2 (2026-12-30), 023 Receive X6: the limit is what runs at a time."""
    monkeypatch.setattr(dispatching, "PARTS_AT_ONCE", 20)
    ids = [str(70_000_000 + n) for n in range(100)]
    with world.migrator.begin() as conn:
        waba = channel_rows.add_waba(conn, second.tenant, waba_id="6660001")
        channel_rows.connect(conn, second.tenant, waba, theirs)
        for each in ids:
            channel_rows.add_number(conn, second.tenant, waba, external_id=each)
    entries = [{"business": "6660001", "account": each, "items": []} for each in ids]
    for n in range(3):
        world.record({"n": n, "entries": entries}, meta_app=theirs)
    good = _good(world)
    added: list[str] = []

    def listen(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        if "INSERT INTO inbound_event_parts" in statement:
            added.append(statement)

    events.listen(world.app, "before_cursor_execute", listen)
    try:
        for handed_out in (20, 0):
            parts, _ = world.dispatch()
            assert len([p for t, p in parts if t == second.tenant]) == handed_out
            waiting = "SELECT count(*) FROM inbound_event_parts WHERE tenant_id = :t AND {}"
            assert world.one(waiting.format("true"), t=second.tenant) == 300
            done = waiting.format("dispatched_at IS NOT NULL")
            assert world.one(done, t=second.tenant) == 20
    finally:
        events.remove(world.app, "before_cursor_execute", listen)
    assert (len(added), len(world.parts(good))) == (2, 1)  # One for each organisation.


def test_too_many_places(world: World, theirs: int) -> None:
    def body(count: int) -> dict[str, Any]:
        numbers = range(10**7, 10**7 + count)
        return {"entries": [{"business": str(n), "account": None, "items": []} for n in numbers]}

    most = world.record(body(1000), meta_app=theirs)
    more = world.record(body(1001), meta_app=theirs)
    world.split()
    assert world.event(most).state == "unroutable"
    assert (world.event(more).state, world.event(more).process_error) == ("failed", "bad_body")


def test_one_body_at_a_time(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """A hundred bodies of 1 MB in one list were 687 MB. The worker has 768."""
    for n in range(3):
        _good(world, f"message {n}")
    held: list[int] = []
    real = dispatching._owned

    def look(conn: Any, adapter: Any, event: Any) -> Any:
        done = "SELECT count(*) FROM inbound_events WHERE parts_expected IS NOT NULL"
        held.append(world.one(done))
        return real(conn, adapter, event)

    monkeypatch.setattr(dispatching, "_owned", look)
    world.split()
    assert held == [0, 1, 2]  # Each is done, and its step ended, before the next one is read.


# --- The public service ---


class _Rows:
    rowcount = 1


class _Database:
    def __init__(self) -> None:
        self.stored = 0
        self.body = ""
        self.held = 0

    def execute(self, statement: Any, values: dict[str, Any]) -> _Rows:
        self.stored += 1
        self.body = values["body"]
        self.held = tracemalloc.get_traced_memory()[0]
        return _Rows()


@pytest.mark.parametrize("one", [b"[]", b'{"a":""}', b"1", b'"a"', b'{"id":"12345678"}'])
def test_a_body_of_many_values_is_refused_before_it_is_read(one: bytes) -> None:
    """4 MB of `[]` were 361 MB in memory. The service has 192."""
    raw = b"[" + b",".join([one] * (4 * 1024 * 1024 // (len(one) + 1) - 2)) + b"]"
    database: Any = _Database()
    tracemalloc.start()
    try:
        with pytest.raises(UnreadableBody):
            inbox.record_inbound(database, "whatsapp_cloud", raw, 1, 1)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert (database.stored, peak < 10 * 1024 * 1024) == (0, True)


@pytest.mark.parametrize("one", [b'{"id":"12345678"}', b'{"a":""}', b"[]", b"1", b'"a"'])
def test_the_largest_body_that_is_taken_fits_into_memory(one: bytes) -> None:
    """One at a time (`test_ingress.py`), so the service must have this much free."""
    count = inbox.MAX_VALUES // max(1, one.count(b"{") + one.count(b"[") + 1) - 1
    raw = b"[" + b",".join([one] * count) + b"]"
    database: Any = _Database()
    tracemalloc.start()
    try:
        inbox.record_inbound(database, "whatsapp_cloud", raw, 1, 1)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert (database.stored, peak < 40 * 1024 * 1024) == (1, True)
    # While the database works, only the text is left of it.
    assert database.held < 2 * len(raw) + 1024 * 1024


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-8-sig"])
def test_a_body_is_read_as_it_was_counted(encoding: str) -> None:
    """JSON between systems is UTF-8. Python reads UTF-16 too. There one sign holds the byte of a
    quotation mark, so everything after it was counted as one text."""
    raw = ('["\u2200",' + ",".join(["[]"] * (inbox.MAX_VALUES + 1)) + "]").encode(encoding)
    database: Any = _Database()
    with pytest.raises(UnreadableBody):
        inbox.record_inbound(database, "whatsapp_cloud", raw, 1, 1)
    small: Any = '["\u2200"]'.encode(encoding)
    with pytest.raises(UnreadableBody):
        inbox.record_inbound(database, "whatsapp_cloud", small, 1, 1)
    assert database.stored == 0


def test_a_text_is_not_sent_longer_than_it_came() -> None:
    """As `\\ud83d\\ude00` a face has twelve bytes instead of four, and each connection keeps the
    room it once needed."""
    words = "\U0001f600 \u0645\u0631\u062d\u0628\u0627"
    raw = json.dumps([words] * 100, ensure_ascii=False).encode()
    database: Any = _Database()
    assert inbox.record_inbound(database, "whatsapp_cloud", raw, 1, 1)
    assert database.body.encode() == raw


def test_a_full_delivery_of_meta_is_not_refused() -> None:
    """1,000 changes, each a message of the greatest length, full of the characters that count."""
    signs = '[{,"\\' * 100
    entries = [
        {"id": str(n), "changes": [{"field": "messages", "value": {
            "messaging_product": "whatsapp",
            "metadata": {"display_phone_number": "966500000000", "phone_number_id": "1" * 15},
            "contacts": [{"profile": {"name": signs}, "wa_id": "966500000001"}],
            "messages": [{"from": "966500000001", "id": f"wamid.{n}", "timestamp": "1767000000",
                          "type": "text", "text": {"body": signs * 5}}],
        }}]}
        for n in range(1000)
    ]  # fmt: skip
    raw = json.dumps({"object": "whatsapp_business_account", "entry": entries}).encode()
    database: Any = _Database()
    assert inbox._values(raw) < 25_000
    assert inbox.record_inbound(database, "whatsapp_cloud", raw, 1, 1)


@pytest.mark.parametrize(
    ("raw", "values"),
    [
        (b"[]", 1), (b"[1,2,3]", 3), (b'{"a":[1,2],"b":{}}', 5), (b'"[[[,,,"', 0),
        (b'["a\\"[,{","b"]', 2), (b'["\\\\",[1]]', 3), (b'["never ends [,,,', 1),
        (b'"ends with \\', 0),
    ],
)  # fmt: skip
def test_what_counts_as_a_value(raw: bytes, values: int) -> None:
    assert inbox._values(raw) == values


def test_counting_takes_the_same_time_for_every_text() -> None:
    """A text without an end, made of quotes: it is not started again at each of them."""
    half = 2 * 1024 * 1024
    for raw in (b'"' + b'\\"' * half, b'"' * (2 * half), b"\\" * (2 * half)):
        began = time.monotonic()
        inbox._values(raw)
        assert time.monotonic() - began < 2


def test_places_are_asked_for_in_one_question(world: World) -> None:
    """8,000 places took 1.8 s, one after the other."""
    asked: list[str] = []
    places = [{"business": str(10**7 + n), "account": str(n), "items": []} for n in range(500)]
    world.record({"entries": places})
    listen = lambda conn, cursor, statement, *rest: asked.append(statement)  # noqa: E731
    events.listen(world.app, "before_cursor_execute", listen)
    try:
        world.split()
    finally:
        events.remove(world.app, "before_cursor_execute", listen)
    assert sum("resolve_delivery_part" in statement for statement in asked) == 1
