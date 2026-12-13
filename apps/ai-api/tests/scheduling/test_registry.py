"""`validate_registry` (contracts/scheduler.md V2, V3; data-model.md §3): a bad entry raises one
error naming the job, so startup can exit 1 with that name (FR-609)."""

from __future__ import annotations

import pytest
from app.application.scheduling import JobSpec, validate_registry


def _noop() -> None:
    return None


def test_an_empty_registry_is_valid() -> None:
    validate_registry((), cycle_s=5)


def test_a_valid_registry_passes() -> None:
    validate_registry(
        (JobSpec("sweep_a", 60, _noop), JobSpec("sweep_b2", 5, _noop)),
        cycle_s=5,
    )


def test_a_duplicate_name_is_refused_naming_the_job() -> None:
    jobs = (JobSpec("sweep", 60, _noop), JobSpec("sweep", 120, _noop))

    with pytest.raises(ValueError, match="'sweep'") as exc_info:
        validate_registry(jobs, cycle_s=5)
    assert "duplicate" in str(exc_info.value)


@pytest.mark.parametrize("name", ["Sweep", "sweep-a", "sweep a", "", "sweep.a", "ﺱ"])
def test_a_name_outside_the_pattern_is_refused_naming_the_job(name: str) -> None:
    with pytest.raises(ValueError, match="a-z0-9_") as exc_info:
        validate_registry((JobSpec(name, 60, _noop),), cycle_s=5)
    assert repr(name) in str(exc_info.value)


def test_an_interval_below_the_cycle_is_refused_naming_the_job() -> None:
    jobs = (JobSpec("fine", 60, _noop), JobSpec("too_fast", 4, _noop))

    with pytest.raises(ValueError, match="'too_fast'") as exc_info:
        validate_registry(jobs, cycle_s=5)
    assert "SCHEDULER_CYCLE_S" in str(exc_info.value)


def test_an_interval_equal_to_the_cycle_is_accepted() -> None:
    validate_registry((JobSpec("edge", 5, _noop),), cycle_s=5)


def test_the_first_bad_entry_is_the_one_named() -> None:
    jobs = (JobSpec("first_bad", 1, _noop), JobSpec("Second", 60, _noop))

    with pytest.raises(ValueError, match="'first_bad'"):
        validate_registry(jobs, cycle_s=5)
