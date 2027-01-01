"""What follows each outcome of a send (FR-1215, FR-1216; specs/020 contracts/messaging-core.md
O4). Pure."""

from __future__ import annotations

import pytest
from app.domain.communication.events import (
    Accepted,
    Address,
    InboundMessage,
    Rejected,
    SendRequest,
    StatusUpdate,
    Unknown,
    clean_code,
)
from app.domain.communication.sending import NextStep, after

AGAIN = Rejected("busy", retryable=True, provably_not_sent=True)


@pytest.mark.parametrize(("attempts", "pause"), [(1, 10), (2, 30), (3, 60), (4, 120)])
def test_a_proven_failure_waits_longer_each_time(attempts: int, pause: int) -> None:
    assert after(AGAIN, attempts) == NextStep("queued", "busy", pause)


@pytest.mark.parametrize("attempts", [5, 6])
def test_the_fifth_attempt_is_the_last(attempts: int) -> None:
    assert after(AGAIN, attempts) == NextStep("rejected", "busy")


@pytest.mark.parametrize(
    "outcome",
    [
        Rejected("bad"),
        Rejected("bad", retryable=True),
        Rejected("bad", provably_not_sent=True),
    ],
)
def test_without_both_flags_there_is_no_other_try(outcome: Rejected) -> None:
    assert after(outcome, 1) == NextStep("rejected", "bad")


def test_an_unknown_outcome_is_never_tried_again() -> None:
    for attempts in range(1, 7):
        assert after(Unknown("timeout"), attempts) == NextStep("unknown", "timeout")


@pytest.mark.parametrize("attempts", [1, 5, 60])
def test_waiting_for_a_limit_is_no_try(attempts: int) -> None:
    """CM-M2, 023 contracts/sending.md D1: so it never runs out of tries."""
    pair = Rejected("131056", provably_not_sent=True, retry_after_s=64, waits="PAIR_RATE")
    assert after(pair, attempts) == NextStep("queued", "131056", 64, "PAIR_RATE")
    number = Rejected("130429", provably_not_sent=True, waits="THROUGHPUT")
    assert after(number, attempts) == NextStep("queued", "130429", 10, "THROUGHPUT")


def test_the_providers_pause_counts_when_it_is_longer() -> None:
    assert after(Rejected("busy", True, True, retry_after_s=90), 1).pause_s == 90
    assert after(Rejected("busy", True, True, retry_after_s=1), 1).pause_s == 10


@pytest.mark.parametrize("code", ["131047", "rate_limit", "E.1:2-3", None])
def test_a_code_is_kept(code: str | None) -> None:
    assert clean_code(code) == code


@pytest.mark.parametrize("text", ["Message to +966500000000 failed", "", "x" * 65, "خطأ", "a\nb"])
def test_a_sentence_never_passes_as_a_code(text: str) -> None:
    assert clean_code(text) == "other"
    assert after(Unknown(text), 1).error_code == "other"
    assert after(Rejected(text), 1).error_code == "other"


def test_no_repr_shows_a_person_or_their_words() -> None:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    person = (Address("phone", "secret-value"),)
    for item in (
        InboundMessage(
            "a", "secret-value", now, person, "text", "secret-value", "secret-value",
            reply_to="secret-value",
        ),
        StatusUpdate("a", "secret-value", "sent", now),
        SendRequest(1, person, "secret-value", reply_to="secret-value"),
        Accepted("secret-value"),
    ):  # fmt: skip
        assert "secret-value" not in repr(item)
