"""Every kind of burst has exactly one stratum (DE-M1a FR-1107, SC-1101; sampling S)."""

from dataclasses import replace
from itertools import product

import pytest
from app.domain import labelling
from app.domain.moderation.label_frame import BurstFacts, stratum_of

NOTHING = BurstFacts(
    opens=False,
    mentions_team=False,
    continues_exchange=False,
    replies_to_moderator=False,
    only_acknowledgements=False,
    moderator_replied=False,
)


@pytest.mark.parametrize(
    ("facts", "stratum"),
    [
        ({"opens": True, "mentions_team": True}, "open_mention"),
        (
            {"opens": True, "continues_exchange": True, "replies_to_moderator": True},
            "open_exchange",
        ),
        ({"opens": True, "replies_to_moderator": True}, "open_reply"),
        ({"opens": True}, "open_rest"),
        ({"only_acknowledgements": True, "replies_to_moderator": True}, "declined_ack"),
        ({"moderator_replied": True}, "declined_replied"),
        ({}, "declined_rest"),
        # Two lines fit, and the first one wins.
        (
            {
                "opens": True,
                "mentions_team": True,
                "continues_exchange": True,
                "replies_to_moderator": True,
                "moderator_replied": True,
            },
            "open_mention",
        ),
        ({"opens": True, "moderator_replied": True}, "open_rest"),
        (
            {
                "only_acknowledgements": True,
                "replies_to_moderator": True,
                "moderator_replied": True,
            },
            "declined_ack",
        ),
        # R1: an acknowledgement never opens, so a mention in it puts it in no `open` stratum.
        (
            {
                "only_acknowledgements": True,
                "mentions_team": True,
                "replies_to_moderator": True,
            },
            "declined_ack",
        ),
    ],
)
def test_the_first_line_that_fits_wins(facts: dict[str, bool], stratum: str) -> None:
    assert stratum_of(replace(NOTHING, **facts)) == stratum


def test_every_combination_has_one_of_the_seven_and_the_half_follows_the_rules() -> None:
    codes = {
        half: {name for name, _ in strata}
        for half, strata in (("open", labelling.OPEN), ("declined", labelling.DECLINED))
    }
    seen = set()
    for values in product([False, True], repeat=6):
        facts = BurstFacts(*values)
        stratum = stratum_of(facts)
        assert stratum in codes["open" if facts.opens else "declined"]
        seen.add(stratum)
    # The two packages share no code, so this is what keeps their names the same.
    assert seen == codes["open"] | codes["declined"]
