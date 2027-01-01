"""CM-M2 T1559 (FR-1553…FR-1556, SC-1510; specs/023 contracts/asking-meta.md T, N3, N4): a token
that ends is replaced by a new one that was tested, and by nothing else."""

from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from app.application.communication import renewal
from app.application.communication.credentials import held_by
from app.application.communication.upkeep import ask_by_time
from app.application.platform.tenancy import tenant_transaction
from app.infrastructure.vault import KeyRing, fingerprint
from app.providers.channels.whatsapp_cloud.account import PERMISSIONS

from tests.communication.asking import Asking, with_number
from tests.communication.conftest import World
from tests.support import channel_rows
from tests.support.scripted_meta import Call, Refuse, Silence

NEW = "EAAplanted-renewed-token"
EXCHANGE = "/oauth/access_token"


def _in_days(days: float) -> datetime:
    return (datetime.now(UTC) + timedelta(days=days)).replace(microsecond=0)


def _about(asking: Asking, **more: Any) -> dict[str, Any]:
    return {"data": {"app_id": asking.app_id, "is_valid": True, "scopes": list(PERMISSIONS),
                     "expires_at": int(_in_days(60).timestamp()), **more}}  # fmt: skip


@pytest.fixture
def line(asking: Asking) -> Asking:
    """A connected account whose token ends in 19 days, and a Meta that renews it."""
    with_number(asking)
    asking.answer(asking.ask())
    _ends(asking, 19)
    asking.meta.on("GET", EXCHANGE, {"access_token": NEW, "token_type": "bearer"})
    asking.meta.on("GET", "/debug_token", _about(asking))
    asking.world.rows("UPDATE meta_questions SET answered_at = now()")
    return asking


def _ends(asking: Asking, days: float | None) -> None:
    asking.world.rows(
        "UPDATE channel_tokens SET expires_at = :at, never_ends = CAST(:at AS timestamptz) IS NULL"
        " WHERE id = :k", at=None if days is None else _in_days(days), k=asking.to.token,
    )  # fmt: skip


def _renewals(asking: Asking) -> list[int]:
    """What this pass asks to renew, by connection."""
    with asking.world.app.connect() as conn:
        ask_by_time(conn)
    return [row.connection_id for row in asking.world.rows(
        "SELECT connection_id FROM meta_questions WHERE kind = 'renew' AND answered_at IS NULL"
        " AND taken_at IS NULL ORDER BY connection_id"
    )]  # fmt: skip


def _renew(asking: Asking) -> str:
    return str(asking.answer(asking.ask("renew", at_once=True)).code)


def _token(asking: Asking) -> Any:
    return asking.world.rows("SELECT * FROM channel_tokens WHERE id = :k", k=asking.to.token)[0]


def _value(asking: Asking) -> str:
    """What the next call is sent with."""
    with asking.world.app.connect() as conn, tenant_transaction(conn, asking.tenant):
        held = held_by(conn, asking.tenant, asking.to.connection, asking.keys)
        return held.credentials.token.reveal()


# --- T1, T5: which, and when ---


@pytest.mark.parametrize(
    ("days", "renewed"), [(21, False), (20.1, False), (19.9, True), (1, True), (-0.1, False),
                          (None, False)],
)  # fmt: skip
def test_from_twenty_days_before_the_end(line: Asking, days: float | None, renewed: bool) -> None:
    assert renewal.FROM_DAYS == 20
    _ends(line, days)
    assert _renewals(line) == ([line.to.connection] if renewed else [])


def test_once_a_day_until_it_works(line: Asking) -> None:
    line.meta.on("GET", EXCHANGE, Refuse(2))
    before = _value(line)
    (first,) = _renewals(line)
    assert first == line.to.connection
    (question,) = [q for q in line.handed_out() if line.question(q).kind == "renew"]
    assert line.answer(question).code == "no_answer"
    assert _token(line).renewal_code == "no_answer" and _value(line) == before
    assert _renewals(line) == []
    for hours, again in ((23, []), (24.1, [first])):
        line.world.rows(
            "UPDATE channel_tokens SET renewal_tried_at = now() - make_interval(secs => :s)",
            s=hours * 3600,
        )
        assert _renewals(line) == again
    line.meta.on("GET", EXCHANGE, {"access_token": NEW})
    assert _renew(line) == "ok" and _value(line) == NEW
    # It ends in 60 days now.
    line.world.rows("UPDATE channel_tokens SET renewal_tried_at = now() - interval '9 days'")
    assert _renewals(line) == []


def test_a_worker_that_dies_has_had_its_try(line: Asking, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.application.communication import meta_questions

    async def dies(*_: Any) -> None:
        raise SystemExit

    monkeypatch.setattr(meta_questions, "renew", dies)
    with pytest.raises(SystemExit):
        _renew(line)
    assert _token(line).renewal_code == "interrupted" and _renewals(line) == []


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE whatsapp_connections SET ended_at = now()",
        "UPDATE whatsapp_accounts SET suspended_at = now()",
        "UPDATE meta_apps SET enabled = false",
        "UPDATE vault_secrets SET ended_at = now(), end_reason = 'leaked'"
        " WHERE kind = 'access_token'",
    ],
)
def test_what_is_not_renewed(line: Asking, change: str) -> None:
    line.world.rows(change)
    assert _renewals(line) == []


# --- T2, T3: the exchange, and storing ---


def test_the_new_one_takes_its_place(line: Asking) -> None:
    former = _value(line)
    calls = len(line.meta.calls)
    assert _renew(line) == "ok"
    exchange, *questions = line.meta.calls[calls:]
    # T2: with the app's own secret, for 60 days, and then everything is asked with the new one.
    assert exchange.query["fb_exchange_token"] == former
    assert exchange.query["set_token_expires_in_60_days"] == "true"
    assert exchange.query["client_id"] == line.app_id and "authorization" not in exchange.headers
    assert questions[0].query["input_token"] == NEW
    assert {call.token for call in questions[1:]} == {NEW}

    assert _value(line) == NEW
    token = _token(line)
    assert abs((token.expires_at - _in_days(60)).total_seconds()) < 60 and not token.never_ends
    assert token.renewal_code == "ok"
    old, new = line.world.rows(
        "SELECT * FROM vault_secrets WHERE token_id = :k ORDER BY id", k=line.to.token
    )
    assert (old.end_reason, new.ended_at, token.checked_secret_id) == ("replaced", None, new.id)
    assert line.history() == ["access_token.renewed"]
    entry = line.world.rows(
        "SELECT * FROM audit_events WHERE action = 'access_token.renewed' ORDER BY id DESC LIMIT 1"
    )[0]
    assert (entry.subject_type, entry.subject_id) == ("vault_secret", new.id)
    assert entry.metadata == {
        "app_id": line.to.app, "fingerprint": fingerprint(NEW.encode()), "former": old.fingerprint,
    }  # fmt: skip
    # And the page is told what the new one reaches.
    (question,) = line.handed_out()
    assert line.question(question).kind == "connection" and line.answer(question).code == "ok"


def test_one_that_never_ends_any_more(line: Asking) -> None:
    line.meta.on("GET", "/debug_token", _about(line, expires_at=0))
    assert _renew(line) == "ok"
    token = _token(line)
    assert (token.expires_at, token.never_ends) == (None, True)


def _no_access(line: Asking) -> None:
    line.meta.on("GET", f"/{line.to.waba_id}", Refuse(100))


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda line: line.meta.on("GET", EXCHANGE, Refuse(190)), "token_invalid"),
        (lambda line: line.meta.on("GET", EXCHANGE, Refuse(100)), "other"),
        (lambda line: line.meta.on("GET", EXCHANGE, Silence), "no_answer"),
        (lambda line: line.meta.on("GET", EXCHANGE, {"token_type": "bearer"}), "no_answer"),
        (lambda line: line.meta.on("GET", EXCHANGE, {"access_token": "two words"}), "no_answer"),
        (lambda line: line.meta.on("GET", "/debug_token", _about(line, is_valid=False)),
         "token_invalid"),
        (lambda line: line.meta.on("GET", "/debug_token", _about(line, scopes=[PERMISSIONS[0]])),
         "missing_permission"),
        (lambda line: line.meta.on("GET", "/debug_token", _about(line, app_id="1")), "wrong_app"),
        (lambda line: line.meta.on("GET", "/debug_token", Silence), "no_answer"),
        # It would end no later, or nobody knows when.
        (lambda line: line.meta.on(
            "GET", "/debug_token", _about(line, expires_at=int(_in_days(18).timestamp()))),
         "other"),
        (lambda line: line.meta.on("GET", "/debug_token", _about(line, expires_at="soon")),
         "other"),
        (_no_access, "no_access"),
    ],
)  # fmt: skip
def test_a_new_one_that_is_no_better_is_not_stored(
    line: Asking, change: Callable[[Asking], None], code: str
) -> None:
    before, rows = _value(line), line.world.count("vault_secrets")
    ends = _token(line).expires_at
    change(line)
    assert _renew(line) == code
    token = _token(line)
    assert (token.renewal_code, token.expires_at) == (code, ends)
    assert _value(line) == before and line.world.count("vault_secrets") == rows
    assert line.history() == []


def test_a_person_enters_another_one_meanwhile(line: Asking) -> None:
    """Q3: theirs counts, and nothing of ours is stored."""

    def meanwhile(_: Call) -> dict[str, Any]:
        with line.world.migrator.begin() as conn:
            channel_rows.end_secret(conn, line.to.secret, "replaced")
            channel_rows.add_secret(
                conn, "access_token", "a person's", token=line.to.token, tenant=line.tenant
            )
        return {"access_token": NEW}

    line.meta.on("GET", EXCHANGE, meanwhile)
    assert _renew(line) == "changed"
    assert _value(line) == "a person's" and line.history() == []
    # What became of the former one's renewal says nothing about theirs.
    line.answer(line.ask(at_once=True))
    token = _token(line)
    assert (token.renewal_code, token.renewal_tried_at) == (None, None)


def test_a_question_that_comes_too_late_renews_nothing(line: Asking) -> None:
    """T5: the token has ended, or never ends, since it was asked for."""
    calls = len(line.meta.calls)
    for days in (-1, None):
        _ends(line, days)
        assert _renew(line) == "changed"
    assert len(line.meta.calls) == calls and _token(line).renewal_code is None


def test_without_a_key_of_the_worker_the_former_stays(line: Asking) -> None:
    before = _value(line)
    line.world.rows("UPDATE vault_keys SET retired_at = now() WHERE reader = 'worker'")
    assert _renew(line) == "no_secret"
    assert (_token(line).renewal_code, _value(line)) == ("no_secret", before)
    assert line.history() == []


def test_replies_go_on_during_the_change(line: Asking) -> None:
    """T4: one that has read the former token still leaves with it, and the next has the new one."""
    world = line.world
    world.write()
    former = _value(line)
    line.meta.on("POST", f"/{world.external_id}/messages", {"messages": [{"id": "wamid.1"}]})
    first = world.reply()

    def meanwhile(_: Call) -> dict[str, Any]:
        with ThreadPoolExecutor(1) as another:
            another.submit(world.send, first).result()
        return {"access_token": NEW}

    line.meta.on("GET", EXCHANGE, meanwhile)
    assert _renew(line) == "ok"
    line.meta.on("POST", f"/{world.external_id}/messages", {"messages": [{"id": "wamid.2"}]})
    second = world.reply()
    world.send(second)
    assert [call.token for call in line.meta.to("/messages")] == [former, NEW]
    assert {world.outbound(reply).send_state for reply in (first, second)} == {"accepted"}


# --- One token for several accounts ---


def _second_account(line: Asking, answer: Any) -> tuple[int, int, str]:
    """With the same token. Returns the connection, the account and Meta's ID of it."""
    waba = channel_rows.digits()
    with line.world.migrator.begin() as conn:
        account = channel_rows.add_waba(conn, line.tenant, waba_id=waba)
        connection = channel_rows.connect(
            conn, line.tenant, account, line.to.app, token=line.to.token
        )
    line.meta.on("GET", f"/{waba}", answer)
    line.meta.on("GET", f"/{waba}/phone_numbers", {"data": []})
    line.meta.on("GET", f"/{waba}/subscribed_apps", {"data": []})
    return connection, account, waba


_GOOD = {"id": "1", "health_status": {"entities": [
    {"entity_type": "WABA", "can_send_message": "AVAILABLE"}
]}}  # fmt: skip


def test_two_accounts_with_one_token(line: Asking) -> None:
    """T1, T2: one question, both are asked about, and both are asked again."""
    connection, _, waba = _second_account(line, _GOOD)
    assert _renewals(line) == [line.to.connection]
    line.world.rows("DELETE FROM meta_questions")
    calls = len(line.meta.calls)
    assert _renew(line) == "ok"
    asked = [call.path for call in line.meta.calls[calls:]]
    assert f"/{waba}" in asked and f"/{line.to.waba_id}" in asked
    assert asked.count(EXCHANGE) == 1
    again = line.world.rows("SELECT connection_id FROM meta_questions WHERE kind = 'connection'")
    assert {row.connection_id for row in again} == {line.to.connection, connection}


def test_one_that_reaches_less_is_not_stored(line: Asking) -> None:
    _second_account(line, Refuse(100))
    before = _value(line)
    assert _renew(line) == "no_access" and _value(line) == before


def test_an_account_that_was_lost_before_costs_the_other_nothing(line: Asking) -> None:
    """D-CM-72: what the former token did not reach either is no reason to let it end."""
    connection, account, waba = _second_account(line, Refuse(100))
    line.world.rows(
        "INSERT INTO meta_connection_state (tenant_id, connection_id, secret_id, waba_id, code,"
        " answered_at, tried_code, blocked_reason, blocked_since) VALUES (:t, :c, :s, :w,"
        " 'no_access', now(), 'no_access', 'no_access', now())",
        t=line.tenant, c=connection, s=line.to.secret, w=waba,
    )  # fmt: skip
    assert _renew(line) == "ok" and _value(line) == NEW
    # One that a super admin has suspended is not asked about at all (Q7).
    line.world.rows("DELETE FROM meta_questions")
    _ends(line, 5)
    line.world.rows("UPDATE whatsapp_accounts SET suspended_at = now() WHERE id = :a", a=account)
    line.meta.on("GET", EXCHANGE, {"access_token": NEW + "2"})
    calls = len(line.meta.calls)
    assert _renew(line) == "ok"
    assert f"/{waba}" not in [call.path for call in line.meta.calls[calls:]]


# --- N3 ---


def test_no_line_names_a_token(
    line: Asking, caplog: pytest.LogCaptureFixture, second: World, keys: KeyRing
) -> None:
    former = _value(line)
    with caplog.at_level(logging.DEBUG):
        _renew(line)
        line.meta.on("GET", EXCHANGE, Silence)
        _ends(line, 3)
        _renew(line)
    for value in (former, NEW, "app secret"):
        assert value not in caplog.text
    held = line.world.rows("SELECT details::text AS d, code FROM meta_questions")
    assert all(former not in row.d and NEW not in row.d for row in held)
