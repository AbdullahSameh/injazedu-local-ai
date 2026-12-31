"""CM-M2 T1519 (FR-1501, FR-1502, FR-1509…FR-1511; specs/023 contracts/asking-meta.md Q1–Q7, C4, R):
a question to Meta is a row. It is asked once, by one worker, and its answer counts only for what it
was asked with."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Any

import pytest
from app.application.communication import meta_questions as module
from app.application.platform.tenancy import TenantSubjectMismatch
from app.infrastructure.vault import KeyRing
from app.providers.channels.whatsapp_cloud.account import PERMISSIONS
from sqlalchemy import text

from tests.communication.asking import PIN, Asking, new_asking
from tests.communication.conftest import World
from tests.support import channel_rows
from tests.support.scripted_meta import Call, Refuse, Silence


def test_a_persons_question(asking: Asking) -> None:
    """Q1, Q2, A2, A4."""
    number_id = asking.good()
    question = asking.add()
    assert asking.handed_out() == [question] and asking.handed_out() == []
    row = asking.answer(question)
    assert (row.code, row.details) == ("ok", [])
    assert row.taken_at is not None and row.answered_at > row.taken_at
    state = asking.state
    assert state is not None
    assert (state.code, state.tried_code, state.waba_id) == ("ok", "ok", asking.to.waba_id)
    assert (state.secret_id, state.name) == (asking.to.secret, "Shop")
    assert (state.ownership_type, state.review_status) == ("SELF", "APPROVED")
    assert state.subscribed and state.subscribed_at == state.answered_at
    assert (state.blocked_reason, state.payment_needed_since) == (None, None)
    number = asking.world.rows("SELECT * FROM meta_numbers WHERE external_id = :e", e=number_id)[0]
    assert (number.whatsapp_account_id, number.listed) == (asking.to.account, True)
    assert (number.quality, number.registered, number.blocked_reason) == ("GREEN", True, None)
    token = asking.world.rows("SELECT * FROM channel_tokens WHERE id = :i", i=asking.to.token)[0]
    assert (token.checked_secret_id, token.expires_at) == (asking.to.secret, None)
    assert token.never_ends and token.checked_at is not None
    # What the panel's "Connect" needs is there: the trigger lets it pass.
    asking.world.rows(channel_rows.CONFIRM, id=asking.to.account)


def test_a_question_is_asked_once(asking: Asking) -> None:
    """Q2: handed out twice, or to two workers at the same moment."""
    asking.good()
    question = asking.add()
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda _: asking.answer(question), range(4)))
    asking.answer(question)
    assert len(asking.meta.to("/debug_token")) == 1


def test_no_transaction_is_open_while_meta_answers(asking: Asking) -> None:
    """Q2."""
    asking.good()
    open_now: list[int] = []

    def look(_: Call) -> dict[str, Any]:
        open_now.append(asking.world.one(
            "SELECT count(*) FROM pg_stat_activity WHERE usename = 'ai_app'"
            " AND datname = current_database() AND state = 'idle in transaction'"
        ))  # fmt: skip
        return {"data": {"is_valid": False}}

    asking.meta.on("GET", "/debug_token", look)
    assert asking.answer(asking.add()).code == "token_invalid"
    assert open_now == [0]


def test_one_question_at_a_time_for_each_connection(asking: Asking) -> None:
    """Two answers at once could be stored in the wrong order."""
    asking.good()
    first, second = asking.add(), asking.ask()
    assert asking.handed_out() == [first] and asking.handed_out() == []
    asking.world.rows("UPDATE meta_questions SET taken_at = now() WHERE id = :i", i=first)
    assert asking.handed_out() == []
    # Also if it was handed out all the same.
    assert asking.answer(second).taken_at is None and asking.meta.calls == []
    asking.world.age(
        "meta_questions", first, taken_at=module.TAKEN_FOR_S + 1, not_before=module.TAKEN_FOR_S + 2
    )
    assert asking.handed_out() == [second]
    assert asking.answer(second).code == "ok"


def _more(asking: Asking, count: int) -> list[Asking]:
    """Other accounts of the same organisation."""
    return [new_asking(asking.world, asking.tenant, asking.keys) for _ in range(count)]


def test_two_at_a_time_and_the_next_at_once(asking: Asking, second: World) -> None:
    """G7: an organisation with many accounts does not hold every thread."""
    accounts = [asking, *_more(asking, 4)]
    questions = [each.ask() for each in accounts]
    other = new_asking(second, second.tenant, asking.keys)
    theirs = other.ask()
    asking.world.dispatch()
    assert asking.world.questions == [
        (asking.tenant, questions[0]), (asking.tenant, questions[1]), (second.tenant, theirs),
    ]  # fmt: skip
    for n in range(3):
        accounts[n].good()
        assert asyncio.run(accounts[n].answer_async(questions[n])) == [questions[n + 2]]
        assert asking.handed_out() == []
    # Also after one without an answer, and nothing follows the last ones.
    accounts[3].meta.on("GET", "/debug_token", Silence)
    accounts[4].good()
    assert asyncio.run(accounts[3].answer_async(questions[3])) == []
    assert asyncio.run(accounts[4].answer_async(questions[4])) == []


def test_a_person_is_answered_before_the_jobs(asking: Asking) -> None:
    accounts = [asking, *_more(asking, 4)]
    jobs = [each.ask() for each in accounts]
    person = accounts[4].add()
    assert sorted(asking.handed_out()) == sorted([person, jobs[0]])


def test_one_that_waits_for_its_connection_comes_back_only_once_it_is_free(asking: Asking) -> None:
    """If whoever finishes handed it out again and again, the two would never stop."""
    asking.good()
    (other,) = _more(asking, 1)
    other.good()
    running, waits, elsewhere = asking.add(), asking.ask(), other.add()
    asking.world.rows(
        "UPDATE meta_questions SET taken_at = now(), handed_out_at = now() WHERE id = :i", i=running
    )
    assert asyncio.run(asking.answer_async(waits)) == []
    assert asyncio.run(other.answer_async(elsewhere)) == []


def test_only_the_sending_connection_says_which_numbers_there_are(asking: Asking) -> None:
    """A5, B6. Another app may be shown fewer, and that would stop the replies."""
    number = asking.good()
    asking.answer(asking.add())
    with asking.world.migrator.begin() as conn:
        receives = channel_rows.connected(conn, asking.tenant)
        channel_rows.add_secret(
            conn, "app_secret", "app secret", app=receives.app, tenant=asking.tenant
        )
        conn.execute(text("UPDATE whatsapp_connections SET ended_at = now() WHERE id = :c"),
                     {"c": receives.connection})  # fmt: skip
        connection = channel_rows.connect(
            conn, asking.tenant, asking.to.account, receives.app, token=receives.token,
            for_sending=False,
        )  # fmt: skip
        app_id = conn.scalar(
            text("SELECT meta_app_id FROM meta_apps WHERE id = :a"), {"a": receives.app}
        )
    other = replace(asking, to=replace(asking.to, connection=connection), app_id=str(app_id))
    listed = "SELECT listed FROM meta_numbers WHERE external_id = :e"

    def without_the_number() -> bool:
        other.good()
        assert other.answer(other.add()).code == "ok"
        return bool(asking.world.one(listed, e=number))

    # Before the account is connected, every answer helps to choose.
    assert without_the_number() is False
    asking.world.rows("UPDATE meta_numbers SET listed = true WHERE external_id = :e", e=number)
    with asking.world.migrator.begin() as conn:
        channel_rows.confirm(conn, asking.to.account)
    assert without_the_number() is True
    assert other.state is not None and other.state.code == "ok"


def test_no_answer_leaves_the_last_one(asking: Asking) -> None:
    """A1."""
    asking.good()
    asking.answer(asking.add())
    before = asking.state
    asking.meta.on("GET", f"/{asking.to.waba_id}", Silence)
    assert asking.answer(asking.add()).code == "no_answer"
    after = asking.state
    assert before is not None and after is not None
    assert after.tried_code == "no_answer" and after.tried_at > before.tried_at
    kept = set(before._mapping) - {"tried_code", "tried_at"}
    assert all(getattr(before, name) == getattr(after, name) for name in kept)


def test_a_first_question_without_an_answer(asking: Asking) -> None:
    asking.meta.on("GET", "/debug_token", Silence)
    asking.answer(asking.add())
    state = asking.state
    assert state is not None and (state.code, state.tried_code) == (None, "no_answer")


def test_the_missing_rights_are_named(asking: Asking) -> None:
    asking.meta.on("GET", "/debug_token", {"data": {
        "app_id": asking.app_id, "is_valid": True, "scopes": [PERMISSIONS[0]],
    }})  # fmt: skip
    row = asking.answer(asking.add())
    assert (row.code, row.details) == ("missing_permission", [PERMISSIONS[1]])


# --- Q3 ---


def _new_token(asking: Asking) -> None:
    with asking.world.migrator.begin() as conn:
        channel_rows.end_secret(conn, asking.to.secret, "replaced")
        channel_rows.add_secret(
            conn, "access_token", "another", token=asking.to.token, tenant=asking.tenant
        )


def _other_token(asking: Asking) -> None:
    with asking.world.migrator.begin() as conn:
        token = channel_rows.add_token(conn, asking.tenant, asking.to.app)
        channel_rows.add_secret(conn, "access_token", "x", token=token, tenant=asking.tenant)
        conn.execute(
            text("UPDATE whatsapp_connections SET token_id = :k WHERE id = :c"),
            {"k": token, "c": asking.to.connection},
        )


def _new_app_secret(asking: Asking) -> None:
    with asking.world.migrator.begin() as conn:
        conn.execute(
            text("""
            UPDATE vault_secrets SET ended_at = now(), end_reason = 'replaced'
            WHERE kind = 'app_secret' AND app_id = :a
            """),
            {"a": asking.to.app},
        )
        channel_rows.add_secret(
            conn, "app_secret", "another", app=asking.to.app, tenant=asking.tenant
        )


def _other_id(asking: Asking) -> None:
    asking.world.rows(
        "UPDATE whatsapp_accounts SET waba_id = :w WHERE id = :a",
        w=channel_rows.digits(), a=asking.to.account,
    )  # fmt: skip


@pytest.mark.parametrize("change", [_new_token, _other_token, _new_app_secret, _other_id])
def test_an_answer_about_something_former_is_dropped(
    asking: Asking, change: Callable[[Asking], None]
) -> None:
    """Q3. And it is asked again."""
    asking.good()

    def meanwhile(_: Call) -> dict[str, Any]:
        change(asking)
        return {"data": {"is_valid": False}}

    asking.meta.on("GET", "/debug_token", meanwhile)
    question = asking.add()
    assert asking.answer(question).code == "changed"
    assert asking.state is None
    (again,) = asking.handed_out()
    assert asking.question(again).asked_by_user_id is None and again != question


def test_a_connection_that_ended_meanwhile(asking: Asking) -> None:
    asking.good()

    def meanwhile(_: Call) -> dict[str, Any]:
        asking.world.rows(
            "UPDATE whatsapp_connections SET ended_at = now() WHERE id = :c",
            c=asking.to.connection,
        )  # fmt: skip
        return {"data": {"is_valid": False}}

    asking.meta.on("GET", "/debug_token", meanwhile)
    assert asking.answer(asking.add()).code == "changed" and asking.state is None


# --- Q4 ---


def test_a_worker_that_dies(asking: Asking, monkeypatch: pytest.MonkeyPatch) -> None:
    """Before the call or after it: nobody asks a second time, and somebody closes it."""
    asking.good()

    async def dies(*_: object) -> None:
        raise SystemExit

    question = asking.add()
    monkeypatch.setattr(module, "_asked", dies)
    with pytest.raises(SystemExit):
        asking.answer(question)
    monkeypatch.undo()
    assert asking.answer(question).code is None and asking.meta.calls == []
    assert asking.handed_out() == [] and asking.question(question).code is None
    asking.world.age("meta_questions", question, taken_at=module.TAKEN_FOR_S + 1,
                     not_before=module.TAKEN_FOR_S + 1)  # fmt: skip
    asking.handed_out()
    assert asking.question(question).code == "interrupted"
    assert module.TAKEN_FOR_S == 120 and module.WAITS_FOR_S == 900


def test_an_answer_that_comes_too_late_is_dropped(asking: Asking) -> None:
    asking.good()
    question = asking.add()

    def closes_it(_: Call) -> dict[str, Any]:
        asking.world.age("meta_questions", question, taken_at=200, not_before=200)
        asking.handed_out()
        return {"data": {"is_valid": False}}

    asking.meta.on("GET", "/debug_token", closes_it)
    assert asking.answer(question).code == "interrupted" and asking.state is None


def test_a_question_that_nobody_took(asking: Asking) -> None:
    question = asking.add()
    asking.world.age("meta_questions", question, asked_at=module.WAITS_FOR_S + 1,
                     not_before=module.WAITS_FOR_S + 1)  # fmt: skip
    assert asking.handed_out() == [] and asking.question(question).code == "interrupted"
    assert asking.answer(question).code == "interrupted" and asking.meta.calls == []


# --- Q5: asked by the system ---


def test_a_job_uses_its_row_again(asking: Asking) -> None:
    """D-CM-47, and not more often than once a minute."""
    asking.good()
    question = asking.ask()
    assert asking.ask() == question and asking.handed_out() == [question]
    asking.answer(question)
    assert asking.ask() == question
    assert asking.question(question).code is None and asking.handed_out() == []
    wait = asking.world.one(
        "SELECT extract(epoch FROM not_before - now()) FROM meta_questions WHERE id = :i",
        i=question,
    )
    assert 50 < wait <= module.PAUSE_S == 60
    # What a person has just done does not wait.
    assert asking.ask(at_once=True) == question and asking.handed_out() == [question]


@pytest.mark.parametrize("at_once", [False, True])
def test_a_reason_that_comes_while_meta_answers(asking: Asking, at_once: bool) -> None:
    """The answer may be older than the reason, so it is asked once more. It counts all the same."""
    asking.good()
    question = asking.ask()

    def news(_: Call) -> dict[str, Any]:
        for _ in range(3):
            asking.ask(at_once=at_once)
        return {"data": {"is_valid": False}}

    asking.meta.on("GET", "/debug_token", news)
    row = asking.answer(question)
    assert (row.answered_at, row.taken_at, row.code) == (None, None, None)
    assert asking.state is not None and asking.state.code == "token_invalid"
    assert asking.handed_out() == ([question] if at_once else [])


def test_a_worker_that_dies_after_a_new_reason(asking: Asking) -> None:
    question = asking.ask()
    asking.world.rows(
        "UPDATE meta_questions SET taken_at = now() - interval '3 minutes' WHERE id = :i",
        i=question,
    )
    assert asking.handed_out() == [question] and asking.question(question).code is None


# --- Q7 ---


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE whatsapp_accounts SET suspended_at = now() WHERE id = :account",
        "UPDATE whatsapp_connections SET ended_at = now() WHERE id = :connection",
        "UPDATE meta_apps SET enabled = false WHERE id = :app",
        "UPDATE meta_app_access SET ended_at = now() WHERE app_id = :app",
    ],
)
def test_what_is_not_asked_about(asking: Asking, change: str) -> None:
    question = asking.add()
    ids = {"account": asking.to.account, "connection": asking.to.connection, "app": asking.to.app}
    if ":account" in change:
        with asking.world.migrator.begin() as conn:
            channel_rows.confirm(conn, asking.to.account)
    asking.world.rows(change, **{k: v for k, v in ids.items() if f":{k}" in change})
    assert asking.answer(question).code == "interrupted" and asking.meta.calls == []


def test_a_suspended_organisation(second: World, keys: KeyRing) -> None:
    asking = new_asking(second, second.tenant, keys)
    number = _connected_number(asking)
    question = asking.add("register", number=number)
    second.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    assert asking.handed_out() == []
    second.age("meta_questions", question, asked_at=1000, not_before=1000)
    asking.handed_out()
    row = asking.question(question)
    assert (row.code, row.sealed_pin, row.pin_key_id) == ("interrupted", None, None)


def test_another_organisations_question(asking: Asking, second: World) -> None:
    """N4."""
    question = asking.add()
    with pytest.raises(TenantSubjectMismatch):
        asking.answer(question, second.tenant)
    assert asking.question(question).taken_at is None


@pytest.mark.parametrize("kind", ["app_secret", "access_token"])
def test_without_a_secret_nobody_is_asked(asking: Asking, kind: str) -> None:
    """A: `no_secret` is no answer of Meta, so the last one stays."""
    asking.good()
    asking.answer(asking.add())
    calls = len(asking.meta.calls)
    asking.world.rows(
        "UPDATE vault_secrets SET ended_at = now(), end_reason = 'revoked' WHERE kind = :k"
        " AND ended_at IS NULL", k=kind,
    )  # fmt: skip
    assert asking.answer(asking.add()).code == "no_secret" and len(asking.meta.calls) == calls
    state = asking.state
    assert state is not None and (state.code, state.tried_code) == ("ok", "no_secret")


# --- C4: our app at Meta ---


def test_subscribing_is_shown_by_the_next_answer(asking: Asking) -> None:
    asking.good()
    asking.meta.on("POST", f"/{asking.to.waba_id}/subscribed_apps", {"success": True})
    question = asking.add("subscribe")
    assert asking.answer(question).code == "ok" and asking.state is None
    (again,) = asking.handed_out()
    asking.answer(again)
    assert asking.state is not None and asking.state.subscribed


def test_an_app_that_meta_lists_no_more(asking: Asking) -> None:
    """C5: since when it was there stays, so the page can say "any more"."""
    asking.good()
    asking.answer(asking.add())
    asking.meta.on("GET", f"/{asking.to.waba_id}/subscribed_apps", {"data": []})
    asking.answer(asking.add())
    state = asking.state
    assert state is not None and not state.subscribed
    assert state.subscribed_at is not None and state.subscribed_at < state.answered_at


# --- R: registering a number ---


def _connected_number(asking: Asking) -> int:
    with asking.world.migrator.begin() as conn:
        channel_rows.confirm(conn, asking.to.account)
        return channel_rows.add_number(conn, asking.tenant, asking.to.account, sending=False)


def _external(asking: Asking, number: int) -> str:
    return str(asking.world.one("SELECT external_id FROM channel_accounts WHERE id = :n", n=number))


@pytest.mark.parametrize(("says", "code"), [({"success": True}, "ok"), (Refuse(133005), "133005"),
                                            (Silence, "no_answer")])  # fmt: skip
def test_the_pin_is_gone_before_the_call(asking: Asking, says: Any, code: str) -> None:
    """R2, R4, D-CM-49."""
    number = _connected_number(asking)
    question = asking.add("register", number=number)
    seen: list[Any] = []

    def look(_: Call) -> Any:
        row = asking.question(question)
        seen.append((row.sealed_pin, row.pin_key_id, row.taken_at is not None))
        return says

    asking.meta.on("POST", f"/{_external(asking, number)}/register", look)
    row = asking.answer(question)
    assert seen == [(None, None, True)] and row.code == code
    (call,) = asking.meta.to("/register")
    assert call.json["pin"] == PIN
    assert asking.history() == (["channel_number.registered"] if code == "ok" else [])
    assert len(asking.handed_out()) == 1


def test_ten_tries_and_no_eleventh(asking: Asking) -> None:
    """R3: a taken question is a try, whatever became of it."""
    number = _connected_number(asking)
    asking.meta.on("POST", f"/{_external(asking, number)}/register", Refuse(133005))
    for _ in range(module.MOST_TRIES):
        assert asking.answer(asking.add("register", number=number)).code == "133005"
    refused = asking.answer(asking.add("register", number=number))
    assert (refused.code, refused.sealed_pin, refused.taken_at) == ("133016", None, None)
    assert len(asking.meta.to("/register")) == module.MOST_TRIES == 10
    asking.world.rows(
        "UPDATE meta_questions SET taken_at = taken_at - interval '73 hours'"
        " WHERE id = (SELECT min(id) FROM meta_questions)"
    )
    assert asking.answer(asking.add("register", number=number)).code == "133005"


def test_a_number_that_was_disconnected(asking: Asking) -> None:
    number = _connected_number(asking)
    question = asking.add("register", number=number)
    asking.world.rows("UPDATE channel_accounts SET status = 'disconnected' WHERE id = :n", n=number)
    row = asking.answer(question)
    assert (row.code, row.sealed_pin) == ("interrupted", None) and asking.meta.calls == []


def test_a_pin_that_cannot_be_opened(asking: Asking) -> None:
    number = _connected_number(asking)
    question = asking.add("register", number=number)
    asking.world.rows("UPDATE meta_questions SET sealed_pin = sealed_pin || '\\x00'")
    row = asking.answer(question)
    assert (row.code, row.sealed_pin) == ("no_secret", None) and asking.meta.calls == []
