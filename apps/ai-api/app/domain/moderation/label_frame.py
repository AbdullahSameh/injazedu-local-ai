"""Which stratum a burst belongs to (DE-M1a FR-1107;
`specs/019-de-m1a-labelling/contracts/sampling.md` S).

Pure: no I/O, no clock, no session. The caller resolves the facts from stored rows and from rule
set v1 (`attention.evaluate`), so the two readings cannot differ.
"""

from __future__ import annotations

from dataclasses import dataclass

OPEN_MENTION = "open_mention"
OPEN_EXCHANGE = "open_exchange"
OPEN_REPLY = "open_reply"
OPEN_REST = "open_rest"
DECLINED_ACK = "declined_ack"
DECLINED_REPLIED = "declined_replied"
DECLINED_REST = "declined_rest"


@dataclass(frozen=True)
class BurstFacts:
    """What S1–S7 ask about one burst.

    - `opens`: rule set v1 opens it, with the mention and reply facts resolved as `open_item` does.
    - `mentions_team`: it @-mentions a moderator who was on the group's team at its first message.
    - `continues_exchange`: it replies to a message of a moderator on the team when that was sent,
      which itself replied to this sender.
    - `replies_to_moderator`: it replies to any moderator's message.
    - `only_acknowledgements`: every present text is an acknowledgement.
    - `moderator_replied`: a moderator replied directly to a member of it, in time (EC-10).
    """

    opens: bool
    mentions_team: bool
    continues_exchange: bool
    replies_to_moderator: bool
    only_acknowledgements: bool
    moderator_replied: bool


def stratum_of(facts: BurstFacts) -> str:
    """S1–S8: the first match wins, so every burst is in exactly one stratum."""
    if facts.opens:
        if facts.mentions_team:
            return OPEN_MENTION
        if facts.continues_exchange:
            return OPEN_EXCHANGE
        if facts.replies_to_moderator:
            return OPEN_REPLY
        return OPEN_REST
    if facts.only_acknowledgements and facts.replies_to_moderator:
        return DECLINED_ACK
    if facts.moderator_replied:
        return DECLINED_REPLIED
    return DECLINED_REST
