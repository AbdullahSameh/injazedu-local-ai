"""`policy_v1`: may this reply leave now? (CM-M1-E2; specs/020 contracts/messaging-policy.md F, R
and V.) The same facts always give the same answer. A changed rule is a new version (V5).

What Meta requires: the 24 hours (WINDOW), a permission before writing to someone (OPT_IN) and
respect for every stop (OPT_OUT). Within the 24 hours an agent's reply needs no permission, and
after them a customer's own message is enough for a follow-up of their request (EC-3).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

VERSION = "policy_v1"

Rule = Literal["ACCOUNT", "OPT_OUT", "AI_MODE", "OPT_IN", "WINDOW"]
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
