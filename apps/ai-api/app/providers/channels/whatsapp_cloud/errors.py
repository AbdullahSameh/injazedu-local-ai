"""What each of Meta's errors means (CM-M2-E2, FR-1541, FR-1542; specs/023 contracts/sending.md E).

The code decides, never the text or the HTTP status. The same table counts for an answer and for a
status that comes later. Every code has a sentence in the panel (`App\\Support\\MetaWords`).
"""

from __future__ import annotations

from typing import Literal

from app.domain.communication.events import Follow

Meaning = Literal[
    "access", "restricted", "not_registered", "pair", "too_fast", "limit", "temporary", "unknown",
    "person", "window", "template", "content", "payment", "other",
]  # fmt: skip

_CODES: dict[Meaning, tuple[int, ...]] = {
    "access": (0, 3, 10, 190, *range(200, 300), 131005),
    "restricted": (33, 368, 131031, 131064),
    "not_registered": (131045, 133010),
    "pair": (131056,),
    "too_fast": (4, 80007, 130429),
    "limit": (131048,),
    "temporary": (2, 131016, 131057, 133004),
    # Only these two say "no" and do not prove it (E2).
    "unknown": (1, 131000),
    "person": (130403, 130472, 130497, 131021, 131026, 131030, 131049, 131050),
    "window": (131047,),
    "template": (
        131063, 132000, 132001, 132005, 132007, 132012, 132015, 132016, 132018, 132068, 132069,
        134100, 134101, 134102,
    ),
    "content": (100, 131008, 131009, 131037, 131051, 131053, 131055, 131062, 135000),
    "payment": (131042, 134011),
}  # fmt: skip
MEANINGS: dict[int, Meaning] = {code: said for said, codes in _CODES.items() for code in codes}


_FOLLOWS: dict[Meaning, Follow] = {
    "access": "ask_connection", "restricted": "ask_connection", "not_registered": "ask_connection",
    # For the quality: messages of this number were blocked or reported.
    "limit": "ask_connection",
    "template": "ask_templates", "payment": "payment",
}  # fmt: skip


def means(code: int) -> Meaning:
    return MEANINGS.get(code, "other")


def follows(code: str) -> Follow | None:
    """`code` as it is stored: Meta's number, or a word of ours."""
    return _FOLLOWS.get(means(int(code))) if code.isdecimal() else None
