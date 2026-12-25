"""Sharing and drawing, pure (DE-M1a FR-1109, FR-1110, SC-1102; contracts/sampling.md A)."""

import random
from collections import Counter
from datetime import date
from fractions import Fraction

import pytest
from app.domain.labelling import DECLINED, OPEN, allocate, draw, spread, week_of

NAMES = {id(half): [name for name, _ in half] for half in (OPEN, DECLINED)}
DAY = date(2026, 12, 1)


def _population(rng: random.Random, half, weeks: int) -> dict[tuple[str, int], int]:
    """Empty, tiny, ordinary and very busy cells, in any mixture."""
    return {
        (name, week): rng.choice([0, 0, 1, rng.randint(1, 5), rng.randint(1, 60), 6_000])
        for name in NAMES[id(half)]
        for week in range(1, weeks + 1)
    }


@pytest.mark.parametrize("half", [OPEN, DECLINED], ids=["open", "declined"])
def test_a4_holds_for_any_population(half) -> None:
    rng = random.Random(1101)
    for _ in range(10_000):
        weeks = rng.randint(1, 4)
        size = rng.randint(50, 200)
        population = _population(rng, half, weeks)
        given = allocate(size, half, population, weeks)
        assert set(given) == set(population)
        assert sum(given.values()) == min(size, sum(population.values()))
        for cell, total in population.items():
            assert 0 <= given[cell] <= total
            assert (given[cell] > 0) == (total > 0), (size, weeks, population)


def test_the_shares_when_every_stratum_has_enough() -> None:
    def shares(size: int, half) -> list[int]:
        given = allocate(size, half, {(n, 1): 999 for n in NAMES[id(half)]}, 1)
        return list(given.values())

    assert shares(100, OPEN) == [20, 20, 20, 40]
    assert shares(100, DECLINED) == [10, 50, 40]
    # F57: a share is rounded down, and the rest gets what is left, so nothing is lost.
    assert shares(52, OPEN) == [10, 10, 10, 22]
    assert shares(53, DECLINED) == [5, 26, 22]


@pytest.mark.parametrize(
    ("quota", "room", "given"),
    [
        (20, [100, 100, 100, 100], [5, 5, 5, 5]),
        (10, [100, 100, 100, 100], [3, 3, 2, 2]),
        (20, [1, 100, 100, 100], [1, 7, 6, 6]),
        (20, [2, 0, 3, 1], [2, 0, 3, 1]),
        (0, [5, 5], [0, 0]),
        (5, [], []),
    ],
)
def test_spread(quota: int, room: list[int], given: list[int]) -> None:
    assert spread(quota, room) == given


def test_one_abnormal_week_gets_one_weeks_share() -> None:
    """EC-3, F52: 6,000 bursts in one week and 100 in each of the others."""
    population = {("open_rest", w): 6_000 if w == 3 else 100 for w in range(1, 5)}
    given = allocate(100, OPEN, population, 4)
    assert [given["open_rest", w] for w in range(1, 5)] == [25, 25, 25, 25]


def test_what_a_stratum_lacks_goes_to_the_rest_then_to_the_others_in_order() -> None:
    population = {("open_mention", 1): 3, ("open_exchange", 1): 90, ("open_reply", 1): 90}
    assert allocate(100, OPEN, {**population, ("open_rest", 1): 500}, 1) == {
        ("open_mention", 1): 3,
        ("open_exchange", 1): 20,
        ("open_reply", 1): 20,
        ("open_rest", 1): 57,
    }
    assert allocate(100, OPEN, {**population, ("open_rest", 1): 41}, 1) == {
        ("open_mention", 1): 3,
        ("open_exchange", 1): 36,
        ("open_reply", 1): 20,
        ("open_rest", 1): 41,
    }


def _subjects(seed: int = 7, weeks: int = 4) -> dict[tuple[str, int], list[int]]:
    rng = random.Random(seed)
    ids = iter(rng.sample(range(1, 1_000_000), 5_000))
    return {
        (name, week): [next(ids) for _ in range(rng.randint(5, 150))]
        for half in (OPEN, DECLINED)
        for name in NAMES[id(half)]
        for week in range(1, weeks + 1)
    }


def _draw(subjects, seed: int = 42, twice: int = 20):
    return draw(subjects, weeks=4, size_open=100, size_declined=120, twice_each=twice, seed=seed)


def test_the_same_seed_gives_the_same_round_in_any_order_and_another_seed_another() -> None:
    subjects = _subjects()
    shuffled = {cell: random.Random(3).sample(ids, len(ids)) for cell, ids in subjects.items()}
    first, again, other = _draw(subjects), _draw(shuffled), _draw(subjects, seed=43)
    assert first.cells == again.cells == other.cells
    assert set(first.bursts) == set(again.bursts)
    assert {b.subject_id for b in first.bursts} != {b.subject_id for b in other.bursts}


def test_the_weights_add_up_to_the_population_exactly() -> None:
    subjects = _subjects()
    drawn = _draw(subjects)
    assert len(drawn.cells) == 28
    weight = {(c.stratum, c.week): Fraction(c.population, c.sampled) for c in drawn.cells}
    assert sum(weight[b.stratum, b.week] for b in drawn.bursts) == sum(map(len, subjects.values()))
    for burst in drawn.bursts:
        assert burst.subject_id in subjects[burst.stratum, burst.week]
    counts = Counter((b.stratum, b.week) for b in drawn.bursts)
    assert counts == {(c.stratum, c.week): c.sampled for c in drawn.cells}


@pytest.mark.parametrize("twice", [0, 20, 50])
def test_as_many_of_each_half_need_two_labels(twice: int) -> None:
    halves = Counter(
        b.stratum.split("_")[0]
        for b in _draw(_subjects(), twice=twice).bursts
        if b.labels_needed == 2
    )
    assert halves == ({"open": twice, "declined": twice} if twice else {})


def test_a_half_with_few_bursts_labels_them_all_twice_and_an_empty_one_has_zeros() -> None:
    drawn = draw(
        {("open_rest", 1): [1, 2, 3]},
        weeks=1, size_open=50, size_declined=50, twice_each=20, seed=1,
    )  # fmt: skip
    assert {(b.subject_id, b.labels_needed) for b in drawn.bursts} == {(1, 2), (2, 2), (3, 2)}
    assert [(c.population, c.sampled) for c in drawn.cells if c.stratum != "open_rest"] == [
        (0, 0)
    ] * 6


def test_the_draw_is_close_to_even() -> None:
    """Every burst of a cell is drawn about as often as the others, over many seeds."""
    subjects = {("open_rest", 1): list(range(1, 201))}
    hits: Counter[int] = Counter()
    for seed in range(1, 401):
        drawn = draw(subjects, weeks=1, size_open=50, size_declined=50, twice_each=0, seed=seed)
        hits.update(b.subject_id for b in drawn.bursts)
    # 400 draws of 50 in 200: 100 each on average, with a standard deviation under 9.
    assert min(hits[i] for i in subjects["open_rest", 1]) > 60
    assert max(hits.values()) < 140


def test_week_of() -> None:
    assert [week_of(date(2026, 12, d), DAY) for d in (1, 7, 8, 14, 28)] == [1, 1, 2, 2, 4]
