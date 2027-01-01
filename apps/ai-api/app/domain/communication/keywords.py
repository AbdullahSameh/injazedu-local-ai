"""`keywords_v2`: the words that stop and start messages (CM-M1-E6, CM-M1-O2; specs/020
contracts/messaging-policy.md K). A word counts only when it is the whole message.

"Stop" alone does not say what: the offers, or everything. So the offers stop, and the customer is
asked (K9; 023 research D-CM-81).

The normaliser is moderation's until KB-M1 moves it, and this package may not import it, so the
caller passes it in (D-CM-12).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from functools import lru_cache
from typing import Literal

VERSION = "keywords_v2"

Normalizer = Callable[[str], str]
Word = Literal["stop_offers", "stop_all", "stop", "start_offers", "start"]

# "الرسايل" is a common spelling that the normaliser does not fold (research F73).
_MESSAGES = ("الرسائل", "الرسايل")
_OFFERS = (
    "العروض", "العروض الترويجية", "الإعلانات",
    *(f"{messages} التسويقية" for messages in _MESSAGES),
)  # fmt: skip
_STOP = ("إيقاف", "أوقف", "أوقفوا", "وقف", "إلغاء")
_START = ("استئناف", "ابدأ")


def _each(verbs: Iterable[str], nouns: Iterable[str]) -> tuple[str, ...]:
    nouns = tuple(nouns)
    return tuple(f"{verb} {noun}" for verb in verbs for noun in nouns)


WORDS: dict[Word, tuple[str, ...]] = {
    "stop_offers": (
        *_each(["stop"], ["offers", "promotions", "marketing", "ads"]),
        *_each(_STOP, _OFFERS),
    ),
    "stop_all": (
        *_each(["stop"], ["all", "messages", "all messages"]),
        # "إلغاء الكل" is not here: it can mean orders or bookings.
        *_each(_STOP[:-1], ["الكل"]),
        *_each(_STOP, _MESSAGES),
        *_each(_STOP, _each(["كل", "جميع"], _MESSAGES)),
    ),
    # What it means is asked, except on the button of an offer.
    "stop": ("stop", "unsubscribe", "opt out", "optout", "إيقاف"),
    "start_offers": (
        *_each(["start"], ["offers", "promotions"]),
        *_each(_START, _OFFERS),
    ),
    # "ابدأ" alone is not here: it cannot be told from "أبدًا", never (EC-1).
    "start": ("start", "unstop", "استئناف", *_each(_START, _MESSAGES)),
}

STOP_QUESTION = (
    "أوقفنا العروض. ستستمر الرسائل المهمة فقط، مثل الدفع والطلبات. لإيقاف كل الرسائل اكتب:"
    " إيقاف الكل"
    "\n\n"
    "We have stopped the offers. Only important messages will continue, such as payments and"
    " orders. To stop all messages, write: stop all"
)

_APOSTROPHES = str.maketrans("", "", "'’ʼ")


def comparison_form(text: str, normalize: Normalizer) -> str:
    """K1: normalised, lower case, letters and digits only, one space between words."""
    plain = normalize(text).lower().translate(_APOSTROPHES)
    return " ".join("".join(c if c.isalnum() else " " for c in plain).split())


@lru_cache(maxsize=4)
def _meanings(normalize: Normalizer) -> dict[str, Word]:
    return {
        comparison_form(word, normalize): meaning
        for meaning, words in WORDS.items()
        for word in words
    }


def detect(text: str | None, normalize: Normalizer) -> Word | None:
    """K2: the word this message is, or None."""
    return _meanings(normalize).get(comparison_form(text, normalize)) if text else None
