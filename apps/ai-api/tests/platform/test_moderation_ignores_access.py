"""FR-932 and N1: moderation never reads who may see its screens.

The feature switch hides screens in the panel only. Recording, incident opening and alert delivery
carry on with the switch off, and no Python module reads the tables that decide access.

1. A scan of `app/`: no file reads `features`, `tenant_features`, the security tables or the role
   tables. `app/scripts/tenancy.py` is the one allowed place, as the plan names it.
2. A run: three moderation modules (ingestion, incident opening, a full alert cycle) are run in a
   second pytest with every switch off (`tests/moderation/conftest.py` turns them off and restores
   them). They pass exactly as they do with the switches on.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config

APP = Path(__file__).resolve().parents[2] / "app"
API_ROOT = Path(__file__).resolve().parents[2]

ALLOWED = {"app/scripts/tenancy.py"}
ACCESS_TABLES = (
    "features",
    "tenant_features",
    "platform_security_settings",
    "tenant_security_settings",
    "tenant_roles",
    "tenant_role_capabilities",
    "tenant_member_capabilities",
)
PATTERN = re.compile(r"\b(" + "|".join(ACCESS_TABLES) + r")\b")


def _readers(root: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for path in sorted(root.rglob("*.py")):
        relative = f"app/{path.relative_to(root).as_posix()}"
        if relative in ALLOWED:
            continue
        hits = sorted(set(PATTERN.findall(path.read_text(encoding="utf-8"))))
        if hits:
            found[relative] = hits
    return found


def test_no_python_module_reads_the_tables_that_decide_access() -> None:
    assert _readers(APP) == {}


def test_the_scan_sees_a_reader(tmp_path: Path) -> None:
    (tmp_path / "workers").mkdir()
    (tmp_path / "workers" / "tick.py").write_text(
        'SQL = "SELECT enabled FROM tenant_features WHERE feature_key = :k"\n'
    )
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "tenancy.py").write_text('SQL = "SELECT 1 FROM features"\n')
    assert _readers(tmp_path) == {"app/workers/tick.py": ["tenant_features"]}


def test_ingestion_incidents_and_alerts_work_with_every_switch_off(
    migration_config: Config,
) -> None:
    # An earlier module may leave an older revision; the run needs the switch tables.
    command.upgrade(migration_config, "head")
    try:
        result = _run_with_the_switches_off()
    finally:
        # The last module leaves the schema empty, as it does in a full run: put it back at head.
        command.upgrade(migration_config, "head")
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-1000:]
    assert " passed" in result.stdout


def _run_with_the_switches_off() -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "MODERATION_FEATURES_OFF": "1"}
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests/moderation/ingest/test_drain.py",
            "tests/moderation/incidents/test_open_incident.py",
            "tests/moderation/alerts/test_silence_end_to_end.py",
            # Last: it empties the tables the three above leave rows in, as in a full run.
            # Incident rows left behind would push a later PHP test's rows off the first page.
            "tests/moderation/ingest/test_migration_0003.py",
        ],
        cwd=API_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
