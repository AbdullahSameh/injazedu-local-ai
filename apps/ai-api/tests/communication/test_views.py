"""The three views of `0019` (FR-1212, FR-1224, FR-1228; specs/020 data-model.md §5)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from tests.communication.conftest import World, add_account
from tests.support.fake_channel import FakeChannel


def _window(world: World) -> Any:
    return world.rows("SELECT * FROM channel_thread_window")[0]


@pytest.mark.parametrize(
    ("ago", "is_open"),
    [
        (timedelta(0), True),
        (timedelta(hours=23, minutes=59), True),
        (timedelta(hours=24, seconds=1), False),
        (timedelta(days=30), False),
    ],
)
def test_the_24_hours_count_from_the_customers_own_time(
    world: World, ago: timedelta, is_open: bool
) -> None:
    world.write(ago=ago)
    window = _window(world)
    assert window.is_open is is_open
    last = world.one("SELECT last_inbound_at FROM channel_threads")
    assert window.closes_at - last == timedelta(hours=24)


def test_a_new_message_starts_them_again(world: World) -> None:
    world.write(ago=timedelta(hours=30))
    assert not _window(world).is_open
    world.write()
    assert _window(world).is_open


def test_a_thread_without_a_message_is_closed(world: World) -> None:
    world.write()
    world.rows("UPDATE channel_threads SET last_inbound_at = NULL")
    assert (_window(world).is_open, _window(world).closes_at) == (False, None)


def test_a_telegram_bot_has_no_end(world: World) -> None:
    world.channel = FakeChannel("telegram_bot")
    world.account, world.external_id = add_account(
        world.migrator, world.tenant, provider="telegram_bot"
    )
    world.write(ago=timedelta(days=300))
    assert (_window(world).is_open, _window(world).closes_at) == (True, None)


def test_the_latest_consent_by_the_customers_time_holds(world: World) -> None:
    world.write()
    contact = world.one("SELECT id FROM contacts")

    def say(action: str, minutes_ago: int, purpose: str = "service") -> None:
        world.call(
            "record_consent(:t, :k, :a, :p, :action, 'form', 'form:1',"
            " now() - make_interval(mins => :m))",
            k=contact, a=world.account, p=purpose, action=action, m=minutes_ago,
        )  # fmt: skip

    def current() -> dict[str, str]:
        return {
            row.purpose: row.action for row in world.rows("SELECT * FROM contact_consent_current")
        }

    say("opt_out", 10)
    say("opt_in", 20)  # Older, and stored later.
    assert current() == {"service": "opt_out"}
    say("opt_in", 5)
    say("opt_out", 1, "marketing")
    assert current() == {"service": "opt_in", "marketing": "opt_out"}


def test_of_two_consents_at_one_moment_the_later_row_holds(world: World) -> None:
    world.write()
    contact = world.one("SELECT id FROM contacts")
    for action in ("opt_in", "opt_out"):
        world.call(
            "record_consent(:t, :k, :a, 'service', :action, 'form', 'form:1', '2026-12-26')",
            k=contact, a=world.account, action=action,
        )  # fmt: skip
    assert world.one("SELECT action FROM contact_consent_current") == "opt_out"


def test_a_first_response_is_a_persons(world: World) -> None:
    world.write(ago=timedelta(minutes=10))
    timing = "SELECT * FROM conversation_timing"
    before = world.rows(timing)[0]
    assert before.first_inbound_at is not None
    assert before.first_response_at is None

    automatic = world.reply(origin="system")
    world.send(automatic)
    assert world.outbound(automatic).send_state == "accepted"
    assert world.rows(timing)[0].first_response_at is None

    world.send(world.reply())
    first = world.rows(timing)[0].first_response_at
    assert first is not None
    world.send(world.reply("and another"))
    assert world.rows(timing)[0].first_response_at == first
