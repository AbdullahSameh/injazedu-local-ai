"""May this reply leave now? (CM-M1-E2; specs/020 contracts/messaging-policy.md F, R and V.)

The same facts always give the same answer. A changed rule is a new version (V5): `policy_v1` stays
for the decisions that name it, and `policy_v2` (CM-M2; specs/023 contracts/sending.md R) is asked.

What Meta requires: the 24 hours (WINDOW), a permission before writing to someone (OPT_IN) and
respect for every stop (OPT_OUT). Within the 24 hours an agent's reply needs no permission, and
after them a customer's own message is enough for a follow-up of their request (EC-3).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

VERSION = "policy_v1"

Rule = Literal[
    "ACCOUNT", "OPT_OUT", "AI_MODE", "OPT_IN", "WINDOW",
    # `policy_v2`. `META_BLOCKED` is P14 too, with a sentence of its own.
    "META_BLOCKED", "TEMPLATE_VALID", "TEMPLATE_PURPOSE", "QUALITY", "PORTFOLIO_LIMIT", "PAIR_RATE",
]  # fmt: skip
Answer = Literal["allow", "deny", "template_required", "defer"]


@dataclass(frozen=True)
class SendFacts:
    """F1: everything the rules may know, and what `policy_decisions.facts` keeps. No text, name,
    address or provider's number (F2)."""

    provider: str
    account_status: str
    sending_enabled: bool
    kind: str
    origin: str
    purpose: str
    window_open: bool
    customer_wrote: bool = False
    opted_in: bool = False
    opted_out: bool = False
    stopped: bool = False
    wrote_since_stop: bool = False
    confirmations_since_stop: int = 0
    # DE-M6 and CM-M4 supply these two. Until then nothing automatic can leave (FR-1225).
    automation_on: bool = False
    fixed_message_on: bool = False


@dataclass(frozen=True)
class Verdict:
    answer: Answer
    rules: tuple[Rule, ...]


def decide(facts: SendFacts) -> Verdict:
    """V1, V2: every rule is asked, and the first in this order is what an agent reads."""
    checks: tuple[tuple[Rule, bool], ...] = (
        ("ACCOUNT", facts.account_status == "active" and facts.sending_enabled),
        ("OPT_OUT", _opt_out(facts)),
        ("AI_MODE", _ai_mode(facts)),
        ("OPT_IN", _opt_in(facts)),
        ("WINDOW", facts.kind == "template" or facts.window_open),
    )
    failed = tuple(rule for rule, passed in checks if not passed)
    if not failed:
        return Verdict("allow", ())
    if failed == ("WINDOW",) and facts.provider == "whatsapp_cloud":
        return Verdict("template_required", failed)
    return Verdict("deny", failed)


def _opt_out(facts: SendFacts) -> bool:
    """R2 (EC-2)."""
    if not facts.stopped:
        return not facts.opted_out
    if facts.origin == "system":
        return facts.window_open and facts.confirmations_since_stop == 0
    return facts.origin == "agent" and facts.kind != "template" and facts.wrote_since_stop


def _ai_mode(facts: SendFacts) -> bool:
    """R3."""
    if facts.origin in ("ai_auto", "workflow", "broadcast"):
        return facts.automation_on
    if facts.origin == "auto_fixed":
        return facts.fixed_message_on
    return facts.origin in ("agent", "system")


def _opt_in(facts: SendFacts) -> bool:
    """R4 (EC-3): templates only."""
    if facts.kind != "template" or facts.opted_in:
        return True
    if facts.purpose == "marketing":
        return False
    return facts.window_open or (facts.purpose == "service" and facts.customer_wrote)


# --- `policy_v2` ---

VERSION_2 = "policy_v2"

# P6 (D-CM-56). WhatsApp takes 45 messages to one person at once, and then one every 6 seconds.
MOST_TO_ONE_PERSON = 45
ONE_PERSON_S = 270
WAITING_RULES: frozenset[Rule] = frozenset({"PORTFOLIO_LIMIT", "PAIR_RATE"})
# What the sender writes for a template that is not the one to use, whatever Meta says of it.
REPLACED = "REPLACED"
OTHER_ACCOUNT = "OTHER_ACCOUNT"


@dataclass(frozen=True)
class SendFactsV2(SendFacts):
    """R1. What Meta has not said is None, and never refuses and never waits (R6)."""

    account_usable: bool = False
    meta_blocked: bool = False
    template_status: str | None = None
    template_category: str | None = None
    template_fits: bool = False
    quality: str | None = None
    sent_270s: int = 0
    people_limit: int | None = None
    people_24h: int = 0
    person_counted: bool = False
    # It has waited for 24 hours, so there is no more waiting (D3).
    waited_out: bool = False


def decide_v2(facts: SendFactsV2) -> Verdict:
    """R2, R3. What can only wait stands last, so an agent reads a "no" first."""
    active = facts.account_status == "active" and facts.sending_enabled
    checks: tuple[tuple[Rule, bool], ...] = (
        ("ACCOUNT", active and facts.account_usable),
        ("META_BLOCKED", not facts.meta_blocked),
        ("OPT_OUT", _opt_out(facts)),
        ("AI_MODE", _ai_mode(facts)),
        ("TEMPLATE_VALID", _template_valid(facts)),
        ("TEMPLATE_PURPOSE", _template_purpose(facts)),
        ("OPT_IN", _opt_in(facts)),
        ("QUALITY", facts.purpose != "marketing" or facts.quality != "RED"),
        ("WINDOW", facts.kind == "template" or facts.window_open),
        ("PORTFOLIO_LIMIT", _portfolio_limit(facts)),
        ("PAIR_RATE", facts.sent_270s < MOST_TO_ONE_PERSON),
    )
    failed = tuple(rule for rule, passed in checks if not passed)
    if not failed:
        return Verdict("allow", ())
    final = [rule for rule in failed if rule not in WAITING_RULES]
    if not final:
        return Verdict("deny" if facts.waited_out else "defer", failed)
    if final == ["WINDOW"] and facts.provider == "whatsapp_cloud":
        return Verdict("template_required", failed)
    return Verdict("deny", failed)


def _template_valid(facts: SendFactsV2) -> bool:
    """P2."""
    return facts.kind != "template" or (
        facts.template_status == "APPROVED" and facts.template_fits
    )


def _template_purpose(facts: SendFactsV2) -> bool:
    """P3, R4. Marketing is only what Meta calls so, and nothing else is."""
    if facts.kind != "template":
        return True
    if facts.template_category == "marketing" or facts.purpose == "marketing":
        return facts.template_category == facts.purpose
    return facts.template_category in ("utility", "free_service")


def _portfolio_limit(facts: SendFactsV2) -> bool:
    """P8: how many different people may be written to first."""
    return (
        facts.window_open
        or facts.person_counted
        or facts.people_limit is None
        or facts.people_24h < facts.people_limit
    )
