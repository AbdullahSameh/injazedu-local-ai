"""`policy_v2` (CM-M2 T1544; FR-1544…FR-1546, SC-1505; specs/023 contracts/sending.md R). Pure: no
database and no clock. `policy_v1` keeps its own tests and its hash
(`tests/communication/test_policy.py`)."""

from __future__ import annotations

import hashlib
from dataclasses import fields, replace
from itertools import product
from typing import Any

import pytest
from app.domain.communication.policy import (
    OTHER_ACCOUNT,
    REPLACED,
    VERSION,
    VERSION_2,
    SendFacts,
    SendFactsV2,
    Verdict,
    decide,
    decide_v2,
)

# An agent's answer inside the 24 hours, through an account that Meta has confirmed.
REPLY = SendFactsV2(
    provider="whatsapp_cloud",
    account_status="active",
    sending_enabled=True,
    kind="text",
    origin="agent",
    purpose="service",
    window_open=True,
    customer_wrote=True,
    account_usable=True,
)
TEMPLATE = replace(
    REPLY, kind="template", window_open=False, template_status="APPROVED",
    template_category="utility", template_fits=True,
)  # fmt: skip
ALLOW = Verdict("allow", ())


def _with(facts: SendFactsV2, **changed: Any) -> Verdict:
    return decide_v2(replace(facts, **changed))


def test_a_plain_answer_and_a_plain_template_leave() -> None:
    assert decide_v2(REPLY) == decide_v2(TEMPLATE) == ALLOW


# --- P14 ---


@pytest.mark.parametrize(
    "changed", [{"account_status": "paused"}, {"sending_enabled": False}, {"account_usable": False}]
)
def test_an_account_that_is_not_ready_here(changed: dict[str, Any]) -> None:
    assert _with(REPLY, **changed) == Verdict("deny", ("ACCOUNT",))


def test_what_meta_blocks_has_a_word_of_its_own() -> None:
    assert _with(REPLY, meta_blocked=True) == Verdict("deny", ("META_BLOCKED",))
    both = _with(REPLY, meta_blocked=True, account_status="paused")
    assert both == Verdict("deny", ("ACCOUNT", "META_BLOCKED"))


# --- P2 ---


@pytest.mark.parametrize(
    "status",
    ["PENDING", "REJECTED", "PAUSED", "DISABLED", "DELETED", "ARCHIVED", "approved", None,
     REPLACED, OTHER_ACCOUNT],
)  # fmt: skip
def test_only_an_approved_template_leaves(status: str | None) -> None:
    assert _with(TEMPLATE, template_status=status) == Verdict("deny", ("TEMPLATE_VALID",))


def test_a_template_needs_its_values() -> None:
    assert _with(TEMPLATE, template_fits=False) == Verdict("deny", ("TEMPLATE_VALID",))


# --- P3, R4 ---


@pytest.mark.parametrize(
    ("category", "purposes"),
    [
        ("utility", {"service", "utility"}),
        ("free_service", {"service", "utility"}),
        ("marketing", {"marketing"}),
        ("authentication", set()),
        ("other", set()),
        (None, set()),
    ],
)
def test_a_template_for_its_purpose(category: str | None, purposes: set[str]) -> None:
    for purpose in ("service", "utility", "marketing"):
        verdict = _with(TEMPLATE, template_category=category, purpose=purpose, opted_in=True)
        assert verdict == (
            ALLOW if purpose in purposes else Verdict("deny", ("TEMPLATE_PURPOSE",))
        ), purpose


# --- P9 ---


def test_a_number_with_low_quality_sends_no_marketing() -> None:
    marketing = replace(TEMPLATE, template_category="marketing", purpose="marketing", opted_in=True)
    assert _with(marketing, quality="RED") == Verdict("deny", ("QUALITY",))
    for quality in ("GREEN", "YELLOW", "UNKNOWN", None):
        assert _with(marketing, quality=quality) == ALLOW
    assert _with(TEMPLATE, quality="RED") == _with(REPLY, quality="RED") == ALLOW


# --- P8 ---


@pytest.mark.parametrize(
    ("changed", "answer"),
    [
        ({"people_limit": 250, "people_24h": 249}, ALLOW),
        ({"people_limit": 250, "people_24h": 250}, Verdict("defer", ("PORTFOLIO_LIMIT",))),
        ({"people_limit": 250, "people_24h": 900}, Verdict("defer", ("PORTFOLIO_LIMIT",))),
        ({"people_limit": 0}, Verdict("defer", ("PORTFOLIO_LIMIT",))),
        # Somebody who was written to today already takes no second place.
        ({"people_limit": 250, "people_24h": 250, "person_counted": True}, ALLOW),
        ({"people_limit": 250, "people_24h": 250, "window_open": True}, ALLOW),
        # R6: nobody has told us.
        ({"people_limit": None, "people_24h": 10**6}, ALLOW),
    ],
)
def test_how_many_people_may_be_written_to_first(changed: dict[str, Any], answer: Verdict) -> None:
    assert _with(TEMPLATE, **changed) == answer


# --- P6 ---


def test_how_much_one_person_gets_at_once() -> None:
    assert _with(REPLY, sent_270s=44) == ALLOW
    assert _with(REPLY, sent_270s=45) == Verdict("defer", ("PAIR_RATE",))


# --- R3 ---


def test_a_no_beats_a_wait() -> None:
    waits = replace(TEMPLATE, sent_270s=45, people_limit=1, people_24h=1)
    assert decide_v2(waits) == Verdict("defer", ("PORTFOLIO_LIMIT", "PAIR_RATE"))
    refused = _with(waits, sending_enabled=False)
    assert refused == Verdict("deny", ("ACCOUNT", "PORTFOLIO_LIMIT", "PAIR_RATE"))


def test_nobody_waits_for_ever() -> None:
    assert _with(REPLY, sent_270s=45, waited_out=True) == Verdict("deny", ("PAIR_RATE",))
    assert _with(REPLY, waited_out=True) == ALLOW


def test_only_the_window_offers_a_template() -> None:
    closed = replace(REPLY, window_open=False)
    assert decide_v2(closed) == Verdict("template_required", ("WINDOW",))
    # What could only wait does not hide it.
    late = _with(closed, people_limit=1, people_24h=1)
    assert late == Verdict("template_required", ("WINDOW", "PORTFOLIO_LIMIT"))
    assert _with(closed, provider="messenger").answer == "deny"
    assert _with(closed, meta_blocked=True) == Verdict("deny", ("META_BLOCKED", "WINDOW"))


def test_the_order_in_which_an_agent_reads_them() -> None:
    everything = SendFactsV2(
        provider="whatsapp_cloud", account_status="paused", sending_enabled=False, kind="template",
        origin="ai_auto", purpose="marketing", window_open=False, stopped=True, meta_blocked=True,
        template_status="PAUSED", template_category="utility", quality="RED", sent_270s=99,
        people_limit=1, people_24h=1,
    )  # fmt: skip
    assert decide_v2(everything).rules == (
        "ACCOUNT", "META_BLOCKED", "OPT_OUT", "AI_MODE", "TEMPLATE_VALID", "TEMPLATE_PURPOSE",
        "OPT_IN", "QUALITY", "PORTFOLIO_LIMIT", "PAIR_RATE",
    )  # fmt: skip
    free = replace(everything, kind="text")
    assert decide_v2(free).rules == (
        "ACCOUNT", "META_BLOCKED", "OPT_OUT", "AI_MODE", "QUALITY", "WINDOW", "PORTFOLIO_LIMIT",
        "PAIR_RATE",
    )  # fmt: skip


# --- V ---

YES_NO = (False, True)
OLD = (
    ("whatsapp_cloud", "messenger"), ("active", "paused"), YES_NO, ("text", "media", "template"),
    ("agent", "ai_auto", "system"), ("service", "utility", "marketing"),
    YES_NO, YES_NO, YES_NO, YES_NO, YES_NO, YES_NO, (0, 1), YES_NO, YES_NO,
)  # fmt: skip


def test_what_did_not_change_answers_as_policy_v1() -> None:
    """P1, P4, P5, P13 and P14, wherever the new rules have nothing to say."""
    for values in product(*OLD):
        before = SendFacts(*values)  # type: ignore[arg-type]
        category = "marketing" if before.purpose == "marketing" else "utility"
        after = SendFactsV2(
            *values, account_usable=True, template_status="APPROVED",  # type: ignore[arg-type]
            template_category=category, template_fits=True,
        )  # fmt: skip
        assert decide_v2(after) == decide(before), before


def test_the_answers_of_policy_v2_are_pinned() -> None:
    """V5: another wording of a rule is `policy_v3`. If this fails, do not change the hash."""
    digest = hashlib.sha256()
    new = product(
        ("text", "template"), ("service", "marketing"), YES_NO, YES_NO, YES_NO,
        ("APPROVED", "PAUSED"), ("utility", "marketing", "free_service", "other"), YES_NO,
        ("GREEN", "RED", None), (44, 45), ((None, 9), (9, 8), (9, 9)), YES_NO, YES_NO,
    )  # fmt: skip
    for (
        kind, purpose, window, usable, blocked, status, category, fits, quality, sent, limit,
        counted, waited,
    ) in new:  # fmt: skip
        verdict = _with(
            REPLY, kind=kind, purpose=purpose, window_open=window, account_usable=usable,
            meta_blocked=blocked, template_status=status, template_category=category,
            template_fits=fits, quality=quality, sent_270s=sent, people_limit=limit[0],
            people_24h=limit[1], person_counted=counted, waited_out=waited,
        )  # fmt: skip
        assert (verdict.answer == "allow") == (verdict.rules == ())
        digest.update(f"{verdict.answer}:{','.join(verdict.rules)};".encode())
    assert (VERSION, VERSION_2) == ("policy_v1", "policy_v2")
    assert digest.hexdigest() == (
        "c1ddc0ab1c77902ef374166e61bd9e29a192d56a031e6f799252111d8988b36b"
    )


def test_a_fact_is_no_text_of_anybody() -> None:
    """F2: codes, numbers and yes or no."""
    kinds = {field.type for field in fields(SendFactsV2)}
    assert kinds == {"str", "bool", "int", "str | None", "int | None"}
