"""What each of Meta's errors means (CM-M2 T1546; FR-1541, FR-1542, SC-1501; specs/023
contracts/sending.md E)."""

from __future__ import annotations

import pytest
from app.domain.communication.events import Rejected, Unknown
from app.providers.channels.whatsapp_cloud.errors import MEANINGS, follows, means
from app.providers.channels.whatsapp_cloud.send import refused

from tests.support.scripted_meta import examples

# The codes of Meta's page "WhatsApp error codes", as it was on 2026-12-29.
PAGE = {
    *(0, 1, 2, 3, 4, 10, 33, 100, 190, 200, 368, 80007, 130403, 130429, 130472, 130497, 131000),
    *(131005, 131008, 131009, 131016, 131021, 131026, 131030, 131031, 131032, 131037, 131042),
    *(131045, 131047, 131048, 131049, 131050, 131051, 131052, 131053, 131055, 131056, 131057),
    *(131063, 131064, 131066, 132000, 132001, 132005, 132007, 132012, 132015, 132016, 132018),
    *(132068, 132069, 133000, 133004, 133005, 133006, 133008, 133009, 133010, 133015, 133016),
    *(134011, 134100, 134101, 134102, 135000, 200005, 200006, 200007, 1752041, 2388012, 2388019),
    *(2388039, 2388040, 2388047, 2388072, 2388073, 2388091, 2388093, 2388103, 2388293, 2388299),
    *(2494100, 2593079, 2593085, 2593107, 2593108),
}
# E5: only registering a number gives them, and it has words of its own.
REGISTERING = {133000, 133005, 133006, 133008, 133009, 133015, 133016, 2494100}
# E7: nothing that this system asks can cause them. They would read "any other".
NOT_OURS = {
    131032,  # A test number of a kind that we do not use.
    131052,  # A customer's file that Meta could not take, told in the message itself.
    131066,  # The marketing messages API, from March 2027.
    200005, 200006, 200007,  # Template insights.
    1752041,  # Onboarding by a partner.
    2388012, 2388091, 2388093, 2388103,  # Moving a number.
    2388019, 2388039, 2388040, 2388047, 2388072, 2388073, 2388293, 2388299,  # Writing templates.
    2593079, 2593085,  # Moving an account.
    2593107, 2593108,  # Synchronising contacts and history.
}  # fmt: skip


def test_every_documented_code_is_known() -> None:
    assert PAGE - set(MEANINGS) == REGISTERING | NOT_OURS
    # And the other way round: from another page, or a range of Meta's.
    assert set(MEANINGS) - PAGE == {131062, *range(201, 300)}


def test_the_panel_knows_the_same_table() -> None:
    """E6. `MetaWordsTest` reads the same file."""
    assert {
        code: meaning for meaning, codes in examples("meanings").items() for code in codes
    } == MEANINGS


@pytest.mark.parametrize(
    ("codes", "waits", "seconds"),
    [((131056,), "PAIR_RATE", 64), ((4, 80007, 130429), "THROUGHPUT", 30),
     ((131048,), "THROUGHPUT", 3600)],
)  # fmt: skip
def test_too_fast_is_no_refusal(codes: tuple[int, ...], waits: str, seconds: int) -> None:
    for code in codes:
        outcome = refused(code)
        assert isinstance(outcome, Rejected)
        assert (outcome.code, outcome.waits, outcome.retry_after_s) == (str(code), waits, seconds)


@pytest.mark.parametrize("code", [2, 131016, 131057, 133004])
def test_a_fault_of_metas_is_tried_again(code: int) -> None:
    assert refused(code) == Rejected(str(code), retryable=True, provably_not_sent=True)


@pytest.mark.parametrize("code", [1, 131000])
def test_two_codes_prove_nothing(code: int) -> None:
    """E2."""
    assert refused(code) == Unknown(str(code))


def test_all_others_are_final() -> None:
    passing = {"pair", "too_fast", "limit", "temporary", "unknown"}
    final = [code for code, meaning in MEANINGS.items() if meaning not in passing]
    assert len(final) > 100
    for code in (*final, 999999, 131999):
        assert refused(code) == Rejected(str(code), provably_not_sent=True)


@pytest.mark.parametrize(
    ("code", "reason"),
    [
        (190, "ask_connection"),
        (250, "ask_connection"),
        (131031, "ask_connection"),
        (133010, "ask_connection"),
        (131048, "ask_connection"),
        (132001, "ask_templates"),
        (131063, "ask_templates"),
        (131042, "payment"),
        (134011, "payment"),
        (131047, None),
        (131026, None),
        (130429, None),
        (1, None),
        (999999, None),
    ],
)
def test_what_else_a_refusal_starts(code: int, reason: str | None) -> None:
    """E4: `follows` takes the code as it is stored, so a late status starts the same."""
    assert follows(str(code)) == reason


@pytest.mark.parametrize("word", ["timeout", "no_answer", "", "-1", "1.5", "190 "])
def test_a_word_of_ours_is_no_code(word: str) -> None:
    assert follows(word) is None


def test_an_unknown_code() -> None:
    assert means(424242) == "other"
