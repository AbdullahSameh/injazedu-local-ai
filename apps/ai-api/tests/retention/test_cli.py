"""Operator CLI argument errors must stop before creating a connection."""

import pytest
from app.scripts import retention


@pytest.mark.parametrize(
    ("args", "option"),
    [
        (["approve", "example"], "--by"),
        (["approve", "example", "--by", "   "], "--by"),
        (["confirm", "example", "--expect", "0"], "--by"),
        (["confirm", "example", "--by", "reviewer"], "--expect"),
        (["confirm", "example", "--by", "reviewer", "--expect", "-1"], "--expect"),
    ],
)
def test_invalid_write_is_rejected(
    args: list[str],
    option: str,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("MIGRATOR_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit) as exc:
        retention.main(args)
    assert exc.value.code == 2
    assert option in capsys.readouterr().err


def test_missing_migrator_url_has_no_fallback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("MIGRATOR_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "must-not-be-used")
    assert retention.main(["status"]) == 1
    out, err = capsys.readouterr()
    assert not out
    assert "MIGRATOR_DATABASE_URL" in err
    assert "must-not-be-used" not in err
