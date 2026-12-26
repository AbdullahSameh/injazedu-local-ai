"""`keywords_v1`: the words that stop and start messages (CM-M1-E6, CM-M1-O2; specs/020
contracts/messaging-policy.md K). A word counts only when it is the whole message.

The normaliser is moderation's until KB-M1 moves it, and this package may not import it, so the
caller passes it in (D-CM-12).
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import Literal

VERSION = "keywords_v1"

Normalizer = Callable[[str], str]
Word = Literal["stop", "start"]

# "الرسايل" is a common spelling that the normaliser does not fold (research F73).
_MESSAGES = ("الرسائل", "الرسايل")

STOP: tuple[str, ...] = (
    "stop",
    "stop all",
    "unsubscribe",
    "opt out",
    "optout",
    "إيقاف",
    *(
        f"{verb} {noun}"
        for verb in ("إيقاف", "أوقف", "أوقفوا", "وقف", "إلغاء")
        for noun in _MESSAGES
    ),
)

# "ابدأ" alone is not here: it cannot be told from "أبدًا", never (EC-1).
START: tuple[str, ...] = (
    "start",
    "unstop",
    "استئناف",
    *(f"{verb} {noun}" for verb in ("استئناف", "ابدأ") for noun in _MESSAGES),
)

_APOSTROPHES = str.maketrans("", "", "'’ʼ")


def comparison_form(text: str, normalize: Normalizer) -> str:
    """K1: normalised, lower case, letters and digits only, one space between words."""
    plain = normalize(text).lower().translate(_APOSTROPHES)
    return " ".join("".join(c if c.isalnum() else " " for c in plain).split())


@lru_cache(maxsize=4)
def _words(normalize: Normalizer) -> dict[str, Word]:
    stop: dict[str, Word] = {comparison_form(word, normalize): "stop" for word in STOP}
    return stop | {comparison_form(word, normalize): "start" for word in START}


def detect(text: str | None, normalize: Normalizer) -> Word | None:
    """K2: the word this message is, or None."""
    return _words(normalize).get(comparison_form(text, normalize)) if text else None
