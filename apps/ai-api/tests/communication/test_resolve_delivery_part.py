"""Whose a place of a delivery is (FR-1430, FR-1432, SC-1403; specs/022 contracts/deliveries.md F),
asked through the worker's login. One table: who owns the account, through which app it is
connected, and which app signed."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError

from tests.communication.conftest import _empty
from tests.support import channel_rows as rows


@dataclass
class Place:
    """Organisation 1 with one account and one number on a shared app that a second one uses too."""

    conn: Connection
    ids: dict[str, int] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)

    def ask(
        self,
        app: str | None = "shared",
        account: str | None = "account",
        number: str | None = "number",
        provider: str = "whatsapp_cloud",
    ) -> tuple[int | None, int | None, str | None]:
        row = self.conn.execute(
            text("SELECT * FROM resolve_delivery_part(:p, :a, :w, :n)"),
            {
                "p": provider,
                "a": app and self.ids[app],
                "w": account and self.names.get(account, account),
                "n": number and self.names.get(number, number),
            },
        ).one()
        return row.tenant_id, row.channel_account_id, row.reason


@pytest.fixture
def place(app_engine: Engine, migrator_engine: Engine) -> Iterator[Place]:
    names = {name: rows.digits() for name in ("account", "number", "theirs", "their_number")}
    with migrator_engine.begin() as conn:
        two = conn.scalar(text("SELECT create_tenant('ch-res', 'R', 'ar', 'UTC', true)"))
        shared, foreign = rows.add_app(conn), rows.add_app(conn, two)
        ids = {"shared": shared, "foreign": foreign, "two": int(two)}
        for tenant, account, number in ((1, "account", "number"), (two, "theirs", "their_number")):
            rows.give(conn, tenant, shared)
            ids[account] = rows.add_waba(conn, tenant, waba_id=names[account])
            ids[number] = rows.add_number(conn, tenant, ids[account], external_id=names[number])
            ids[f"{account}_connection"] = rows.connect(conn, tenant, ids[account], shared)
    with app_engine.connect() as conn:
        yield Place(conn, ids, names)
    _empty(migrator_engine)
    with migrator_engine.begin() as conn:
        rows.remove_tenant(conn, two)


def _change(engine: Engine, sql: str, **values: object) -> None:
    with engine.begin() as conn:
        conn.execute(text(sql), values)


def test_each_gets_its_own(place: Place) -> None:
    """F5."""
    assert place.ask() == (1, place.ids["number"], None)
    assert place.ask(account="theirs", number="their_number") == (
        place.ids["two"], place.ids["their_number"], None,
    )  # fmt: skip


def test_a_part_without_a_number_goes_to_the_account(place: Place) -> None:
    """F3."""
    assert place.ask(number=None) == (1, None, None)


@pytest.mark.parametrize(
    ("question", "reason"),
    [
        ({"account": "999999"}, "unknown_account"),
        ({"account": None}, "unknown_account"),
        ({"account": ""}, "unknown_account"),
        ({"number": "999999"}, "unknown_number"),
        # Another organisation's number under my account, and the reverse.
        ({"number": "their_number"}, "unknown_number"),
        ({"account": "theirs"}, "unknown_number"),
        # FR-1430, F105: the other organisation's own app names my account and my number.
        ({"app": "foreign"}, "not_connected"),
        ({"app": "foreign", "number": None}, "not_connected"),
        ({"app": "foreign", "account": "theirs", "number": "their_number"}, "not_connected"),
        ({"app": None}, "not_connected"),
        ({"provider": "messenger"}, "unknown_account"),  # F8
    ],
)
def test_nobody(place: Place, question: dict[str, str | None], reason: str) -> None:
    assert place.ask(**question) == (None, None, reason)


@pytest.mark.parametrize(
    ("change", "row", "reason"),
    [
        (
            "UPDATE whatsapp_accounts SET suspended_at = now() WHERE id = :id",
            "account",
            "unknown_account",
        ),
        (
            "UPDATE whatsapp_connections SET ended_at = now() WHERE id = :id",
            "account_connection",
            "not_connected",
        ),
        (
            "UPDATE meta_app_access SET ended_at = now() WHERE tenant_id = 1 AND app_id = :id",
            "shared",
            "not_connected",
        ),
        (
            "UPDATE channel_accounts SET status = 'disconnected' WHERE id = :id",
            "number",
            "unknown_number",
        ),
    ],
)
def test_what_stops_an_organisation(
    place: Place, migrator_engine: Engine, change: str, row: str, reason: str
) -> None:
    """F1, F2, F4. The other organisation on the same app notices nothing."""
    _change(migrator_engine, change, id=place.ids[row])
    assert place.ask() == (None, None, reason)
    assert place.ask(account="theirs", number="their_number")[0] == place.ids["two"]


def test_what_does_not_stop_it(place: Place, migrator_engine: Engine) -> None:
    """F7: paused, suspended, "Channels" off, and a connection that does not send."""
    switch = "UPDATE tenant_features SET enabled = :on WHERE feature_key = 'channels'"
    try:
        for change, values in (
            ("UPDATE channel_accounts SET status = 'paused'", {}),
            ("UPDATE channel_accounts SET sending_enabled = false", {}),
            ("UPDATE whatsapp_connections SET for_sending = false", {}),
            (switch, {"on": False}),
        ):
            _change(migrator_engine, change, **values)
            assert place.ask() == (1, place.ids["number"], None)
    finally:
        _change(migrator_engine, switch, on=True)  # The migration's row, which no fixture restores.
    _change(
        migrator_engine, "UPDATE tenants SET status = 'suspended' WHERE id = :t", t=place.ids["two"]
    )
    assert place.ask(account="theirs", number="their_number")[0] == place.ids["two"]


def test_a_number_under_the_organisations_other_account(
    place: Place, migrator_engine: Engine
) -> None:
    """F6, F92: Meta lets one number stand under two accounts. Both must be the organisation's."""
    waba = rows.digits()
    with migrator_engine.begin() as conn:
        other = rows.add_waba(conn, 1, waba_id=waba)
        rows.connect(conn, 1, other, place.ids["shared"])
    assert place.ask(account=waba) == (1, place.ids["number"], None)


def test_an_unconfirmed_twin_changes_nothing(place: Place, migrator_engine: Engine) -> None:
    """FR-1406: another organisation typed the same account.

    Amended by CM-M2, FR-1506 and D-CM-79: it could add the number too, before."""
    with migrator_engine.begin() as conn:
        twin = rows.add_waba(
            conn, place.ids["two"], confirmed=False, waba_id=place.names["account"]
        )
        rows.connect(conn, place.ids["two"], twin, place.ids["shared"])
    with (
        pytest.raises(DBAPIError, match="account_not_connected"),
        migrator_engine.begin() as conn,
    ):
        rows.add_number(conn, place.ids["two"], twin, external_id=place.names["number"])
    assert place.ask() == (1, place.ids["number"], None)


def test_two_apps_during_a_move(place: Place, migrator_engine: Engine) -> None:
    """EC-3: both deliver until the old connection is ended."""
    with migrator_engine.begin() as conn:
        own = rows.add_app(conn, 1)
        rows.connect(conn, 1, place.ids["account"], own, for_sending=False)
    place.ids["own"] = own
    assert place.ask(app="own") == place.ask() == (1, place.ids["number"], None)
    _change(
        migrator_engine, "UPDATE whatsapp_connections SET ended_at = now() WHERE id = :c",
        c=place.ids["account_connection"],
    )  # fmt: skip
    assert place.ask(app="own")[0] == 1
    assert place.ask()[2] == "not_connected"


def test_an_account_that_a_super_admin_confirmed_gets_nothing(
    place: Place, migrator_engine: Engine
) -> None:
    """CM-M2 FR-1513 (2026-12-30): a row of before Meta was asked."""
    with migrator_engine.begin() as conn, rows.set_aside(
        conn, "whatsapp_accounts", "whatsapp_account_fixed"
    ):
        user = conn.scalar(
            text("""
            INSERT INTO users (name, email, password)
            VALUES ('Admin', 'cm-m1-old@example.test', 'x') RETURNING id
            """)
        )
        conn.execute(
            text("""
            UPDATE whatsapp_accounts SET confirmed_by = 'super_admin', confirmed_by_user_id = :u
            WHERE id = :a
            """),
            {"u": user, "a": place.ids["account"]},
        )
    assert place.ask() == (None, None, "unknown_account")
    assert place.ask(account="theirs", number="their_number")[0] == place.ids["two"]
