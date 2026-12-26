"""The stop and start words (CM-M1-A8, CM-M1-O2; FR-1226, SC-1208; specs/020
contracts/messaging-policy.md K1–K3). Pure, with the project's real normaliser."""

from __future__ import annotations

import pytest
from app.application.moderation.text import normalize
from app.domain.communication.keywords import START, STOP, VERSION, comparison_form, detect

# The spec's table, as the operator approved it on 2026-12-26.
APPROVED_STOP = (
    "stop", "stop all", "unsubscribe", "opt out", "إيقاف", "إيقاف الرسائل", "أوقف الرسائل",
    "أوقفوا الرسائل", "وقف الرسائل", "إلغاء الرسائل",
)  # fmt: skip
APPROVED_START = ("start", "unstop", "استئناف", "استئناف الرسائل", "ابدأ الرسائل")
LEFT_OUT = ("cancel", "subscribe", "إلغاء", "إلغاء الاشتراك", "اشتراك", "توقف", "ابدأ")


def _spellings(word: str) -> list[str]:
    return [
        word,
        word.upper(),
        word.capitalize(),
        f"  {word}\n",
        f"{word}!",
        f"«{word}».",
        f"*{word}*",
        f"🛑 {word} 🙏",
        word.replace(" ", "   "),
        word.replace("أ", "ا").replace("إ", "ا"),
        word.replace("ا", "اااا") if "ا" in word else word,
        word.replace("ق", "قَ").replace("س", "سْ"),
        word.replace("ا", "اـ"),
        word.replace("الرسائل", "الرسايل"),
    ]


@pytest.mark.parametrize("word", APPROVED_STOP)
def test_every_stop_word_in_every_spelling(word: str) -> None:
    for text in _spellings(word):
        assert detect(text, normalize) == "stop", text


@pytest.mark.parametrize("word", APPROVED_START)
def test_every_start_word_in_every_spelling(word: str) -> None:
    for text in _spellings(word):
        assert detect(text, normalize) == "start", text


@pytest.mark.parametrize("text", ["opt-out", "OPT-OUT", "OptOut", "Unsubscribe."])
def test_the_english_forms_people_type(text: str) -> None:
    assert detect(text, normalize) == "stop"


@pytest.mark.parametrize("word", LEFT_OUT)
def test_the_words_left_out_on_purpose(word: str) -> None:
    for text in _spellings(word):
        assert detect(text, normalize) is None, text


@pytest.mark.parametrize("text", ["أبدًا", "أبداً", "ابدا", "Never", "لا أبدًا"])
def test_never_is_not_start(text: str) -> None:
    """F73: the normaliser makes "أبدًا" and "ابدأ" the same word."""
    assert detect(text, normalize) is None


@pytest.mark.parametrize(
    "text",
    [
        "أريد إيقاف الاشتراك في الدورة",
        "stop sending me the wrong link",
        "don't stop",
        "please stop",
        "stop it",
        "non stop",
        "full stop",
        "bus stop",
        "stopped",
        "stops",
        "stop?no",
        "When does it start?",
        "start date",
        "starting",
        "I can't start the video",
        "how do I unsubscribe from the course",
        "unsubscribed",
        "opt out of the exam",
        "إيقاف الفيديو",
        "إيقاف الدورة",
        "كيف إيقاف الفيديو",
        "الفيديو توقف",
        "توقف الدرس",
        "وقف الفيديو",
        "أوقف الدرس",
        "أوقف",
        "وقف",
        "قف",
        "لا توقف الرسائل",
        "لماذا توقفت الرسائل",
        "متى إيقاف التسجيل؟",
        "إلغاء الدورة",
        "إلغاء الطلب",
        "أريد إلغاء الرسائل القديمة",
        "الرسائل",
        "الرسائل لا تصل",
        "ابدأ الدرس",
        "متى أبدأ؟",
        "استئناف الدورة",
        "أريد استئناف الدراسة",
        "stop إيقاف",
        "1",
    ],
)
def test_a_sentence_with_a_word_in_it_changes_nothing(text: str) -> None:
    assert detect(text, normalize) is None


@pytest.mark.parametrize("text", [None, "", "   ", "🛑", "؟!", "\u0000"])
def test_a_message_without_words_is_no_word(text: str | None) -> None:
    assert detect(text, normalize) is None


def test_the_two_lists_share_nothing_and_have_a_version() -> None:
    stop = {comparison_form(word, normalize) for word in STOP}
    start = {comparison_form(word, normalize) for word in START}
    assert not stop & start
    assert {comparison_form(word, normalize) for word in APPROVED_STOP} <= stop
    assert {comparison_form(word, normalize) for word in APPROVED_START} <= start
    # Nothing is in the code that the operator did not approve, but for the spelling "الرسايل".
    assert {w for w in STOP if "الرسايل" not in w} - set(APPROVED_STOP) == {"optout"}
    assert {w for w in START if "الرسايل" not in w} == set(APPROVED_START)
    assert VERSION == "keywords_v1"
