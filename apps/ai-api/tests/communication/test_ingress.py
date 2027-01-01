"""PF-M4a: what the public address answers, and what it stores (FR-1301…FR-1307, SC-1303, A2;
specs/021 contracts/ingress.md W1–W6). Through the service's own login.

Amended by PF-M4b (2026-12-28): the address has a key and its secrets are in the database (FR-1417,
FR-1423…FR-1426, SC-1406; specs/022 contracts/webhook-addresses.md W, V1, V6, T1).

Amended by CM-M2 (2026-12-30): one app holds two of the four places for large deliveries, and an app
over its limit gets 503 (FR-1521, FR-1522, SC-1511; specs/023 contracts/receiving.md X1–X3).
"""

from __future__ import annotations

import asyncio
import gc
import json
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from app import ingress_main
from app.application.communication.addresses import AddressList
from app.domain.communication.events import UnreadableBody
from app.ingress_main import MAX_BODY_BYTES, Ingress
from sqlalchemy import Connection, text
from sqlalchemy import event as events
from starlette.requests import ClientDisconnect

from tests.communication.conftest import ONE, World, role_url
from tests.support import channel_rows
from tests.support.channel_rows import TestKey
from tests.support.ingress import (
    APP_SECRET,
    CHANNEL_PATH,
    VERIFY_TOKEN,
    OpenedAddress,
    client,
    new_address,
    open_address,
    pieces,
    service,
    signed,
)

BODY = b'{"entry":[{"id":"1"}]}'
HANDSHAKE = {
    "hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "1158201444",
}  # fmt: skip


@pytest.fixture
def address(world: World) -> OpenedAddress:
    """The main address of the app that the test's organisations share."""
    return new_address(world.migrator, world.meta_app)


@pytest.fixture
async def ingress(address: OpenedAddress, tmp_path: Path) -> AsyncIterator[Ingress]:
    made = service(role_url("ai_ingress"), tmp_path)
    yield made
    await made.close()


def _forget(ingress: Ingress) -> None:
    """The list is read again at the next call. That it may be 10 seconds old is tested in
    `test_ingress_failure.py`."""
    ingress._addresses = AddressList(ingress._read_addresses)


async def _post(
    service: Ingress, address: OpenedAddress | str, body: bytes = BODY, **kwargs: Any
) -> int:
    kwargs.setdefault("headers", signed(body))
    path = address if isinstance(address, str) else address.path
    async with client(service) as http:
        answer = await http.post(path, content=body, **kwargs)
    assert answer.content == b""  # W4
    return answer.status_code


async def _get(service: Ingress, address: OpenedAddress, **wrong: str) -> int:
    params = {**HANDSHAKE, **{f"hub.{name}": value for name, value in wrong.items()}}
    async with client(service) as http:
        return (await http.get(address.path, params=params)).status_code


async def test_a_signed_delivery_is_stored_once(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    assert [await _post(ingress, address) for _ in range(3)] == [200, 200, 200]
    (row,) = world.rows("SELECT * FROM inbound_events")
    assert (row.provider, row.body, row.state) == ("whatsapp_cloud", json.loads(BODY), "pending")
    assert (row.app_id, row.address_id) == (world.meta_app, address.id)
    assert row.body_bytes == len(BODY)  # 023 X1.


@pytest.mark.parametrize(
    "headers",
    [
        {}, signed(BODY, "another secret"), signed(BODY + b" "),
        {"X-Hub-Signature": signed(BODY)["X-Hub-Signature-256"]},
        {"X-Hub-Signature-256": "sha256=0"},
    ],
    ids=["missing", "another secret", "another body", "the old header", "malformed"],
)  # fmt: skip
async def test_without_a_right_signature_nothing_is_stored(
    world: World, ingress: Ingress, address: OpenedAddress, headers: dict[str, str]
) -> None:
    assert await _post(ingress, address, headers=headers) == 401
    assert world.count("inbound_events") == 0


async def test_the_size_limit(world: World, ingress: Ingress, address: OpenedAddress) -> None:
    fits = b'"' + b"x" * (MAX_BODY_BYTES - 2) + b'"'
    assert (len(fits), MAX_BODY_BYTES) == (4_194_304, 4 * 1024 * 1024)
    assert await _post(ingress, address, fits) == 200
    too_long = b'"' + b"x" * (MAX_BODY_BYTES - 1) + b'"'
    async with client(ingress) as http:
        for content in (too_long, pieces(too_long)):  # With a declared length, and without one.
            answer = await http.post(address.path, content=content, headers=signed(too_long))
            assert answer.status_code == 413
    assert world.count("inbound_events") == 1


def _large(n: int = 0) -> bytes:
    return b'"%d' % n + b"x" * ingress_main.LARGE_BYTES + b'"'


def _other_apps(count: int, *owners: World) -> list[OpenedAddress]:
    """The addresses of apps of their own, so many for each organisation."""
    with owners[0].migrator.begin() as conn:
        return [
            open_address(conn, channel_rows.add_app(conn, owner.tenant))
            for owner in owners for _ in range(count)
        ]  # fmt: skip


async def test_only_a_few_large_deliveries_are_inside_at_once(
    world: World, second: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """022 D5: twenty of 4 MB would not fit into 192 MB. The next one is not read, and gets 503, so
    Meta sends it again. A small one waits for none of them."""
    most, for_one = ingress_main.LARGE_AT_ONCE, ingress_main.LARGE_FOR_ONE
    assert (most, for_one) == (4, 2)
    others = _other_apps(2, world, second)
    async with ingress._one_large:  # As if one were being stored.
        inside = [asyncio.create_task(_post(ingress, address, _large(n))) for n in range(for_one)]
        while ingress._large_ones.total() < for_one:
            await asyncio.sleep(0.01)
        body = _large(most)
        # 023 X3: two of this app, so its third is refused, and another app still has its places.
        assert await _post(ingress, address, body) == 503
        # The own apps of one organisation share theirs.
        inside += [asyncio.create_task(_post(ingress, others[n], _large(n))) for n in range(2)]
        while ingress._large_ones.total() < most:
            await asyncio.sleep(0.01)
        assert await _post(ingress, others[2], body) == 503
        assert await _post(ingress, address, headers=signed(b"")) == 401
        assert await _post(ingress, address) == 200
        # Without a declared length it is noticed on the way.
        async with client(ingress) as http:
            answer = await http.post(address.path, content=pieces(body), headers=signed(body))
        assert answer.status_code == 503
        assert world.count("inbound_events") == 1
    assert await asyncio.gather(*inside) == [200] * most
    assert (ingress._large_ones.total(), world.count("inbound_events")) == (0, 1 + most)
    assert await _post(ingress, address, body) == 200


async def test_a_connection_is_closed_after_a_large_delivery(
    ingress: Ingress, address: OpenedAddress
) -> None:
    """022 D5: it keeps a buffer as large as the largest body it sent, and there are five."""
    closed: list[Any] = []
    events.listen(ingress._engine.sync_engine, "invalidate", lambda *args: closed.append(args))
    assert await _post(ingress, address) == 200
    assert closed == []
    assert await _post(ingress, address, _large()) == 200
    assert len(closed) == 1
    assert await _post(ingress, address, _large(1)) == await _post(ingress, address) == 200


async def test_nothing_is_left_of_a_refused_delivery(
    ingress: Ingress, address: OpenedAddress
) -> None:
    """022 D5: an error that held itself would keep the body until Python looks for such circles,
    and its place for a large one would be free long before."""
    assert await _post(ingress, address, b"[") == 400
    gc.collect()
    gc.disable()
    try:
        for n in range(3):
            assert await _post(ingress, address, b"[%d" % n) == 400
        assert [o for o in gc.get_objects() if isinstance(o, UnreadableBody)] == []
    finally:
        gc.enable()


async def test_a_large_delivery_gives_its_place_back(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """Whatever becomes of it: refused, unreadable, too long, or hung up in the middle."""
    good, unreadable = _large(), b"[" + _large()
    too_long = pieces(b"x" * (MAX_BODY_BYTES + 1))

    async def hangs_up() -> AsyncIterator[bytes]:
        yield good
        raise ClientDisconnect

    async with client(ingress) as http:
        for content, right, status in (
            (good, signed(b"other"), 401), (unreadable, signed(unreadable), 400),
            (too_long, signed(b""), 413), (good, signed(good), 200),
        ):  # fmt: skip
            answer = await http.post(address.path, content=content, headers=right)
            assert (answer.status_code, ingress._large_ones.total()) == (status, 0)
        with pytest.raises(AssertionError):  # The test client's: there was no answer.
            await http.post(address.path, content=hangs_up(), headers=signed(good))
    assert ingress._large_ones.total() == 0


async def test_many_values_are_not_readable(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """022 D4. It counts as unreadable, and the page of the address says so."""
    assert await _post(ingress, address, b"[" + b"[]," * 100_000 + b"[]]") == 400
    assert (await _health(ingress))[1]["unreadable_1h"] == 1
    assert world.count("inbound_events") == 0


async def test_a_body_is_not_read_without_need(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    async def never() -> AsyncIterator[bytes]:
        raise AssertionError("the body was read")
        yield b""

    async with client(ingress) as http:
        for path, headers, status in (
            (address.path, {}, 401),
            (f"/webhooks/telegram_bot/{'a' * 32}", signed(BODY), 404),
            (f"{CHANNEL_PATH}/{'a' * 32}", signed(BODY), 404),
            (address.path, {**signed(BODY), "Content-Length": str(MAX_BODY_BYTES + 1)}, 413),
        ):
            answer = await http.post(path, content=never(), headers=headers)
            assert answer.status_code == status


def _load(world: World, app: int, over: str | None, checked: str = "0 seconds") -> None:
    world.rows(
        "INSERT INTO meta_app_load (app_id, over_since, checked_at)"
        " VALUES (:a, now() - CAST(:o AS interval), now() - CAST(:c AS interval))"
        " ON CONFLICT (app_id) DO UPDATE"
        " SET over_since = excluded.over_since, checked_at = excluded.checked_at",
        a=app, o=over, c=checked,
    )  # fmt: skip


async def test_an_app_over_its_limit(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """023 X1, X2: nothing of it is read, the other apps go on, and an old count limits nobody."""
    (other,) = _other_apps(1, world)

    async def never() -> AsyncIterator[bytes]:
        raise AssertionError("the body was read")
        yield b""

    _load(world, address.app, "1 hour")
    async with client(ingress) as http:
        answer = await http.post(address.path, content=never(), headers=signed(BODY))
    assert answer.status_code == 503
    assert await _post(ingress, address, headers={}) == 401
    assert await _get(ingress, address) == 200  # Meta may still check the address.
    assert await _post(ingress, other) == 200
    for over, checked, status in (
        ("1 hour", "5 minutes 1 second", 200), ("1 hour", "4 minutes", 503),
        (None, "0 seconds", 200),
    ):  # fmt: skip
        _load(world, address.app, over, checked)
        _forget(ingress)
        assert await _post(ingress, address) == status


@pytest.mark.parametrize(
    "raw", [b"", b"not json", b'{"a": NaN}', b"\xff"], ids=["empty", "text", "nan", "bytes"]
)
async def test_signed_and_not_readable(
    world: World, ingress: Ingress, address: OpenedAddress, raw: bytes
) -> None:
    """EC-9: refused, so that the provider sends it again, and not stored."""
    assert await _post(ingress, address, raw) == 400
    assert world.count("inbound_events") == 0


async def test_the_handshake(ingress: Ingress, address: OpenedAddress) -> None:
    async with client(ingress) as http:
        answer = await http.get(address.path, params=HANDSHAKE)
        assert (answer.status_code, answer.text) == (200, "1158201444")
        assert answer.headers["content-type"].startswith("text/plain")
        for wrong in ({"hub.verify_token": "x"}, {"hub.mode": "x"}, {"hub.verify_token": ""}):
            answer = await http.get(address.path, params={**HANDSHAKE, **wrong})
            assert (answer.status_code, answer.content) == (403, b"")


@pytest.mark.parametrize(
    "path",
    [
        "/", "/webhooks", "/webhooks/", CHANNEL_PATH, f"{CHANNEL_PATH}/", "<path>/", "<path>/x",
        "<path>x", "<path>%0a", f"{CHANNEL_PATH}/{'a' * 31}", f"{CHANNEL_PATH}/{'a' * 31}%d9%a1",
        "/webhooks/messenger/<key>", "/webhooks/telegram_bot/<key>", "/webhooks/<key>",
        "/webhooks/WHATSAPP_CLOUD/<key>", f"{CHANNEL_PATH}/{'a' * 32}", "/docs", "//",
        "/webhooks/..",
    ],
)  # fmt: skip
async def test_every_other_path_is_not_found(
    ingress: Ingress, address: OpenedAddress, path: str
) -> None:
    async with client(ingress) as http:
        for method in ("GET", "POST", "PUT"):
            real = path.replace("<path>", address.path).replace("<key>", address.path[-32:])
            url = httpx.URL("http://ingress", raw_path=real.encode())
            answer = await http.request(method, url, headers=signed(b""))
            assert (answer.status_code, answer.content) == (404, b"")
            assert "location" not in answer.headers


async def test_other_methods(ingress: Ingress, address: OpenedAddress) -> None:
    async with client(ingress) as http:
        for method in ("PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
            assert (await http.request(method, address.path)).status_code == 405


def _dedicated(conn: Connection, world: World) -> OpenedAddress:
    return open_address(conn, channel_rows.add_app(conn, world.tenant), tenant=world.tenant)


Change = Callable[[Connection, OpenedAddress], None]


def _run(sql: str) -> Change:
    return lambda conn, a: conn.execute(text(sql), {"app": a.app, "id": a.id}) and None


@pytest.mark.parametrize(
    "change",
    [
        _run("UPDATE webhook_addresses SET enabled = false WHERE id = :id AND app_id = :app"),
        _run("UPDATE meta_apps SET enabled = false WHERE id = :app AND :id > 0"),
        _run("UPDATE meta_app_access SET ended_at = now() WHERE app_id = :app AND :id > 0"),
        lambda conn, a: channel_rows.end_secret(conn, a.app_secret),
        lambda conn, a: channel_rows.end_secret(conn, a.verify_token),
    ],
    ids=["address off", "app off", "access ended", "no app secret", "no verify token"],
)
async def test_an_address_that_is_not_open(
    world: World, ingress: Ingress, address: OpenedAddress, change: Change
) -> None:
    """V1. A dedicated address, because only that one depends on the organisation's access."""
    with world.migrator.begin() as conn:
        closed = _dedicated(conn, world)
    assert (await _post(ingress, closed), await _get(ingress, closed)) == (200, 200)
    with world.migrator.begin() as conn:
        change(conn, closed)
    _forget(ingress)
    assert (await _post(ingress, closed), await _get(ingress, closed)) == (404, 404)
    assert await _post(ingress, address) == 200  # The other one is not affected.
    assert world.count("inbound_events") == 2


async def test_an_address_that_does_not_receive(world: World, tmp_path: Path) -> None:
    """EC-11, N6: it is confirmed by Meta and takes no delivery."""
    waits = new_address(world.migrator, world.meta_app, receiving=False)
    ingress = service(role_url("ai_ingress"), tmp_path)
    assert (await _get(ingress, waits), await _post(ingress, waits)) == (200, 404)
    assert await _post(ingress, waits, headers={}) == 404
    assert (await _health(ingress))[1]["channels_open"] == 0
    await ingress.close()
    assert world.count("inbound_events") == 0


async def test_the_former_app_secret_counts_until_it_ends(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """FR-1417, W5."""
    with world.migrator.begin() as conn:
        conn.execute(
            text("UPDATE vault_secrets SET valid_until = now() + interval '7 days' WHERE id = :s"),
            {"s": address.app_secret},
        )
        new = channel_rows.add_secret(conn, "app_secret", "a new one", app=address.app)
    bodies = iter(b'{"n": %d}' % n for n in range(99))

    async def both() -> tuple[int, int]:
        _forget(ingress)
        old, now = next(bodies), next(bodies)
        return (
            await _post(ingress, address, old),
            await _post(ingress, address, now, headers=signed(now, "a new one")),
        )

    assert await both() == (200, 200)
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, address.app_secret, "leaked")
    assert await both() == (401, 200)
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, new)
    assert await both() == (404, 404)
    assert APP_SECRET != "a new one"


async def test_a_former_secret_ends_by_the_databases_clock(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    with world.migrator.begin() as conn:
        conn.execute(
            text("""
            UPDATE vault_secrets SET valid_until = now() - interval '1 second' WHERE id = :s
            """),
            {"s": address.app_secret},
        )
        channel_rows.add_secret(conn, "app_secret", "a new one", app=address.app)
    assert await _post(ingress, address) == 401


async def test_a_secret_of_one_app_opens_no_other_address(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """FR-1430: the address says which app's secret counts, and the delivery is stored under it."""
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, world.tenant)
        other = open_address(conn, app, app_secret="of another app", token="another token")
    theirs = signed(BODY, "of another app")
    assert await _post(ingress, address, headers=theirs) == 401
    assert await _post(ingress, other) == 401
    assert await _get(ingress, other) == 403
    assert await _post(ingress, other, headers=theirs) == 200
    assert await _post(ingress, address) == 200  # The same body: another app, another delivery.
    rows = world.rows("SELECT app_id, address_id FROM inbound_events ORDER BY id")
    assert [tuple(row) for row in rows] == [(app, other.id), (world.meta_app, address.id)]


async def test_what_cannot_be_opened_closes_that_address_only(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """V6: sealed for a key whose file is not there."""
    held = {"ingress": TestKey("ingress", "a lost key")}
    with world.migrator.begin() as conn:
        # One current key per reader, so the values were sealed for it before the present one.
        conn.execute(text("UPDATE vault_keys SET retired_at = now() WHERE reader = 'ingress'"))
        app = channel_rows.add_app(conn, world.tenant)
        closed, key = channel_rows.add_address(conn, app)
        secret = channel_rows.add_secret(
            conn, "app_secret", APP_SECRET, app=app, tenant=ONE, keys=held
        )
        token = channel_rows.add_secret(
            conn, "verify_token", VERIFY_TOKEN, address=closed, tenant=ONE, keys=held
        )
    assert await _post(ingress, f"{CHANNEL_PATH}/{key}") == 404
    assert await _post(ingress, address) == 200
    told = await _status(ingress)
    assert {each["id"] for each in told["addresses"]} == {address.id, closed}
    assert {each["id"]: each["opens"] for each in told["secrets"]} == {
        address.app_secret: True, address.verify_token: True, secret: False, token: False,
    }  # fmt: skip


async def _health(service: Ingress) -> tuple[int, dict[str, Any]]:
    async with client(service) as http:
        answer = await http.get("/health")
    return answer.status_code, answer.json()


async def _status(service: Ingress) -> dict[str, Any]:
    async with client(service) as http:
        answer = await http.get("/status")
    assert answer.status_code == 200
    told: dict[str, Any] = answer.json()
    return told


async def test_health_counts_each_refusal_apart(
    world: World, ingress: Ingress, address: OpenedAddress
) -> None:
    """EC-7 and EC-9: wrong signatures and unreadable deliveries have a counter each."""
    fresh = {
        "can_store": True, "channels_open": 1, "signatures_refused_1h": 0, "unreadable_1h": 0,
    }  # fmt: skip
    assert await _health(ingress) == (200, fresh)
    for headers in ({}, signed(b"other")):
        assert await _post(ingress, address, headers=headers) == 401
    assert await _health(ingress) == (200, {**fresh, "signatures_refused_1h": 2})
    for raw in (b"not json", b"", b"["):
        assert await _post(ingress, address, raw) == 400
    expected = {**fresh, "signatures_refused_1h": 2, "unreadable_1h": 3}
    assert await _health(ingress) == (200, expected)
    # Nothing else counts: a good one, a repeat, a handshake, a wrong path, a body too long.
    await _post(ingress, address)
    await _post(ingress, address)
    async with client(ingress) as http:
        await http.get(address.path, params={**HANDSHAKE, "hub.verify_token": "x"})
        await http.post(f"{CHANNEL_PATH}/{'a' * 32}", content=BODY)
        too_long = {**signed(BODY), "Content-Length": str(MAX_BODY_BYTES + 1)}
        await http.post(address.path, headers=too_long)
    assert await _health(ingress) == (200, expected)


async def test_a_count_leaves_after_an_hour(
    ingress: Ingress, address: OpenedAddress, monkeypatch: pytest.MonkeyPatch
) -> None:
    now, real = 0.0, time.monotonic
    monkeypatch.setattr("app.ingress_main.time.monotonic", lambda: real() + now)
    await _post(ingress, address, headers={})
    now += 1800
    await _post(ingress, address, headers={})
    assert (await _health(ingress))[1]["signatures_refused_1h"] == 2
    now += 1861
    assert (await _health(ingress))[1]["signatures_refused_1h"] == 1
    now += 1861
    assert (await _health(ingress))[1]["signatures_refused_1h"] == 0


async def test_status_tells_numbers_only(
    world: World, ingress: Ingress, address: OpenedAddress, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T1, N8."""
    with world.migrator.begin() as conn:
        other = _dedicated(conn, world)
    assert await _get(ingress, address, verify_token="x") == 403
    fresh = {"verified_age_s": None, "signatures_refused_1h": 0, "unreadable_1h": 0}
    told = await _status(ingress)
    assert told["addresses"] == [{"id": address.id, **fresh}, {"id": other.id, **fresh}]
    assert await _get(ingress, address) == 200
    await _post(ingress, other, headers={})
    await _post(ingress, other, b"not json")
    now, real = 45.0, time.monotonic
    monkeypatch.setattr("app.ingress_main.time.monotonic", lambda: real() + now)
    (first, second), secrets = (await _status(ingress)).values()
    assert first.pop("verified_age_s") in (45, 46)
    assert first == {"id": address.id, "signatures_refused_1h": 0, "unreadable_1h": 0}
    assert second == {
        "id": other.id, "verified_age_s": None, "signatures_refused_1h": 1, "unreadable_1h": 1,
    }  # fmt: skip
    assert all(set(each) == {"id", "opens"} and each["opens"] is True for each in secrets)
    assert len(secrets) == 4
    async with client(ingress) as http:
        for path in ("/status", "/health"):
            written = (await http.get(path)).text
            for hidden in (APP_SECRET, VERIFY_TOKEN, address.path[-32:], other.path[-32:]):
                assert hidden not in written
        assert (await http.post("/status")).status_code == 404


async def test_nothing_that_holds_a_secret_shows_it(
    ingress: Ingress, address: OpenedAddress
) -> None:
    listing = await ingress._addresses.current(5)
    assert listing is not None
    (opened,) = listing.by_path.values()
    assert (opened.app_secrets, opened.verify_token) == ((APP_SECRET.encode(),), VERIFY_TOKEN)
    for shown in (repr(listing), repr(opened), str(vars(ingress))):
        for hidden in (APP_SECRET, VERIFY_TOKEN, address.path[-32:]):
            assert hidden not in shown


async def test_health_without_the_right_or_a_channel(tmp_path: Path, head: None) -> None:
    """The panel's login may not store, so it stands in for a login that lost its right."""
    without = service(role_url("ai_control"), tmp_path)
    status, report = await _health(without)
    await without.close()
    assert (status, report["can_store"], report["channels_open"]) == (503, False, 0)
