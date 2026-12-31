"""What Meta says about an account, and the two things we tell it (CM-M2, FR-1501, FR-1507, FR-1509;
specs/023 contracts/asking-meta.md A, C4, R4).

One answer is one code. Only a clear one blocks or confirms anything, so everything that could also
be a passing fault is `no_answer`, `too_fast` or `other`, which change nothing (A1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.providers.channels.base import Secret
from app.providers.channels.whatsapp_cloud.graph import (
    Graph,
    MetaError,
    NoAnswer,
    Refused,
    within,
)
from app.providers.channels.whatsapp_cloud.values import items, meta_id, moment, part, word, words

# G4: one question, with all its calls.
QUESTION_S = 10.0
MOST_NUMBERS = 500
MOST_APPS = 200
PERMISSIONS = ("whatsapp_business_management", "whatsapp_business_messaging")

# A. What changes nothing.
UNCLEAR = frozenset({"no_answer", "too_fast", "other"})

_ACCOUNT_FIELDS = (
    "id,name,status,ownership_type,account_review_status,business_verification_status,health_status"
)
_NUMBER_FIELDS = (
    "id,display_phone_number,verified_name,status,quality_rating,host_platform,"
    "whatsapp_business_manager_messaging_limit,health_status"
)
_LIMITS = {
    "TIER_50": 50, "TIER_250": 250, "TIER_1K": 1_000, "TIER_2K": 2_000, "TIER_10K": 10_000,
    "TIER_100K": 100_000,
}  # fmt: skip
_NOT_REGISTERED = frozenset({"PENDING", "DISCONNECTED", "DELETED", "MIGRATED"})  # G5
_GONE = frozenset({"BANNED", "DELETED", "DISCONNECTED", "MIGRATED"})  # A5
# A6. Meta's page about health names no code for it. 141006 is what others report; the two others
# are those of a refused message (sending.md E). It stops no reply, so it does not block (F144).
_PAYMENT = frozenset({141006, 131042, 134011})
# A7. The business is not verified, or its information is incomplete. Meta calls that blocked too,
# and sends all the same (T1529). 131000 means this only here; at a message it means "unknown".
_BUSINESS_SETUP = frozenset({141010, 131000})
# E5: these say more than a meaning, and the panel has a sentence for each.
_ABOUT_REGISTERING = frozenset({133000, 133005, 133006, 133008, 133009, 133015, 133016, 2494100})


@dataclass(frozen=True)
class Number:
    external_id: str
    display_phone: str | None = field(repr=False)
    verified_name: str | None = field(repr=False)
    status: str | None
    host_platform: str | None
    quality: str
    people_limit: int | None
    unlimited: bool
    registered: bool
    blocked: bool


@dataclass(frozen=True)
class TokenAnswer:
    """`code` is `ok` for a token that is good, whatever it reaches."""

    code: str
    details: tuple[str, ...] = ()
    expires_at: datetime | None = None
    never_ends: bool = False


@dataclass(frozen=True)
class AccountAnswer:
    """`numbers` is None if Meta did not list them. `all_numbers` is False if there were more."""

    code: str
    details: tuple[str, ...] = ()
    token: TokenAnswer | None = None
    name: str | None = field(default=None, repr=False)
    ownership_type: str | None = None
    review_status: str | None = None
    verification_status: str | None = None
    payment_needed: bool = False
    subscribed: bool | None = None
    numbers: tuple[Number, ...] | None = None
    all_numbers: bool = True

    @property
    def clear(self) -> bool:
        return self.code not in UNCLEAR


async def ask_about(graph: Graph, token: Secret, app_id: str, waba_id: str) -> AccountAnswer:
    """`connection`: the token, the account, its numbers, and whether our app is there."""
    try:
        return await within(QUESTION_S, _ask(graph, token, app_id, waba_id))
    except MetaError as error:
        return AccountAnswer(meaning(error))


async def subscribe(graph: Graph, waba_id: str) -> str:
    """C4. Without an address of its own: the account's messages go to the app's (D-CM-41)."""
    return await _told(graph, f"{waba_id}/subscribed_apps", {})


async def register(graph: Graph, number_id: str, pin: Secret) -> str:
    """R4."""
    body = {"messaging_product": "whatsapp", "pin": pin.reveal()}
    return await _told(graph, f"{number_id}/register", body)


async def _told(graph: Graph, path: str, body: dict[str, Any]) -> str:
    try:
        answer = await graph.post(path, body)
    except Refused as error:
        if error.code in _ABOUT_REGISTERING:
            return str(error.code)
        return meaning(error)
    except MetaError as error:
        return meaning(error)
    return "ok" if answer.get("success") is True else "other"


def meaning(error: MetaError) -> str:
    """A refused call about an account, as a code of A. 100 may be our own mistake, so it is not
    clear (`_account`)."""
    if not isinstance(error, Refused):
        return "no_answer"
    match error.code:
        case 0 | 190:
            return "token_invalid"
        case 3 | 10 | 33 | 803 | 131005:
            return "no_access"
        case code if 200 <= code <= 299:
            return "no_access"
        case 368 | 131031:
            return "account_restricted"
        case 4 | 17 | 32 | 613 | 80007 | 80008 | 130429 | 133016:
            return "too_fast"
        case 2 | 131016 | 131057 | 133004:
            return "no_answer"
    return "other"


async def _ask(graph: Graph, token: Secret, app_id: str, waba_id: str) -> AccountAnswer:
    known = await ask_about_token(graph, token, app_id)
    if known.code != "ok":
        return AccountAnswer(known.code, known.details)
    account = await _account(graph, waba_id)
    if account is None:
        return AccountAnswer("no_access", token=known)
    code, payment_needed = _judged(account)
    numbers: tuple[Number, ...] | None = None
    subscribed: bool | None = None
    all_numbers = True
    try:
        found = await graph.listed(
            f"{waba_id}/phone_numbers", {"fields": _NUMBER_FIELDS}, MOST_NUMBERS
        )
        apps = await graph.listed(f"{waba_id}/subscribed_apps", {}, MOST_APPS)
    except MetaError as error:
        # An account that is blocked may not show them. That it is blocked is clear all the same.
        if code == "ok":
            if meaning(error) == "no_access":
                # A8: Meta has just shown the account itself, so this blocks nobody.
                return AccountAnswer("other", token=known)
            raise
    else:
        numbers = tuple(number for item in found.items if (number := _number(item)))
        all_numbers = found.complete
        subscribed = any(
            str(part(item, "whatsapp_business_api_data").get("id")) == app_id for item in apps.items
        )
        if not subscribed and not apps.complete:
            raise NoAnswer
    return AccountAnswer(
        code,
        token=known,
        name=words(account.get("name"), 200),
        ownership_type=word(account.get("ownership_type")),
        review_status=word(account.get("account_review_status")),
        verification_status=word(account.get("business_verification_status")),
        payment_needed=payment_needed,
        subscribed=subscribed,
        numbers=numbers,
        all_numbers=all_numbers,
    )


async def ask_about_token(graph: Graph, token: Secret, app_id: str) -> TokenAnswer:
    """The rows of A that need no account. Meta refuses this question itself for two reasons: the
    app's own token is wrong, or the asked one is another app's (100)."""
    try:
        answer = await graph.about_token(token)
    except Refused as error:
        if error.code == 100:
            return TokenAnswer("wrong_app")
        if error.code in (0, 101, 190):
            return TokenAnswer("wrong_app_secret")
        raise
    found = part(answer, "data")
    if type(found.get("is_valid")) is not bool:
        raise NoAnswer
    if not found["is_valid"]:
        return TokenAnswer("token_invalid")
    if str(found.get("app_id")) != app_id:
        return TokenAnswer("wrong_app")
    scopes = found.get("scopes")
    if not isinstance(scopes, list):
        raise NoAnswer
    missing = tuple(name for name in PERMISSIONS if name not in scopes)
    if missing:
        return TokenAnswer("missing_permission", missing)
    ends = found.get("expires_at")
    return TokenAnswer("ok", expires_at=moment(ends), never_ends=type(ends) is int and ends == 0)


async def _account(graph: Graph, waba_id: str) -> dict[str, Any] | None:
    """None if this token does not reach it. Meta answers 100 for that, and also for a field that it
    has taken away: then it still shows the bare id, and nobody is blocked for our mistake."""
    try:
        return await graph.get(waba_id, {"fields": _ACCOUNT_FIELDS})
    except Refused as error:
        if meaning(error) == "no_access":
            return None
        if error.code == 100:
            try:
                await graph.get(waba_id, {"fields": "id"})
            except Refused as again:
                if again.code == 100:
                    return None
                raise
        raise


def _judged(account: dict[str, Any]) -> tuple[str, bool]:
    """The account, its business or the app is blocked, and whether a payment method is missing. The
    sum over all of them is not used: it also says `BLOCKED` for calls (F144)."""
    entities = items(part(account, "health_status").get("entities"))
    if not entities:
        raise NoAnswer
    payment = any(_codes(entity) & _PAYMENT for entity in entities)
    if any(
        _blocked(entity) and entity.get("entity_type") in ("WABA", "BUSINESS", "APP")
        for entity in entities
    ):
        gone = account.get("status") in ("DISABLED", "BANNED")
        return ("account_disabled" if gone else "account_restricted"), payment
    return "ok", payment


def _blocked(entity: dict[str, Any]) -> bool:
    """Not if all its reasons are among those that stop no message."""
    codes = _codes(entity)
    harmless = _PAYMENT | _BUSINESS_SETUP if entity.get("entity_type") == "BUSINESS" else _PAYMENT
    return entity.get("can_send_message") == "BLOCKED" and not (codes and codes <= harmless)


def _codes(entity: dict[str, Any]) -> set[int]:
    """0 stands for a reason without a readable number."""
    found = [error.get("error_code") for error in items(entity.get("errors"))]
    return {code if type(code) is int else 0 for code in found}


def _number(item: dict[str, Any]) -> Number | None:
    external_id = meta_id(item.get("id"))
    if external_id is None:
        return None
    status, platform = word(item.get("status")), word(item.get("host_platform"))
    registered = platform == "CLOUD_API" and status is not None and status not in _NOT_REGISTERED
    limit = item.get("whatsapp_business_manager_messaging_limit")
    quality = item.get("quality_rating")
    # One that is not registered yet cannot send, and its own step says so.
    held = registered and any(
        _blocked(entity) and entity.get("entity_type") == "PHONE_NUMBER"
        for entity in items(part(item, "health_status").get("entities"))
    )
    return Number(
        external_id=external_id,
        display_phone=words(item.get("display_phone_number"), 40),
        verified_name=words(item.get("verified_name"), 200),
        status=status,
        host_platform=platform,
        quality=quality if quality in ("GREEN", "YELLOW", "RED") else "UNKNOWN",
        people_limit=_LIMITS.get(limit) if isinstance(limit, str) else None,
        unlimited=limit == "TIER_UNLIMITED",
        registered=registered,
        blocked=status in _GONE or held,
    )
