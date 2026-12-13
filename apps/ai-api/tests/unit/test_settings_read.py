"""No setting is unread (PF-M1a, FR-622, SC-606, D-PF-14, ISS-11).

Every `Settings` field must be read somewhere: as an attribute (`.{field}`) in a Python file under
`app/` other than `infrastructure/config.py`, or by a recorded outside consumer. An outside
consumer is named with its file and reason, and its environment variable must appear in that
file, so the list cannot drift silently: a consumer that stops reading the variable fails here
too.

Three settings were accepted, validated and documented while nothing read them (`GATEWAY_*`,
ISS-11). An operator who changed them changed nothing. This test makes the next one fail by name.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from app.infrastructure.config import Settings

_API_ROOT = Path(__file__).resolve().parents[2]
_APP = _API_ROOT / "app"
_REPO_ROOT = _API_ROOT.parents[1]
_CONFIG = _APP / "infrastructure" / "config.py"

# field -> (the file that reads it, relative to the repository root; why it is read there).
OUTSIDE_CONSUMERS: dict[str, tuple[str, str]] = {
    "api_port": (
        "infra/docker-compose.yml",
        "publishes ai-api's port; the server binds 8000 inside the container",
    ),
    "worker_processes": (
        "infra/docker-compose.yml",
        "the Dramatiq worker command's --processes",
    ),
    "worker_threads": (
        "infra/docker-compose.yml",
        "the Dramatiq worker command's --threads",
    ),
    "moderation_percentile_min_samples": (
        "apps/ai-control/config/moderation.php",
        "the panel's half of the percentile minimum (contracts/attention-metrics.md M6)",
    ),
    "moderation_incident_max_age_s": (
        "apps/ai-control/config/moderation.php",
        "the panel's half of the incident window (TG-M4)",
    ),
}


def _app_sources() -> str:
    return "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted(_APP.rglob("*.py"))
        if path.resolve() != _CONFIG.resolve()
    )


def _unread(fields: list[str], sources: str) -> list[str]:
    return [
        field
        for field in fields
        if field not in OUTSIDE_CONSUMERS
        and re.search(rf"\.{re.escape(field)}\b", sources) is None
    ]


def test_every_setting_is_read_in_app_or_by_a_recorded_outside_consumer() -> None:
    unread = _unread(list(Settings.model_fields), _app_sources())
    assert unread == [], (
        "Settings fields read nowhere: not under app/ and not in OUTSIDE_CONSUMERS. Read each "
        f"one, remove it, or record its outside reader: {unread}"
    )


def test_an_unread_field_is_reported_by_name() -> None:
    # The check itself, on a field no code reads: SC-606's "add a field nothing reads and watch
    # the test fail".
    assert _unread(["pf_m1a_never_read_setting"], _app_sources()) == [
        "pf_m1a_never_read_setting"
    ]


def test_every_outside_consumer_names_a_real_setting() -> None:
    stale = sorted(set(OUTSIDE_CONSUMERS) - set(Settings.model_fields))
    assert stale == [], f"OUTSIDE_CONSUMERS names fields Settings no longer has: {stale}"


@pytest.mark.parametrize("field", sorted(OUTSIDE_CONSUMERS))
def test_each_outside_consumer_reads_the_setting(field: str) -> None:
    consumer, _reason = OUTSIDE_CONSUMERS[field]
    alias = Settings.model_fields[field].alias
    assert alias is not None, f"{field} has no environment alias"
    path = _REPO_ROOT / consumer
    assert path.is_file(), f"{field}'s recorded consumer {consumer} does not exist"
    assert alias in path.read_text(encoding="utf-8"), (
        f"{field}'s recorded consumer {consumer} no longer mentions {alias}"
    )
