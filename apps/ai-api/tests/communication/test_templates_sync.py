"""CM-M2 T1549 (FR-1547, FR-1548; specs/023 contracts/asking-meta.md M, D-CM-33): the templates are
copied from Meta, one row for each version, and a message keeps the one that it was sent with."""

from __future__ import annotations

from typing import Any

import pytest
from app.application.communication import meta_questions
from app.infrastructure.vault import KeyRing
from app.providers.channels.whatsapp_cloud import templates as module
from sqlalchemy import Row, text

from tests.communication.asking import Asking, new_asking
from tests.communication.conftest import World
from tests.support import channel_rows
from tests.support.fake_channel import delivery, message
from tests.support.scripted_meta import Call, NoConnection, Refuse, Silence, Slow, example

LINK = "https://scontent.whatsapp.net/v/t61/{}?oe=66B5C6B1"


def template(name: str = "follow_up", body: str = "Dear {{1}}, welcome.", **more: Any) -> Any:
    """As Meta lists it, with an example."""
    return {
        "id": str(abs(hash(name)) % 10**15 + 1), "name": name, "language": "ar",
        "status": "APPROVED", "category": "UTILITY", "parameter_format": "POSITIONAL",
        "components": [{"type": "BODY", "text": body, "example": {"body_text": [["Sara"]]}}],
        "quality_score": {"score": "GREEN", "date": 1789000000}, **more,
    }  # fmt: skip


def lists(asking: Asking, *found: Any) -> None:
    asking.meta.on("GET", f"/{asking.to.waba_id}/message_templates", {"data": list(found)})


def read(asking: Asking) -> Row[Any]:
    """A question, as a job asks it, and its answer."""
    question = asking.ask("templates", at_once=True)
    return asking.answer(question)


def kept(asking: Asking) -> dict[str, Row[Any]]:
    """The versions that can be chosen now."""
    rows = asking.world.rows(
        "SELECT * FROM message_templates WHERE whatsapp_account_id = :a AND replaced_at IS NULL",
        a=asking.to.account,
    )
    return {row.name: row for row in rows}


def test_the_first_reading(asking: Asking) -> None:
    lists(asking, template(), template("offer", "Half price!", category="MARKETING"))
    assert read(asking).code == "ok"
    found = kept(asking)
    assert set(found) == {"follow_up", "offer"}
    row = found["follow_up"]
    assert (row.language, row.category, row.status) == ("ar", "utility", "APPROVED")
    assert (row.quality, row.value_form) == ("GREEN", "positional")
    # Without Meta's example: it is not needed, and some change with every reading.
    assert row.components == [{"type": "BODY", "text": "Dear {{1}}, welcome."}]
    assert (found["offer"].category, found["offer"].value_form) == ("marketing", "none")
    state = asking.state
    assert state is not None and state.templates_read_at is not None
    assert (state.code, state.answered_at) == (None, None)  # Not its question.
    (call,) = asking.meta.calls
    assert call.query["fields"].split(",") == [
        "id", "name", "language", "status", "category", "parameter_format", "components",
        "quality_score",
    ]  # fmt: skip


def test_metas_own_example(asking: Asking) -> None:
    """It names no language and no parts, so there is nothing to keep, and nothing breaks."""
    answer = example("answers", "templates")
    answer["paging"].pop("next")
    asking.meta.on("GET", f"/{asking.to.waba_id}/message_templates", answer)
    assert read(asking).code == "ok" and kept(asking) == {}


def test_nothing_new_changes_nothing(asking: Asking) -> None:
    lists(asking, template())
    read(asking)
    before = kept(asking)["follow_up"]
    lists(asking, template())
    read(asking)
    after = kept(asking)["follow_up"]
    assert (after.id, after.content_hash) == (before.id, before.content_hash)
    assert after.synced_at > before.synced_at
    assert asking.world.count("message_templates") == 1


def test_an_example_that_changes_makes_no_version(asking: Asking) -> None:
    for number in range(2):
        picture = {"type": "HEADER", "format": "IMAGE",
                   "example": {"header_handle": [LINK.format(number)]}}  # fmt: skip
        lists(asking, template(components=[picture, {"type": "BODY", "text": "Hello."}]))
        read(asking)
    assert asking.world.count("message_templates") == 1


@pytest.mark.parametrize(
    "change",
    [{"body": "Dear {{1}}, good morning."}, {"category": "MARKETING"},
     {"parameter_format": "NAMED"}],
    ids=["its words", "its purpose", "its form"],
)  # fmt: skip
def test_another_content_is_another_version(asking: Asking, change: dict[str, Any]) -> None:
    """M1. Also its category: Meta changes that by itself."""
    lists(asking, template())
    read(asking)
    first = kept(asking)["follow_up"]
    lists(asking, template(**change))
    read(asking)
    second = kept(asking)["follow_up"]
    assert second.id != first.id and second.content_hash != first.content_hash
    old = asking.world.rows("SELECT * FROM message_templates WHERE id = :i", i=first.id)[0]
    assert old.replaced_at is not None and old.components == first.components


def test_the_state_and_the_quality_are_no_version(asking: Asking) -> None:
    lists(asking, template())
    read(asking)
    before = kept(asking)["follow_up"]
    lists(asking, template(status="PAUSED", quality_score={"score": "RED"}))
    read(asking)
    after = kept(asking)["follow_up"]
    assert (after.id, after.status, after.quality) == (before.id, "PAUSED", "RED")


def test_one_that_is_gone_and_comes_back(asking: Asking) -> None:
    lists(asking, template(), template("offer"))
    read(asking)
    before = kept(asking)
    lists(asking, template("offer"))
    read(asking)
    after = kept(asking)
    assert (after["follow_up"].status, after["offer"].status) == ("DELETED", "APPROVED")
    lists(asking, template(), template("offer"))
    read(asking)
    assert kept(asking)["follow_up"].status == "APPROVED"
    assert kept(asking)["follow_up"].id == before["follow_up"].id


def test_one_name_in_two_languages(asking: Asking) -> None:
    lists(asking, template(), template(language="en_US", body="Dear {{1}}."))
    read(asking)
    lists(asking, template())
    read(asking)
    rows = asking.world.rows("SELECT language, status FROM message_templates ORDER BY language")
    assert [tuple(row) for row in rows] == [("ar", "APPROVED"), ("en_US", "DELETED")]


def test_an_account_without_templates(asking: Asking) -> None:
    lists(asking)
    assert read(asking).code == "ok"
    assert kept(asking) == {} and asking.state is not None


# --- M2: all pages, or none ---


def _pages(asking: Asking, *answers: Any) -> None:
    """Page after page, each found by the cursor of the one before."""

    def answer(call: Call) -> Any:
        return answers[int(call.query.get("after", "0"))]

    asking.meta.on("GET", f"/{asking.to.waba_id}/message_templates", answer)


def _page(number: int, *found: Any) -> dict[str, Any]:
    paging = {"cursors": {"after": str(number)}, "next": "https://graph.facebook.com/v27.0/next"}
    return {"data": list(found), "paging": paging}


def test_several_pages(asking: Asking) -> None:
    _pages(asking, _page(1, template("a")), _page(2, template("b")), {"data": [template("c")]})
    read(asking)
    assert set(kept(asking)) == {"a", "b", "c"}


@pytest.mark.parametrize("trouble", [Refuse(2, 500), Silence, NoConnection, {"data": "x"}])
def test_a_reading_that_stops_in_the_middle(asking: Asking, trouble: Any) -> None:
    """Otherwise the second half would look deleted."""
    lists(asking, template("a"), template("b"))
    read(asking)
    before = kept(asking)
    _pages(asking, _page(1, template("a", status="PAUSED")), trouble)
    assert read(asking).code != "ok"
    assert kept(asking) == before


def test_more_than_we_read(asking: Asking, monkeypatch: pytest.MonkeyPatch) -> None:
    """What was read counts, and nothing is called deleted."""
    lists(asking, template("a"), template("b"))
    read(asking)
    monkeypatch.setattr(module, "MOST_TEMPLATES", 1)
    _pages(asking, _page(1, template("a", status="PAUSED")), {"data": [template("b")]})
    assert read(asking).code == "ok"
    assert {name: row.status for name, row in kept(asking).items()} == {
        "a": "PAUSED", "b": "APPROVED",
    }  # fmt: skip


def test_a_reading_ends_before_its_question_is_given_to_another(
    asking: Asking, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert module.READING_S < meta_questions.TAKEN_FOR_S - 15
    monkeypatch.setattr(module, "READING_S", 0.05)
    asking.meta.on("GET", f"/{asking.to.waba_id}/message_templates", Slow(1.0, {"data": []}))
    assert read(asking).code == "no_answer" and kept(asking) == {}


# --- What Meta may send ---


@pytest.mark.parametrize(
    "strange",
    [
        {"id": None}, {"id": "x y"}, {"name": None}, {"name": "Has Capitals"}, {"name": "x" * 513},
        {"language": None}, {"language": "a language"}, {"status": None}, "text", None, 5,
    ],
)  # fmt: skip
def test_an_entry_that_is_none(asking: Asking, strange: Any) -> None:
    broken = template("strange") | strange if isinstance(strange, dict) else strange
    lists(asking, template(), broken)
    read(asking)
    assert "follow_up" in kept(asking) and len(kept(asking)) == 1


@pytest.mark.parametrize(
    ("given", "category"),
    [("FREE_SERVICE", "free_service"), ("AUTHENTICATION", "authentication"), ("NEW_KIND", "other"),
     (None, "other")],
)  # fmt: skip
def test_its_category(asking: Asking, given: Any, category: str) -> None:
    lists(asking, template(category=given))
    read(asking)
    assert kept(asking)["follow_up"].category == category


def test_what_the_database_cannot_keep(asking: Asking) -> None:
    lists(asking, template(body="Hello\0 {{1}} \ud800"), template("deep", components=_deep(50)))
    assert read(asking).code == "ok"
    assert kept(asking)["follow_up"].components[0]["text"] == "Hello {{1}} "


def _deep(levels: int) -> Any:
    found: Any = "x"
    for _ in range(levels):
        found = [found]
    return found


def test_the_same_one_twice_in_a_list(asking: Asking) -> None:
    lists(asking, template(), template(status="PAUSED"))
    assert read(asking).code == "ok"
    assert kept(asking)["follow_up"].status == "PAUSED"


# --- A message keeps its version ---


def test_a_sent_message_keeps_its_words(asking: Asking, world: World) -> None:
    lists(asking, template())
    read(asking)
    first = kept(asking)["follow_up"]
    with world.migrator.begin() as conn:
        channel_rows.confirm(conn, asking.to.account)
        world.external_id = channel_rows.digits()
        world.account = channel_rows.add_number(
            conn, world.tenant, asking.to.account, external_id=world.external_id
        )
    body = delivery(world.external_id, message(world.person), business=asking.to.waba_id)
    world.process(world.record(body, meta_app=asking.to.app))
    reply = world.reply(kind="template", template=first.id, params={"body": ["Sara"]})
    late = world.reply(kind="template", template=first.id, params={"body": ["Sara"]})
    world.send(reply)
    assert world.outbound(reply).send_state == "accepted"

    lists(asking, template(body="Other words, {{1}}."))
    read(asking)
    assert world.outbound(reply).message_template_id == first.id
    words = world.one("SELECT components FROM message_templates WHERE id = :i", i=first.id)
    assert words == first.components
    # And one that has not left yet does not leave with other words than its author saw.
    world.send(late)
    assert world.outbound(late).error_code == "TEMPLATE_VALID"


# --- Whose answer it is ---


def test_another_organisations_account(asking: Asking, second: World, keys: KeyRing) -> None:
    theirs = new_asking(second, second.tenant, keys)
    theirs.meta = asking.meta
    lists(asking, template())
    lists(theirs, template(body="Theirs."))
    read(asking)
    read(theirs)
    assert kept(asking)["follow_up"].components != kept(theirs)["follow_up"].components
    assert kept(theirs)["follow_up"].tenant_id == second.tenant


def test_the_account_changed_while_we_read(asking: Asking) -> None:
    """Q3: the answer is of an account that this connection has no more."""

    def change(_: Call) -> Any:
        with asking.world.migrator.begin() as conn:
            conn.execute(
                text("UPDATE whatsapp_accounts SET waba_id = :w WHERE id = :a"),
                {"w": channel_rows.digits(), "a": asking.to.account},
            )
        return {"data": [template()]}

    asking.meta.on("GET", f"/{asking.to.waba_id}/message_templates", change)
    # A job uses its row again, so the question is open once more.
    assert read(asking).answered_at is None and kept(asking) == {}
    open_ = asking.world.rows("SELECT kind FROM meta_questions WHERE answered_at IS NULL")
    assert [row.kind for row in open_] == ["templates"]


@pytest.mark.parametrize(
    ("refusal", "code", "asks"),
    [(Refuse(190, 401), "token_invalid", True), (Refuse(200, 403), "no_access", True),
     (Refuse(100), "other", False)],
)  # fmt: skip
def test_a_refusal(asking: Asking, refusal: Refuse, code: str, asks: bool) -> None:
    """Only the other question may say what has become of our access."""
    asking.meta.on("GET", f"/{asking.to.waba_id}/message_templates", refusal)
    assert read(asking).code == code
    open_ = asking.world.rows("SELECT kind FROM meta_questions WHERE answered_at IS NULL")
    assert [row.kind for row in open_] == (["connection"] if asks else [])
