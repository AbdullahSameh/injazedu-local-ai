"""PF-M3 check 5 (FR-826, contracts/tenancy.md C6). Each probe plants files in a scratch tree that
mirrors the repository's layout and runs `scripts/check_tenant_context.sh` on it, so nothing is
written into the real source tree."""

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
CHECK5 = REPO_ROOT / "scripts" / "check_tenant_context.sh"

PY_HELPER = "apps/ai-api/app/application/platform/tenancy.py"
PHP_SET = "apps/ai-control/app/Http/Middleware/SetTenantDatabaseContext.php"
PHP_ASSERT = "apps/ai-control/app/Http/Middleware/AssertNoTenantDatabaseContext.php"
NEW_TASKS = "apps/ai-api/app/workers/tasks/conversations/route.py"
CHANNEL_TASKS = "apps/ai-api/app/workers/tasks/channels.py"

SET_SQL = "SQL = \"SELECT set_config('app.tenant_id', :t, true)\"\n"
PHP_SET_SQL = "<?php\nDB::select('SELECT set_config(?, ?, false)', ['app.tenant_id', '1']);\n"


def _check(root: Path, files: dict[str, str]) -> subprocess.CompletedProcess[str]:
    for rel_path, content in files.items():
        path = root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return subprocess.run(
        ["bash", str(CHECK5), str(root)], capture_output=True, text=True, timeout=60
    )


def _actor(signature: str, decorator: str = "@dramatiq.actor(max_retries=0)") -> str:
    return f"import dramatiq\n\n\n{decorator}\ndef {signature}:\n    return None\n"


def test_the_repository_passes() -> None:
    result = subprocess.run(
        ["bash", str(CHECK5)], cwd=REPO_ROOT, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_check_sh_runs_check5() -> None:
    assert "./scripts/check_tenant_context.sh" in (REPO_ROOT / "scripts" / "check.sh").read_text()


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({PY_HELPER: SET_SQL}, id="python-helper"),
        pytest.param({PHP_SET: PHP_SET_SQL, PHP_ASSERT: "<?php\n'app.tenant_id';\n"}, id="php"),
        pytest.param({NEW_TASKS: _actor("route(tenant_id: int, item_id: int)")}, id="actor"),
        pytest.param(
            {NEW_TASKS: _actor("route(tenant_id, conversation_id)", decorator="@actor")},
            id="bare-actor",
        ),
        pytest.param(
            # Legacy modules exist at 0015 and wait for PF-M7.
            {
                "apps/ai-api/app/workers/tasks/moderation/new.py": _actor("tick()"),
                "apps/ai-api/app/workers/tasks/retention.py": _actor("retention_daily()"),
                "apps/ai-api/app/workers/tasks/diagnostics.py": _actor("ping(value: int)"),
            },
            id="legacy-actors",
        ),
        pytest.param({NEW_TASKS: "def helper(conversation_id: int) -> None: ..."}, id="no-actor"),
        pytest.param(
            # Amended by CM-M1 (2026-12-26), 020 EC-7: the one task that finds the organisation.
            {CHANNEL_TASKS: _actor("dispatch_channel_work()")},
            id="the-dispatcher",
        ),
        pytest.param(
            # Amended by PF-M4b (2026-12-28), 022 D-PF-146: the look after every secret.
            {CHANNEL_TASKS: _actor("vault_upkeep()")},
            id="the-look-after-the-secrets",
        ),
    ],
)
def test_allowed(tmp_path: Path, files: dict[str, str]) -> None:
    result = _check(tmp_path, files)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("files", "flagged", "rule"),
    [
        pytest.param(
            {"apps/ai-api/app/application/conversations/open.py": SET_SQL},
            "apps/ai-api/app/application/conversations/open.py:1:",
            "outside apps/ai-api/app/application/platform/tenancy.py",
            id="python-set-config",
        ),
        pytest.param(
            {"apps/ai-api/app/infrastructure/db.py": 'SQL = "SET LOCAL app.tenant_id = 2"\n'},
            "apps/ai-api/app/infrastructure/db.py:1:",
            "outside apps/ai-api/app/application/platform/tenancy.py",
            id="python-set-local",
        ),
        pytest.param(
            {"apps/ai-api/app/infrastructure/db.py": 'SQL = "SELECT set_config(:k, :v, true)"\n'},
            "apps/ai-api/app/infrastructure/db.py:1:",
            "outside apps/ai-api/app/application/platform/tenancy.py",
            id="python-set-config-by-parameter",
        ),
        pytest.param(
            {"apps/ai-control/app/Services/Probe.php": PHP_SET_SQL},
            "apps/ai-control/app/Services/Probe.php:2:",
            "outside the two middleware files",
            id="php-set-config",
        ),
        pytest.param(
            {"apps/ai-control/app/Http/Middleware/Other.php": "<?php\n$s = 'app.tenant_id';\n"},
            "apps/ai-control/app/Http/Middleware/Other.php:2:",
            "outside the two middleware files",
            id="php-setting-name",
        ),
        pytest.param(
            {NEW_TASKS: _actor("route(conversation_id: int)")},
            f"{NEW_TASKS}:5: route",
            "does not take tenant_id as its first parameter",
            id="actor-without-tenant",
        ),
        pytest.param(
            {NEW_TASKS: _actor("route(conversation_id: int, tenant_id: int)")},
            f"{NEW_TASKS}:5: route",
            "does not take tenant_id as its first parameter",
            id="actor-with-tenant-second",
        ),
        pytest.param(
            {NEW_TASKS: _actor("route()", decorator="@actor")},
            f"{NEW_TASKS}:5: route",
            "does not take tenant_id as its first parameter",
            id="bare-actor-without-parameters",
        ),
        pytest.param(
            {CHANNEL_TASKS: _actor("send_outbound(outbound_id: int)")},
            f"{CHANNEL_TASKS}:5: send_outbound",
            "does not take tenant_id as its first parameter",
            id="beside-the-dispatcher",
        ),
        pytest.param(
            {NEW_TASKS: _actor("dispatch_channel_work()")},
            f"{NEW_TASKS}:5: dispatch_channel_work",
            "does not take tenant_id as its first parameter",
            id="the-dispatchers-name-elsewhere",
        ),
        pytest.param(
            {NEW_TASKS: _actor("vault_upkeep()")},
            f"{NEW_TASKS}:5: vault_upkeep",
            "does not take tenant_id as its first parameter",
            id="the-upkeeps-name-elsewhere",
        ),
        pytest.param(
            {"apps/ai-api/app/workers/tasks/digest.py": _actor("send(*, tenant_id: int)")},
            "apps/ai-api/app/workers/tasks/digest.py:5: send",
            "does not take tenant_id as its first parameter",
            id="keyword-only-tenant",
        ),
    ],
)
def test_refused(tmp_path: Path, files: dict[str, str], flagged: str, rule: str) -> None:
    result = _check(tmp_path, files)
    assert result.returncode == 1
    assert flagged in result.stdout
    assert "Architecture violation (check 5)" in result.stderr
    assert rule in result.stderr
