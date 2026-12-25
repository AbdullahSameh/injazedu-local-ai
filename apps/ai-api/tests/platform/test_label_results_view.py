"""The one definition of agreement (DE-M1a FR-1121, SC-1107; data-model §5)."""

from itertools import count, product

import pytest
from sqlalchemy import Connection, text

from tests.platform.conftest import add_user
from tests.platform.labelling_rows import LABEL, SAMPLE, insert, ready_round

YES_HARM, YES, NO, UNCLEAR = ("yes", True), ("yes", False), ("no", None), ("unclear", None)
ANSWERS = (YES_HARM, YES, NO, UNCLEAR)
Answer = tuple[str, bool | None]


class Round:
    def __init__(self, conn: Connection, tenant: int = 1) -> None:
        self.conn, self.tenant = conn, tenant
        self.people = [add_user(conn, f"label-{tenant}-{name}") for name in ("a", "b", "c")]
        self.round_id, self.stratum_id = ready_round(conn, self.people[0], tenant=tenant)
        self._subjects = count(1)

    def sample(self, needed: int = 2) -> int:
        return insert(
            self.conn, "label_samples", SAMPLE, tenant_id=self.tenant, round_id=self.round_id,
            stratum_id=self.stratum_id, subject_id=next(self._subjects), labels_needed=needed,
        )  # fmt: skip

    def say(
        self, sample: int, person: int, answer: Answer, *, kind: str = "label", **other: str
    ) -> None:
        needs, harm = answer
        insert(
            self.conn, "decision_labels", LABEL, tenant_id=self.tenant, sample_id=sample,
            labeller_user_id=self.people[person], kind=f"'{kind}'", needs_team=f"'{needs}'",
            harm_if_missed="NULL" if harm is None else str(harm).lower(), **other,
        )  # fmt: skip

    def result(self, sample: int) -> tuple:
        return tuple(
            self.conn.execute(
                text("""
                SELECT labels, answers, state, needs_team, harm_if_missed
                FROM decision_label_results WHERE tenant_id = :t AND sample_id = :s
                """),
                {"t": self.tenant, "s": sample},
            ).one()
        )


@pytest.fixture
def drawn(migrator: Connection) -> Round:
    return Round(migrator)


@pytest.mark.parametrize(("one", "two"), list(product(ANSWERS, repeat=2)), ids=str)
def test_every_pair_of_answers(drawn: Round, one: Answer, two: Answer) -> None:
    sample = drawn.sample()
    drawn.say(sample, 0, one)
    assert drawn.result(sample) == (1, 1, "waiting", None, None)
    drawn.say(sample, 1, two)
    if one == two:
        assert drawn.result(sample) == (2, 1, "agreed", *one)
    else:
        assert drawn.result(sample) == (2, 2, "disagreed", None, None)


def test_the_two_diagnostic_questions_do_not_count(drawn: Round) -> None:
    sample = drawn.sample()
    drawn.say(sample, 0, NO, function="'asking'", addressee="'a_member'")
    drawn.say(sample, 1, NO, function="'social'", addressee="'unclear'")
    assert drawn.result(sample) == (2, 1, "agreed", *NO)


def test_one_label_is_enough_where_one_is_needed(drawn: Round) -> None:
    sample = drawn.sample(needed=1)
    assert drawn.result(sample) == (0, 0, "waiting", None, None)
    drawn.say(sample, 0, YES_HARM)
    assert drawn.result(sample) == (1, 1, "agreed", *YES_HARM)
    # Two people saved it at once (V5). A second opinion is evidence, so it counts.
    drawn.say(sample, 1, YES)
    assert drawn.result(sample) == (2, 2, "disagreed", None, None)


def test_a_correction_replaces_that_persons_label_only(drawn: Round) -> None:
    sample = drawn.sample()
    drawn.say(sample, 0, YES)
    drawn.say(sample, 0, NO)
    assert drawn.result(sample) == (1, 1, "waiting", None, None)
    drawn.say(sample, 1, YES)
    assert drawn.result(sample)[2] == "disagreed"
    drawn.say(sample, 0, YES)
    assert drawn.result(sample) == (2, 1, "agreed", *YES)
    drawn.say(sample, 1, YES_HARM)
    assert drawn.result(sample) == (2, 2, "disagreed", None, None)


def test_a_third_label(drawn: Round) -> None:
    sample = drawn.sample()
    for person, answer in enumerate((NO, NO, UNCLEAR)):
        drawn.say(sample, person, answer)
    assert drawn.result(sample) == (3, 2, "disagreed", None, None)


def test_a_settlement_decides_and_leaves_the_agreement_as_it_was(drawn: Round) -> None:
    sample = drawn.sample()
    drawn.say(sample, 0, YES_HARM)
    drawn.say(sample, 1, NO)
    drawn.say(sample, 2, NO, kind="settlement")
    # The harm of a settlement that says No is empty, not one of the labels' answers.
    assert drawn.result(sample) == (2, 2, "settled", *NO)
    drawn.say(sample, 2, YES, kind="settlement")
    assert drawn.result(sample) == (2, 2, "settled", *YES)
    drawn.say(sample, 0, NO)
    assert drawn.result(sample) == (2, 1, "settled", *YES)


def test_two_organisations_do_not_mix(drawn: Round, migrator: Connection) -> None:
    two = migrator.scalar(text("SELECT create_tenant('view-two', 'Two', 'ar', 'UTC', true)"))
    other = Round(migrator, two)
    ours, theirs = drawn.sample(), other.sample()
    drawn.say(ours, 0, NO)
    drawn.say(ours, 1, NO)
    other.say(theirs, 0, YES)
    assert drawn.result(ours) == (2, 1, "agreed", *NO)
    assert other.result(theirs) == (1, 1, "waiting", None, None)
    rows = migrator.execute(
        text("SELECT tenant_id, round_id, stratum_id, subject_type FROM decision_label_results")
    ).all()
    assert sorted(tuple(row) for row in rows) == sorted(
        (r.tenant, r.round_id, r.stratum_id, "telegram_burst") for r in (drawn, other)
    )
