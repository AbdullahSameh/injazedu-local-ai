"""Two real sessions at once, on people and conversations (specs/020 contracts/messaging-core.md C1,
C2; D-CM-16). Each round uses a new person."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import World, add_account
from tests.support.fake_channel import deliveries, delivery, message

ROUNDS = 50


def _together(*jobs: Callable[[], object]) -> list[object]:
    start = Barrier(len(jobs))

    def run(job: Callable[[], object]) -> object:
        start.wait()
        try:
            return job()
        except DBAPIError as error:
            return error

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


@pytest.mark.parametrize("same_address", [True, False])
def test_two_first_messages_make_one_person(world: World, same_address: bool) -> None:
    for number in range(ROUNDS):
        both = {"wa_bsuid": f"SA.r{number}", "phone": f"r{number}"}
        other = both if same_address else {"phone": f"r{number}"}
        events = [
            world.record(delivery(world.external_id, message(person))) for person in (both, other)
        ]
        _together(*(lambda e=event: world.process(e) for event in events))
    assert world.one("SELECT count(*) FROM inbound_events WHERE state = 'processed'") == 2 * ROUNDS
    assert world.one("SELECT count(*) FROM inbound_events WHERE attempts > 1") == 0
    assert world.count("contacts") == world.count("channel_threads") == ROUNDS
    assert world.count("conversations") == ROUNDS
    assert world.count("messages") == 2 * ROUNDS


def test_a_message_against_resolve_ends_open(world: World) -> None:
    """Whichever is first: an unseen message stops the resolve, or it opens the conversation."""
    outcomes = set()
    for number in range(ROUNDS):
        world.person = {"wa_bsuid": f"SA.s{number}"}
        world.write("first")
        conversation = world.conversation
        seen = world.one("SELECT max(id) FROM messages")
        event = world.record(delivery(world.external_id, message(world.person, "second")))
        _, resolved = _together(
            lambda e=event: world.process(e),
            lambda c=conversation, m=seen: world.call(
                "set_conversation_status(:t, :c, 'resolved', :u, :m)", c=c, u=world.agent, m=m
            ),
        )
        outcomes.add(type(resolved).__name__)
        if isinstance(resolved, DBAPIError):
            assert "newer_message" in str(resolved)
        row = world.rows("SELECT status FROM conversations WHERE id = :c", c=conversation)[0]
        assert row.status == "open"
        assert world.count("conversations") == number + 1
    assert outcomes <= {"list", "InternalError"}


def test_two_deliveries_for_two_accounts_in_opposite_order(world: World) -> None:
    _, other = add_account(world.migrator, world.tenant)
    for number in range(ROUNDS):
        person = {"wa_bsuid": f"SA.o{number}"}
        events = [
            world.record(deliveries(*(delivery(a, message(person)) for a in order)))
            for order in ((world.external_id, other), (other, world.external_id))
        ]
        _together(*(lambda e=event: world.process(e) for event in events))
    # No try was lost to a deadlock.
    assert world.one("SELECT max(attempts) FROM inbound_event_parts") == 1
    assert world.count("messages") == 4 * ROUNDS
    assert world.count("contacts") == 2 * ROUNDS
