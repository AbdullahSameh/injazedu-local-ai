"""What belongs to nobody, and what must never belong to somebody else (FR-1433, FR-1445, FR-1446,
SC-1415; specs/022 contracts/deliveries.md C3, D4, N4, U3…U7; D-PF-153…D-PF-155, D-PF-161).

Amended by CM-M2 (2026-12-30), 023 FR-1506: another organisation cannot even add the number any
more, not only not confirm its account.
"""

from __future__ import annotations

from collections.abc import Callable
from threading import Thread
from typing import Any

import pytest
from app.application.communication import dispatch as dispatching
from app.application.communication import processing
from app.application.communication.accounts import KEPT_FOR_NOBODY
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World
from tests.support import channel_rows
from tests.support.fake_channel import business_of, deliveries, delivery, message

DAY = 86400


@pytest.fixture
def address(world: World) -> int:
    with world.migrator.begin() as conn:
        return channel_rows.add_address(conn, world.meta_app)[0]


def _unowned(world: World, address: int, number: str = "77777", words: str = "early") -> int:
    event = world.record(delivery(number, message(world.person, words)), address=address)
    world.split()
    assert world.event(event).state == "unroutable"
    return event


def _ask(world: World, address: int) -> None:
    """What the panel does, and nothing more (U6)."""
    world.rows("UPDATE webhook_addresses SET recheck_requested_at = now() WHERE id = :a", a=address)


def _adopt(world: World, number: str = "77777") -> int:
    """This organisation adds the account and the number, confirmed and connected."""
    with world.migrator.begin() as conn:
        waba = channel_rows.add_waba(conn, world.tenant, waba_id=business_of(number))
        channel_rows.connect(conn, world.tenant, waba, world.meta_app)
        return channel_rows.add_number(conn, world.tenant, waba, external_id=number)


def _account(world: World, number: str) -> int:
    waba = world.one(
        "SELECT id FROM whatsapp_accounts WHERE waba_id = :w AND tenant_id = :t",
        w=business_of(number), t=world.tenant,
    )  # fmt: skip
    return int(waba)


def _suspend(world: World, number: str, *, yes: bool = True) -> None:
    waba = _account(world, number)
    with world.migrator.begin() as conn:
        channel_rows.suspend(conn, waba, yes=yes)


def _types(world: World, number: str) -> int:
    """The organisation adds an account that another one has: nobody checks what it types. It can
    never be confirmed (D-PF-161), and the number of it is refused."""
    with world.migrator.begin() as conn:
        waba = channel_rows.add_waba(
            conn, world.tenant, confirmed=False, waba_id=business_of(number)
        )
        channel_rows.connect(conn, world.tenant, waba, world.meta_app)
    with (
        pytest.raises(DBAPIError, match="account_not_connected"),
        world.migrator.begin() as conn,
    ):
        channel_rows.add_number(conn, world.tenant, waba, external_id=number)
    with (
        pytest.raises(DBAPIError, match="uq_whatsapp_account_confirmed"),
        world.migrator.begin() as conn,
    ):
        channel_rows.confirm(conn, waba)
    return waba


def _texts(world: World) -> list[str]:
    rows = world.rows("SELECT text FROM messages WHERE tenant_id = :t ORDER BY id", t=world.tenant)
    return [row.text for row in rows]


# --- Kept, and looked at again ---


def test_looked_at_once_an_hour_for_a_week(world: World, address: int) -> None:
    """U3, D1. The message keeps the time the customer sent it."""
    event = _unowned(world, address)
    _adopt(world)
    world.age("inbound_events", event, dispatched_at=3590, received_at=6 * DAY)
    assert world.dispatch()[0] == []
    world.age("inbound_events", event, dispatched_at=11)
    assert world.dispatch()[0] == [(1, world.part(event).id)]
    world.process(event)
    assert (world.event(event).state, _texts(world)) == ("processed", ["early"])
    late = world.one("SELECT now() - received_at > interval '5 days' FROM messages")
    assert late


def test_kept_after_a_week_and_found_by_hand_only(world: World, address: int) -> None:
    """U5, U6: also when it is a year old. Nothing removes it, whatever the retention run says."""
    event = _unowned(world, address)
    before = world.event(event).body
    _adopt(world)
    world.age("inbound_events", event, dispatched_at=2 * 3600, received_at=365 * DAY)
    assert world.dispatch()[0] == []

    verdicts = dict(
        tuple(row) for row in world.rows("SELECT * FROM retention_dry_run('inbound_event_bodies')")
    )
    assert {verdict: n for verdict, n in verdicts.items() if n} == {"unroutable": 1}
    assert world.event(event).body == before

    _ask(world, address)
    ((_, part),) = world.dispatch()[0]
    world.process_part(part)
    assert (world.event(event).state, _texts(world)) == ("processed", ["early"])


def test_asked_for_once_and_not_again_and_again(world: World, address: int) -> None:
    """U6: without an owner it is looked at once per request."""
    event = _unowned(world, address)
    other = _unowned(world, address, "66666")
    for each in (event, other):
        world.age("inbound_events", each, dispatched_at=DAY, received_at=30 * DAY)
    _ask(world, address)
    before = world.event(event).dispatched_at
    world.dispatch()
    looked = world.event(event).dispatched_at
    assert looked > before
    world.dispatch()
    assert world.event(event).dispatched_at == looked
    assert world.event(event).state == "unroutable"


def test_a_request_is_for_one_address(world: World, address: int) -> None:
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, 1)
        elsewhere = channel_rows.add_address(conn, app)[0]
    event = _unowned(world, address)
    world.age("inbound_events", event, dispatched_at=DAY, received_at=30 * DAY)
    _adopt(world)
    _ask(world, elsewhere)
    assert world.dispatch()[0] == []


def test_new_deliveries_go_first(
    world: World, address: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D1: thousands of old ones do not hold up a customer who writes now."""
    monkeypatch.setattr(dispatching, "BATCH", 5)
    old = [_unowned(world, address, words=f"old {n}") for n in range(8)]
    for event in old:
        world.age("inbound_events", event, dispatched_at=DAY, received_at=30 * DAY)
    _ask(world, address)
    new = world.record(delivery(world.external_id, message(world.person, "now")), address=address)
    world.dispatch()
    assert world.event(new).state == "pending" and world.part(new).dispatched_at is not None
    asked = "SELECT count(*) FROM inbound_events WHERE dispatched_at > now() - interval '1 minute'"
    assert world.one(asked) == 5
    world.dispatch()
    assert world.one(asked) == 9


# --- One place, one organisation ---


def test_a_second_number_added_later_gets_its_message(world: World, address: int) -> None:
    """D-PF-154: the first number's part does not stand in its way."""
    mine = business_of(world.external_id)
    event = world.record(
        deliveries(
            delivery(world.external_id, message(world.person, "first")),
            delivery("88888", message(world.person, "second"), business=mine),
        ),
        address=address,
    )
    world.split()
    world.process(event)
    assert (world.event(event).state, _texts(world)) == ("unroutable", ["first"])
    with world.migrator.begin() as conn:
        waba = conn.scalar(
            text("SELECT id FROM whatsapp_accounts WHERE waba_id = :w"), {"w": mine}
        )
        channel_rows.add_number(conn, 1, waba, external_id="88888")
    world.age("inbound_events", event, dispatched_at=3601)
    world.split()
    world.process(event)
    assert (world.event(event).state, _texts(world)) == ("processed", ["first", "second"])


def test_what_one_received_is_never_given_to_another(
    world: World, second: World, address: int
) -> None:
    """N4, SC-1415, D-PF-161: the account is suspended, somebody else types its ID, and a super
    admin asks for everything to be looked at again."""
    unowned = "77777"
    event = world.record(
        deliveries(
            delivery(world.external_id, message(world.person, "for the first")),
            delivery(unowned, message(world.person, "for nobody")),
        ),
        address=address,
    )
    world.split()
    world.process(event)
    assert world.event(event).state == "unroutable"

    _suspend(world, world.external_id)
    _types(second, world.external_id)
    meanwhile = _unowned(world, address, world.external_id, "meanwhile")
    _ask(world, address)
    world.split()
    assert second.parts(event) == second.parts(meanwhile) == []
    # The rest of the same delivery still finds its owner.
    _adopt(second, unowned)
    _ask(world, address)
    world.split()
    second.process(event)
    assert (_texts(world), _texts(second)) == (["for the first"], ["for nobody"])
    assert world.event(event).state == "processed"
    # What came meanwhile waits for the first one.
    _suspend(world, world.external_id, yes=False)
    _ask(world, address)
    world.split()
    world.process(meanwhile)
    assert (_texts(world), _texts(second)) == (["for the first", "meanwhile"], ["for nobody"])


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_resumed_account_gets_what_came_meanwhile(
    world: World, address: int, by_hand: bool
) -> None:
    """By itself for a week, and later by hand (U5, U6)."""
    first = world.record(delivery(world.external_id, message(world.person, "before")))
    world.split()
    world.process(first)
    _suspend(world, world.external_id)
    meanwhile = _unowned(world, address, world.external_id, "meanwhile")
    assert world.event(meanwhile).unowned_reasons == ["unknown_account"]
    _suspend(world, world.external_id, yes=False)
    if by_hand:
        world.age("inbound_events", meanwhile, received_at=30 * DAY, dispatched_at=60)
        _ask(world, address)
    else:
        world.age("inbound_events", meanwhile, dispatched_at=3601)
    world.split()
    world.process(meanwhile)
    assert _texts(world) == ["before", "meanwhile"]


def test_a_stop_that_came_meanwhile_counts_before_the_next_reply(
    world: World, address: int
) -> None:
    """Review S1: Resume asks for another look itself, so the customer's "stop all" is read in the
    next pass, and not an hour after the first reply."""
    world.write()
    _suspend(world, world.external_id)
    stop = world.record(
        delivery(world.external_id, message(world.person, "stop all")), address=address
    )
    world.split()
    assert world.event(stop).state == "unroutable"
    _suspend(world, world.external_id, yes=False)
    _ask(world, address)
    ((_, part),) = world.dispatch()[0]
    world.process_part(part)
    reply = world.reply("still here?")
    world.send(reply)
    assert (world.event(stop).state, world.outbound(reply).error_code) == ("processed", "OPT_OUT")
    assert world.channel.calls == []


@pytest.mark.parametrize("by_hand", [False, True])
def test_a_failed_part_does_not_hide_what_belonged_to_nobody(
    world: World, second: World, address: int, by_hand: bool
) -> None:
    """U3, U6, C7: the first one's part has failed for good. The rest is found all the same, and the
    delivery says again that a part of it has failed (review R4)."""
    event = world.record(
        deliveries(
            delivery(world.external_id, message(world.person, "fails")),
            delivery("88888", message(world.person, "for the second")),
        ),
        address=address,
    )
    world.split()
    part = world.part(event)
    world.rows("UPDATE inbound_event_parts SET attempts = 5 WHERE id = :id", id=part.id)
    world.process_part(part.id)
    assert (world.event(event).state, world.event(event).unowned_reasons) == (
        "failed", ["unknown_account"],
    )  # fmt: skip
    if by_hand:
        world.age("inbound_events", event, received_at=30 * DAY, dispatched_at=60)
        _ask(world, address)
    else:
        world.age("inbound_events", event, dispatched_at=3601)
    # Nobody yet: it stays as it was, and a request is used once.
    world.split()
    row = world.event(event)
    assert (row.state, row.process_error, row.unowned_reasons) == (
        "failed", "error", ["unknown_account"],
    )  # fmt: skip
    looked = row.dispatched_at
    world.split()
    assert world.event(event).dispatched_at == looked

    _adopt(second, "88888")
    _ask(world, address)
    world.split()
    assert world.event(event).state == "pending"
    second.process(event)
    row = world.event(event)
    assert (_texts(second), _texts(world)) == (["for the second"], [])
    assert (row.state, row.process_error, row.unowned_reasons) == ("failed", "error", [])
    _ask(world, address)
    world.split()
    assert world.event(event).dispatched_at == row.dispatched_at


def test_one_that_could_not_be_sorted_is_tried_again_by_hand(world: World, address: int) -> None:
    """U6: a fault of ours, repaired by a later release. Every hour would be of no use."""
    late = message(world.person, "late")
    event = world.record(delivery(world.external_id, late), address=address)
    world.rows(
        "UPDATE inbound_events SET state = 'failed', process_error = 'error',"
        " dispatched_at = now() - interval '2 hours' WHERE id = :id", id=event,
    )  # fmt: skip
    world.split()
    assert world.event(event).state == "failed"
    _ask(world, address)
    world.split()
    assert world.event(event).state == "pending"
    world.process(event)
    assert (world.event(event).state, _texts(world)) == ("processed", ["late"])


@pytest.mark.parametrize("typed_by_another", [True, False])
def test_an_account_suspended_before_the_part_is_processed(
    world: World, second: World, address: int, typed_by_another: bool
) -> None:
    """C3: nothing is stored, and the part is given back. It waits for the same organisation."""
    event = world.record(delivery(world.external_id, message(world.person)), address=address)
    world.split()
    _suspend(world, world.external_id)
    if typed_by_another:
        _types(second, world.external_id)
    world.process(event)
    assert (world.part(event).state, world.event(event).state) == ("released", "pending")
    assert world.count("messages") == world.count("contacts") == 0

    world.age("inbound_events", event, dispatched_at=61)
    world.split()
    row = world.event(event)
    assert (row.state, row.unowned_reasons) == ("unroutable", ["unknown_account"])
    assert second.parts(event) == []
    _suspend(world, world.external_id, yes=False)
    _ask(world, address)
    world.split()
    world.process(event)
    assert (_texts(world), _texts(second)) == (["hello"], [])


def test_a_mistaken_confirmation_is_undone_by_hand(
    world: World, second: World, address: int
) -> None:
    """quickstart.md §8, D-PF-161: before anything was stored, the right organisation then gets what
    came meanwhile. Afterwards the step changes nothing: that is an incident of its own."""
    number = "77777"
    _adopt(second, number)  # By mistake: it is the first one's.
    mistaken = _account(second, number)
    waiting = world.record(delivery(number, message(world.person, "waits")), address=address)
    world.split()

    def undo() -> int:
        with world.migrator.begin() as conn:
            return channel_rows.undo_confirmation(conn, mistaken)

    assert undo() == 0  # Not before it is suspended, or something could be stored in between.
    _suspend(second, number)
    assert undo() == 0  # Something is on its way.
    second.process(waiting)
    assert undo() == 1
    _adopt(world, number)
    world.age("inbound_events", waiting, dispatched_at=61)
    world.split()
    world.process(waiting)
    assert (_texts(world), _texts(second)) == (["waits"], [])

    # The first one has it for ever now, and has received something.
    mistaken = _account(world, number)
    _suspend(world, number)
    assert undo() == 0
    world.rows("DELETE FROM inbound_event_parts")  # As a later clean-up does it.
    assert undo() == 0
    with (
        pytest.raises(DBAPIError, match="confirmed_account_fixed"),
        world.migrator.begin() as conn,
    ):
        conn.execute(text("DELETE FROM whatsapp_accounts WHERE id = :id"), {"id": mistaken})


def test_one_that_was_given_back_and_then_given_up(
    world: World, address: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D9, U6 (review N4): it is counted as kept, and found by hand when its owner is back."""
    event = world.record(delivery(world.external_id, message(world.person)), address=address)
    world.split()
    _suspend(world, world.external_id)
    world.process(event)
    fails: Callable[..., Any] = lambda *args: 1 / 0  # noqa: E731
    monkeypatch.setattr(dispatching, "_owned", fails)
    for _ in range(dispatching.MAX_TRIES + 1):
        world.age("inbound_events", event, dispatched_at=61)
        world.split()
    monkeypatch.undo()
    assert (world.event(event).state, world.event(event).process_error) == ("failed", "error")
    assert world.one(f"SELECT count(*) FROM inbound_events e WHERE {KEPT_FOR_NOBODY}") == 1
    _suspend(world, world.external_id, yes=False)
    _ask(world, address)
    world.split()
    world.process(event)
    assert (_texts(world), world.event(event).state) == (["hello"], "processed")


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE whatsapp_connections SET ended_at = now()",
        "UPDATE meta_app_access SET ended_at = now()",
        "UPDATE channel_accounts SET status = 'disconnected'",
    ],
)
def test_every_other_way_out_gives_the_part_back_too(world: World, change: str) -> None:
    event = world.record(delivery(world.external_id, message(world.person)))
    world.split()
    world.rows(change)
    world.process(event)
    assert (world.part(event).state, world.count("messages")) == ("released", 0)


def _while_storing(world: World, monkeypatch: pytest.MonkeyPatch, act: Callable[[], Any]) -> Thread:
    """Runs `act` in another session after the worker has asked whose the place is, and before it
    has stored the message."""
    real = processing._message
    thread = Thread(target=act)

    def slow(*args: Any) -> bool:
        thread.start()
        thread.join(0.5)
        assert thread.is_alive(), "it did not wait for the message"
        return real(*args)

    monkeypatch.setattr(processing, "_message", slow)
    return thread


def test_an_account_suspended_while_a_message_is_stored(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-PF-155: it waits for that message, and afterwards no other gets in."""
    event = world.record(delivery(world.external_id, message(world.person, "in time")))
    world.split()
    with monkeypatch.context() as patch:
        thread = _while_storing(world, patch, lambda: _suspend(world, world.external_id))
        world.process(event)
        thread.join(5)
    assert not world.one("SELECT account_in_use FROM channel_accounts")
    assert _texts(world) == ["in time"]
    after = world.record(delivery(world.external_id, message(world.person, "too late")))
    world.split()
    assert (world.event(after).state, _texts(world)) == ("unroutable", ["in time"])


def test_a_number_that_was_not_locked_receives_nothing(
    world: World, address: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review S7: its ID appears between the lock and the question, so a suspension would not wait
    for this message. It is given back, and stored at the next look."""
    event = world.record(delivery(world.external_id, message(world.person)), address=address)
    world.split()
    rename = "UPDATE channel_accounts SET external_id = :e WHERE id = :i"
    with world.migrator.begin() as conn:
        channel_rows.list_number(conn, world.tenant, _account(world, world.external_id), "55555")
    world.rows(rename, e="55555", i=world.account)
    real = processing.owner_of

    def owner(*args: Any) -> Any:
        world.rows(rename, e=world.external_id, i=world.account)
        return real(*args)

    with monkeypatch.context() as patch:
        patch.setattr(processing, "owner_of", owner)
        world.process(event)
    assert (world.count("messages"), world.part(event).state) == (0, "released")
    world.age("inbound_events", event, dispatched_at=61)
    world.split()
    world.process(event)
    assert (world.count("messages"), world.event(event).state) == (1, "processed")


def test_a_message_waits_for_an_account_that_is_being_suspended(world: World) -> None:
    """D-PF-155, the other order: the worker sees the end of it, not the state before."""
    event = world.record(delivery(world.external_id, message(world.person)))
    world.split()
    part = world.part(event).id
    worker = Thread(target=lambda: world.process_part(part))
    with world.migrator.begin() as conn:
        waba = conn.scalar(text("SELECT id FROM whatsapp_accounts"))
        channel_rows.suspend(conn, waba)
        worker.start()
        worker.join(0.5)
        assert worker.is_alive()
    worker.join(5)
    assert (world.part(event).state, world.count("messages")) == ("released", 0)


# --- The app that signed ---


def test_another_organisations_app_cannot_write_here(world: World, second: World) -> None:
    """FR-1430, F105, SC-1403: whoever owns an app signs whatever they like with it."""
    with world.migrator.begin() as conn:
        theirs = channel_rows.add_app(conn, second.tenant)
    forged = world.record(
        delivery(world.external_id, message(world.person, "forged")), meta_app=theirs
    )
    world.split()
    row = world.event(forged)
    assert (row.state, row.unowned_reasons, row.parts_expected) == (
        "unroutable", ["not_connected"], 0,
    )  # fmt: skip
    # The genuine one, with the same bytes, is not taken for a repeat of it (FR-1429).
    genuine = world.record(world.event(forged).body)
    assert genuine != forged
    world.split()
    world.process(genuine)
    assert _texts(world) == ["forged"]


def test_two_apps_deliver_the_same_message(world: World) -> None:
    """N3, EC-3: during a move both apps deliver. It is stored once."""
    with world.migrator.begin() as conn:
        own = channel_rows.add_app(conn, 1)
        waba = conn.scalar(text("SELECT id FROM whatsapp_accounts"))
        channel_rows.connect(conn, 1, waba, own, for_sending=False)
    body = delivery(world.external_id, message(world.person, "once"))
    for app in (world.meta_app, own):
        event = world.record(body, meta_app=app)
        world.split()
        world.process(event)
        assert world.event(event).state == "processed"
    assert (world.count("inbound_events"), _texts(world)) == (2, ["once"])


def test_news_without_a_number(world: World) -> None:
    """F3, C4: the account's organisation gets it. Amended by CM-M2 (2026-12-30), 023 W1: what it is
    is known now, so the delivery is completely read. What follows is in `test_processing.py`."""
    news = delivery(None, {"type": "account_update"}, business=business_of(world.external_id))
    event = world.record(deliveries(news, delivery(world.external_id, message(world.person))))
    world.split()
    world.process(event)
    row = world.event(event)
    assert (row.state, row.parse_complete, row.parts_expected) == ("processed", True, 2)
    assert [part.parse_complete for part in world.parts(event)] == [True, True]
    assert world.count("messages") == 1
