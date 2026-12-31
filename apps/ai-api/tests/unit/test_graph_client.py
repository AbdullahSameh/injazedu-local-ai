"""CM-M2 T1517 (FR-1552, SC-1514; specs/023 contracts/asking-meta.md G1–G6, D-CM-57): one call to
Meta. What it holds must be nowhere else afterwards."""

from __future__ import annotations

import hashlib
import hmac
import logging
import traceback
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from app.providers.channels.base import Credentials, Secret
from app.providers.channels.whatsapp_cloud import graph as module
from app.providers.channels.whatsapp_cloud.graph import (
    Graph,
    MetaError,
    NoAnswer,
    NoConnection,
    Refused,
)

from tests.support.scripted_meta import (
    BreakOff,
    Raw,
    Redirect,
    Refuse,
    ScriptedMeta,
    Silence,
    Slow,
)
from tests.support.scripted_meta import (
    NoConnection as NobodyThere,
)

APP_SECRET, TOKEN = "planted-app-secret", "planted-access-token"
PROOF = hmac.new(APP_SECRET.encode(), TOKEN.encode(), hashlib.sha256).hexdigest()
PLANTED = (APP_SECRET, TOKEN, PROOF, "planted-words")
CREDENTIALS = Credentials("7001", Secret(APP_SECRET), Secret(TOKEN))


@pytest.fixture
def meta() -> ScriptedMeta:
    return ScriptedMeta()


def _graph(meta: ScriptedMeta) -> Graph:
    return Graph(CREDENTIALS, lambda: meta)


async def test_a_call_with_the_organisations_token(meta: ScriptedMeta) -> None:
    """G1, G2."""
    meta.on("GET", "/42", {"id": "42"})
    async with _graph(meta) as graph:
        assert await graph.get("42", {"fields": "id,name"}) == {"id": "42"}
    (call,) = meta.calls
    assert (call.host, call.token) == ("graph.facebook.com", TOKEN)
    assert call.query == {"fields": "id,name", "appsecret_proof": PROOF}
    assert module.VERSION == "v27.0"


async def test_a_call_that_changes_something(meta: ScriptedMeta) -> None:
    meta.on("POST", "/42/register", {"success": True})
    async with _graph(meta) as graph:
        await graph.post("42/register", {"pin": "123456"})
    (call,) = meta.calls
    assert call.json == {"pin": "123456"}
    assert (call.token, call.query) == (TOKEN, {"appsecret_proof": PROOF})


async def test_the_two_calls_with_a_secret_in_the_address(meta: ScriptedMeta) -> None:
    """G3, F158. The app proves itself in the header, so only the asked token is in the address."""
    meta.on("GET", "/debug_token", {"data": {"is_valid": True}})
    meta.on("GET", "/oauth/access_token", {"access_token": "new", "expires_in": 5183944})
    async with _graph(meta) as graph:
        await graph.about_token(Secret("another"))
        await graph.exchanged(Secret(TOKEN), seconds=60)
    asked, renewed = meta.calls
    assert (asked.query, asked.token) == ({"input_token": "another"}, f"7001|{APP_SECRET}")
    assert renewed.token is None
    assert renewed.query == {
        "grant_type": "fb_exchange_token", "client_id": "7001", "client_secret": APP_SECRET,
        "set_token_expires_in_60_days": "true", "fb_exchange_token": TOKEN,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (NobodyThere, NoConnection),
        (Silence, NoAnswer),
        (BreakOff(), NoAnswer),
        (Redirect("https://graph.facebook.com/v27.0/43"), NoAnswer),
        (Raw(200, b"<html>planted-words</html>"), NoAnswer),
        (Raw(200, b""), NoAnswer),
        (Raw(200, b"[1, 2]"), NoAnswer),
        (Raw(200, b"[" * 100_000), NoAnswer),
        (Raw(200, b'{"error": "planted-words"}'), NoAnswer),
        (Raw(200, b'{"error": {"code": "190"}}'), NoAnswer),
        (Raw(200, b'{"error": {"code": true}}'), NoAnswer),
        (Raw(500, b"{}"), NoAnswer),
        (Raw(502, b"Bad Gateway"), NoAnswer),
        (Raw(200, b'{"x": "' + b"a" * module.MOST_BYTES + b'"}'), NoAnswer),
        (Raw(200, b"not gzip", {"content-encoding": "gzip"}), NoAnswer),
        (OSError("planted-words"), NoAnswer),
        (Refuse(190, details="planted-words"), Refused),
        # The code decides, and not the status (sending.md E1).
        (Raw(200, b'{"error": {"code": 4, "message": "planted-words"}}'), Refused),
    ],
)
async def test_what_is_no_good_answer(
    meta: ScriptedMeta, answer: Any, expected: type[MetaError], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    for name in ("httpx", "httpcore", "asyncio"):
        caplog.set_level(logging.DEBUG, logger=name)
    calls: list[tuple[str, str, Callable[[Graph], Awaitable[Any]]]] = [
        ("GET", "/42", lambda graph: graph.get("42", {"fields": "planted-words"})),
        ("POST", "/42", lambda graph: graph.post("42", {"text": "planted-words"})),
        ("GET", "/debug_token", lambda graph: graph.about_token(Secret(TOKEN))),
        ("GET", "/oauth/access_token", lambda graph: graph.exchanged(Secret(TOKEN), seconds=5)),
    ]
    for method, path, act in calls:
        meta.on(method, path, answer)
        async with _graph(meta) as graph:
            with pytest.raises(expected) as caught:
                await act(graph)
            shown = [
                "".join(traceback.format_exception(caught.value)), repr(caught.value), repr(graph),
                repr(caught.value.__dict__), caplog.text,
            ]  # fmt: skip
        assert caught.value.__cause__ is None and caught.value.__context__ is None
        for planted in PLANTED:
            assert not any(planted in text for text in shown), planted
    assert len(meta.calls) == len(calls), "nothing is asked twice"


async def test_a_refusal_has_its_code(meta: ScriptedMeta) -> None:
    meta.on("GET", "/42", Refuse(131031, status=403))
    async with _graph(meta) as graph:
        with pytest.raises(Refused) as caught:
            await graph.get("42")
    assert caught.value.code == 131031 and str(caught.value) == "refused (131031)"


async def test_a_call_has_its_time(meta: ScriptedMeta) -> None:
    """G4. Also one whose answer comes in drops."""
    assert module.CALL_S == 5.0
    meta.on("GET", "/42", Slow(1.0, {"id": "42"}))
    async with _graph(meta) as graph:
        with pytest.raises(NoAnswer):
            await graph.get("42", seconds=0.05)


async def test_a_good_call_is_in_no_log(
    meta: ScriptedMeta, caplog: pytest.LogCaptureFixture
) -> None:
    for name in ("", "httpx", "httpcore"):
        caplog.set_level(logging.DEBUG, logger=name)
    meta.on("GET", "/debug_token", {"data": {"is_valid": True}})
    async with _graph(meta) as graph:
        await graph.about_token(Secret(TOKEN))
    assert "graph.facebook.com" not in caplog.text
    assert not [record for record in caplog.records if record.name.startswith("http")]


def test_nothing_of_the_environment_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    """A proxy of the machine would see every token's address."""
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")
    pool = module.new_transport()._pool  # type: ignore[attr-defined]
    assert type(pool).__name__ == "AsyncConnectionPool"


# --- Pages ---


def _page(first: int, count: int, *, after: str | None, more: bool) -> dict[str, Any]:
    paging: dict[str, Any] = {"cursors": {"before": "b", "after": after}} if after else {}
    if more:
        paging["next"] = f"https://graph.facebook.com/v27.0/42/numbers?access_token={TOKEN}"
    return {"data": [{"id": str(n)} for n in range(first, first + count)], "paging": paging}


async def test_a_list_page_by_page(meta: ScriptedMeta) -> None:
    """The next page's address holds the token, so it is not used."""
    meta.on(
        "GET", "/42/numbers", _page(0, 100, after="c1", more=True),
        _page(100, 100, after="c2", more=True), _page(200, 7, after="c3", more=False),
    )  # fmt: skip
    async with _graph(meta) as graph:
        found = await graph.listed("42/numbers", {"fields": "id"}, 500)
    assert [item["id"] for item in found.items] == [str(n) for n in range(207)] and found.complete
    assert [call.query.get("after") for call in meta.calls] == [None, "c1", "c2"]
    assert all(call.query["limit"] == "100" and call.token == TOKEN for call in meta.calls)


async def test_a_list_that_is_too_long_says_so(meta: ScriptedMeta) -> None:
    meta.on("GET", "/42/numbers", *[
        _page(n * 100, 100, after=f"c{n}", more=True) for n in range(9)
    ])  # fmt: skip
    async with _graph(meta) as graph:
        found = await graph.listed("42/numbers", {}, 250)
    assert len(found.items) == 250 and not found.complete and len(meta.calls) == 3


@pytest.mark.parametrize(
    "second",
    [NobodyThere, Silence, Refuse(4), {"data": {"id": "1"}}, {"paging": {}}],
    ids=["no connection", "silence", "refused", "no list", "no data"],
)
async def test_a_list_that_stops_in_the_middle_is_none(meta: ScriptedMeta, second: Any) -> None:
    """M2."""
    meta.on("GET", "/42/numbers", _page(0, 100, after="c1", more=True), second)
    async with _graph(meta) as graph:
        with pytest.raises(MetaError):
            await graph.listed("42/numbers", {}, 500)


async def test_a_list_that_goes_in_circles_ends(meta: ScriptedMeta) -> None:
    meta.on("GET", "/42/numbers", _page(0, 1, after="same", more=True))
    async with _graph(meta) as graph:
        found = await graph.listed("42/numbers", {}, 500)
    assert len(meta.calls) == 2 and not found.complete
