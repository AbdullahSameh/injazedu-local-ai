"""PF-M4b T1453: what is written down about each webhook address (FR-1433…FR-1435, SC-1411;
specs/022 contracts/webhook-addresses.md T2–T4, contracts/deliveries.md U1, U7). Through the login
of `ai-api`, with what the service would tell."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from app.application.communication import channel_status
from app.application.health_recorder import HealthRecorder
from app.application.probes import ingress as probe
from sqlalchemy import Row
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from tests.communication.conftest import ONE, World, role_url
from tests.support import channel_rows
from tests.support.channel_rows import TestKey
from tests.support.fake_channel import delivery, message
from tests.support.ingress import client, service

DAY = 86400


@pytest.fixture
async def engine(head: None) -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(role_url("ai_app"))
    yield engine
    await engine.dispose()


@pytest.fixture
def address(world: World) -> int:
    with world.migrator.begin() as conn:
        return channel_rows.add_address(conn, world.meta_app)[0]


def _seen(address: int, **more: Any) -> dict[str, Any]:
    quiet = {"verified_age_s": None, "signatures_refused_1h": 0, "unreadable_1h": 0}
    return {"id": address, **quiet, **more}


async def _record(engine: AsyncEngine, *addresses: dict[str, Any], secrets: Any = ()) -> None:
    async def ask() -> Any:
        return {"addresses": list(addresses), "secrets": list(secrets)}

    await channel_status.record(engine, ask)


def _row(world: World, address: int) -> Row[Any]:
    (row,) = world.rows(
        """
        SELECT *, extract(epoch FROM now() - verified_at)::integer AS verified_s,
               extract(epoch FROM now() - checked_at)::integer AS checked_s
        FROM webhook_address_status WHERE address_id = :a
        """,
        a=address,
    )
    return row


async def test_the_numbers_are_written(engine: AsyncEngine, world: World, address: int) -> None:
    await _record(
        engine, _seen(address, verified_age_s=40, signatures_refused_1h=6, unreadable_1h=7)
    )
    row = _row(world, address)
    assert (row.signatures_refused_1h, row.unreadable_1h) == (6, 7)
    assert 40 <= row.verified_s <= 42 and row.checked_s <= 1
    assert row.last_delivery_at is None
    world.age("inbound_events", (event := world.record("{}", address=address)), received_at=90)
    await _record(engine, _seen(address))
    row = _row(world, address)
    assert (row.signatures_refused_1h, row.unreadable_1h) == (0, 0)
    assert row.last_delivery_at == world.event(event).received_at


async def test_a_confirmed_address_stays_confirmed(
    engine: AsyncEngine, world: World, address: int
) -> None:
    """T2: the service starts again and has seen no handshake, or tells of an older one."""
    await _record(engine, _seen(address, verified_age_s=40))
    first = _row(world, address).verified_at
    for told in (None, 4000):
        await _record(engine, _seen(address, verified_age_s=told))
        assert _row(world, address).verified_at == first
    await _record(engine, _seen(address, verified_age_s=1))
    assert _row(world, address).verified_at > first


async def test_what_belongs_to_nobody_is_counted(
    engine: AsyncEngine, world: World, address: int
) -> None:
    """U1, U7: three numbers of the last 7 days, and all that are kept. Of this address only."""
    with world.migrator.begin() as conn:
        other = channel_rows.add_address(conn, channel_rows.add_app(conn))[0]
    plan = [
        ("unknown_account", 1), ("unknown_account", 6), ("unknown_number", 1),
        ("not_connected", 6), ("unknown_account", 8), ("not_connected", 400),
    ]  # fmt: skip
    for number, (reason, days) in enumerate(plan):
        event = world.record(delivery(f"{number}"), address=address)
        world.rows(
            "UPDATE inbound_events SET state = 'unroutable', process_error = :r,"
            " unowned_reasons = ARRAY[:r], received_at = now() - make_interval(days => :d)"
            " WHERE id = :id",
            r=reason, d=days, id=event,
        )  # fmt: skip
    # Two places of one delivery, for two reasons: it counts for each, and is kept once.
    event = world.record(delivery("both"), address=address)
    world.rows(
        "UPDATE inbound_events SET state = 'unroutable', process_error = 'unknown_account',"
        " unowned_reasons = ARRAY['unknown_account', 'unknown_number'] WHERE id = :id",
        id=event,
    )
    # A failed one is kept as well if a place of it has no owner, or if it could not be sorted (U7).
    for number, (error, reasons, parts, days) in enumerate([
        ("error", ["unknown_number"], 1, 30), ("error", [], None, 30), ("error", [], 1, 1),
        ("bad_body", [], None, 1),
    ]):  # fmt: skip
        event = world.record(delivery(f"failed {number}"), address=address)
        world.rows(
            "UPDATE inbound_events SET state = 'failed', process_error = :e, unowned_reasons = :r,"
            " parts_expected = :p, received_at = now() - make_interval(days => :d) WHERE id = :id",
            e=error, r=reasons, p=parts, d=days, id=event,
        )  # fmt: skip
    world.record(delivery(world.external_id, message(world.person)), address=other)
    await _record(engine, _seen(address), _seen(other))
    row = _row(world, address)
    assert (row.unknown_account_7d, row.unknown_number_7d, row.not_connected_7d) == (3, 2, 1)
    assert row.unowned_kept == 9
    row = _row(world, other)
    assert (row.unknown_account_7d, row.unowned_kept) == (0, 0)
    assert row.last_delivery_at is not None


async def test_the_answers_about_secrets(engine: AsyncEngine, world: World, address: int) -> None:
    """C1, C2: as `ingress`. A secret that is over keeps its last answer, and an unknown one is
    left out."""
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, ONE)
        good = channel_rows.add_secret(conn, "app_secret", "one", app=app, tenant=ONE)
        token = channel_rows.add_secret(conn, "verify_token", "two", address=address)
    told = [{"id": good, "opens": True}, {"id": token, "opens": False}, {"id": 10**9, "opens": 1}]

    def checks() -> dict[int, bool]:
        rows = world.rows("SELECT * FROM vault_checks WHERE reader = 'ingress'")
        return {row.secret_id: row.opens for row in rows}

    await _record(engine, secrets=told)
    assert checks() == {good: True, token: False}
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, token)
    await _record(engine, secrets=[{"id": good, "opens": False}, {"id": token, "opens": True}])
    assert checks() == {good: False, token: False}


@pytest.mark.parametrize(
    "told",
    [
        {}, [], None, {"addresses": [{}], "secrets": []},
        {"addresses": [], "secrets": [{"id": "x", "opens": True}]},
    ],
)  # fmt: skip
async def test_another_answer_writes_nothing(engine: AsyncEngine, world: World, told: Any) -> None:
    async def ask() -> Any:
        return told

    with pytest.raises((KeyError, TypeError, ValueError)):
        await channel_status.record(engine, ask)
    assert world.count("webhook_address_status") == 0


async def test_the_real_service_and_the_real_question(
    engine: AsyncEngine, world: World, tmp_path: Path
) -> None:
    """The report as the service gives it, through the probe's own request."""
    TestKey("ingress").write(tmp_path)
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, ONE)
        address, key = channel_rows.add_address(conn, app)
        channel_rows.add_secret(conn, "app_secret", "the-secret", app=app, tenant=ONE)
        channel_rows.add_secret(conn, "verify_token", "the-token", address=address, tenant=ONE)
    ingress = service(role_url("ai_ingress"), tmp_path)
    try:
        async with client(ingress) as http:
            params = {
                "hub.mode": "subscribe",
                "hub.verify_token": "the-token",
                "hub.challenge": "1158201444",
            }
            answer = await http.get(f"/webhooks/whatsapp_cloud/{key}", params=params)
            assert answer.status_code == 200

            async def ask() -> Any:
                return (await http.get("/status")).json()

            await channel_status.record(engine, ask)
    finally:
        await ingress.close()
    assert _row(world, address).verified_s <= 2
    assert [r.opens for r in world.rows("SELECT opens FROM vault_checks")] == [True, True]


async def test_nobody_answers(world: World) -> None:
    """T4, and an answer that is no report."""
    with pytest.raises(httpx.TransportError):
        await probe.status(url="http://127.0.0.1:1/status")


# --- Beside System health (T3) ---


def _recorder(also: Any, monkeypatch: pytest.MonkeyPatch, health: Exception | None = None) -> Any:
    recorder = HealthRecorder(SimpleNamespace(), 30, also)
    rounds: list[str] = []

    async def record_once() -> None:
        rounds.append("health")
        if health:
            raise health

    monkeypatch.setattr(recorder, "record_once", record_once)
    return recorder, rounds


async def test_its_failure_leaves_system_health_alone(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def fails() -> None:
        raise httpx.ConnectError("planted-text http://ai-ingress:8080/status")

    recorder, rounds = _recorder(fails, monkeypatch)
    with caplog.at_level(logging.DEBUG, "app"):
        await recorder.round()
    assert rounds == ["health"]
    assert [r.getMessage() for r in caplog.records] == ["channel status failed: ConnectError"]


async def test_a_failed_health_round_does_not_stop_it(monkeypatch: pytest.MonkeyPatch) -> None:
    done: list[str] = []

    async def works() -> None:
        done.append("status")

    recorder, rounds = _recorder(works, monkeypatch, health=RuntimeError("planted-text"))
    await recorder.round()
    assert (rounds, done) == (["health"], ["status"])
