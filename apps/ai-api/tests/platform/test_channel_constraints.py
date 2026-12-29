"""What the tables of apps, accounts, connections and addresses refuse (FR-1401, FR-1403,
FR-1405…FR-1408, FR-1423; specs/022 data-model.md §1, §2), as the migrator, whom no privilege
stops."""

from __future__ import annotations

import os
from collections.abc import Iterator
from threading import Thread

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError

from tests.platform.conftest import add_user
from tests.support import channel_rows as rows


@pytest.fixture
def two(migrator: Connection) -> int:
    return int(
        migrator.scalar(text("SELECT create_tenant('ch-two', 'Two', 'ar', 'UTC', true)")) or 0
    )


def _refused(
    conn: Connection, kind: type[Exception], name: str, sql: str, **values: object
) -> None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql), values)
    assert isinstance(error.value.orig, kind), error.value.orig
    assert name in str(error.value.orig)


# --- Apps ---


@pytest.mark.parametrize("bad", ["", "1234", "1" * 26, "12a45", "1234567 "])
def test_a_meta_id_is_digits(migrator: Connection, bad: str) -> None:
    for table, columns, values in (
        ("meta_apps", "meta_app_id, name", ":v, 'A'"),
        ("whatsapp_accounts", "tenant_id, waba_id, name", "1, :v, 'A'"),
    ):
        sql = f"INSERT INTO {table} ({columns}) VALUES ({values})"
        _refused(migrator, CheckViolation, table, sql, v=bad)


def test_an_app_id_exists_once(migrator: Connection, two: int) -> None:
    app = rows.add_app(migrator, 1)
    _refused(
        migrator, UniqueViolation, "uq_meta_app",
        "INSERT INTO meta_apps (meta_app_id, name, owner_tenant_id)"
        " SELECT meta_app_id, 'B', :t FROM meta_apps WHERE id = :a", t=two, a=app,
    )  # fmt: skip


def test_an_app_that_is_off_does_not_hold_its_id(migrator: Connection, two: int) -> None:
    """Panel L5: whoever typed an App ID first, or typed it wrongly, does not keep it for ever."""
    app = rows.add_app(migrator, 1)
    migrator.execute(text("UPDATE meta_apps SET enabled = false WHERE id = :a"), {"a": app})
    second = migrator.scalar(
        text(
            "INSERT INTO meta_apps (meta_app_id, name, owner_tenant_id)"
            " SELECT meta_app_id, 'B', :t FROM meta_apps WHERE id = :a RETURNING id"
        ),
        {"t": two, "a": app},
    )
    assert second != app
    _refused(
        migrator, UniqueViolation, "uq_meta_app",
        "UPDATE meta_apps SET enabled = true WHERE id = :a", a=app,
    )  # fmt: skip


def test_a_platform_app_that_is_off_keeps_its_id(migrator: Connection) -> None:
    app = rows.add_app(migrator)
    migrator.execute(text("UPDATE meta_apps SET enabled = false WHERE id = :a"), {"a": app})
    _refused(
        migrator, UniqueViolation, "uq_meta_app",
        "INSERT INTO meta_apps (meta_app_id, name, owner_tenant_id)"
        " SELECT meta_app_id, 'B', 1 FROM meta_apps WHERE id = :a", a=app,
    )  # fmt: skip


def test_one_row_of_access_for_ever(migrator: Connection, two: int) -> None:
    app = rows.add_app(migrator)
    rows.give(migrator, 1, app)
    rows.give(migrator, two, app)  # FR-1403: one app, several organisations.
    rows.withdraw(migrator, two, app)
    _refused(
        migrator, UniqueViolation, "uq_meta_app_access",
        "INSERT INTO meta_app_access (tenant_id, app_id) VALUES (:t, :a)", t=two, a=app,
    )  # fmt: skip


def test_an_own_app_is_never_given_to_another(migrator: Connection, two: int) -> None:
    """D-PF-162: also not by the operator, and not by changing whose the app or the access is."""
    app = rows.add_app(migrator, 1)
    _refused(
        migrator, CheckViolation, "own_app_is_its_owners",
        "INSERT INTO meta_app_access (tenant_id, app_id) VALUES (:t, :a)", t=two, a=app,
    )  # fmt: skip
    shared = rows.add_app(migrator)
    rows.give(migrator, two, shared)
    for change in ("tenant_id = 1", "app_id = :a"):
        _refused(
            migrator, CheckViolation, "meta_app_access_fixed",
            f"UPDATE meta_app_access SET {change} WHERE tenant_id = :t AND app_id = :s AND :a > 0",
            t=two, s=shared, a=app,
        )  # fmt: skip


def test_whose_an_app_is_never_changes(migrator: Connection, two: int) -> None:
    """D-PF-162: a shared app that became one organisation's would leave the others on it."""
    own, shared = rows.add_app(migrator, 1), rows.add_app(migrator)
    for app, owner in ((own, two), (own, None), (shared, 1)):
        _refused(
            migrator, CheckViolation, "meta_app_owner_fixed",
            "UPDATE meta_apps SET owner_tenant_id = :o WHERE id = :a", o=owner, a=app,
        )  # fmt: skip
    migrator.execute(text("UPDATE meta_apps SET name = 'B', enabled = false"))


# --- Accounts, tokens and connections ---


def test_nothing_uses_an_app_without_access(migrator: Connection, two: int) -> None:
    """D-PF-133: the token, the connection and the dedicated address."""
    app = rows.add_app(migrator, 1)
    account = rows.add_waba(migrator, two)
    for name, sql in (
        ("channel_tokens", "INSERT INTO channel_tokens (tenant_id, app_id) VALUES (:t, :a)"),
        (
            "whatsapp_connections",
            "INSERT INTO whatsapp_connections (tenant_id, app_id, whatsapp_account_id)"
            " VALUES (:t, :a, :w)",
        ),
        (
            "webhook_addresses",
            "INSERT INTO webhook_addresses (tenant_id, app_id, path_key)"
            " VALUES (:t, :a, repeat('a', 32))",
        ),
    ):
        used = {"t": two, "a": app} | ({"w": account} if ":w" in sql else {})
        _refused(migrator, ForeignKeyViolation, name, sql, **used)


def test_a_connection_takes_only_its_own_token(migrator: Connection, two: int) -> None:
    """FR-1407: not another organisation's, nor one of another app."""
    shared, other = rows.add_app(migrator), rows.add_app(migrator)
    for tenant in (1, two):
        for app in (shared, other):
            rows.give(migrator, tenant, app)
    account = rows.add_waba(migrator, 1)
    foreign = rows.add_token(migrator, two, shared)
    wrong_app = rows.add_token(migrator, 1, other)
    connection = rows.connect(
        migrator, 1, account, shared, token=rows.add_token(migrator, 1, shared)
    )
    for token in (foreign, wrong_app):
        _refused(
            migrator, ForeignKeyViolation, "whatsapp_connections",
            "UPDATE whatsapp_connections SET token_id = :k WHERE id = :c", k=token, c=connection,
        )  # fmt: skip
    # One token serves several accounts of its organisation.
    token = migrator.scalar(text("SELECT token_id FROM whatsapp_connections"))
    rows.connect(migrator, 1, rows.add_waba(migrator, 1), shared, token=token)


def test_a_connection_takes_only_its_own_account(migrator: Connection, two: int) -> None:
    app = rows.add_app(migrator, 1)
    account = rows.add_waba(migrator, two)
    _refused(
        migrator, ForeignKeyViolation, "whatsapp_connections",
        "INSERT INTO whatsapp_connections (tenant_id, app_id, whatsapp_account_id)"
        " VALUES (1, :a, :w)", a=app, w=account,
    )  # fmt: skip


def test_one_open_connection_to_an_app_and_one_that_sends(migrator: Connection) -> None:
    """FR-1408, A7."""
    first, second = rows.add_app(migrator, 1), rows.add_app(migrator, 1)
    account = rows.add_waba(migrator, 1)
    connection = rows.connect(migrator, 1, account, first)
    again = (
        "INSERT INTO whatsapp_connections (tenant_id, whatsapp_account_id, app_id, for_sending)"
        " VALUES (1, :w, :a, :s)"
    )
    _refused(
        migrator, UniqueViolation, "uq_whatsapp_connection", again, w=account, a=first, s=False
    )
    _refused(
        migrator, UniqueViolation, "uq_whatsapp_connection_sending", again,
        w=account, a=second, s=True,
    )  # fmt: skip
    rows.connect(migrator, 1, account, second, for_sending=False)
    migrator.execute(
        text("UPDATE whatsapp_connections SET ended_at = now() WHERE id = :c"), {"c": connection}
    )
    rows.connect(migrator, 1, account, first)  # Ended ones stay, and do not count.


# --- Confirmed or not ---


def test_only_a_confirmed_id_exists_once(migrator: Connection, two: int) -> None:
    """FR-1406: whoever types it first blocks nobody."""
    waba, number = rows.digits(), rows.digits()
    mine = rows.add_waba(migrator, 1, confirmed=False, waba_id=waba)
    theirs = rows.add_waba(migrator, two, confirmed=False, waba_id=waba)
    rows.add_number(migrator, 1, mine, external_id=number)
    rows.add_number(migrator, two, theirs, external_id=number)
    _refused(
        migrator, UniqueViolation, "uq_whatsapp_account_own",
        "INSERT INTO whatsapp_accounts (tenant_id, waba_id, name) VALUES (1, :w, 'B')", w=waba,
    )  # fmt: skip
    _refused(
        migrator, UniqueViolation, "uq_channel_account_own",
        "INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name)"
        " VALUES (1, 'whatsapp_cloud', :n, 'B')", n=number,
    )  # fmt: skip

    rows.confirm(migrator, theirs)
    with pytest.raises(DBAPIError, match="uq_whatsapp_account_confirmed"), migrator.begin_nested():
        rows.confirm(migrator, mine)
    # Suspended, it is still the other one's (D-PF-161).
    rows.suspend(migrator, theirs)
    with pytest.raises(DBAPIError, match="uq_whatsapp_account_confirmed"), migrator.begin_nested():
        rows.confirm(migrator, mine)


def _numbers_in_use(conn: Connection) -> list[bool]:
    return list(conn.scalars(text("SELECT account_in_use FROM channel_accounts ORDER BY id")))


def test_the_numbers_follow_their_account(migrator: Connection) -> None:
    """F114, D-PF-138."""
    account = rows.add_waba(migrator, 1, confirmed=False)
    for _ in range(2):
        rows.add_number(migrator, 1, account)
    assert _numbers_in_use(migrator) == [False, False]
    rows.confirm(migrator, account)
    assert _numbers_in_use(migrator) == [True, True]
    rows.suspend(migrator, account)
    assert _numbers_in_use(migrator) == [False, False]
    rows.suspend(migrator, account, yes=False)
    assert _numbers_in_use(migrator) == [True, True]
    rows.suspend(migrator, account)
    # Nobody can say of a number what its account does not say.
    _refused(
        migrator, ForeignKeyViolation, "channel_accounts_whatsapp_account_fkey",
        "UPDATE channel_accounts SET account_in_use = true",
    )  # fmt: skip


def test_a_number_that_somebody_else_typed_first_blocks_nobody(
    migrator: Connection, two: int
) -> None:
    """FR-1406 (review R6): nobody checks a number, so it is only as good as its account. Whose a
    message is, the confirmed account decides (`resolve_delivery_part`)."""
    number = rows.digits()
    rows.add_number(migrator, two, rows.add_waba(migrator, two), external_id=number)
    account = rows.add_waba(migrator, 1, confirmed=False)
    rows.add_number(migrator, 1, account)
    rows.add_number(migrator, 1, account, external_id=number)
    rows.confirm(migrator, account)
    assert _numbers_in_use(migrator) == [True, True, True]


def test_a_number_without_an_account_is_never_confirmed(migrator: Connection) -> None:
    _refused(
        migrator, CheckViolation, "ck_channel_account_in_use",
        "INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name,"
        " account_in_use) VALUES (1, 'whatsapp_cloud', '1', 'A', true)",
    )  # fmt: skip


def test_other_channels_keep_their_old_rule(migrator: Connection, two: int) -> None:
    sql = (
        "INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name)"
        " VALUES (:t, 'messenger', '77', 'A')"
    )
    migrator.execute(text(sql), {"t": 1})
    _refused(migrator, UniqueViolation, "uq_channel_account_route", sql, t=two)


@pytest.mark.parametrize("suspended", [False, True])
@pytest.mark.parametrize(
    "change",
    [
        "UPDATE whatsapp_accounts SET waba_id = '1234567'",
        "UPDATE whatsapp_accounts SET tenant_id = :two",
        "UPDATE whatsapp_accounts SET confirmed_at = NULL, confirmed_by = NULL,"
        " suspended_at = NULL",
        "UPDATE whatsapp_accounts SET confirmed_at = confirmed_at + interval '1 second'",
        "UPDATE whatsapp_accounts SET confirmed_by = 'super_admin', confirmed_by_user_id = :user",
        "DELETE FROM whatsapp_accounts",
    ],
)
def test_a_confirmation_is_for_ever(
    migrator: Connection, two: int, change: str, suspended: bool
) -> None:
    """D-PF-161: whose a confirmed account is, its ID and its confirmation. The migrator has every
    right on the table, so this holds for every login."""
    user = add_user(migrator, "ch-admin")
    account = rows.add_waba(migrator, 1)
    rows.suspend(migrator, account, yes=suspended)
    _refused(
        migrator, CheckViolation, "confirmed_account_fixed", change,
        **{name: id for name, id in (("two", two), ("user", user)) if f":{name}" in change},
    )  # fmt: skip


def test_a_temporary_table_deceives_no_rule(migrator: Connection, two: int) -> None:
    """Review S4: every login may create temporary tables, and Postgres looks there first."""
    own, shared = rows.add_app(migrator, 1), rows.add_app(migrator)
    rows.give(migrator, 1, shared)
    token = rows.add_token(migrator, 1, shared)
    secret = rows.add_secret(migrator, "access_token", "planted", token=token, tenant=1)
    of_service = rows.add_key(migrator, rows.TestKey("ingress"))
    for sql in (
        "CREATE TEMP TABLE meta_apps (id bigint, owner_tenant_id bigint)",
        "CREATE TEMP TABLE vault_keys (id bigint, reader text, retired_at timestamptz)",
        "INSERT INTO pg_temp.vault_keys SELECT id, 'worker', NULL FROM public.vault_keys",
        f"INSERT INTO pg_temp.meta_apps VALUES ({own}, {two})",
    ):
        migrator.execute(text(sql))
    _refused(
        migrator, CheckViolation, "own_app_is_its_owners",
        "INSERT INTO meta_app_access (tenant_id, app_id) VALUES (:t, :a)", t=two, a=own,
    )  # fmt: skip
    _refused(
        migrator, CheckViolation, "vault_wrong_reader",
        "INSERT INTO vault_sealed (secret_id, key_id, sealed) VALUES (:s, :k, :v)",
        s=secret, k=of_service, v=b"x" * 60,
    )  # fmt: skip
    _refused(
        migrator, CheckViolation, "vault_secret_owner",
        "INSERT INTO vault_secrets (tenant_id, kind, app_id, fingerprint)"
        " VALUES (:t, 'app_secret', :a, '00000000')", t=two, a=own,
    )  # fmt: skip


def test_an_app_that_nobody_can_see_is_given_to_nobody(migrator: Connection, two: int) -> None:
    """Review S5: it may be another one's, committed before the foreign key looks."""
    _refused(
        migrator, CheckViolation, "own_app_is_its_owners",
        "INSERT INTO meta_app_access (tenant_id, app_id) VALUES (:t, :a)",
        t=two, a=rows.add_app(migrator) + 1,
    )  # fmt: skip


def test_what_may_change_on_a_confirmed_account(migrator: Connection) -> None:
    account = rows.add_waba(migrator, 1)
    migrator.execute(text("UPDATE whatsapp_accounts SET name = 'Renamed'"))
    rows.suspend(migrator, account)
    rows.suspend(migrator, account, yes=False)
    assert migrator.scalar(text("SELECT in_use FROM whatsapp_accounts"))


def test_an_account_that_nobody_confirmed_is_free(migrator: Connection) -> None:
    account = rows.add_waba(migrator, 1, confirmed=False)
    migrator.execute(text("UPDATE whatsapp_accounts SET waba_id = :w"), {"w": rows.digits()})
    _refused(
        migrator, CheckViolation, "ck_whatsapp_account_suspended",
        "UPDATE whatsapp_accounts SET suspended_at = now() WHERE id = :id", id=account,
    )  # fmt: skip
    migrator.execute(text("DELETE FROM whatsapp_accounts"))


@pytest.mark.parametrize(
    "change",
    [
        "confirmed_at = now()",
        "confirmed_by = 'meta'",
        "confirmed_at = now(), confirmed_by = 'super_admin'",  # Without the person.
        "confirmed_at = now(), confirmed_by = 'someone'",
        # Meta's answer has none.
        "confirmed_at = now(), confirmed_by = 'meta', confirmed_by_user_id = {user}",
        "confirmed_by_user_id = {user}",
    ],
)
def test_who_confirmed_is_complete(migrator: Connection, change: str) -> None:
    user = add_user(migrator, "ch-admin")
    account = rows.add_waba(migrator, 1, confirmed=False)
    _refused(
        migrator, CheckViolation, "whatsapp_accounts",
        f"UPDATE whatsapp_accounts SET {change.format(user=user)} WHERE id = :id", id=account,
    )  # fmt: skip
    migrator.execute(
        text(
            "UPDATE whatsapp_accounts SET confirmed_at = now(), confirmed_by = 'super_admin',"
            " confirmed_by_user_id = :u WHERE id = :id"
        ),
        {"u": user, "id": account},
    )


# --- Addresses ---


def test_one_main_address_and_any_number_of_dedicated_ones(migrator: Connection) -> None:
    """FR-1423."""
    app = rows.add_app(migrator, 1)
    rows.add_address(migrator, app)
    _refused(
        migrator, UniqueViolation, "uq_webhook_address_main",
        "INSERT INTO webhook_addresses (app_id, path_key) VALUES (:a, repeat('a', 32))", a=app,
    )  # fmt: skip
    for _ in range(2):
        rows.add_address(migrator, app, tenant=1)


@pytest.mark.parametrize("key", ["", "a" * 31, "a" * 33, "a" * 31 + "-", "a" * 31 + "/"])
def test_the_key_of_an_address(migrator: Connection, key: str) -> None:
    app = rows.add_app(migrator, 1)
    _refused(
        migrator, CheckViolation, "webhook_addresses",
        "INSERT INTO webhook_addresses (app_id, path_key) VALUES (:a, :k)", a=app, k=key,
    )  # fmt: skip


def test_an_address_starts_without_receiving(migrator: Connection) -> None:
    app = rows.add_app(migrator, 1)
    assert migrator.execute(
        text("""
        INSERT INTO webhook_addresses (app_id, path_key) VALUES (:a, repeat('a', 32))
        RETURNING enabled, receiving
        """),
        {"a": app},
    ).one() == (True, False)


# --- Two at once ---


@pytest.fixture
def engine(at_head: None) -> Iterator[Engine]:
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    yield engine
    engine.dispose()


def test_two_confirmations_of_one_id_at_once(engine: Engine) -> None:
    """A9: the second waits, and is then refused. The rows are committed, and removed afterwards."""
    waba = rows.digits()
    with engine.begin() as conn:
        tenant = conn.scalar(text("SELECT create_tenant('ch-race', 'R', 'ar', 'UTC', true)"))
        accounts = [
            rows.add_waba(conn, owner, confirmed=False, waba_id=waba) for owner in (1, tenant)
        ]
    failures: list[str] = []

    def other() -> None:
        try:
            with engine.begin() as conn:
                rows.confirm(conn, accounts[1])
        except DBAPIError as error:
            failures.append(str(error.orig))

    try:
        with engine.begin() as conn:
            rows.confirm(conn, accounts[0])
            thread = Thread(target=other)
            thread.start()
            thread.join(0.5)
            assert thread.is_alive()  # It waits for this one.
        thread.join(5)
        assert len(failures) == 1 and "uq_whatsapp_account_confirmed" in failures[0]
        with engine.connect() as conn:
            assert conn.scalars(text("SELECT id FROM whatsapp_accounts WHERE in_use")).all() == [
                accounts[0]
            ]
    finally:
        with engine.begin() as conn:
            rows.remove_accounts(conn)
            rows.remove_tenant(conn, tenant)
