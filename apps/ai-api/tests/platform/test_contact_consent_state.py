"""One person, one stop (FR-1530, SC-1513; specs/023 contracts/receiving.md S2…S4): the function
`contact_consent_state`, over two numbers and two contacts."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from sqlalchemy import Connection, text

from tests.support import channel_rows as rows
from tests.support.channel_rows import insert


@dataclass(frozen=True)
class People:
    conn: Connection
    here: int
    there: int
    """Two numbers of organisation 1."""
    ann: int
    bob: int
    """Two contacts: `ann` writes to `here`, `bob` to `there`. Are they one person?"""

    def address(
        self, contact: int, number: int, kind: str, value: str, retired: str | None = None,
        tenant: int = 1,
    ) -> None:
        insert(
            self.conn, "contact_identities", tenant_id=tenant, contact_id=contact,
            channel_account_id=number, kind=kind, value=value,
            retired_at="now" if retired else None, retired_reason=retired,
        )  # fmt: skip

    def say(
        self, contact: int, number: int, action: str, at: int = 1, purpose: str = "service",
        tenant: int = 1,
    ) -> None:
        """`at`: the minute, by the customer's own clock."""
        insert(
            self.conn, "contact_consents", tenant_id=tenant, contact_id=contact,
            channel_account_id=number, purpose=purpose, action=action, source="form",
            evidence_ref="form:1", occurred_at=f"2026-12-30 10:{at:02}",
        )  # fmt: skip

    def state(self, contact: int, number: int, tenant: int = 1) -> dict[str, str]:
        found = self.conn.execute(
            text("SELECT purpose, action FROM contact_consent_state(:t, :c, :n)"),
            {"t": tenant, "c": contact, "n": number},
        )
        return {row.purpose: row.action for row in found}


@pytest.fixture
def people(migrator: Connection) -> People:
    account = rows.add_waba(migrator, 1)
    here, there = (rows.add_number(migrator, 1, account) for _ in range(2))
    ann, bob = (insert(migrator, "contacts", tenant_id=1, display_name="C") for _ in range(2))
    return People(migrator, here, there, ann, bob)


def _same_id(p: People) -> None:
    p.address(p.ann, p.here, "wa_bsuid", "SA.1")
    p.address(p.bob, p.there, "wa_bsuid", "SA.1")


def _former_id(p: People) -> None:
    """She had it before her number changed."""
    p.address(p.ann, p.here, "wa_bsuid", "SA.2")
    p.address(p.ann, p.here, "wa_bsuid", "SA.1", retired="changed")
    p.address(p.bob, p.there, "wa_bsuid", "SA.1")


def _same_phone(p: People) -> None:
    p.address(p.ann, p.here, "phone", "+966500000001")
    p.address(p.bob, p.there, "phone", "+966500000001")


def _same_wa_id(p: People) -> None:
    p.address(p.ann, p.here, "wa_id", "966500000001")
    p.address(p.bob, p.there, "wa_id", "966500000001")


@pytest.mark.parametrize("one", [_same_id, _former_id, _same_phone, _same_wa_id])
def test_one_person(people: People, one: Callable[[People], None]) -> None:
    p = people
    one(p)
    p.say(p.ann, p.here, "opt_out")
    # In both directions.
    assert p.state(p.bob, p.there) == p.state(p.ann, p.here) == {"service": "opt_out"}
    p.say(p.bob, p.there, "opt_in", at=2)
    assert p.state(p.ann, p.here) == p.state(p.bob, p.there) == {"service": "opt_in"}


def _strangers(p: People) -> None:
    p.address(p.ann, p.here, "wa_bsuid", "SA.1")
    p.address(p.bob, p.there, "wa_bsuid", "SA.2")


def _phone_was_taken(p: People) -> None:
    """The phone company gave her former number to him."""
    p.address(p.ann, p.here, "wa_bsuid", "SA.1")
    p.address(p.ann, p.here, "phone", "+966500000001", retired="taken")
    p.address(p.bob, p.there, "wa_bsuid", "SA.2")
    p.address(p.bob, p.there, "phone", "+966500000001")


def _phone_was_changed(p: People) -> None:
    """She has another one now. Whoever has it today is not she."""
    p.address(p.ann, p.here, "phone", "+966500000001", retired="changed")
    p.address(p.bob, p.there, "phone", "+966500000001")


def _id_was_taken(p: People) -> None:
    p.address(p.ann, p.here, "wa_bsuid", "SA.1", retired="taken")
    p.address(p.bob, p.there, "wa_bsuid", "SA.1")


def _one_value_of_two_kinds(p: People) -> None:
    p.address(p.ann, p.here, "wa_id", "966500000001")
    p.address(p.bob, p.there, "phone", "966500000001")


@pytest.mark.parametrize(
    "apart",
    [_strangers, _phone_was_taken, _phone_was_changed, _id_was_taken, _one_value_of_two_kinds],
)
def test_two_persons(people: People, apart: Callable[[People], None]) -> None:
    p = people
    apart(p)
    p.say(p.ann, p.here, "opt_out")
    assert p.state(p.bob, p.there) == {}
    assert p.state(p.ann, p.here) == {"service": "opt_out"}


def test_another_organisation_hears_nothing(people: People) -> None:
    p = people
    two = p.conn.scalar(text("SELECT create_tenant('co-two', 'Two', 'ar', 'UTC', true)"))
    number = rows.add_number(p.conn, two, rows.add_waba(p.conn, two))
    theirs = insert(p.conn, "contacts", tenant_id=two, display_name="C")
    p.address(p.ann, p.here, "wa_bsuid", "SA.1")
    p.address(theirs, number, "wa_bsuid", "SA.1", tenant=two)
    p.say(p.ann, p.here, "opt_out")
    assert p.state(theirs, number, tenant=two) == {}
    # Nor does a mixture of ids tell anything.
    assert p.state(p.ann, p.here, tenant=two) == {}


@pytest.mark.parametrize("purpose", ["service", "utility"])
def test_the_customers_own_time_decides(people: People, purpose: str) -> None:
    """Deliveries come in the wrong order."""
    p = people
    _same_id(p)
    p.say(p.bob, p.there, "opt_out", at=20, purpose=purpose)
    p.say(p.ann, p.here, "opt_in", at=10, purpose=purpose)  # Older, and stored later.
    assert p.state(p.ann, p.here) == {purpose: "opt_out"}
    p.say(p.ann, p.here, "opt_in", at=30, purpose=purpose)
    assert p.state(p.bob, p.there) == {purpose: "opt_in"}


def test_at_one_moment_the_later_row_holds(people: People) -> None:
    p = people
    for action in ("opt_in", "opt_out"):
        p.say(p.ann, p.here, action)
    assert p.state(p.ann, p.here) == {"service": "opt_out"}


def test_marketing_is_agreed_to_for_one_number_and_stopped_for_all(people: People) -> None:
    """S4."""
    p = people
    _same_id(p)
    p.say(p.ann, p.here, "opt_in", at=1, purpose="marketing")
    assert p.state(p.ann, p.here) == {"marketing": "opt_in"}
    # Not on the other number, and not in the other contact.
    assert p.state(p.bob, p.there) == p.state(p.ann, p.there) == {}
    p.say(p.bob, p.there, "opt_out", at=2, purpose="marketing")
    assert p.state(p.ann, p.here) == {"marketing": "opt_out"}
    p.say(p.bob, p.there, "opt_in", at=3, purpose="marketing")
    assert p.state(p.bob, p.there) == {"marketing": "opt_in"}
    assert p.state(p.ann, p.here) == {"marketing": "opt_out"}


def test_who_said_nothing_has_no_row(people: People) -> None:
    assert people.state(people.ann, people.here) == {}
    assert people.state(0, people.here) == {}


def test_every_login_asks_with_its_own_rights(migrator: Connection) -> None:
    lending, volatility = migrator.execute(
        text("SELECT prosecdef, provolatile FROM pg_proc WHERE proname = 'contact_consent_state'")
    ).one()
    assert (lending, volatility) == (False, "s")
