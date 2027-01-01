"""The stop and start words (CM-M1-A8, CM-M1-O2; FR-1226, SC-1208; specs/020
contracts/messaging-policy.md K1–K3). Pure, with the project's real normaliser."""

from __future__ import annotations

import pytest
from app.application.moderation.text import normalize
from app.domain.communication.keywords import (
    STOP_QUESTION,
    VERSION,
    WORDS,
    Word,
    comparison_form,
    detect,
)

# Approved by the operator on 2026-12-26, and what each stops on 2026-12-31.
APPROVED: dict[Word, tuple[str, ...]] = {
    "stop_offers": ("stop offers", "stop promotions", "إيقاف العروض", "أوقف العروض"),
    "stop_all": (
        "stop all", "إيقاف الكل", "إيقاف الرسائل", "أوقف الرسائل", "أوقفوا الرسائل",
        "وقف الرسائل", "إلغاء الرسائل",
    ),
    "stop": ("stop", "unsubscribe", "opt out", "إيقاف"),
    "start_offers": ("start offers", "استئناف العروض"),
    "start": ("start", "unstop", "استئناف", "استئناف الرسائل", "ابدأ الرسائل"),
}  # fmt: skip
LEFT_OUT = (
    "cancel", "subscribe", "offers", "all", "إلغاء", "إلغاء الاشتراك", "إلغاء الكل", "اشتراك",
    "توقف", "ابدأ", "العروض", "الكل",
)  # fmt: skip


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


@pytest.mark.parametrize(
    ("meaning", "word"), [(m, word) for m, words in APPROVED.items() for word in words]
)
def test_every_word_in_every_spelling(meaning: Word, word: str) -> None:
    for text in _spellings(word):
        assert detect(text, normalize) == meaning, text


@pytest.mark.parametrize("word", ["الإعلانات", "العروض الترويجية", "الرسائل التسويقية"])
def test_other_names_of_offers(word: str) -> None:
    for verb in ("إيقاف", "أوقف", "أوقفوا", "وقف", "إلغاء"):
        assert detect(f"{verb} {word}", normalize) == "stop_offers"
    assert detect(f"استئناف {word}", normalize) == "start_offers"


def test_the_question_names_words_that_stop_everything() -> None:
    """K9: whoever copies a word out of the question gets what it promises."""
    arabic, english = STOP_QUESTION.split("\n\n")
    for said in (arabic, english):
        assert detect(said.rsplit(": ", 1)[1], normalize) == "stop_all"
    assert len(STOP_QUESTION) < 1000
    assert detect(STOP_QUESTION, normalize) is None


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
        "stop offers for the maths course",
        "stop the ads in the video",
        "إيقاف العروض القديمة",
        "متى إيقاف العروض؟",
        "أوقف عرض الدرس",
        "أريد كل العروض",
        "stop all the videos",
        "إيقاف كل الفيديوهات",
        "1",
    ],
)
def test_a_sentence_with_a_word_in_it_changes_nothing(text: str) -> None:
    assert detect(text, normalize) is None


@pytest.mark.parametrize("text", [None, "", "   ", "🛑", "؟!", "\u0000"])
def test_a_message_without_words_is_no_word(text: str | None) -> None:
    assert detect(text, normalize) is None


def test_no_word_has_two_meanings_and_the_list_has_a_version() -> None:
    forms = [comparison_form(word, normalize) for words in WORDS.values() for word in words]
    assert len(forms) == len(set(forms))
    for meaning, words in APPROVED.items():
        assert set(words) <= set(WORDS[meaning])
    assert set(WORDS["stop"]) - set(APPROVED["stop"]) == {"optout"}
    assert VERSION == "keywords_v2"
