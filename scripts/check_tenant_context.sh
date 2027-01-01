#!/usr/bin/env bash
# Check 5 — the tenant context has one place per language, and new actors take the tenant first
# (PF-M3 FR-826, contracts/tenancy.md C1, C4, C5 and C6, D-PF-52). `scripts/check.sh` runs it.
#
# Usage: check_tenant_context.sh [ROOT]. ROOT defaults to the repository; the probes in
# apps/ai-api/tests/platform/test_check5.py point it at a planted tree.
#
# A backstop, like checks 1–4: rules a and b read lines, so a name built at run time evades them,
# and rule c sees only actors declared with the `@dramatiq.actor` or `@actor` decorator.
set -euo pipefail

ROOT="${1:-$(git rev-parse --show-toplevel)}"
cd "$ROOT"

PY_APP='apps/ai-api/app'
PY_HELPER="$PY_APP/application/platform/tenancy.py"
PHP_APP='apps/ai-control/app'
PHP_MIDDLEWARE_SET="$PHP_APP/Http/Middleware/SetTenantDatabaseContext.php"
PHP_MIDDLEWARE_ASSERT="$PHP_APP/Http/Middleware/AssertNoTenantDatabaseContext.php"
failed=0

# Rule a (C1): only the Python helper names the setting or calls set_config at all.
if [ -d "$PY_APP" ] && grep -rnE "app\.tenant_id|set_config\(" --include='*.py' "$PY_APP" \
    | grep -v "^${PY_HELPER}:"; then
  echo "Architecture violation (check 5): the tenant context is set or named outside $PY_HELPER (contracts/tenancy.md C1). Use tenant_transaction(conn, tenant_id)." >&2
  failed=1
else
  echo "  OK: only $PY_HELPER sets the tenant context in Python"
fi

# Rule b (C5): only the two PHP middleware files name the setting or call set_config.
if [ -d "$PHP_APP" ] && grep -rnE "app\.tenant_id|set_config\(" --include='*.php' "$PHP_APP" \
    | grep -v "^${PHP_MIDDLEWARE_SET}:" \
    | grep -v "^${PHP_MIDDLEWARE_ASSERT}:"; then
  echo "Architecture violation (check 5): the tenant context is set or named outside the two middleware files in $PHP_APP/Http/Middleware/ (contracts/tenancy.md C5)." >&2
  failed=1
else
  echo "  OK: only the two middleware files set the tenant context in PHP"
fi

# Rule c (C4): a Dramatiq actor outside the legacy modules takes tenant_id as its first parameter.
# The legacy list is what exists at revision 0015 and only shrinks (PF-M7). CM-M1 and PF-M4b added
# one exception each, and CM-M2 two, by file and name.
if ! python3 -I - "$PY_APP/workers/tasks" <<'PYEOF'
import ast
import sys
from pathlib import Path

tasks = Path(sys.argv[1])
LEGACY = {tasks / "moderation", tasks / "retention.py", tasks / "diagnostics.py"}
# CM-M1 (specs/020 EC-7): the one task that finds the organisation, and hands the work out with it.
# PF-M4b (specs/022 D-PF-146): the secrets of every organisation, and of the platform, which has none.
# CM-M2 (specs/023 plan): what is due at Meta for each organisation, and leftovers on the disk, which
# belong to none.
FINDS_THE_TENANT = {
    (tasks / "channels.py", "dispatch_channel_work"),
    (tasks / "channels.py", "vault_upkeep"),
    (tasks / "channels.py", "channel_upkeep"),
    (tasks / "channels.py", "tidy_files"),
}


def is_legacy(path: Path) -> bool:
    return any(path == legacy or legacy in path.parents for legacy in LEGACY)


def is_actor(decorator: ast.expr) -> bool:
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    if isinstance(target, ast.Attribute):
        return target.attr == "actor" and isinstance(target.value, ast.Name) and target.value.id == "dramatiq"
    return isinstance(target, ast.Name) and target.id == "actor"


bad = []
for path in sorted(tasks.rglob("*.py")) if tasks.is_dir() else []:
    if is_legacy(path):
        continue
    for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(map(is_actor, node.decorator_list)):
            if (path, node.name) in FINDS_THE_TENANT:
                continue
            params = [*node.args.posonlyargs, *node.args.args]
            if not params or params[0].arg != "tenant_id":
                bad.append(f"{path}:{node.lineno}: {node.name}")

for line in bad:
    print(line)
sys.exit(1 if bad else 0)
PYEOF
then
  echo "Architecture violation (check 5): a Dramatiq actor outside the legacy modules does not take tenant_id as its first parameter (contracts/tenancy.md C4)." >&2
  failed=1
else
  echo "  OK: every non-legacy Dramatiq actor takes tenant_id first"
fi

exit "$failed"
