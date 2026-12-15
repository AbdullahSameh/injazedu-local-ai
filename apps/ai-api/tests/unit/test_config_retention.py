"""PF-M6b batch budgets (D-PF-33, FR-707)."""

import pytest
from app.infrastructure.config import load_settings

BUDGETS = ("RETENTION_BATCH_SIZE", "RETENTION_MAX_BATCHES_PER_RUN")


@pytest.fixture(autouse=True)
def _environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://localhost/injaz_ai_test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    for variable in BUDGETS:
        monkeypatch.delenv(variable, raising=False)


def test_retention_defaults() -> None:
    settings = load_settings()
    assert settings.retention_batch_size == 500
    assert settings.retention_max_batches_per_run == 200


@pytest.mark.parametrize("value", [1, 10_000])
def test_inclusive_bounds(monkeypatch: pytest.MonkeyPatch, value: int) -> None:
    for variable in BUDGETS:
        monkeypatch.setenv(variable, str(value))
    settings = load_settings()
    assert settings.retention_batch_size == settings.retention_max_batches_per_run == value


@pytest.mark.parametrize("variable", BUDGETS)
@pytest.mark.parametrize("value", ["0", "10001"])
def test_refused_bound_names_variable(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], variable: str, value: str
) -> None:
    monkeypatch.setenv(variable, value)
    with pytest.raises(SystemExit) as exc:
        load_settings()
    assert exc.value.code == 1
    assert variable in capsys.readouterr().err
