"""What only Meta's answer opens (FR-1503, FR-1506, FR-1513, SC-1509; specs/023 data-model.md
§1…§3), as the migrator, whom no privilege stops. Every row here is made the real way: nothing is
set aside."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from threading import Thread
from typing import Any

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import _empty
from tests.platform.conftest import add_user
from tests.support import channel_rows as rows
from tests.support.channel_rows import CONFIRM, Connected

NUMBER = """
    INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name,
                                  whatsapp_account_id, account_in_use)
    SELECT a.tenant_id, 'whatsapp_cloud', :e, 'Support', a.id, a.in_use
    FROM whatsapp_accounts a WHERE a.id = :a RETURNING id
"""
SEND = "UPDATE channel_accounts SET sending_enabled = true WHERE id = :id"
RECEIVE = "UPDATE webhook_addresses SET receiving = true WHERE id = :id"


@pytest.fixture
def two(migrator: Connection) -> int:
    return int(
        migrator.scalar(text("SELECT create_tenant('wa-two', 'Two', 'ar', 'UTC', true)")) or 0
    )


@pytest.fixture
def mine(migrator: Connection) -> Connected:
    return rows.connected(migrator, 1)


def _refused(
    conn: Connection, sql: str, name: str, error_type: type[Exception] = CheckViolation, /,
    **values: Any,
) -> None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql), values)
    assert isinstance(error.value.orig, error_type), error.value.orig
    assert name in str(error.value.orig)


def _run(conn: Connection, sql: str, **values: Any) -> Any:
    result = conn.execute(text(sql), values)
    return result.scalar() if result.returns_rows else None


# --- An account ---


def test_metas_answer_confirms(migrator: Connection, mine: Connected) -> None:
    rows.answer(migrator, mine)
    _run(migrator, CONFIRM, id=mine.account)
    assert _run(migrator, "SELECT in_use FROM whatsapp_accounts")
    # From then on nothing asks for an answer again.
    rows.answer(migrator, mine, code="no_access", tried_code="no_access")
    _run(migrator, "UPDATE whatsapp_accounts SET name = 'B', suspended_at = now()")
    _run(migrator, "UPDATE whatsapp_accounts SET suspended_at = NULL")


def _nothing(conn: Connection, mine: Connected) -> None:
    pass


def _old(conn: Connection, mine: Connected) -> None:
    rows.answer(conn, mine, ago=15 * 60 + 1)


def _bad(conn: Connection, mine: Connected) -> None:
    rows.answer(conn, mine, code="missing_permission")


def _only_tried(conn: Connection, mine: Connected) -> None:
    rows.answer(conn, mine)
    _run(
        conn, "UPDATE meta_connection_state SET code = NULL, answered_at = NULL, tried_at = now()"
    )


def _other_id(conn: Connection, mine: Connected) -> None:
    rows.answer(conn, mine)
    _run(conn, "UPDATE whatsapp_accounts SET waba_id = :w WHERE id = :a", w=rows.digits(),
         a=mine.account)  # fmt: skip


def _former_token(conn: Connection, mine: Connected) -> None:
    rows.answer(conn, mine)
    rows.end_secret(conn, mine.secret, "replaced")
    rows.add_secret(conn, "access_token", "new", token=mine.token, tenant=1)


def _another_place(conn: Connection, mine: Connected) -> None:
    """The connection has another token since."""
    rows.answer(conn, mine)
    token = rows.add_token(conn, 1, mine.app)
    rows.add_secret(conn, "access_token", "new", token=token, tenant=1)
    _run(conn, "UPDATE whatsapp_connections SET token_id = :k", k=token)


def _ended(conn: Connection, mine: Connected) -> None:
    rows.answer(conn, mine)
    _run(conn, "UPDATE whatsapp_connections SET ended_at = now()")


def _of_another_account(conn: Connection, mine: Connected) -> None:
    """The answer is good, and about an account beside it, also under this ID."""
    beside = rows.connected(conn, 1)
    rows.answer(conn, beside, waba_id=mine.waba_id)


@pytest.mark.parametrize(
    "before",
    [_nothing, _old, _bad, _only_tried, _other_id, _former_token, _another_place, _ended,
     _of_another_account],
)  # fmt: skip
def test_no_other_way_to_a_confirmation(
    migrator: Connection, mine: Connected, before: Callable[[Connection, Connected], None]
) -> None:
    before(migrator, mine)
    _refused(migrator, CONFIRM, "not_confirmed_by_meta", id=mine.account)


def test_a_person_confirms_nothing(migrator: Connection, mine: Connected) -> None:
    """FR-1503: also not beside a good answer."""
    rows.answer(migrator, mine)
    _refused(
        migrator,
        "UPDATE whatsapp_accounts SET confirmed_at = now(), confirmed_by = 'super_admin',"
        " confirmed_by_user_id = :u WHERE id = :id",
        "not_confirmed_by_meta", id=mine.account, u=add_user(migrator, "wa-admin"),
    )  # fmt: skip


def test_no_account_starts_confirmed(migrator: Connection) -> None:
    _refused(
        migrator,
        "INSERT INTO whatsapp_accounts (tenant_id, waba_id, name, confirmed_at, confirmed_by)"
        " VALUES (1, '1234567', 'A', now(), 'meta')",
        "not_confirmed_by_meta",
    )


def test_a_confirmed_id_is_nobody_elses(migrator: Connection, mine: Connected, two: int) -> None:
    theirs = rows.connected(migrator, two, waba_id=mine.waba_id)
    for each in (mine, theirs):
        rows.answer(migrator, each)
    _run(migrator, CONFIRM, id=mine.account)
    _refused(
        migrator, CONFIRM, "uq_whatsapp_account_confirmed", UniqueViolation, id=theirs.account
    )


# --- A number ---


def test_only_a_connected_account_takes_a_number(
    migrator: Connection, mine: Connected, two: int
) -> None:
    """D-CM-79. Both have a token that works for the same account, and Meta lists its number."""
    theirs = rows.connected(migrator, two, waba_id=mine.waba_id)
    external = rows.digits()
    for each in (mine, theirs):
        rows.answer(migrator, each)
        rows.list_number(migrator, each.tenant, each.account, external)
    _refused(migrator, NUMBER, "account_not_connected", e=external, a=theirs.account)
    _run(migrator, CONFIRM, id=mine.account)
    _refused(migrator, NUMBER, "account_not_connected", e=external, a=theirs.account)
    number = _run(migrator, NUMBER, e=external, a=mine.account)
    # Nor does it move to an account that is not connected.
    beside = rows.connected(migrator, 1).account
    rows.list_number(migrator, 1, beside, external)
    _refused(
        migrator, "UPDATE channel_accounts SET whatsapp_account_id = :a, account_in_use = false"
        " WHERE id = :id", "account_not_connected", a=beside, id=number,
    )  # fmt: skip


def test_only_a_number_of_metas_list(migrator: Connection, mine: Connected) -> None:
    rows.confirm(migrator, mine.account)
    listed, gone, elsewhere = (rows.digits() for _ in range(3))
    rows.list_number(migrator, 1, mine.account, listed)
    rows.list_number(migrator, 1, mine.account, gone, listed=False)
    rows.list_number(migrator, 1, rows.connected(migrator, 1).account, elsewhere)
    for number in (rows.digits(), gone, elsewhere):
        _refused(migrator, NUMBER, "number_not_listed", e=number, a=mine.account)
    number = _run(migrator, NUMBER, e=listed, a=mine.account)
    assert _run(migrator, "SELECT confirmed_at IS NOT NULL FROM channel_accounts")
    # Nor does it turn into another one.
    change = "UPDATE channel_accounts SET external_id = :other WHERE id = :id"
    _refused(migrator, change, "number_not_listed", id=number, other=gone)
    alone = (
        "UPDATE channel_accounts SET whatsapp_account_id = NULL, account_in_use = false"
        " WHERE id = :id"
    )
    _refused(migrator, alone, "account_not_connected", id=number)


def test_another_organisations_list_is_not_mine(
    migrator: Connection, mine: Connected, two: int
) -> None:
    rows.confirm(migrator, mine.account)
    number = rows.digits()
    rows.list_number(migrator, two, rows.connected(migrator, two).account, number)
    _refused(migrator, NUMBER, "number_not_listed", e=number, a=mine.account)


def test_a_confirmed_number_stays_confirmed(migrator: Connection, mine: Connected) -> None:
    rows.confirm(migrator, mine.account)
    number = rows.add_number(migrator, 1, mine.account)
    for value in ("NULL", "confirmed_at + interval '1 second'"):
        _refused(
            migrator, f"UPDATE channel_accounts SET confirmed_at = {value} WHERE id = :id",
            "number_stays_confirmed", id=number,
        )  # fmt: skip
    # It is no longer on the list: what is here stays, and messages keep arriving.
    _run(migrator, "UPDATE meta_numbers SET listed = false")
    _run(migrator, "UPDATE channel_accounts SET display_name = 'B', status = 'paused'")


def test_an_old_number_is_confirmed_by_the_list(migrator: Connection, mine: Connected) -> None:
    """A row of before `0022`."""
    rows.confirm(migrator, mine.account)
    external = rows.digits()
    with rows.set_aside(migrator, "channel_accounts", "channel_number_rules"):
        number = _run(migrator, NUMBER, e=external, a=mine.account)
    confirm = "UPDATE channel_accounts SET confirmed_at = '2020-01-01' WHERE id = :id"
    _refused(migrator, confirm, "number_not_listed", id=number)
    rows.list_number(migrator, 1, mine.account, external)
    _run(migrator, confirm, id=number)
    assert _run(migrator, "SELECT confirmed_at = now() FROM channel_accounts")


def test_a_number_is_one_organisations_until_it_disconnects_it(
    migrator: Connection, mine: Connected, two: int
) -> None:
    """FR-1506."""
    theirs = rows.connected(migrator, two)
    external = rows.digits()
    for each in (mine, theirs):
        rows.confirm(migrator, each.account)
        rows.list_number(migrator, each.tenant, each.account, external)
    number = _run(migrator, NUMBER, e=external, a=mine.account)
    _refused(
        migrator, NUMBER, "uq_channel_number_confirmed", UniqueViolation, e=external,
        a=theirs.account,
    )  # fmt: skip
    _run(migrator, "UPDATE channel_accounts SET status = 'disconnected'")
    _run(migrator, NUMBER, e=external, a=theirs.account)
    back = "UPDATE channel_accounts SET status = 'active' WHERE id = :id"
    _refused(migrator, back, "uq_channel_number_confirmed", UniqueViolation, id=number)
    # And it comes back only if Meta still lists it.
    _run(migrator, "UPDATE meta_numbers SET listed = false WHERE tenant_id = 1")
    _refused(migrator, back, "number_not_listed", id=number)


def test_sending_needs_a_connected_account(migrator: Connection, mine: Connected) -> None:
    with rows.set_aside(migrator, "channel_accounts", "channel_number_rules"):  # Of before `0022`.
        number = rows.add_number(migrator, 1, mine.account)
    _run(migrator, "UPDATE channel_accounts SET display_name = 'A'")
    _refused(migrator, SEND, "number_not_connected", id=number)
    rows.answer(migrator, mine)
    _run(migrator, CONFIRM, id=mine.account)
    _refused(migrator, SEND, "number_not_connected", id=number)
    _run(migrator, "UPDATE channel_accounts SET confirmed_at = now()")
    _run(migrator, SEND, id=number)
    # Suspended: what is on stays on, and nothing is switched on.
    rows.suspend(migrator, mine.account)
    _run(migrator, "UPDATE channel_accounts SET display_name = 'B'")
    _run(migrator, "UPDATE channel_accounts SET sending_enabled = false")
    _refused(migrator, SEND, "number_not_connected", id=number)


def test_an_account_that_a_super_admin_confirmed_sends_nothing(migrator: Connection) -> None:
    """A row of before `0022`."""
    account = rows.add_waba(migrator, 1, confirmed=False)
    with rows.set_aside(migrator, "whatsapp_accounts", "whatsapp_account_confirmed"):
        _run(
            migrator,
            "UPDATE whatsapp_accounts SET confirmed_at = now(), confirmed_by = 'super_admin',"
            " confirmed_by_user_id = :u",
            u=add_user(migrator, "wa-admin"),
        )
    with rows.set_aside(migrator, "channel_accounts", "channel_number_rules"):
        number = rows.add_number(migrator, 1, account, sending=False)
    _refused(migrator, SEND, "number_not_connected", id=number)


def test_other_channels_have_none_of_these_rules(migrator: Connection) -> None:
    _run(
        migrator,
        "INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name,"
        " sending_enabled) VALUES (1, 'messenger', '77', 'A', true)",
    )
    assert _run(migrator, "SELECT confirmed_at FROM channel_accounts") is None


# --- An address ---


@pytest.fixture
def address(migrator: Connection, mine: Connected) -> int:
    return rows.add_address(migrator, mine.app, receiving=False)[0]


def _secrets(conn: Connection, app: int, address: int) -> list[int]:
    return [
        rows.add_secret(conn, "app_secret", "s", app=app, tenant=1),
        rows.add_secret(conn, "verify_token", "v", address=address, tenant=1),
    ]


def test_receiving_needs_both_secrets_opened(
    migrator: Connection, mine: Connected, address: int
) -> None:
    """FR-1513."""
    _refused(migrator, RECEIVE, "address_not_ready", id=address)
    app_secret, verify_token = _secrets(migrator, mine.app, address)
    _refused(migrator, RECEIVE, "address_not_ready", id=address)
    rows.opens(migrator, app_secret)
    _refused(migrator, RECEIVE, "address_not_ready", id=address)
    rows.opens(migrator, verify_token, reader="worker")  # Not the one that needs it.
    _refused(migrator, RECEIVE, "address_not_ready", id=address)
    rows.opens(migrator, verify_token, yes=False)
    _refused(migrator, RECEIVE, "address_not_ready", id=address)
    rows.opens(migrator, verify_token)
    _run(migrator, RECEIVE, id=address)
    # What receives keeps receiving while a secret is replaced.
    rows.end_secret(migrator, verify_token, "replaced")
    _run(migrator, "UPDATE webhook_addresses SET recheck_requested_at = now()")
    _run(migrator, "UPDATE webhook_addresses SET receiving = false")
    _refused(migrator, RECEIVE, "address_not_ready", id=address)


def test_a_former_secret_or_an_app_that_is_off_receives_nothing(
    migrator: Connection, mine: Connected, address: int
) -> None:
    app_secret, verify_token = _secrets(migrator, mine.app, address)
    for secret in (app_secret, verify_token):
        rows.opens(migrator, secret)
    _run(migrator, "UPDATE meta_apps SET enabled = false")
    _refused(migrator, RECEIVE, "address_not_ready", id=address)
    _run(migrator, "UPDATE meta_apps SET enabled = true")
    _run(migrator, "UPDATE vault_secrets SET valid_until = now() WHERE id = :s", s=app_secret)
    _refused(migrator, RECEIVE, "address_not_ready", id=address)
    _refused(
        migrator,
        "INSERT INTO webhook_addresses (app_id, path_key, receiving) VALUES (:a, :k, true)",
        "address_not_ready", a=rows.add_app(migrator, 1), k="a" * 32,
    )  # fmt: skip


# --- Questions ---

ASK = """
    INSERT INTO meta_questions (tenant_id, connection_id, kind, asked_by_user_id,
                                channel_account_id, sealed_pin, pin_key_id)
    VALUES (1, :c, :kind, :u, :n, :pin, :k) RETURNING id
"""


@pytest.fixture
def ask(migrator: Connection, mine: Connected) -> dict[str, Any]:
    user = add_user(migrator, "wa-asks")
    return {"c": mine.connection, "kind": "connection", "u": user, "n": None, "pin": None,
            "k": None}  # fmt: skip


def test_people_ask_once_and_a_job_has_one_row(migrator: Connection, ask: dict[str, Any]) -> None:
    first = _run(migrator, ASK, **ask)
    _refused(migrator, ASK, "uq_meta_question_open", UniqueViolation, **ask)
    _run(migrator, ASK, **{**ask, "kind": "templates"})
    _run(migrator, ASK, **{**ask, "u": None})
    answered = "UPDATE meta_questions SET answered_at = now(), code = 'ok'"
    _run(migrator, answered)
    _run(migrator, ASK, **ask)
    _refused(migrator, ASK, "uq_meta_question_job", UniqueViolation, **{**ask, "u": None})
    _refused(
        migrator, "UPDATE meta_questions SET code = NULL WHERE id = :id", "ck_meta_question_answer",
        id=first,
    )  # fmt: skip


def test_a_pin_is_there_only_until_the_call(
    migrator: Connection, mine: Connected, ask: dict[str, Any]
) -> None:
    """D-CM-49."""
    rows.confirm(migrator, mine.account)
    number = rows.add_number(migrator, 1, mine.account)
    key = rows.add_key(migrator, rows.TestKey("worker"))
    pin = {"pin": b"x" * 54, "k": key}
    _refused(migrator, ASK, "ck_meta_question_pin", **{**ask, **pin})
    _refused(migrator, ASK, "ck_meta_question_number", **{**ask, "kind": "register"})
    _refused(migrator, ASK, "ck_meta_question_number", **{**ask, "n": number})
    register = {**ask, "kind": "register", "n": number, **pin}
    _refused(migrator, ASK, "ck_meta_question_pin", **{**register, "k": None})
    question = _run(migrator, ASK, **register)
    gone = "sealed_pin = NULL, pin_key_id = NULL"
    for change in ("taken_at = now()", "answered_at = now(), code = 'ok'"):
        update = f"UPDATE meta_questions SET {change}"
        _refused(migrator, f"{update} WHERE id = :id", "ck_meta_question_pin", id=question)
    _run(migrator, f"UPDATE meta_questions SET taken_at = now(), {gone}")


@pytest.mark.parametrize(
    ("table", "change"),
    [
        ("meta_questions", "kind = 'delete'"),
        ("meta_questions", "code = 'it went wrong', answered_at = now()"),
        ("meta_questions", "details = ARRAY['a sentence of Meta']"),
        ("meta_connection_state", "code = 'it went wrong'"),
        ("meta_connection_state", "waba_id = 'abc'"),
        ("meta_connection_state", "blocked_reason = 'restricted'"),  # Without its time.
        ("meta_connection_state", "answered_at = NULL"),
        ("meta_numbers", "quality = 'BLUE'"),
        ("meta_numbers", "people_limit = -1, unlimited = false"),
        ("meta_numbers", "people_limit = 250, unlimited = true"),
        ("meta_numbers", "status = 'a sentence of Meta'"),
        ("meta_numbers", "blocked_since = now()"),
        ("channel_tokens", "renewal_code = 'it went wrong'"),
        ("channel_tokens", "checked_at = now()"),  # Of which value?
        ("channel_tokens", "never_ends = true, expires_at = now()"),
    ],
)
def test_a_bad_value_is_refused(
    migrator: Connection, mine: Connected, ask: dict[str, Any], table: str, change: str
) -> None:
    _run(migrator, ASK, **ask)
    rows.answer(migrator, mine)
    rows.list_number(migrator, 1, mine.account, rows.digits())
    _refused(migrator, f"UPDATE {table} SET {change}", table.removesuffix("s"))


def test_nothing_points_into_another_organisation(
    migrator: Connection, mine: Connected, ask: dict[str, Any], two: int
) -> None:
    theirs = rows.connected(migrator, two)
    fails: tuple[Any, ...] = ("foreign key", ForeignKeyViolation)
    _refused(migrator, ASK, *fails, **{**ask, "c": theirs.connection})
    rows.confirm(migrator, theirs.account)
    number = rows.add_number(migrator, two, theirs.account)
    _refused(migrator, ASK, *fails, **{**ask, "kind": "register", "n": number})
    rows.answer(migrator, mine)
    _refused(migrator, "UPDATE meta_connection_state SET secret_id = :s", *fails, s=theirs.secret)
    rows.list_number(migrator, 1, mine.account, rows.digits())
    _refused(
        migrator, "UPDATE meta_numbers SET whatsapp_account_id = :a WHERE tenant_id = 1", *fails,
        a=theirs.account,
    )  # fmt: skip
    _refused(
        migrator, "UPDATE channel_tokens SET checked_secret_id = :s, checked_at = now()"
        " WHERE id = :k", *fails, s=theirs.secret, k=mine.token,
    )  # fmt: skip


def test_one_current_version_of_a_template(migrator: Connection, mine: Connected) -> None:
    """FR-1547: the former words stay beside the new ones."""
    add = """
        INSERT INTO message_templates (tenant_id, whatsapp_account_id, meta_template_id, name,
                                       language, category, status, content_hash)
        VALUES (1, :a, '1', 'hello', 'ar', 'utility', 'APPROVED', repeat(:h, 64))
    """
    _run(migrator, add, a=mine.account, h="a")
    _refused(
        migrator, add, "uq_message_template_current", UniqueViolation, a=mine.account, h="b"
    )
    _run(migrator, "UPDATE message_templates SET replaced_at = now()")
    _run(migrator, add, a=mine.account, h="b")


def test_a_temporary_table_deceives_no_rule(migrator: Connection, mine: Connected) -> None:
    """As in 022: every login may create temporary tables, and Postgres looks there first."""
    external = rows.digits()
    for sql in (
        "CREATE TEMP TABLE meta_connection_state AS SELECT * FROM public.meta_connection_state",
        "CREATE TEMP TABLE meta_numbers AS SELECT * FROM public.meta_numbers",
        "INSERT INTO pg_temp.meta_connection_state (tenant_id, connection_id, code, waba_id,"
        f" secret_id, answered_at) VALUES (1, {mine.connection}, 'ok', '{mine.waba_id}',"
        f" {mine.secret}, now())",
        "INSERT INTO pg_temp.meta_numbers (tenant_id, whatsapp_account_id, external_id, listed)"
        f" VALUES (1, {mine.account}, '{external}', true)",
    ):
        _run(migrator, sql)
    _refused(migrator, CONFIRM, "not_confirmed_by_meta", id=mine.account)
    rows.confirm(migrator, mine.account)
    _refused(migrator, NUMBER, "number_not_listed", e=external, a=mine.account)


# --- Two at once. The rows are committed, and removed afterwards. ---


@pytest.fixture
def engine(at_head: None) -> Iterator[Engine]:
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    yield engine
    engine.dispose()


@pytest.fixture
def pair(engine: Engine) -> Iterator[tuple[Connected, Connected, str]]:
    """Two organisations with one account ID and one number, both confirmed by Meta's answers."""
    waba, external = rows.digits(), rows.digits()
    with engine.begin() as conn:
        tenant = int(
            conn.scalar(text("SELECT create_tenant('wa-race', 'R', 'ar', 'UTC', true)")) or 0
        )
        both = [rows.connected(conn, each, waba_id=waba) for each in (1, tenant)]
        for each in both:
            rows.answer(conn, each)
            rows.list_number(conn, each.tenant, each.account, external)
    yield both[0], both[1], external
    _empty(engine)
    with engine.begin() as conn:
        rows.remove_tenant(conn, tenant)


def _at_once(engine: Engine, sql: str, first: dict[str, Any], second: dict[str, Any]) -> str:
    """The second waits for the first, and is then refused. Returns with what."""
    failures: list[str] = []

    def other() -> None:
        try:
            with engine.begin() as conn:
                conn.execute(text(sql), second)
        except DBAPIError as error:
            failures.append(str(error.orig))

    with engine.begin() as conn:
        conn.execute(text(sql), first)
        thread = Thread(target=other)
        thread.start()
        thread.join(0.5)
        assert thread.is_alive()
    thread.join(5)
    (failure,) = failures
    return failure


def test_two_confirmations_of_one_account_at_once(
    engine: Engine, pair: tuple[Connected, Connected, str]
) -> None:
    mine, theirs, _ = pair
    failure = _at_once(engine, CONFIRM, {"id": mine.account}, {"id": theirs.account})
    assert "uq_whatsapp_account_confirmed" in failure
    with engine.connect() as conn:
        in_use = conn.scalars(text("SELECT id FROM whatsapp_accounts WHERE in_use")).all()
    assert in_use == [mine.account]


def test_two_organisations_take_one_number_at_once(
    engine: Engine, pair: tuple[Connected, Connected, str]
) -> None:
    """Meta has just moved it from one connected account to another."""
    external = pair[2]
    accounts = []
    with engine.begin() as conn:
        for each in pair[:2]:
            accounts.append(rows.add_waba(conn, each.tenant))
            rows.list_number(conn, each.tenant, accounts[-1], external)
    failure = _at_once(engine, NUMBER, *({"e": external, "a": account} for account in accounts))
    assert "uq_channel_number_confirmed" in failure
