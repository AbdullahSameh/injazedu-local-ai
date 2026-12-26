"""`policy_v1` (CM-M1-A5; FR-1222, FR-1225, SC-1205; specs/020 contracts/messaging-policy.md F, R
and V). Pure: no database and no clock."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from itertools import product
from typing import Any

import pytest
from app.domain.communication.policy import VERSION, SendFacts, Verdict, decide

# An agent's answer inside the 24 hours to a customer nobody ever asked for a consent.
REPLY = SendFacts(
    provider="whatsapp_cloud",
    account_status="active",
    sending_enabled=True,
    kind="text",
    origin="agent",
    purpose="service",
    window_open=True,
    customer_wrote=True,
)
ALLOW = Verdict("allow", ())


def _rules(**changed: Any) -> tuple[str, ...]:
    return decide(replace(REPLY, **changed)).rules


def test_an_agent_replies_freely_within_the_24_hours() -> None:
    """EC-3: no consent is asked, recorded or needed."""
    assert decide(REPLY) == ALLOW
    assert decide(replace(REPLY, kind="media")) == ALLOW


# --- P14 ACCOUNT ---


@pytest.mark.parametrize("status", ["paused", "restricted", "disconnected"])
def test_an_account_that_is_not_active_sends_nothing(status: str) -> None:
    assert decide(replace(REPLY, account_status=status)) == Verdict("deny", ("ACCOUNT",))


def test_an_account_whose_sending_is_off_sends_nothing() -> None:
    assert decide(replace(REPLY, sending_enabled=False)) == Verdict("deny", ("ACCOUNT",))


# --- P1 WINDOW ---


@pytest.mark.parametrize(
    ("provider", "answer"),
    [
        ("whatsapp_cloud", "template_required"),
        ("messenger", "deny"),
        ("instagram", "deny"),
        ("telegram_bot", "deny"),
    ],
)
def test_a_free_reply_needs_the_window_and_only_whatsapp_offers_a_template(
    provider: str, answer: str
) -> None:
    closed = decide(replace(REPLY, provider=provider, window_open=False))
    assert closed == Verdict(answer, ("WINDOW",))  # type: ignore[arg-type]
    assert decide(replace(REPLY, provider=provider)) == ALLOW


def test_a_template_is_offered_only_when_the_window_is_the_only_reason() -> None:
    verdict = decide(replace(REPLY, window_open=False, sending_enabled=False))
    assert verdict == Verdict("deny", ("ACCOUNT", "WINDOW"))


# --- P4 OPT_IN, as the operator changed EC-3 ---


@pytest.mark.parametrize(
    ("purpose", "window_open", "customer_wrote", "opted_in", "allowed"),
    [
        # Inside the window a template about anything but marketing needs nothing.
        ("service", True, True, False, True),
        ("service", True, False, False, True),
        ("utility", True, True, False, True),
        # After it, the customer's own message is enough for a follow-up of their request.
        ("service", False, True, False, True),
        ("service", False, False, False, False),
        ("service", False, False, True, True),
        # Any other notice needs an agreement, even for a customer who wrote.
        ("utility", False, True, False, False),
        ("utility", False, False, True, True),
        # Marketing always needs its own.
        ("marketing", True, True, False, False),
        ("marketing", False, True, False, False),
        ("marketing", True, False, True, True),
        ("marketing", False, False, True, True),
    ],
)
def test_who_may_get_a_template(
    purpose: str, window_open: bool, customer_wrote: bool, opted_in: bool, allowed: bool
) -> None:
    verdict = decide(
        replace(
            REPLY,
            kind="template",
            purpose=purpose,
            window_open=window_open,
            customer_wrote=customer_wrote,
            opted_in=opted_in,
        )
    )
    assert verdict == (ALLOW if allowed else Verdict("deny", ("OPT_IN",)))


@pytest.mark.parametrize("purpose", ["service", "utility", "marketing"])
def test_a_free_reply_never_needs_an_opt_in(purpose: str) -> None:
    assert _rules(purpose=purpose, customer_wrote=False) == ()


# --- P5 OPT_OUT ---

STOPPED = replace(REPLY, stopped=True, opted_out=True)


def test_after_a_stop_nothing_leaves_until_the_customer_writes_again() -> None:
    for kind, origin, purpose in product(
        ("text", "media", "template"),
        ("agent", "auto_fixed", "ai_auto", "workflow", "broadcast"),
        ("service", "utility", "marketing"),
    ):
        facts = replace(
            STOPPED, kind=kind, origin=origin, purpose=purpose, automation_on=True,
            fixed_message_on=True, opted_in=False,
        )  # fmt: skip
        assert "OPT_OUT" in decide(facts).rules, (kind, origin, purpose)


@pytest.mark.parametrize("kind", ["text", "media"])
def test_once_the_customer_writes_again_a_person_may_reply(kind: str) -> None:
    again = replace(STOPPED, wrote_since_stop=True, kind=kind)
    assert decide(again) == ALLOW
    # Inside the 24 hours only.
    assert decide(replace(again, window_open=False)).rules == ("WINDOW",)


@pytest.mark.parametrize("origin", ["auto_fixed", "ai_auto", "workflow", "broadcast"])
def test_a_new_message_brings_back_nothing_automatic(origin: str) -> None:
    facts = replace(
        STOPPED, wrote_since_stop=True, origin=origin, automation_on=True, fixed_message_on=True
    )
    assert decide(facts) == Verdict("deny", ("OPT_OUT",))


def test_a_new_message_brings_back_no_template() -> None:
    facts = replace(STOPPED, wrote_since_stop=True, kind="template")
    assert "OPT_OUT" in decide(facts).rules


def test_one_confirmation_of_the_stop_and_no_second() -> None:
    confirmation = replace(STOPPED, origin="system")
    assert decide(confirmation) == ALLOW
    assert decide(replace(confirmation, confirmations_since_stop=1)).rules == ("OPT_OUT",)
    assert decide(replace(confirmation, window_open=False)).rules == ("OPT_OUT", "WINDOW")


def test_a_refusal_of_one_purpose_leaves_the_others() -> None:
    template = replace(REPLY, kind="template", opted_out=True, purpose="marketing")
    assert decide(template).rules == ("OPT_OUT", "OPT_IN")
    assert decide(replace(template, opted_out=False, purpose="service")) == ALLOW


# --- P13 AI_MODE ---


@pytest.mark.parametrize("origin", ["ai_auto", "workflow", "broadcast"])
def test_automation_needs_its_switch(origin: str) -> None:
    assert _rules(origin=origin) == ("AI_MODE",)
    assert _rules(origin=origin, fixed_message_on=True) == ("AI_MODE",)
    assert _rules(origin=origin, automation_on=True) == ()


def test_a_fixed_message_needs_its_own_switch() -> None:
    assert _rules(origin="auto_fixed") == ("AI_MODE",)
    assert _rules(origin="auto_fixed", automation_on=True) == ("AI_MODE",)
    assert _rules(origin="auto_fixed", fixed_message_on=True) == ()


def test_an_origin_nobody_knows_is_refused() -> None:
    assert _rules(origin="something_new") == ("AI_MODE",)


# --- V ---


def test_every_failed_rule_is_named_in_the_order_an_agent_reads() -> None:
    facts = replace(
        REPLY, account_status="paused", stopped=True, origin="ai_auto", kind="template",
        purpose="marketing", window_open=False,
    )  # fmt: skip
    assert decide(facts).rules == ("ACCOUNT", "OPT_OUT", "AI_MODE", "OPT_IN")
    assert decide(replace(facts, kind="text")).rules == (
        "ACCOUNT", "OPT_OUT", "AI_MODE", "WINDOW",
    )  # fmt: skip


def test_the_answers_of_policy_v1_are_pinned() -> None:
    """V5: another wording of a rule is `policy_v2`. If this fails, do not change the hash: give
    the changed rules a new version."""
    digest = hashlib.sha256()
    yes_no = (False, True)
    for values in product(
        ("whatsapp_cloud", "messenger"), ("active", "paused"), yes_no,
        ("text", "media", "template"),
        ("agent", "auto_fixed", "ai_auto", "workflow", "broadcast", "system"),
        ("service", "utility", "marketing"),
        yes_no, yes_no, yes_no, yes_no, yes_no, yes_no, (0, 1), yes_no, yes_no,
    ):  # fmt: skip
        verdict = decide(SendFacts(*values))  # type: ignore[arg-type]
        assert (verdict.answer == "allow") == (verdict.rules == ())
        digest.update(f"{verdict.answer}:{','.join(verdict.rules)};".encode())
    assert VERSION == "policy_v1"
    assert digest.hexdigest() == (
        "40bee2872097f88c9d1775442c0ec78e5272bed630cdb59c5c3188650301db07"
    )
