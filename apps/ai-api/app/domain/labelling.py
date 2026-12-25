"""How a labelling round shares its bursts and draws them (DE-M1a FR-1109, FR-1110;
`specs/019-de-m1a-labelling/contracts/sampling.md` A).

Pure: no I/O, no clock, no random source. The same population and the same seed always give the
same sample, on any version of anything (D-DE-08). It knows nothing of moderation: a burst is a
number in a stratum and a week.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

# A1: each half's strata in the order of S, with their share in percent. The last one, "the rest",
# gets what the others leave. Fixed: changing a share would make rounds incomparable (D-DE-07).
OPEN: tuple[tuple[str, int | None], ...] = (
    ("open_mention", 20),
    ("open_exchange", 20),
    ("open_reply", 20),
    ("open_rest", None),
)
DECLINED: tuple[tuple[str, int | None], ...] = (
    ("declined_ack", 10),
    ("declined_replied", 50),
    ("declined_rest", None),
)

Cell = tuple[str, int]  # stratum, week


@dataclass(frozen=True)
class DrawnCell:
    """N and n of one stratum in one week. A drawn burst's weight is N/n (A7)."""

    stratum: str
    week: int
    population: int
    sampled: int


@dataclass(frozen=True)
class DrawnBurst:
    subject_id: int
    stratum: str
    week: int
    labels_needed: int


@dataclass(frozen=True)
class Draw:
    """A row for every stratum and week, zeros included, and the drawn bursts."""

    cells: tuple[DrawnCell, ...]
    bursts: tuple[DrawnBurst, ...]


def week_of(day: date, first_day: date) -> int:
    """F2: the week of the period, from 1."""
    return (day - first_day).days // 7 + 1


def spread(quota: int, room: Sequence[int]) -> list[int]:
    """A2: gives each week with room the same number, again and again, until the quota or the room
    ends. A remainder smaller than the number of weeks goes to the earliest ones."""
    given = [0] * len(room)
    while quota > 0:
        open_weeks = [i for i, cap in enumerate(room) if given[i] < cap]
        if not open_weeks:
            break
        each = max(1, quota // len(open_weeks))
        for i in open_weeks:
            step = min(each, room[i] - given[i], quota)
            given[i] += step
            quota -= step
    return given


def allocate(
    size: int, half: Sequence[tuple[str, int | None]], population: Mapping[Cell, int], weeks: int
) -> dict[Cell, int]:
    """A1–A4: how many bursts each stratum and week gives. The sum is min(size, population), and no
    stratum and week with bursts gives none, for every size the panel allows."""
    shares = {name: size * percent // 100 for name, percent in half if percent is not None}
    *_, (rest, _) = half
    shares[rest] = size - sum(shares.values())

    given: dict[str, list[int]] = {}
    left = 0
    for name, _ in half:
        given[name] = spread(shares[name], [population.get((name, w + 1), 0) for w in range(weeks)])
        left += shares[name] - sum(given[name])

    # A3: what a stratum could not use goes to the rest, then to the others in their order.
    for name in (rest, *(name for name, _ in half if name != rest)):
        room = [population.get((name, w + 1), 0) - given[name][w] for w in range(weeks)]
        more = spread(left, room)
        given[name] = [a + b for a, b in zip(given[name], more, strict=True)]
        left -= sum(more)
    return {(name, w + 1): given[name][w] for name, _ in half for w in range(weeks)}


def _in_random_order(subject_ids: Iterable[int], prefix: str) -> list[int]:
    return sorted(subject_ids, key=lambda s: sha256(f"{prefix}:{s}".encode()).hexdigest())


def draw(
    subjects: Mapping[Cell, Sequence[int]],
    *,
    weeks: int,
    size_open: int,
    size_declined: int,
    twice_each: int,
    seed: int,
) -> Draw:
    """A5 and A6: the first n of each stratum and week in the seed's order, and the first
    `twice_each` of each half in a second order for two labels."""
    cells: list[DrawnCell] = []
    bursts: list[DrawnBurst] = []
    population = {cell: len(ids) for cell, ids in subjects.items()}
    for half, size in ((OPEN, size_open), (DECLINED, size_declined)):
        cell_of: dict[int, Cell] = {}
        for (stratum, week), count in allocate(size, half, population, weeks).items():
            ids = subjects.get((stratum, week), ())
            cells.append(DrawnCell(stratum, week, len(ids), count))
            for subject_id in _in_random_order(ids, str(seed))[:count]:
                cell_of[subject_id] = (stratum, week)
        twice = set(_in_random_order(cell_of, f"{seed}:twice")[:twice_each])
        bursts += [
            DrawnBurst(subject_id, stratum, week, 2 if subject_id in twice else 1)
            for subject_id, (stratum, week) in cell_of.items()
        ]
    return Draw(tuple(cells), tuple(bursts))
