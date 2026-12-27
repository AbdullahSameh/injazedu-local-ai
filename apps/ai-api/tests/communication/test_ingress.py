"""PF-M4a: what the public address answers, and what it stores (FR-1301…FR-1307, SC-1303, A2;
specs/021 contracts/ingress.md W1–W6, S2, S3). Through the service's own login."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.ingress_main import MAX_BODY_BYTES, Ingress

from tests.communication.conftest import World, role_url
from tests.support.ingress import (
    APP_SECRET,
    PATH,
    VERIFY_TOKEN,
    client,
    open_channel,
    pieces,
    signed,
)

BODY = b'{"entry":[{"id":"1"}]}'
HANDSHAKE = {
    "hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "1158201444",
}  # fmt: skip


@pytest.fixture
async def ingress(head: None, tmp_path: Path) -> AsyncIterator[Ingress]:
    open_channel(tmp_path)
    service = Ingress(role_url("ai_ingress").render_as_string(hide_password=False), tmp_path)
    yield service
    await service.close()


async def _post(service: Ingress, body: bytes = BODY, path: str = PATH, **kwargs: Any) -> int:
    kwargs.setdefault("headers", signed(body))
    async with client(service) as http:
        answer = await http.post(path, content=body, **kwargs)
    assert answer.content == b""  # W3
    return answer.status_code


async def test_a_signed_delivery_is_stored_once(world: World, ingress: Ingress) -> None:
    assert [await _post(ingress) for _ in range(3)] == [200, 200, 200]
    (row,) = world.rows("SELECT * FROM inbound_events")
    assert (row.provider, row.body, row.state) == ("whatsapp_cloud", json.loads(BODY), "pending")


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
    world: World, ingress: Ingress, headers: dict[str, str]
) -> None:
    assert await _post(ingress, headers=headers) == 401
    assert world.count("inbound_events") == 0


async def test_the_size_limit(world: World, ingress: Ingress) -> None:
    fits = b'"' + b"x" * (MAX_BODY_BYTES - 2) + b'"'
    assert (len(fits), MAX_BODY_BYTES) == (4_194_304, 4 * 1024 * 1024)
    assert await _post(ingress, fits) == 200
    too_long = b'"' + b"x" * (MAX_BODY_BYTES - 1) + b'"'
    async with client(ingress) as http:
        for content in (too_long, pieces(too_long)):  # With a declared length, and without one.
            answer = await http.post(PATH, content=content, headers=signed(too_long))
            assert answer.status_code == 413
    assert world.count("inbound_events") == 1


async def test_a_body_is_not_read_without_need(world: World, ingress: Ingress) -> None:
    async def never() -> AsyncIterator[bytes]:
        raise AssertionError("the body was read")
        yield b""

    async with client(ingress) as http:
        for path, headers, status in (
            (PATH, {}, 401),
            ("/webhooks/telegram_bot", signed(BODY), 404),
            (PATH, {**signed(BODY), "Content-Length": str(MAX_BODY_BYTES + 1)}, 413),
        ):
            answer = await http.post(path, content=never(), headers=headers)
            assert answer.status_code == status


@pytest.mark.parametrize(
    "raw", [b"", b"not json", b'{"a": NaN}', b"\xff"], ids=["empty", "text", "nan", "bytes"]
)
async def test_signed_and_not_readable(world: World, ingress: Ingress, raw: bytes) -> None:
    """EC-9: refused, so that the provider sends it again, and not stored."""
    assert await _post(ingress, raw) == 400
    assert world.count("inbound_events") == 0


async def test_the_handshake(ingress: Ingress) -> None:
    async with client(ingress) as http:
        answer = await http.get(PATH, params=HANDSHAKE)
        assert (answer.status_code, answer.text) == (200, "1158201444")
        assert answer.headers["content-type"].startswith("text/plain")
        for wrong in ({"hub.verify_token": "x"}, {"hub.mode": "x"}, {"hub.verify_token": ""}):
            answer = await http.get(PATH, params={**HANDSHAKE, **wrong})
            assert (answer.status_code, answer.content) == (403, b"")


@pytest.mark.parametrize(
    "path",
    [
        "/", "/webhooks", "/webhooks/", f"{PATH}/", f"{PATH}/x", "/webhooks/messenger",
        "/webhooks/telegram_bot", "/docs", "//",
        "/webhooks/..", "/webhooks/WHATSAPP_CLOUD", f"{PATH}%0a",
    ],
)  # fmt: skip
async def test_every_other_path_is_not_found(ingress: Ingress, path: str) -> None:
    async with client(ingress) as http:
        for method in ("GET", "POST", "PUT"):
            url = httpx.URL("http://ingress", raw_path=path.encode())
            answer = await http.request(method, url, headers=signed(b""))
            assert (answer.status_code, answer.content) == (404, b"")
            assert "location" not in answer.headers


async def test_other_methods(ingress: Ingress) -> None:
    async with client(ingress) as http:
        for method in ("PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
            assert (await http.request(method, PATH)).status_code == 405


async def test_a_channel_is_open_while_both_secrets_exist(
    world: World, tmp_path: Path, ingress: Ingress
) -> None:
    """EC-1, S2, S3: each change counts at the next call."""
    folder = tmp_path / "whatsapp_cloud"

    async def both() -> tuple[int, int]:
        async with client(ingress) as http:
            return await _post(ingress), (await http.get(PATH, params=HANDSHAKE)).status_code

    assert await both() == (200, 200)
    for name in ("app_secret", "verify_token"):
        kept = (folder / name).read_text()
        (folder / name).write_text(" \n")
        assert await both() == (404, 404)
        (folder / name).write_bytes(b"\xff\xfe")
        assert await both() == (404, 404)
        (folder / name).unlink()
        assert await both() == (404, 404)
        (folder / name).mkdir()
        assert await both() == (404, 404)
        (folder / name).rmdir()
        (folder / name).write_text(kept)
        assert await both() == (200, 200)
    open_channel(tmp_path, app_secret="a new one")
    assert await both() == (401, 200)
    assert await _post(ingress, headers=signed(BODY, "a new one")) == 200
    assert APP_SECRET != "a new one"


async def _health(service: Ingress) -> tuple[int, dict[str, Any]]:
    async with client(service) as http:
        answer = await http.get("/health")
    return answer.status_code, answer.json()


async def test_health_counts_each_refusal_apart(world: World, ingress: Ingress) -> None:
    """EC-7 and EC-9: wrong signatures and unreadable deliveries have a counter each."""
    fresh = {
        "can_store": True, "channels_open": 1, "signatures_refused_1h": 0, "unreadable_1h": 0,
    }  # fmt: skip
    assert await _health(ingress) == (200, fresh)
    for headers in ({}, signed(b"other")):
        assert await _post(ingress, headers=headers) == 401
    assert await _health(ingress) == (200, {**fresh, "signatures_refused_1h": 2})
    for raw in (b"not json", b"", b"["):
        assert await _post(ingress, raw) == 400
    expected = {**fresh, "signatures_refused_1h": 2, "unreadable_1h": 3}
    assert await _health(ingress) == (200, expected)
    # Nothing else counts: a good one, a repeat, a handshake, a wrong path, a body too long.
    await _post(ingress)
    await _post(ingress)
    async with client(ingress) as http:
        await http.get(PATH, params={**HANDSHAKE, "hub.verify_token": "x"})
        await http.post("/webhooks/messenger", content=BODY)
        await http.post(PATH, headers={**signed(BODY), "Content-Length": str(MAX_BODY_BYTES + 1)})
    assert await _health(ingress) == (200, expected)


async def test_a_count_leaves_after_an_hour(
    ingress: Ingress, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1_000_000.0
    monkeypatch.setattr("app.ingress_main.time.monotonic", lambda: now)
    await _post(ingress, headers={})
    now += 1800
    await _post(ingress, headers={})
    assert (await _health(ingress))[1]["signatures_refused_1h"] == 2
    now += 1861
    assert (await _health(ingress))[1]["signatures_refused_1h"] == 1
    now += 1861
    assert (await _health(ingress))[1]["signatures_refused_1h"] == 0


async def test_health_without_the_right_or_a_channel(tmp_path: Path, head: None) -> None:
    """The panel's login may not store, so it stands in for a login that lost its right."""
    service = Ingress(role_url("ai_control").render_as_string(hide_password=False), tmp_path)
    status, report = await _health(service)
    await service.close()
    assert (status, report["can_store"], report["channels_open"]) == (503, False, 0)
