"""What one app may send in a day, and what its largest deliveries cost the others (CM-M2; FR-1520,
FR-1521, FR-1523, SC-1511; specs/023 contracts/receiving.md X1, X2, X5, X6). With WhatsApp's own
reader. What the public service does with an app over its limit is in `test_ingress.py`."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from typing import Any

import dramatiq
import pytest
from app.application.communication import processing, upkeep
from app.application.communication.dispatch import _waiting, next_parts
from app.application.communication.upkeep import count_apps
from app.domain.platform.tenancy import TenantId
from app.providers.channels.whatsapp_cloud.channel import WhatsAppCloud
from app.workers.tasks import channels
from dramatiq.brokers.redis import RedisBroker
from sqlalchemy import Row

from tests.communication.conftest import World, role_url
from tests.scheduling.conftest import redis_url
from tests.support import channel_rows
from tests.support.fake_channel import business_of
from tests.support.scripted_meta import example


def _count(world: World) -> dict[int, Row[Any]]:
    with world.app.connect() as conn:
        count_apps(conn)
    return {row.app_id: row for row in world.rows("SELECT * FROM meta_app_load")}


def _sent(world: World, app: int | None, count: int, *, size: int = 10, ago: str = "0") -> None:
    world.rows(
        "INSERT INTO inbound_events (provider, body_sha256, body, body_bytes, signature_ok, app_id,"
        " received_at)"
        " SELECT 'whatsapp_cloud', encode(sha256(gen_random_uuid()::text::bytea), 'hex'), '{}',"
        " :size, true, :app, now() - CAST(:ago AS interval)"
        " FROM generate_series(1, :count)",
        app=app, count=count, size=size, ago=ago,
    )  # fmt: skip


def test_the_limits() -> None:
    assert (upkeep.MOST_DELIVERIES, upkeep.MOST_BYTES) == (50_000, 1024**3)


def test_each_app_is_counted_for_a_day(world: World) -> None:
    with world.migrator.begin() as conn:
        quiet = channel_rows.add_app(conn, world.tenant)
    _sent(world, world.meta_app, 3, size=1000)
    _sent(world, world.meta_app, 2, ago="23 hours 59 minutes")
    _sent(world, world.meta_app, 5, ago="24 hours 1 minute")
    _sent(world, None, 7)
    load = _count(world)
    assert (load[world.meta_app].deliveries_24h, load[world.meta_app].bytes_24h) == (5, 3020)
    assert (load[quiet].deliveries_24h, load[quiet].bytes_24h) == (0, 0)
    assert {row.over_since for row in load.values()} == {None}
    # A delivery from before this revision has no size.
    world.rows("UPDATE inbound_events SET body_bytes = NULL")
    assert _count(world)[world.meta_app].bytes_24h == 0


@pytest.mark.parametrize(("name", "limit"), [("MOST_DELIVERIES", 4), ("MOST_BYTES", 40)])
def test_over_the_limit_and_below_it_again(
    world: World, monkeypatch: pytest.MonkeyPatch, name: str, limit: int
) -> None:
    monkeypatch.setattr(upkeep, name, limit)
    with world.migrator.begin() as conn:
        other = channel_rows.add_app(conn, world.tenant)
    _sent(world, other, 1)
    _sent(world, world.meta_app, 3)
    assert _count(world)[world.meta_app].over_since is None
    _sent(world, world.meta_app, 1)
    since = _count(world)[world.meta_app].over_since
    assert since is not None
    # The time stays, and the count is always the newest: an old one limits nobody.
    world.rows("UPDATE meta_app_load SET checked_at = checked_at - interval '1 hour'")
    load = _count(world)
    assert load[world.meta_app].over_since == since and load[other].over_since is None
    assert load[world.meta_app].checked_at > since
    world.rows("UPDATE inbound_events SET received_at = received_at - interval '1 day 1 second'")
    assert _count(world)[world.meta_app].over_since is None


def test_the_apps_of_one_organisation_count_together(
    world: World, second: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """X1: whoever adds a second app has no second limit. A platform app has its own."""
    monkeypatch.setattr(upkeep, "MOST_DELIVERIES", 4)
    with world.migrator.begin() as conn:
        first, other = (channel_rows.add_app(conn, world.tenant) for _ in range(2))
        theirs = channel_rows.add_app(conn, second.tenant)
        platform = channel_rows.add_app(conn)
    for app in (first, other, theirs, platform, world.meta_app):
        _sent(world, app, 2)
    load = _count(world)
    assert {app for app, row in load.items() if row.over_since is not None} == {first, other}
    assert load[first].deliveries_24h == 2


def test_the_apps_of_one_organisation_take_one_turn(world: World, second: World) -> None:
    """022 D1: deliveries are looked at in turns, and an organisation has one of them."""
    with world.migrator.begin() as conn:
        mine = [channel_rows.add_app(conn, world.tenant) for _ in range(3)]
        theirs = channel_rows.add_app(conn, second.tenant)
    for app in (*mine, theirs):
        _sent(world, app, 2)
    with world.app.connect() as conn:
        ids = _waiting(conn, {"whatsapp_cloud": WhatsAppCloud()})
    apps = [world.one("SELECT app_id FROM inbound_events WHERE id = :i", i=i) for i in ids]
    assert apps.index(theirs) < 2 and len(apps) == 8


@pytest.fixture
def broker(monkeypatch: pytest.MonkeyPatch) -> Iterator[RedisBroker]:
    before, own = dramatiq.get_broker(), RedisBroker(url=redis_url(), namespace="cm-m2-upkeep")
    dramatiq.set_broker(own)
    own.declare_actor(channels.channel_upkeep)
    monkeypatch.setattr(channels.channel_upkeep, "broker", own)
    monkeypatch.setattr(channels, "CHANNEL_MARK", "cm-m2-upkeep:waiting")

    def clear() -> None:
        for key in own.client.scan_iter("cm-m2-upkeep*"):
            own.client.delete(key)

    clear()
    yield own
    clear()
    own.close()
    dramatiq.set_broker(before)


def test_the_job(world: World, broker: RedisBroker, monkeypatch: pytest.MonkeyPatch) -> None:
    """One waits at a time, and the next may come once it runs."""
    for _ in range(3):
        channels.request_channel_upkeep()
    assert broker.do_qsize("default") == 1
    url = role_url("ai_app").render_as_string(hide_password=False)
    settings = channels.load_settings().model_copy(update={"database_url": url})
    monkeypatch.setattr(channels, "load_settings", lambda: settings)
    _sent(world, world.meta_app, 2)
    channels.channel_upkeep()
    assert world.one("SELECT deliveries_24h FROM meta_app_load WHERE app_id = :a",
                     a=world.meta_app) == 2  # fmt: skip
    channels.request_channel_upkeep()
    assert broker.do_qsize("default") == 2


# --- X5: the real reader and Meta's largest deliveries ---


def _delivery(world: World, texts: int, *, people: int, words: str = "hello") -> dict[str, Any]:
    """`texts` changes for this organisation's number, from so many people."""
    entries = []
    for n in range(texts):
        entry = example("messages", "text")["entry"][0]
        value = entry["changes"][0]["value"]
        entry["id"] = business_of(world.external_id)
        value["metadata"]["phone_number_id"] = world.external_id
        person = n % people
        (sender,), (message,) = value["contacts"], value["messages"]
        sender["wa_id"] = message["from"] = f"9665{person:08d}"
        sender["user_id"] = message["from_user_id"] = f"SA.{world.tenant}{person:08d}"
        message["id"] = f"wamid.{channel_rows.digits()}"
        message["text"]["body"] = words
        entries.append(entry)
    return {"object": "whatsapp_business_account", "entry": entries}


@pytest.fixture
def real(world: World, second: World) -> World:
    world.channel = second.channel = WhatsAppCloud()  # type: ignore[assignment]
    return world


THREADS = 4  # WORKER_PROCESSES * WORKER_THREADS in production.


def _work_until(world: World, done: Callable[[], bool]) -> float:
    """The worker: four threads, one queue, the dispatcher's pass, and the next part at once. How
    many seconds it took."""
    waiting: Queue[tuple[int, int] | None] = Queue()
    began = time.monotonic()

    def work() -> None:
        while (task := waiting.get()) is not None and not done():
            tenant, part = TenantId(task[0]), task[1]
            world.process_part(part, tenant=tenant)
            with world.app.connect() as conn:
                for following in next_parts(conn, tenant):
                    waiting.put((tenant, following))

    with ThreadPoolExecutor(THREADS) as pool:
        for _ in range(THREADS):
            pool.submit(work)
        while not done() and time.monotonic() - began < 60:
            for task in world.dispatch()[0]:
                waiting.put(task)
            time.sleep(0.2)
        took = time.monotonic() - began
        for _ in range(THREADS):
            waiting.put(None)
    return took


def _own_app(world: World) -> int:
    """The organisation's number moves to an app of its own."""
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, world.tenant)
        conn.exec_driver_sql(
            f"UPDATE whatsapp_connections SET ended_at = now() WHERE tenant_id = {world.tenant}"
        )
        waba = conn.exec_driver_sql(
            f"SELECT whatsapp_account_id FROM channel_accounts WHERE id = {world.account}"
        ).scalar_one()
        channel_rows.connect(conn, world.tenant, waba, app)
        return app


@pytest.mark.parametrize("people", [1, 1000])
def test_another_app_waits_for_none_of_it(real: World, second: World, people: int) -> None:
    """SC-1511, X6: one organisation sends many of the largest deliveries that Meta makes, all for
    one number, so they also wait for each other."""
    theirs = _own_app(second)
    for _ in range(12):
        second.record(_delivery(second, 1000, people=people), meta_app=theirs)
    good = [real.record(_delivery(real, 1, people=1)) for _ in range(3)]
    took = _work_until(real, lambda: all(real.event(e).state == "processed" for e in good))
    assert took < 15
    left = second.one(
        "SELECT count(*) FROM inbound_event_parts WHERE tenant_id = :t AND state = 'pending'",
        t=second.tenant,
    )
    assert left > 0  # They were still in the way when it was done.


def test_two_at_a_time_and_the_next_at_once(real: World, second: World) -> None:
    events = [real.record(_delivery(real, 1, people=1)) for _ in range(5)]
    second.record(_delivery(second, 1, people=1))
    handed_out, _ = real.dispatch()
    assert [tenant for tenant, _ in handed_out] == [real.tenant, real.tenant, second.tenant]
    assert real.dispatch()[0] == []

    def following() -> list[int]:
        with real.app.connect() as conn:
            return next_parts(conn, real.tenant)

    assert following() == []
    parts = [part for tenant, part in handed_out if tenant == real.tenant]
    for expected in (1, 1, 1, 0, 0):
        real.process_part(parts.pop(0))
        found = following()
        assert len(found) == expected
        parts += found
    assert {real.event(event).state for event in events} == {"processed"}


def test_one_that_fails_is_in_nobodys_way(real: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """It waits a minute for its next try. If it counted as running, two of them would stop their
    organisation for five."""
    for _ in range(4):
        real.record(_delivery(real, 1, people=1))
    bad = [part for _, part in real.dispatch()[0]]
    with monkeypatch.context() as broken:
        broken.setattr(processing, "_apply", lambda *_: 1 / 0)
        for part in bad:
            real.process_part(part)
    with real.app.connect() as conn:
        good = next_parts(conn, real.tenant)
    assert len(good) == 2 and not set(good) & set(bad)
    for part in good:
        real.process_part(part)
    assert real.dispatch()[0] == []
    for part in bad:
        real.age("inbound_event_parts", part, dispatched_at=61)
    assert [part for _, part in real.dispatch()[0]] == bad
    assert real.dispatch()[0] == []  # And now it counts again.


@pytest.mark.parametrize(
    "body",
    [
        [], 7, "x", {"object": "page", "entry": []}, {"entry": [None] * 1000},
        {"object": "whatsapp_business_account", "entry": [{"id": {"a": 1}, "changes": 3}]},
        {"object": "whatsapp_business_account", "entry": {"a": [[[[[]]]]]}},
    ],
)  # fmt: skip
def test_wrong_content_ends_by_itself(real: World, body: Any) -> None:
    odd = real.record(body)
    good = real.record(_delivery(real, 1, people=1))
    parts, _ = real.dispatch()
    for _, part in parts:
        real.process_part(part)
    assert real.event(good).state == "processed"
    row = real.event(odd)
    assert (row.state, row.process_error) in (
        ("failed", "bad_body"), ("unroutable", "unknown_account"),
    )  # fmt: skip


def test_deep_content(real: World) -> None:
    """As deep as the public service lets through."""
    deep: Any = "end"
    for _ in range(900):
        deep = [deep]
    body = _delivery(real, 1, people=1)
    body["entry"][0]["changes"][0]["value"]["messages"][0]["text"] = {"body": deep}
    event = real.record(body)
    for _, part in real.dispatch()[0]:
        real.process_part(part)
    assert (real.event(event).state, real.event(event).parse_complete) == ("processed", False)
