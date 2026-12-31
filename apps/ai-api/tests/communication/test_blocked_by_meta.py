"""CM-M2 T1558 (FR-1549, FR-1550, FR-1556, SC-1505, SC-1506; specs/023 contracts/asking-meta.md A,
B, Q5): a lost access is noticed, ends the sending, and ends itself. With WhatsApp's own channel and
a Meta that the test plays. What asks because of news is in `test_processing.py`, and what one
answer means in `tests/unit/test_meta_answers.py`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from app.application.communication import upkeep
from app.application.communication.upkeep import ask_by_time
from app.infrastructure.vault import KeyRing
from app.providers.channels.whatsapp_cloud.account import PERMISSIONS

from tests.communication.asking import Asking, new_asking, with_number
from tests.communication.conftest import World
from tests.support import channel_rows
from tests.support.scripted_meta import Refuse, Silence

BLOCKED = "whatsapp_account.blocked"
RELEASED = "whatsapp_account.released"


@pytest.fixture
def line(asking: Asking) -> Asking:
    """A connected account with a number, and a customer who has just written."""
    with_number(asking)
    asking.world.write()
    asking.meta.on(
        "POST", f"/{asking.world.external_id}/messages",
        lambda call: {"messages": [{"id": f"wamid.{len(asking.meta.calls)}"}]},
    )  # fmt: skip
    asking.answer(asking.ask())
    return asking


def _state(asking: Asking) -> Any:
    assert asking.state is not None
    return asking.state


def _sent(asking: Asking) -> tuple[str, str | None]:
    reply = asking.world.reply()
    asking.world.send(reply)
    row = asking.world.outbound(reply)
    return row.send_state, row.error_code


def _token(line: Asking, **data: Any) -> None:
    line.meta.on("GET", "/debug_token", {"data": {
        "app_id": line.app_id, "is_valid": True, "expires_at": 0, "scopes": list(PERMISSIONS),
        **data,
    }})  # fmt: skip


def _account(line: Asking, says: str, **more: Any) -> None:
    line.meta.on("GET", f"/{line.to.waba_id}", {
        "id": line.to.waba_id, "name": "Shop", **more,
        "health_status": {"entities": [
            {"entity_type": "WABA", "can_send_message": says, "errors": [{"error_code": 141000}]},
        ]},
    })  # fmt: skip


def _revoked(line: Asking) -> None:
    _token(line, is_valid=False)


def _of_another_app(line: Asking) -> None:
    _token(line, app_id="1")


def _without_a_right(line: Asking) -> None:
    _token(line, scopes=[PERMISSIONS[0]])


def _wrong_app_secret(line: Asking) -> None:
    line.meta.on("GET", "/debug_token", Refuse(190))


def _no_access(line: Asking) -> None:
    line.meta.on("GET", f"/{line.to.waba_id}", Refuse(100))


def _disabled(line: Asking) -> None:
    _account(line, "BLOCKED", status="DISABLED")


def _restricted(line: Asking) -> None:
    _account(line, "BLOCKED", status="ACTIVE")


@pytest.mark.parametrize(
    ("lost", "reason"),
    [
        (_revoked, "token_invalid"),
        (_of_another_app, "wrong_app"),
        (_without_a_right, "missing_permission"),
        (_wrong_app_secret, "wrong_app_secret"),
        (_no_access, "no_access"),
        (_disabled, "account_disabled"),
        (_restricted, "account_restricted"),
    ],
)
def test_each_reason_blocks_and_ends(
    line: Asking, lost: Callable[[Asking], None], reason: str
) -> None:
    """A, B1, B3, B4: one entry for each change, and no call for a reply while it lasts."""
    assert _sent(line) == ("accepted", None) and line.history() == []
    lost(line)
    line.answer(line.ask(at_once=True))
    state = _state(line)
    since = state.blocked_since
    assert (state.blocked_reason, state.code) == (reason, reason) and since is not None
    calls = len(line.meta.to("/messages"))
    assert _sent(line) == ("blocked", "META_BLOCKED")
    assert len(line.meta.to("/messages")) == calls
    line.world.write("Is somebody there?")  # Receiving goes on.
    # The same again is no news, and it is still since then.
    line.answer(line.ask(at_once=True))
    assert _state(line).blocked_since == since and line.history() == [BLOCKED]

    _token(line)
    _account(line, "AVAILABLE")
    line.answer(line.ask(at_once=True))
    state = _state(line)
    assert (state.blocked_reason, state.blocked_since) == (None, None)
    assert line.history() == [BLOCKED, RELEASED]
    entry = line.world.rows(
        "SELECT * FROM audit_events WHERE action = :a ORDER BY id DESC LIMIT 1", a=BLOCKED
    )[0]
    assert (entry.metadata, entry.subject_id) == ({"reason": reason}, line.to.account)
    assert _sent(line) == ("accepted", None)


@pytest.mark.parametrize("answer", [Silence, Refuse(4), Refuse(2), Refuse(999)])
@pytest.mark.parametrize("blocked", [False, True])
def test_no_clear_answer_changes_nothing(line: Asking, answer: Any, blocked: bool) -> None:
    """A1, N2: neither blocks nor releases."""
    if blocked:
        _revoked(line)
        line.answer(line.ask(at_once=True))
    before, history = _state(line), line.history()
    line.meta.on("GET", "/debug_token", answer)
    line.answer(line.ask(at_once=True))
    after = _state(line)
    assert (after.blocked_reason, after.blocked_since, after.code, after.answered_at) == (
        before.blocked_reason, before.blocked_since, before.code, before.answered_at,
    )  # fmt: skip
    assert after.tried_at > before.tried_at and line.history() == history


# --- B2: a person's pause and Meta's block ---


def _pause(line: Asking, status: str) -> None:
    line.world.rows(
        "UPDATE channel_accounts SET status = :s WHERE id = :n", s=status, n=line.world.account
    )


def _block(line: Asking, on: bool) -> None:
    _token(line, is_valid=not on)
    line.answer(line.ask(at_once=True))


@pytest.mark.parametrize(
    "steps",
    [
        ("pause", "block", "resume", "release"),
        ("pause", "block", "release", "resume"),
        ("block", "pause", "release", "resume"),
        ("block", "pause", "resume", "release"),
    ],
)
def test_paused_and_blocked_are_two_facts(line: Asking, steps: tuple[str, ...]) -> None:
    """FR-1549: it sends only when both are clear, whatever ended last."""
    paused = blocked = False
    for step in steps:
        match step:
            case "pause" | "resume":
                paused = step == "pause"
                _pause(line, "paused" if paused else "active")
            case _:
                blocked = step == "block"
                _block(line, blocked)
        status = line.world.one("SELECT status FROM channel_accounts WHERE id = :n",
                                n=line.world.account)  # fmt: skip
        assert status == ("paused" if paused else "active")
        assert (_state(line).blocked_reason is not None) == blocked
        assert _sent(line)[0] == ("blocked" if paused or blocked else "accepted")
    assert line.history() == [BLOCKED, RELEASED]


def test_a_blocked_number_is_not_its_account(line: Asking) -> None:
    """A5: the other number goes on, and each change is one entry."""
    world = line.world
    first, other = world.external_id, channel_rows.digits()
    with world.migrator.begin() as conn:
        channel_rows.add_number(conn, line.tenant, line.to.account, external_id=other)

    def listed(**status: str) -> None:
        line.meta.on("GET", f"/{line.to.waba_id}/phone_numbers", {"data": [
            {"id": number, "host_platform": "CLOUD_API", "status": status.get(name, "CONNECTED")}
            for name, number in (("first", first), ("other", other)) if status.get(name) != "gone"
        ]})  # fmt: skip
        line.answer(line.ask(at_once=True))

    def held() -> list[bool]:
        return [row.number_blocked for row in world.rows(
            "SELECT r.number_blocked FROM channel_readiness r JOIN channel_accounts n"
            " ON n.id = r.channel_account_id WHERE n.whatsapp_account_id = :a ORDER BY n.id",
            a=line.to.account,
        )]  # fmt: skip

    for word in ("BANNED", "gone"):
        listed(first=word)
        assert (held(), _state(line).blocked_reason) == ([True, False], None)
        assert _sent(line) == ("blocked", "META_BLOCKED")
        listed(first=word)
        listed()
        assert held() == [False, False] and _sent(line)[0] == "accepted"
    blocked, released = "channel_number.blocked", "channel_number.released"
    assert line.history() == [blocked, released, blocked, released]


# --- Q5: what asks ---


def test_a_refused_reply_ends_the_sending_within_a_minute(line: Asking) -> None:
    """FR-1550, SC-1506: Meta's refusal asks, the answer blocks, a new token starts it again."""
    world = line.world
    world.rows("UPDATE meta_questions SET answered_at = answered_at - interval '61 seconds'")
    messages = f"/{world.external_id}/messages"
    line.meta.on("POST", messages, Refuse(190))
    _revoked(line)
    assert _sent(line) == ("rejected", "190")
    (question,) = line.handed_out()
    line.answer(question)
    assert _state(line).blocked_reason == "token_invalid"
    assert _sent(line) == ("blocked", "META_BLOCKED") and len(line.meta.to("/messages")) == 1

    # A person enters a new one, which is a question of its own (Q5).
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, line.to.secret, "replaced")
        channel_rows.add_secret(
            conn, "access_token", "a new token", token=line.to.token, tenant=line.tenant
        )
    _token(line)
    line.meta.on("POST", messages, {"messages": [{"id": "wamid.again"}]})
    line.answer(line.add())
    assert _sent(line) == ("accepted", None)
    assert line.meta.to("/messages")[-1].token == "a new token"
    assert line.history() == [BLOCKED, RELEASED]


def _by_time(line: Asking) -> list[tuple[int, str]]:
    """What this pass has asked."""
    with line.world.app.connect() as conn:
        ask_by_time(conn)
    rows = line.world.rows(
        "SELECT connection_id, kind FROM meta_questions"
        " WHERE answered_at IS NULL AND taken_at IS NULL ORDER BY connection_id, kind"
    )
    return [(row.connection_id, row.kind) for row in rows]


def _all_answered(line: Asking, *, ago: int = 0, code: str = "ok") -> None:
    line.world.rows(
        "UPDATE meta_questions SET taken_at = now() - make_interval(secs => :s),"
        " asked_at = now() - make_interval(secs => :s),"
        " not_before = now() - make_interval(secs => :s),"
        " answered_at = now() - make_interval(secs => :s), code = :code", s=ago, code=code,
    )  # fmt: skip


def test_an_hour_asks(line: Asking) -> None:
    """The account itself, and its templates, because it sends."""
    both = [(line.to.connection, "connection"), (line.to.connection, "templates")]
    assert upkeep.ASK_AGAIN_S == 3600
    assert _by_time(line) == both[1:]  # The connection was asked about a moment ago.
    _all_answered(line, ago=3590)
    assert _by_time(line) == []
    _all_answered(line, ago=3610)
    assert _by_time(line) == both
    before = line.world.rows("SELECT * FROM meta_questions ORDER BY id")
    assert _by_time(line) == both
    assert line.world.rows("SELECT * FROM meta_questions ORDER BY id") == before
    # A person's answer is as good as the job's.
    line.world.rows("DELETE FROM meta_questions")
    line.answer(line.add())
    assert _by_time(line) == both[1:]


def test_a_question_that_was_interrupted_is_no_answer(line: Asking) -> None:
    _by_time(line)
    _all_answered(line, ago=70, code="interrupted")
    assert [kind for _, kind in _by_time(line)] == ["connection", "templates"]


def test_an_account_that_is_not_connected_yet_and_one_that_only_receives(line: Asking) -> None:
    """Both are asked about, and their templates are not read."""
    world = line.world
    with world.migrator.begin() as conn:
        new = channel_rows.connected(conn, line.tenant)
        app = channel_rows.add_app(conn, line.tenant)
        receives = channel_rows.connect(
            conn, line.tenant, line.to.account, app, for_sending=False,
            token=channel_rows.add_token(conn, line.tenant, app),
        )  # fmt: skip
        without = channel_rows.add_waba(conn, line.tenant)
        channel_rows.connect(conn, line.tenant, without, line.to.app)
    asked = _by_time(line)
    assert (new.connection, "connection") in asked and (receives, "connection") in asked
    assert [kind for _, kind in asked].count("templates") == 1 and len(asked) == 3


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE whatsapp_accounts SET suspended_at = now()",
        "UPDATE whatsapp_connections SET ended_at = now()",
        "UPDATE whatsapp_connections SET token_id = NULL",
        "UPDATE meta_apps SET enabled = false",
        "UPDATE meta_app_access SET ended_at = now()",
    ],
)
def test_what_time_does_not_ask_about(line: Asking, change: str) -> None:
    """Q7."""
    _all_answered(line, ago=9999)
    line.world.rows(change)
    assert _by_time(line) == []


def test_a_suspended_organisation_and_one_with_trouble(
    line: Asking, second: World, keys: KeyRing, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = new_asking(second, second.tenant, keys)
    _all_answered(line)
    due = upkeep._due

    def fails(conn: Any, tenant: int) -> Any:
        if tenant == line.tenant:
            raise RuntimeError("planted")
        return due(conn, tenant)  # type: ignore[arg-type]

    monkeypatch.setattr(upkeep, "_due", fails)
    assert (other.to.connection, "connection") in _by_time(line)
    second.rows("DELETE FROM meta_questions")
    second.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    assert _by_time(line) == []


# --- B5, B6 ---


def test_a_connection_that_only_receives_blocks_no_reply(line: Asking) -> None:
    """B6: it has its own state, and the account's history has no entry."""
    world = line.world
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, line.tenant)
        other = channel_rows.connect(
            conn, line.tenant, line.to.account, app, for_sending=False,
            token=channel_rows.add_token(conn, line.tenant, app),
        )  # fmt: skip
    world.rows(
        "INSERT INTO meta_connection_state (tenant_id, connection_id, tried_code, blocked_reason,"
        " blocked_since) VALUES (:t, :c, 'no_access', 'no_access', now())", t=line.tenant, c=other,
    )  # fmt: skip
    assert _sent(line) == ("accepted", None) and line.history() == []


def test_waiting_files_are_due_when_it_ends(line: Asking) -> None:
    """B5."""
    _block(line, True)
    world = line.world
    world.rows(
        "INSERT INTO message_attachments (tenant_id, message_id, provider_media_id, download_state,"
        " not_before) SELECT tenant_id, id, '77', 'pending', now() + interval '1 hour'"
        " FROM messages WHERE tenant_id = :t", t=line.tenant,
    )  # fmt: skip
    _block(line, True)
    waits = "SELECT not_before > now() FROM message_attachments"
    assert world.one(waits) is True
    _block(line, False)
    assert world.one(waits) is False
    # And no reply that was refused leaves now.
    assert [row.send_state for row in world.rows("SELECT send_state FROM outbound_messages")] == []
