"""The rules at the moment a reply leaves (CM-M1-A5; FR-1214, FR-1222…FR-1225; specs/020
contracts/messaging-policy.md, contracts/messaging-core.md N1).

Amended by CM-M2 (2026-12-30), 023 Send R: `policy_v2` is asked, so a template has the category of
its purpose, and a decision has more facts."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from app.domain.communication.events import Rejected
from app.domain.communication.policy import SendFactsV2

from tests.communication.conftest import World

APP = Path(__file__).resolve().parents[2] / "app"
HOUR = timedelta(hours=1)


def _consent(world: World, action: str, *purposes: str) -> None:
    contact = world.one("SELECT max(id) FROM contacts")
    for purpose in purposes:
        world.call(
            "record_consent(:t, :k, :a, :p, :action, 'form', 'form:1', now())",
            k=contact, a=world.account, p=purpose, action=action,
        )  # fmt: skip


def _decision(world: World) -> Any:
    return world.rows("SELECT * FROM policy_decisions ORDER BY id DESC LIMIT 1")[0]


def _try(world: World, **kwargs: Any) -> tuple[str, list[str]]:
    """Requests a reply and lets it leave: the verdict and its rules."""
    calls = len(world.channel.calls)
    if kwargs.get("kind") == "template":
        marketing = kwargs.get("purpose") == "marketing"
        kwargs["template"] = world.template("marketing" if marketing else "utility")
    reply = world.reply(**kwargs)
    world.send(reply)
    decision, row = _decision(world), world.outbound(reply)
    assert decision.outbound_message_id == reply
    allowed = decision.verdict == "allow"
    # Core N1, FR-1214: the channel is called after an allow, and only then.
    assert len(world.channel.calls) == calls + allowed
    assert row.send_state == ("accepted" if allowed else "blocked")
    assert row.error_code == (None if allowed else decision.rule_codes[0])
    assert (row.finished_at is not None) and row.attempts == int(allowed)
    return decision.verdict, list(decision.rule_codes)


def test_an_answer_within_the_24_hours_needs_no_consent(world: World) -> None:
    """EC-3, the operator's words of 2026-12-26."""
    world.write(ago=timedelta(hours=23, minutes=59))
    assert _try(world) == ("allow", [])
    assert world.count("contact_consents") == 0


def test_after_24_hours_a_template_is_offered(world: World) -> None:
    world.write(ago=timedelta(hours=24, seconds=2))
    assert _try(world) == ("template_required", ["WINDOW"])
    # The follow-up of their own request needs no recorded consent.
    assert _try(world, kind="template") == ("allow", [])
    assert _try(world, kind="template", purpose="utility") == ("deny", ["OPT_IN"])
    assert _try(world, kind="template", purpose="marketing") == ("deny", ["OPT_IN"])
    assert world.count("contact_consents") == 0

    _consent(world, "opt_in", "utility")
    assert _try(world, kind="template", purpose="utility") == ("allow", [])
    assert _try(world, kind="template", purpose="marketing") == ("deny", ["OPT_IN"])
    _consent(world, "opt_in", "marketing")
    assert _try(world, kind="template", purpose="marketing") == ("allow", [])


def test_a_conversation_the_customer_never_wrote_in(world: World) -> None:
    """Only a later milestone can start one. The rule is ready for it."""
    world.write(ago=48 * HOUR)
    world.rows("DELETE FROM conversation_events")
    world.rows("DELETE FROM messages")
    assert _try(world, kind="template") == ("deny", ["OPT_IN"])


def test_sending_is_off_until_somebody_switches_it_on(world: World) -> None:
    world.write()
    waiting = world.reply()
    world.rows("UPDATE channel_accounts SET sending_enabled = false")
    world.send(waiting)
    assert world.outbound(waiting).send_state == "blocked"
    assert _decision(world).rule_codes == ["ACCOUNT"]
    # A new account starts like that.
    default = world.one("""
        SELECT column_default FROM information_schema.columns
        WHERE table_name = 'channel_accounts' AND column_name = 'sending_enabled'
    """)
    assert default == "false"


@pytest.mark.parametrize("status", ["paused", "restricted", "disconnected"])
def test_an_account_that_is_not_active(world: World, status: str) -> None:
    world.write()
    world.rows("UPDATE channel_accounts SET status = :s", s=status)
    assert _try(world) == ("deny", ["ACCOUNT"])


@pytest.mark.parametrize("origin", ["ai_auto", "workflow", "broadcast", "auto_fixed"])
def test_nothing_automatic_leaves_in_this_milestone(world: World, origin: str) -> None:
    """FR-1225."""
    world.write()
    _consent(world, "opt_in", "service", "utility", "marketing")
    assert _try(world, origin=origin) == ("deny", ["AI_MODE"])


def test_a_refused_purpose(world: World) -> None:
    world.write()
    _consent(world, "opt_out", "marketing")
    assert _try(world, kind="template", purpose="marketing") == ("deny", ["OPT_OUT", "OPT_IN"])
    assert _try(world, kind="template", purpose="service") == ("allow", [])


def test_a_decision_holds_its_facts_and_no_text(world: World) -> None:
    """FR-1223, F1, F2."""
    world.write("a secret question", name="Sara")
    world.send(world.reply("a secret answer"))
    decision = _decision(world)
    assert decision.policy_version == "policy_v2"
    assert set(decision.facts) == set(SendFactsV2.__dataclass_fields__)
    kept = str(decision.facts)
    for private in ("secret", "Sara", *world.person.values(), world.external_id):
        assert private not in kept
    for value in decision.facts.values():
        assert value is None or isinstance(value, bool | int) or re.fullmatch(r"[A-Za-z_]+", value)


def test_every_try_asks_again_with_fresh_facts(world: World) -> None:
    """O5: a stop between two tries."""
    world.write()
    world.channel.outcomes = [Rejected("busy", True, True)]
    reply = world.reply()
    world.send(reply)
    world.write("stop all")
    world.age("outbound_messages", reply, not_before=60)
    world.send(reply)
    verdicts = [
        row.verdict for row in world.rows("SELECT verdict FROM policy_decisions ORDER BY id")
    ]
    assert verdicts == ["allow", "deny"]
    assert world.outbound(reply).send_state == "blocked"
    assert len(world.channel.calls) == 1


@pytest.mark.parametrize(
    ("call", "place", "taken"),
    [
        ("adapter.send(", "sending.py", "return Taken("),
        ("adapter.upload_media(", "reply_files.py", "return _Taken("),
    ],
)
def test_one_place_calls_a_channel(call: str, place: str, taken: str) -> None:
    """O7: `.send(` on an adapter appears once, after the decision. 023 N1: and so does an
    upload."""
    callers = [
        path.relative_to(APP).as_posix() for path in APP.rglob("*.py") if call in path.read_text()
    ]
    assert callers == [f"application/communication/{place}"]
    source = (APP / callers[0]).read_text()
    assert source.count(call) == source.count(taken) == source.count("may_leave(conn") == 1
    # The only thing that carries an adapter to it is made after `allow`.
    assert source.index("may_leave(conn") < source.index(taken)


def test_only_an_allow_lets_a_reply_leave() -> None:
    source = (APP / "application/communication/rules.py").read_text()
    body = source[source.index("def may_leave(") : source.index("def finish(")]
    assert body.index('if verdict.answer == "allow":') < body.index("return facts")
    assert body.count("return facts") == body.count("return None") == body.count("return ") / 2
