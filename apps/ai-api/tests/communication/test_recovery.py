"""Nothing is lost when a part fails (CM-M1-A7; SC-1207, SC-1210; specs/020 D-CM-01, D-CM-05).

A real broker and a real worker, in a namespace of their own on the test's Redis, so development's
worker never sees these tasks and only these keys are emptied.

Amended by PF-M4b (2026-12-28): a delivery is processed in parts, and each part counts its own tries
(022 contracts/deliveries.md C2, D8).

Amended by CM-M3 (2027-01-01): the test with 300 rows brings Postgres's statistics up to date first
(024 research.md F190).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import dramatiq
import pytest
from app.application.communication import dispatch as dispatch_module
from app.application.communication import processing, sending
from app.infrastructure.config import Settings
from app.workers.tasks import channels
from dramatiq.brokers.redis import RedisBroker

from tests.communication.conftest import CREDENTIALS, World, role_url
from tests.scheduling.conftest import redis_url
from tests.support.fake_channel import delivery, message, status

NAMESPACE = "cm-m1-recovery"
# Amended by CM-M2 (2026-12-30): every task of the module, so that none reaches development's Redis.
ACTORS = tuple(task for task in vars(channels).values() if isinstance(task, dramatiq.Actor))


@dataclass
class Running:
    broker: RedisBroker
    worker: dramatiq.Worker | None = None

    def start(self) -> None:
        self.worker = dramatiq.Worker(self.broker, worker_threads=8, worker_timeout=50)
        self.worker.start()

    def stop(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.worker = None

    def empty(self) -> int:
        """What a lost Redis leaves: nothing of this namespace."""
        keys = list(self.broker.client.scan_iter(f"{NAMESPACE}*"))
        return int(self.broker.client.delete(*keys)) if keys else 0


@pytest.fixture
def running(world: World, monkeypatch: pytest.MonkeyPatch) -> Iterator[Running]:
    before = dramatiq.get_broker()
    broker = RedisBroker(url=redis_url(), namespace=NAMESPACE)
    dramatiq.set_broker(broker)
    for actor in ACTORS:
        monkeypatch.setattr(actor, "broker", broker)
        broker.declare_actor(actor)
    settings = Settings(
        DATABASE_URL=role_url("ai_app").render_as_string(hide_password=False),
        REDIS_URL=redis_url(),
    )
    monkeypatch.setattr(channels, "load_settings", lambda: settings)
    monkeypatch.setattr(channels, "CHANNELS", world.channels)
    monkeypatch.setattr(channels, "WAITING_MARK", f"{NAMESPACE}:waiting")
    monkeypatch.setattr(channels, "_credentials_for", lambda *_: CREDENTIALS)
    system = Running(broker)
    system.empty()
    yield system
    system.stop()
    system.empty()
    broker.close()
    dramatiq.set_broker(before)


def _until(done: Callable[[], bool], limit_s: float, every: Callable[[], Any]) -> float:
    start = time.monotonic()
    while not done():
        assert time.monotonic() - start < limit_s, "it did not finish in time"
        every()
        time.sleep(0.2)
    return time.monotonic() - start


def _finished(world: World, deliveries: int, replies: int) -> Callable[[], bool]:
    def done() -> bool:
        return (
            world.one("SELECT count(*) FROM inbound_events WHERE state = 'processed'") == deliveries
            and world.one("SELECT count(*) FROM outbound_messages WHERE send_state = 'accepted'")
            == replies
        )

    return done


def test_an_emptied_redis_loses_nothing_and_doubles_nothing(
    world: World, running: Running, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A7, SC-1207. The minute between two hand-outs is shortened to two seconds here, and the
    scheduler's five seconds to a fifth of one."""
    monkeypatch.setattr(dispatch_module, "HAND_OUT_AGAIN_S", 2)
    for number in range(100):
        world.person = {"wa_bsuid": f"SA.old{number}"}
        world.write()
        world.reply(str(number))
    for number in range(100):
        body = delivery(world.external_id, message({"wa_bsuid": f"SA.new{number}"}, str(number)))
        world.record(body)
    # F190: a table that was analysed while an earlier test had just emptied it counts as empty for
    # up to a minute, and the query for the facts of a reply then takes minutes instead of 20 ms.
    world.rows(
        "ANALYZE outbound_messages, conversations, channel_threads, contact_identities, messages"
    )

    lost = 0
    running.start()
    channels.request_dispatch()
    for _ in range(3):  # In the middle of it, three times.
        time.sleep(0.3)
        lost += running.empty()
        channels.request_dispatch()
    assert lost > 0
    assert not _finished(world, 200, 100)()
    _until(_finished(world, 200, 100), 60, channels.request_dispatch)

    assert world.one("SELECT count(*) FROM messages WHERE direction = 'in'") == 200
    assert world.one("SELECT count(*) FROM messages WHERE direction = 'out'") == 100
    assert sorted(int(call.text or "") for call in world.channel.calls) == list(range(100))
    assert world.count("contacts") == 200


def test_a_message_and_its_answer_are_fast(world: World, running: Running) -> None:
    """SC-1210. The scheduler's round adds at most five seconds to each."""
    running.start()
    world.record(delivery(world.external_id, message(world.person)))
    channels.request_dispatch()
    assert _until(_finished(world, 1, 0), 10, lambda: None) < 5
    for number in range(3):
        world.reply(str(number))
    channels.request_dispatch()
    assert _until(_finished(world, 1, 3), 10, lambda: None) < 5
    assert [call.text for call in world.channel.calls] == ["0", "1", "2"]


def test_an_hour_without_a_worker(world: World, running: Running) -> None:
    """US5, scenario 3: nothing failed for waiting."""
    event = world.record(delivery(world.external_id, message(world.person)))
    for _ in range(60):
        channels.request_dispatch()
        running.broker.client.delete(channels.WAITING_MARK)
    world.age("inbound_events", event, received_at=3600)
    running.start()
    _until(_finished(world, 1, 0), 20, lambda: None)
    assert world.part(event).attempts == 1
    assert running.broker.client.zcard(f"{NAMESPACE}:channel_inbound.XQ") == 0


# --- A worker that dies at each step ---


class Killed(BaseException):
    """What a stopped process looks like to the code: no handler of `Exception` sees it."""


def _die(*args: Any, **kwargs: Any) -> None:
    raise Killed


@pytest.mark.parametrize("step", ["_apply", "_lock", "_message", "stop_or_start"])
def test_a_death_while_processing(world: World, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    event = world.record(delivery(world.external_id, message(world.person, "stop all")))
    with monkeypatch.context() as patch:
        patch.setattr(processing, step, _die)
        with pytest.raises(Killed):
            world.process(event)
    assert (world.event(event).state, world.part(event).attempts) == ("pending", 1)
    assert world.count("messages") == world.count("contacts") == 0
    part = world.part(event).id
    world.age("inbound_event_parts", part, dispatched_at=61)
    assert world.dispatch()[0] == [(1, part)]
    world.process(event)
    assert (world.event(event).state, world.count("messages")) == ("processed", 1)
    assert world.count("contact_consents") == 3


@pytest.mark.parametrize(
    ("step", "state", "calls"),
    [("_request", "queued", 0), ("_call", "sending", 0), ("_settle", "sending", 1)],
)
def test_a_death_while_sending(
    world: World, monkeypatch: pytest.MonkeyPatch, step: str, state: str, calls: int
) -> None:
    world.write()
    reply = world.reply()
    with monkeypatch.context() as patch:
        patch.setattr(sending, step, _die)
        with pytest.raises(Killed):
            world.send(reply)
    assert world.outbound(reply).send_state == state
    assert len(world.channel.calls) == calls
    if state == "queued":
        assert world.count("policy_decisions") == 0  # Undone with the step that took the reply.
        world.send(reply)
        assert world.outbound(reply).send_state == "accepted"
        return
    world.age("outbound_messages", reply, claimed_at=121)
    assert world.dispatch()[1] == []
    assert world.outbound(reply).send_state == "unknown"
    # It did arrive, and the provider says so.
    world.receive(status("wamid.after", "delivered", reference=reply))
    assert world.outbound(reply).send_state == "accepted"
    assert len(world.channel.calls) == calls
