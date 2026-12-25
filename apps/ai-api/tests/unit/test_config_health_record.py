"""`HEALTH_RECORD_INTERVAL_S` (PF-M3.2 FR-1014, data-model §7): 30 by default, 0 is off, otherwise
10 to 300. A bad value exits naming the variable, as every other setting does."""

from __future__ import annotations

import pytest
from app.infrastructure.config import load_settings

from tests.unit.test_config_scheduler import (
    VALID_DATABASE_URL,
    VALID_REDIS_URL,
    _assert_exits_naming,
)

VARIABLE = "HEALTH_RECORD_INTERVAL_S"


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(VARIABLE, raising=False)
    monkeypatch.setenv("DATABASE_URL", VALID_DATABASE_URL)
    monkeypatch.setenv("REDIS_URL", VALID_REDIS_URL)


def test_it_is_30_by_default() -> None:
    assert load_settings().health_record_interval_s == 30


@pytest.mark.parametrize("value", [0, 10, 300])
def test_accepted(monkeypatch: pytest.MonkeyPatch, value: int) -> None:
    monkeypatch.setenv(VARIABLE, str(value))
    assert load_settings().health_record_interval_s == value


@pytest.mark.parametrize("value", ["-1", "5", "9", "301"])
def test_refused_at_start_up(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    monkeypatch.setenv(VARIABLE, value)
    _assert_exits_naming(capsys, VARIABLE)
