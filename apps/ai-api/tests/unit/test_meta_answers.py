"""CM-M2 T1518 (FR-1501, FR-1509, SC-1508; specs/023 contracts/asking-meta.md A, C4, R4): what Meta
says about an account becomes one code. The answers are those of Meta's documentation."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from app.providers.channels.base import Credentials, Secret
from app.providers.channels.whatsapp_cloud import account as module
from app.providers.channels.whatsapp_cloud.account import (
    PERMISSIONS,
    AccountAnswer,
    ask_about,
    register,
    subscribe,
)
from app.providers.channels.whatsapp_cloud.graph import Graph

from tests.support.scripted_meta import (
    NoConnection,
    Raw,
    Refuse,
    ScriptedMeta,
    Silence,
    Slow,
    example,
)

APP, WABA, NUMBER = "634974688087057", "102290129340398", "106540352242922"
TOKEN = Secret("token")
CREDENTIALS = Credentials(APP, Secret("app secret"), TOKEN)
ENDS = 1_800_000_000


@pytest.fixture
def meta() -> ScriptedMeta:
    """Everything is good."""
    meta = ScriptedMeta()
    meta.on("GET", "/debug_token", _token())
    meta.on("GET", f"/{WABA}", _account())
    meta.on("GET", f"/{WABA}/phone_numbers", {"data": [_number()]})
    meta.on("GET", f"/{WABA}/subscribed_apps", _apps(APP))
    return meta


def _token(**changes: Any) -> dict[str, Any]:
    return {"data": {
        "app_id": APP, "type": "SYSTEM_USER", "is_valid": True, "expires_at": ENDS,
        "scopes": [*PERMISSIONS, "public_profile"], **changes,
    }}  # fmt: skip


def _account(**changes: Any) -> dict[str, Any]:
    health = {"can_send_message": "AVAILABLE", "entities": [_entity("WABA"), _entity("APP")]}
    return {**example("answers", "account"), "health_status": health, **changes}


def _entity(kind: str, says: str = "AVAILABLE", *codes: Any) -> dict[str, Any]:
    entity: dict[str, Any] = {"entity_type": kind, "id": "1", "can_send_message": says}
    if codes:
        entity["errors"] = [{"error_code": code, "error_description": "Words."} for code in codes]
    return entity


def _health(*entities: dict[str, Any]) -> dict[str, Any]:
    return {"can_send_message": "BLOCKED", "entities": list(entities)}


def _number(**changes: Any) -> dict[str, Any]:
    return {**example("answers", "numbers_3")["data"][0], "id": NUMBER, "status": "CONNECTED",
            "host_platform": "CLOUD_API", "whatsapp_business_manager_messaging_limit": "TIER_250",
            "health_status": example("answers", "health")["health_status"], **changes}  # fmt: skip


def _apps(*ids: str) -> dict[str, Any]:
    return {"data": [{"whatsapp_business_api_data": {"id": i, "name": "App"}} for i in ids]}


async def _ask(meta: ScriptedMeta) -> AccountAnswer:
    async with Graph(CREDENTIALS, lambda: meta) as graph:
        answer = await ask_about(graph, TOKEN, APP, WABA)
    meta.the_end()
    return answer


async def test_a_good_account(meta: ScriptedMeta) -> None:
    answer = await _ask(meta)
    assert (answer.code, answer.clear, answer.details) == ("ok", True, ())
    assert (answer.name, answer.verification_status) == ("Lucky Shrub", "verified")
    assert answer.token is not None
    assert answer.token.expires_at == datetime.fromtimestamp(ENDS, UTC)
    assert not answer.token.never_ends and not answer.payment_needed
    assert answer.subscribed is True and answer.all_numbers
    assert answer.numbers is not None
    (number,) = answer.numbers
    assert (number.external_id, number.display_phone) == (NUMBER, "+1 631-555-5555")
    assert (number.verified_name, number.quality) == ("Jasper's Market", "GREEN")
    assert (number.people_limit, number.unlimited) == (250, False)
    assert number.registered and not number.blocked
    # Neither names nor phone numbers are in what a traceback could show.
    assert "Jasper" not in repr(answer) and "Shrub" not in repr(answer)
    assert "631" not in repr(answer)


@pytest.mark.parametrize(
    ("answer", "code", "details"),
    [
        (Refuse(190), "wrong_app_secret", ()),
        (Refuse(101), "wrong_app_secret", ()),
        # Meta's way to say that the asked token is another app's.
        (Refuse(100), "wrong_app", ()),
        ({"data": {"is_valid": False, "error": {"code": 190, "message": "Words."}}},
         "token_invalid", ()),
        (_token(is_valid=False, app_id="1", scopes=[]), "token_invalid", ()),
        (_token(app_id="999", scopes=[]), "wrong_app", ()),
        (_token(scopes=[]), "missing_permission", PERMISSIONS),
        (_token(scopes=[PERMISSIONS[0]]), "missing_permission", (PERMISSIONS[1],)),
    ],
)  # fmt: skip
async def test_what_is_wrong_with_the_token(
    meta: ScriptedMeta, answer: Any, code: str, details: tuple[str, ...]
) -> None:
    """In the order of A: nothing further is asked."""
    meta.on("GET", "/debug_token", answer)
    found = await _ask(meta)
    assert (found.code, found.details, found.clear) == (code, details, True)
    assert found.numbers is None and found.subscribed is None and len(meta.calls) == 1


@pytest.mark.parametrize("app_id", [APP, int(APP)])
async def test_the_apps_number_as_text_or_as_a_number(meta: ScriptedMeta, app_id: Any) -> None:
    meta.on("GET", "/debug_token", _token(app_id=app_id))
    assert (await _ask(meta)).code == "ok"


@pytest.mark.parametrize(
    ("ends", "expires_at", "never"),
    [(0, None, True), (None, None, False), ("soon", None, False), (10**20, None, False)],
)
async def test_the_end_of_a_token(
    meta: ScriptedMeta, ends: Any, expires_at: Any, never: bool
) -> None:
    """A4: "never" is said, and not concluded from something unreadable."""
    meta.on("GET", "/debug_token", _token(expires_at=ends))
    token = (await _ask(meta)).token
    assert token is not None and (token.expires_at, token.never_ends) == (expires_at, never)


@pytest.mark.parametrize("code", [3, 10, 33, 100, 200, 299, 803, 131005])
async def test_an_account_that_the_token_does_not_reach(meta: ScriptedMeta, code: int) -> None:
    meta.on("GET", f"/{WABA}", Refuse(code))
    answer = await _ask(meta)
    assert answer.code == "no_access" and answer.token is not None


async def test_a_field_that_meta_has_taken_away_blocks_nobody(meta: ScriptedMeta) -> None:
    meta.on("GET", f"/{WABA}", Refuse(100), {"id": WABA})
    answer = await _ask(meta)
    assert answer.code == "other" and not answer.clear


@pytest.mark.parametrize("kind", ["WABA", "BUSINESS", "APP"])
@pytest.mark.parametrize("numbers", [{"data": [_number()]}, Refuse(131031), Silence])
async def test_a_blocked_account(meta: ScriptedMeta, kind: str, numbers: Any) -> None:
    """A2: its numbers come with it, if Meta shows them."""
    meta.on("GET", f"/{WABA}", _account(health_status=_health(_entity(kind, "BLOCKED", 1))))
    meta.on("GET", f"/{WABA}/phone_numbers", numbers)
    answer = await _ask(meta)
    assert (answer.code, answer.name) == ("account_restricted", "Lucky Shrub")
    shown = isinstance(numbers, dict)
    assert (answer.numbers is not None) is shown and (answer.subscribed is True) is shown


async def test_a_disabled_account(meta: ScriptedMeta) -> None:
    blocked = _health(_entity("WABA", "BLOCKED"))
    meta.on("GET", f"/{WABA}", _account(health_status=blocked, status="DISABLED"))
    assert (await _ask(meta)).code == "account_disabled"


@pytest.mark.parametrize("name", ["health_2", "health_4"])
async def test_a_limit_or_calls_block_nothing(meta: ScriptedMeta, name: str) -> None:
    """A3; and the sum says `BLOCKED` for calls alone."""
    meta.on("GET", f"/{WABA}", _account(health_status=example("answers", name)["health_status"]))
    assert (await _ask(meta)).code == "ok"


@pytest.mark.parametrize("says", ["BLOCKED", "LIMITED"])
async def test_a_missing_payment_method_is_shown_and_blocks_nothing(
    meta: ScriptedMeta, says: str
) -> None:
    """A6."""
    meta.on("GET", f"/{WABA}", _account(health_status=_health(_entity("WABA", says, 141006))))
    answer = await _ask(meta)
    assert (answer.code, answer.payment_needed) == ("ok", True)


@pytest.mark.parametrize("codes", [(141010,), (131000,), (141010, 131000)])
async def test_a_business_that_is_not_verified_yet_blocks_nothing(
    meta: ScriptedMeta, codes: tuple[int, ...]
) -> None:
    """A7: as Meta answered for the test account, which sent all the same (T1529)."""
    health = _health(
        _entity("WABA", "BLOCKED", 141006), _entity("BUSINESS", "BLOCKED", *codes), _entity("APP")
    )
    meta.on("GET", f"/{WABA}", _account(health_status=health))
    answer = await _ask(meta)
    assert (answer.code, answer.payment_needed) == ("ok", True)


@pytest.mark.parametrize(
    ("kind", "codes"),
    [("BUSINESS", (141010, 1)), ("BUSINESS", (131000, None)), ("BUSINESS", ()),
     ("WABA", (141010,)), ("APP", (131000,))],
)  # fmt: skip
async def test_any_other_reason_of_a_business_blocks(
    meta: ScriptedMeta, kind: str, codes: tuple[Any, ...]
) -> None:
    """A7: only these two, and only at the business."""
    meta.on("GET", f"/{WABA}", _account(health_status=_health(_entity(kind, "BLOCKED", *codes))))
    assert (await _ask(meta)).code == "account_restricted"


@pytest.mark.parametrize("other", [1, "x", None, [1]])
async def test_a_second_reason_blocks_all_the_same(meta: ScriptedMeta, other: Any) -> None:
    health = _health(_entity("WABA", "BLOCKED", 141006, other))
    meta.on("GET", f"/{WABA}", _account(health_status=health))
    answer = await _ask(meta)
    assert (answer.code, answer.payment_needed) == ("account_restricted", True)


@pytest.mark.parametrize("path", ["/debug_token", f"/{WABA}", f"/{WABA}/phone_numbers",
                                  f"/{WABA}/subscribed_apps"])  # fmt: skip
@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (NoConnection, "no_answer"),
        (Silence, "no_answer"),
        (Raw(200, b"<html>"), "no_answer"),
        ({}, "no_answer"),
        ({"data": {}, "health_status": {}}, "no_answer"),
        (Refuse(2), "no_answer"),
        (Refuse(4), "too_fast"),
        (Refuse(80007), "too_fast"),
        (Refuse(1), "other"),
        (Refuse(424242), "other"),
    ],
)
async def test_what_changes_nothing(
    meta: ScriptedMeta, path: str, answer: Any, code: str
) -> None:
    """A1. Half an answer is none."""
    meta.on("GET", path, answer)
    found = await _ask(meta)
    assert (found.code, found.clear, found.numbers) == (code, False, None)


@pytest.mark.parametrize("path", [f"/{WABA}/phone_numbers", f"/{WABA}/subscribed_apps"])
@pytest.mark.parametrize("code", [3, 10, 33, 200, 803, 131005])
async def test_a_list_that_we_may_not_read_blocks_nobody(
    meta: ScriptedMeta, path: str, code: int
) -> None:
    """A8: Meta has just shown the account itself, so we do reach it."""
    meta.on("GET", path, Refuse(code))
    found = await _ask(meta)
    assert (found.code, found.clear, found.numbers) == ("other", False, None)


async def test_a_question_has_ten_seconds_in_all(
    meta: ScriptedMeta, monkeypatch: pytest.MonkeyPatch
) -> None:
    """G4."""
    assert module.QUESTION_S == 10.0
    monkeypatch.setattr(module, "QUESTION_S", 0.05)
    meta.on("GET", f"/{WABA}", Slow(1.0, _account()))
    assert (await _ask(meta)).code == "no_answer"


# --- Its numbers ---


async def _numbers(meta: ScriptedMeta, *items: Any) -> tuple[Any, ...]:
    meta.on("GET", f"/{WABA}/phone_numbers", {"data": list(items)})
    answer = await _ask(meta)
    assert answer.code == "ok" and answer.numbers is not None
    return answer.numbers


async def test_one_blocked_number_beside_a_good_account(meta: ScriptedMeta) -> None:
    """A5."""
    blocked = _health(_entity("PHONE_NUMBER", "BLOCKED", 1), _entity("WABA"))
    first, second = await _numbers(meta, _number(), _number(id="222222", health_status=blocked))
    assert (first.blocked, second.blocked) == (False, True) and second.registered


@pytest.mark.parametrize(
    ("status", "registered", "blocked"),
    [
        ("CONNECTED", True, False), ("FLAGGED", True, False), ("RESTRICTED", True, False),
        ("RATE_LIMITED", True, False), ("PENDING", False, False), ("BANNED", True, True),
        ("DISCONNECTED", False, True), ("DELETED", False, True), ("MIGRATED", False, True),
        (None, False, False),
    ],
)  # fmt: skip
async def test_the_state_of_a_number(
    meta: ScriptedMeta, status: str | None, registered: bool, blocked: bool
) -> None:
    """G5, A5."""
    (number,) = await _numbers(meta, _number(status=status))
    assert (number.registered, number.blocked) == (registered, blocked)


async def test_a_new_number_is_not_registered_and_not_blocked(meta: ScriptedMeta) -> None:
    """Meta calls it blocked, because it cannot send yet. The step "Registered" says it better."""
    health = _health(_entity("PHONE_NUMBER", "BLOCKED", 141000))
    for changes in ({"status": "PENDING"}, {"host_platform": "NOT_APPLICABLE"}):
        (number,) = await _numbers(meta, _number(health_status=health, **changes))
        assert not number.registered and not number.blocked


@pytest.mark.parametrize(
    ("limit", "people", "unlimited"),
    [
        ("TIER_50", 50, False), ("TIER_250", 250, False), ("TIER_1K", 1000, False),
        ("TIER_2K", 2000, False), ("TIER_10K", 10_000, False), ("TIER_100K", 100_000, False),
        ("TIER_UNLIMITED", None, True), ("TIER_NOT_SET", None, False), (None, None, False),
        (["TIER_50"], None, False),
    ],
)  # fmt: skip
async def test_the_limit_of_a_number(
    meta: ScriptedMeta, limit: Any, people: int | None, unlimited: bool
) -> None:
    (number,) = await _numbers(meta, _number(whatsapp_business_manager_messaging_limit=limit))
    assert (number.people_limit, number.unlimited) == (people, unlimited)


async def test_what_does_not_fit_is_not_taken(meta: ScriptedMeta) -> None:
    """G6: one line, short enough for its column, and nothing that the database refuses."""
    odd = _number(
        verified_name="a\x00b\nc\ud800" + "x" * 300, display_phone_number=5, quality_rating="NA",
        status="not a code!", host_platform=7,
    )  # fmt: skip
    listed = {"data": ["text", _number(id="../1"), _number(id=12345), odd]}
    meta.on("GET", f"/{WABA}/phone_numbers", Raw(200, json.dumps(listed).encode()))
    numbers = (await _ask(meta)).numbers
    assert numbers is not None
    (number,) = numbers
    assert number.verified_name == "a b c" + "x" * 195
    assert (number.display_phone, number.quality) == (None, "UNKNOWN")
    assert (number.status, number.host_platform) == ("other", None)


async def test_more_numbers_than_we_ask_for(
    meta: ScriptedMeta, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(module, "MOST_NUMBERS", 1)
    page = {"cursors": {"after": "x"}, "next": "https://graph.facebook.com/next"}
    meta.on("GET", f"/{WABA}/phone_numbers", {"data": [_number()], "paging": page})
    answer = await _ask(meta)
    assert answer.numbers is not None and len(answer.numbers) == 1 and not answer.all_numbers


# --- Our app ---


async def test_our_app_is_not_there(meta: ScriptedMeta) -> None:
    meta.on("GET", f"/{WABA}/subscribed_apps", example("answers", "subscribed_apps"))
    answer = await _ask(meta)
    assert (answer.code, answer.subscribed) == ("ok", False)


async def test_we_subscribe_our_app(meta: ScriptedMeta) -> None:
    """C4, D-CM-41: with no address of its own."""
    meta.on("POST", f"/{WABA}/subscribed_apps", {"success": True})
    async with Graph(CREDENTIALS, lambda: meta) as graph:
        assert await subscribe(graph, WABA) == "ok"
    assert meta.calls[0].json == {}


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ({"success": True}, "ok"),
        ({"success": False}, "other"),
        ({}, "other"),
        *[(Refuse(code), str(code)) for code in
          (133000, 133005, 133006, 133008, 133009, 133015, 133016, 2494100)],
        (Refuse(190), "token_invalid"),
        (Refuse(10), "no_access"),
        (Refuse(368), "account_restricted"),
        (Refuse(4), "too_fast"),
        (Refuse(100), "other"),
        (Silence, "no_answer"),
        (NoConnection, "no_answer"),
    ],
)  # fmt: skip
async def test_we_register_a_number(meta: ScriptedMeta, answer: Any, code: str) -> None:
    """R4. The PIN is in the body alone."""
    meta.on("POST", f"/{NUMBER}/register", answer)
    async with Graph(CREDENTIALS, lambda: meta) as graph:
        assert await register(graph, NUMBER, Secret("123456")) == code
    (call,) = meta.calls
    assert call.json == {"messaging_product": "whatsapp", "pin": "123456"}
    assert "123456" not in str(call.query) and len(meta.calls) == 1
