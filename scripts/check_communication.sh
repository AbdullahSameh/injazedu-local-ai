#!/usr/bin/env bash
# Check 6 — the messaging code keeps its boundaries and logs nobody's words
# (CM-M1-E7, FR-1234; specs/020 contracts/messaging-core.md B1–B6). `scripts/check.sh` runs it.
#
# Usage: check_communication.sh [ROOT]. ROOT defaults to the repository; the probes in
# apps/ai-api/tests/communication/test_check6.py point it at a planted tree.
#
# It reads the syntax tree, so a call over several lines is seen too. A backstop all the same: a
# name built at run time evades it.
set -euo pipefail

ROOT="${1:-$(git rev-parse --show-toplevel)}"
cd "$ROOT"

python3 -I - <<'PYEOF'
import ast
import re
import sys
from pathlib import Path

API = Path("apps/ai-api/app")
PANEL = Path("apps/ai-control/app")
OWN = (API / "domain/communication", API / "application/communication", API / "providers/channels")
TASKS = API / "workers/tasks/channels.py"

# B1. The task joins the messaging code with moderation's normaliser, so it is not in OWN.
MAY_IMPORT = (
    "app.domain.communication", "app.application.communication", "app.providers.channels",
    "app.domain.platform", "app.application.platform", "app.infrastructure",
)
MESSAGING = ("app.domain.communication", "app.application.communication", "app.providers.channels")
# B2. Composition roots (app/main.py, app/workers/, app/scheduler_main.py) are outside of these.
OTHERS = tuple(API / name for name in ("domain", "application", "providers", "api"))
# B3.
SERVERS = re.compile(r"graph\.(facebook|instagram)\.com")
LIBRARIES = {"facebook_business", "pywa", "heyoo", "whatsapp", "pymessenger"}
# B4. Names that hold a person's words, name or address, a provider's number or an error's text.
PRIVATE = {
    "body", "raw_body", "text", "content", "display_name", "profile_name", "value", "values",
    "provider_message_id", "external_id", "address", "addresses", "emoji", "message", "exc_info",
    "params", "request", "outcome",
}
LEVELS = {"debug", "info", "warning", "error", "critical", "exception", "log"}
# B5.
IMPURE = {"sqlalchemy", "redis", "httpx", "dramatiq", "time", "random", "asyncio", "os", "secrets"}

problems = []


def within(path, folders):
    return any(folder in path.parents for folder in folders)


def under(name, prefixes):
    return any(name == prefix or name.startswith(prefix + ".") for prefix in prefixes)


def imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((node.lineno, alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            yield node.lineno, node.module
            # `from app.application import communication` names the package here.
            yield from ((node.lineno, f"{node.module}.{alias.name}") for alias in node.names)


def private_names(call):
    """What a logging call mentions. The class of an error may be named: type(exc).__name__."""
    allowed = {
        id(part)
        for node in ast.walk(call)
        if isinstance(node, ast.Attribute) and node.attr == "__name__"
        for part in ast.walk(node)
    }
    for node in ast.walk(call):
        if id(node) in allowed:
            continue
        if isinstance(node, ast.Name) and (node.id in PRIVATE or node.id in ("exc", "error", "e")):
            yield node.id
        elif isinstance(node, ast.Attribute) and node.attr in PRIVATE:
            yield node.attr
        elif isinstance(node, ast.keyword) and node.arg in PRIVATE:
            yield node.arg
        elif isinstance(node, ast.Dict):
            yield from (
                k.value for k in node.keys if isinstance(k, ast.Constant) and k.value in PRIVATE
            )


for path in sorted(API.rglob("*.py")) if API.is_dir() else []:
    source = path.read_text()
    tree = ast.parse(source, filename=str(path))
    own = within(path, OWN)
    for line, name in imports(tree):
        if own and under(name, ("app",)) and not under(name, MAY_IMPORT):
            # `from app.x import y` yields app.x and app.x.y; the first one is enough.
            problems.append(f"{path}:{line}: B1: the messaging code imports {name}")
        if not own and within(path, OTHERS) and under(name, MESSAGING):
            problems.append(f"{path}:{line}: B2: {name} is imported outside the messaging code")
        if name.split(".")[0] in LIBRARIES and not within(path, (API / "providers/channels",)):
            problems.append(f"{path}:{line}: B3: a provider's library outside app/providers/channels")
        if within(path, (API / "domain/communication",)) and name.split(".")[0] in IMPURE:
            problems.append(f"{path}:{line}: B5: {name} in the pure part")
    if not within(path, (API / "providers/channels",)):
        for number, text in enumerate(source.splitlines(), 1):
            if SERVERS.search(text):
                problems.append(f"{path}:{number}: B3: a provider's server outside app/providers/channels")
    if own or path == TASKS:
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr in LEVELS and isinstance(node.func.value, ast.Name) \
                    and "logg" in node.func.value.id:
                if node.func.attr == "exception":
                    problems.append(f"{path}:{node.lineno}: B4: logger.exception logs an error's text")
                for name in sorted(set(private_names(node))):
                    problems.append(f"{path}:{node.lineno}: B4: a log call mentions {name}")
            if within(path, (API / "domain/communication",)) \
                    and node.func.attr in ("now", "today", "utcnow"):
                problems.append(f"{path}:{node.lineno}: B5: a clock in the pure part")

for path in sorted(PANEL.rglob("*.php")) if PANEL.is_dir() else []:
    for number, text in enumerate(path.read_text().splitlines(), 1):
        if SERVERS.search(text):
            problems.append(f"{path}:{number}: B3: the panel never calls a provider")

for problem in dict.fromkeys(problems):
    print(problem)
if problems:
    print(
        "Architecture violation (check 6): see specs/020-cm-m1-messaging-core/contracts/"
        "messaging-core.md B1–B6.", file=sys.stderr,
    )
    sys.exit(1)
print("  OK: the messaging code keeps its boundaries, and its log calls name no private value")
PYEOF
