"""Validators for the PF-M1a settings (spec FR-606, FR-609, FR-611a; data-model.md §2).

Same fail-fast pattern as the gateway settings: a bad value exits naming the variable, never a
stack trace.
"""

from __future__ import annotations

import pytest
from app.infrastructure.config import load_settings

VALID_DATABASE_URL = "postgresql+psycopg://ai_app:x@localhost:5432/injaz_ai"
VALID_REDIS_URL = "redis://localhost:6379/0"

_PF_M1A_VARS = (
    "SCHEDULER_CYCLE_S",
    "SCHEDULER_LEASE_TTL_S",
    "SCHEDULER_HEARTBEAT_STALE_S",
    "SCHEDULER_LATE_GRACE_S",
    "HEALTH_QUEUE_OLDEST_DEGRADED_S",
    "API_DOCS_ENABLED",
)


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in _PF_M1A_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("REDIS_URL", VALID_REDIS_URL)


def _assert_exits_naming(capsys: pytest.CaptureFixture[str], variable: str) -> None:
    with pytest.raises(SystemExit) as exc_info:
        load_settings()
    assert exc_info.value.code == 1
    err = capsys.readouterr().err
    assert variable in err
    assert "Traceback" not in err


def test_defaults_load(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)

    settings = load_settings()

    assert settings.scheduler_cycle_s == 5
    assert settings.scheduler_lease_ttl_s == 20
    assert settings.scheduler_heartbeat_stale_s == 30
    assert settings.scheduler_late_grace_s == 600
    assert settings.health_queue_oldest_degraded_s == 900
    assert settings.api_docs_enabled is False


@pytest.mark.parametrize("cycle", ["0", "11"])
def test_cycle_must_be_between_1_and_10(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], cycle: str
) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER_CYCLE_S", cycle)

    _assert_exits_naming(capsys, "SCHEDULER_CYCLE_S")


def test_cycle_of_10_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER_CYCLE_S", "10")
    monkeypatch.setenv("SCHEDULER_LEASE_TTL_S", "30")

    assert load_settings().scheduler_cycle_s == 10


def test_lease_ttl_must_be_at_least_three_cycles(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER_LEASE_TTL_S", "14")  # cycle 5 → needs ≥ 15

    _assert_exits_naming(capsys, "SCHEDULER_LEASE_TTL_S")


def test_heartbeat_stale_must_be_at_least_lease_ttl(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER_HEARTBEAT_STALE_S", "19")  # lease TTL 20

    _assert_exits_naming(capsys, "SCHEDULER_HEARTBEAT_STALE_S")


def test_late_grace_has_a_floor_of_120(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER_LATE_GRACE_S", "119")

    _assert_exits_naming(capsys, "SCHEDULER_LATE_GRACE_S")


def test_late_grace_must_cover_a_lease_takeover(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Above the 120 s floor but below lease TTL + one cycle (200 + 10).
    _clear_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER_CYCLE_S", "10")
    monkeypatch.setenv("SCHEDULER_LEASE_TTL_S", "200")
    monkeypatch.setenv("SCHEDULER_HEARTBEAT_STALE_S", "200")
    monkeypatch.setenv("SCHEDULER_LATE_GRACE_S", "209")

    _assert_exits_naming(capsys, "SCHEDULER_LATE_GRACE_S")


def test_late_grace_equal_to_lease_ttl_plus_cycle_is_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER_CYCLE_S", "10")
    monkeypatch.setenv("SCHEDULER_LEASE_TTL_S", "200")
    monkeypatch.setenv("SCHEDULER_HEARTBEAT_STALE_S", "200")
    monkeypatch.setenv("SCHEDULER_LATE_GRACE_S", "210")

    assert load_settings().scheduler_late_grace_s == 210


def test_queue_oldest_threshold_must_be_at_least_60(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("HEALTH_QUEUE_OLDEST_DEGRADED_S", "59")

    _assert_exits_naming(capsys, "HEALTH_QUEUE_OLDEST_DEGRADED_S")


@pytest.mark.parametrize(("raw", "expected"), [("true", True), ("false", False)])
def test_api_docs_enabled_parses(monkeypatch: pytest.MonkeyPatch, raw: str, expected: bool) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("API_DOCS_ENABLED", raw)

    assert load_settings().api_docs_enabled is expected
