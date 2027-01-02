#!/usr/bin/env bash
# Check 6 — the messaging code keeps its boundaries and logs nobody's words
# (CM-M1-E7, FR-1234; specs/020 contracts/messaging-core.md B1–B6), and the public webhook service
# loads almost nothing and logs less (PF-M4a; specs/021 contracts/ingress.md B7, B8).
# A secret is opened in one place (PF-M4b; specs/022 contracts/vault.md B9, B10).
# One folder calls Meta, and only the worker loads it (CM-M2; specs/023 contracts/asking-meta.md
# G1, G3, N1, N3).
# In the panel one service stores a reply and one cancels it, the inbox's page asks no other server,
# and no log call names what somebody wrote (CM-M3; specs/024 contracts/working-together.md N2, N4,
# inbox-page.md N1).
# `scripts/check.sh` runs it.
#
# Usage: check_communication.sh [ROOT]. ROOT defaults to the repository; the probes in
# apps/ai-api/tests/communication/test_check6.py point it at a planted tree.
#
# It reads the syntax tree, so a call over several lines is seen too. PHP is read as text, and its log
# calls up to their last bracket. A backstop all the same: a name built at run time evades it.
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
# B3. Since CM-M2 one folder of the channels knows Meta's servers.
SERVERS = re.compile(r"graph\.(facebook|instagram)\.com|lookaside\.fbsbx\.com")
META = API / "providers/channels/whatsapp_cloud"
META_PACKAGE = "app.providers.channels.whatsapp_cloud"
# N1. Not the panel's API, not the scheduler, and not the public service (B7).
MAY_CALL_META = (
    META, API / "providers/channels/registry.py", API / "application/communication", TASKS,
)
LIBRARIES = {"facebook_business", "pywa", "heyoo", "whatsapp", "pymessenger"}
# B4. Names that hold a person's words, name or address, a provider's number or an error's text.
PRIVATE = {
    "body", "raw_body", "text", "content", "display_name", "profile_name", "value", "values",
    "provider_message_id", "external_id", "address", "addresses", "emoji", "message", "exc_info",
    "params", "request", "outcome",
    # B10 (PF-M4b): a secret, sealed or open, and what opens it.
    "sealed", "opened", "token", "app_secret", "verify_token", "access_token", "private_key",
    # CM-M2: a PIN, a person or a number by name or phone, a file's name, and the address of a call,
    # which holds a token in two cases (F158).
    "pin", "sealed_pin", "credentials", "phone", "display_phone", "name", "verified_name",
    "file_name", "url", "query",
}
LEVELS = {"debug", "info", "warning", "error", "critical", "exception", "log"}
# B5.
IMPURE = {"sqlalchemy", "redis", "httpx", "dramatiq", "time", "random", "asyncio", "os", "secrets"}

# B7. The public service, and every module of ours that it loads, may name only these.
INGRESS = API / "ingress_main.py"
INGRESS_LOADS = {
    "app.application.communication.addresses", "app.application.communication.inbox",
    "app.domain.communication.events", "app.infrastructure.logging", "app.infrastructure.vault",
    "app.providers.channels.meta_webhook",
}
INGRESS_LIBRARIES = {"nacl", "sqlalchemy", "starlette", "uvicorn"}
# B8. What a caller sends, and what proves who they are.
INGRESS_PRIVATE = PRIVATE | {
    "query", "query_params", "headers", "path", "scope", "receive", "claimed", "mac", "challenge",
    "secret", "secrets", "app_secret", "verify_token", "token", "signature", "database_url",
    "key", "path_key", "key_name",
}
# B9. The library that opens a secret, our module that uses it, and who may load that module.
VAULT = "app.infrastructure.vault"
OPENS = (
    API / "infrastructure/vault.py", API / "scripts/vault_keys.py",
    API / "scripts/ingress_drill_setup.py",
)
VAULT_USERS = API / "application/communication"
MAY_OPEN = (
    INGRESS, API / "workers/tasks", API / "scripts", VAULT_USERS / "addresses.py",
    VAULT_USERS / "upkeep.py", VAULT_USERS / "credentials.py", VAULT_USERS / "meta_questions.py",
)

# B11. The panel's only way into the queue, and its only way out (CM-M3). A call, not a mention in a
# comment. The functions ask who may; a change of the table itself would not (Together C5).
CONTROL = PANEL.parent
REPLIES = PANEL / "Services/ReplyService.php"
CANCELS = PANEL / "Services/InboxService.php"
STORES_A_REPLY = re.compile(r"\b(reply_to_conversation|enqueue_outbound)\s*\(")
CANCELS_A_REPLY = re.compile(r"\bcancel_outbound\s*\(")
CHANGES_A_REPLY = re.compile(
    r"\b(?:update|insert\s+into|delete\s+from)\s+outbound_messages\b"
    r"|\b(?:table\(\s*['\"]outbound_messages\b|OutboundMessage::)[^;]*->(?:update|insert|delete|upsert)\w*\(",
    re.I,
)
# B12. What the inbox's page is made of, and how PHP would ask another server. The name of a format
# of the W3C is no address.
PAGE = (CONTROL / "resources/views/filament/inbox", CONTROL / "resources/views/livewire")
PAGE_FILES = (CONTROL / "public/css/inbox.css", CONTROL / "public/js/inbox.js")
ADDRESS = re.compile(
    r"\b(?:https?|wss?|ftp)://(?!www\.w3\.org/(?:2000/svg|1999/xlink))|[\"'`(=]//(?=[\w$\[{])", re.I
)
ASKS_A_SERVER = re.compile(
    r"\bHttp::|\bGuzzleHttp\\|\b(?:curl_init|fsockopen|stream_socket_client)\s*\("
    r"|\b(?:file_get_contents|fopen|copy|readfile)\s*\(\s*['\"](?:https?|ftp)://", re.I
)
# B13. As B4, for PHP. `$value` is the number of an organisation in one log call of PF-M3.
PHP_LOG = re.compile(r"\bLog::\w+\(|(?<![\w>:$])(?<!function )(?:logger|report|error_log)\(")
PHP_PRIVATE = PRIVATE - {"value"} | {
    "caption", "note", "title", "search", "searched", "typed", "word", "words", "original_name",
    "media_file_name", "get_client_original_name", "get_message", "get_trace_as_string",
    "error_info", "get_sql", "get_raw_sql", "get_bindings",
}
PHP_NAMES = re.compile(r"(?:\$|->|\[\s*['\"])(\w+)|['\"](\w+)['\"]\s*=>")
PHP_EXCEPTION = re.compile(r"\$(?:e|exception|error|throwable)\b(?!\s*(?:->|::))")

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


def module_file(name):
    """The file of a module of ours. None for a package, or a name inside a module."""
    path = API.parent / (name.replace(".", "/") + ".py")
    return path if path.is_file() else None


def loaded_by_the_ingress():
    """B7: the files, each once, starting from the service. A package's own file counts too."""
    waiting, seen = [INGRESS], []
    while waiting:
        path = waiting.pop()
        if path in seen or not path.is_file():
            continue
        seen.append(path)
        waiting += [folder / "__init__.py" for folder in path.parents if within(folder, (API,))]
        waiting.append(API / "__init__.py")
        waiting += [
            found for _, name in imports(ast.parse(path.read_text()))
            if under(name, ("app",)) and (found := module_file(name))
        ]
    return seen


def private_names(call, private=PRIVATE):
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
        if isinstance(node, ast.Name) and (node.id in private or node.id in ("exc", "error", "e")):
            yield node.id
        elif isinstance(node, ast.Attribute) and node.attr in private:
            yield node.attr
        elif isinstance(node, ast.keyword) and node.arg in private:
            yield node.arg
        elif isinstance(node, ast.Dict):
            yield from (
                k.value for k in node.keys if isinstance(k, ast.Constant) and k.value in private
            )


def php_call(source, start):
    """The text of a call from `start` to its last bracket, with what is chained to it."""
    at, depth, quote = source.index("(", start), 0, None
    while at < len(source):
        char = source[at]
        if quote:
            if char == "\\":
                at += 1
            elif char == quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if not depth:
                chained = re.compile(r"\s*->\s*\w+(?=\()").match(source, at + 1)
                if not chained:
                    return source[start:at + 1]
                at = chained.end() - 1
        at += 1
    return source[start:]


def php_private_names(call):
    for found in PHP_NAMES.finditer(call):
        name = found[1] or found[2]
        if re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower() in PHP_PRIVATE:
            yield name
    yield from (found[0] for found in PHP_EXCEPTION.finditer(call))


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
        if under(name, (META_PACKAGE,)) and path not in MAY_CALL_META \
                and not within(path, MAY_CALL_META):
            problems.append(f"{path}:{line}: N1: this module may not call Meta")
        if name.split(".")[0] == "nacl" and path not in OPENS:
            problems.append(f"{path}:{line}: B9: nacl is imported outside app/infrastructure/vault.py")
        if under(name, (VAULT,)) and path not in MAY_OPEN and not within(path, MAY_OPEN):
            problems.append(f"{path}:{line}: B9: this module may not open secrets")
        if within(path, (API / "domain/communication",)) and name.split(".")[0] in IMPURE:
            problems.append(f"{path}:{line}: B5: {name} in the pure part")
    if not within(path, (META,)):
        for number, text in enumerate(source.splitlines(), 1):
            if SERVERS.search(text):
                problems.append(f"{path}:{number}: B3: a provider's server outside its own folder")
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

if INGRESS.is_file():
    for path in loaded_by_the_ingress():
        tree = ast.parse(path.read_text(), filename=str(path))
        for line, name in imports(tree):
            top = name.split(".")[0]
            ours = under(name, ("app",))
            if ours and not under(name, INGRESS_LOADS):
                # `from app.x import y` also yields app.x, which is a folder on the way to y.
                if any(allowed.startswith(name + ".") for allowed in INGRESS_LOADS) \
                        and not module_file(name):
                    continue
                problems.append(f"{path}:{line}: B7: the public service loads {name}")
            elif not ours and top not in INGRESS_LIBRARIES | set(sys.stdlib_module_names):
                problems.append(f"{path}:{line}: B7: the public service loads {name}")
        if path.name in ("ingress_main.py", "meta_webhook.py", "addresses.py", "vault.py"):
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                        and node.func.attr in LEVELS and isinstance(node.func.value, ast.Name) \
                        and "logg" in node.func.value.id:
                    if node.func.attr == "exception":
                        problems.append(f"{path}:{node.lineno}: B8: logger.exception logs an error's text")
                    for name in sorted(set(private_names(node, INGRESS_PRIVATE))):
                        problems.append(f"{path}:{node.lineno}: B8: a log call mentions {name}")
                elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                        and node.func.id == "print":
                    problems.append(f"{path}:{node.lineno}: B8: print() bypasses the quiet log")

for path in sorted(PANEL.rglob("*.php")) if PANEL.is_dir() else []:
    for number, text in enumerate(path.read_text().splitlines(), 1):
        if SERVERS.search(text):
            problems.append(f"{path}:{number}: B3: the panel never calls a provider")
        if "sodium_" in text and path != PANEL / "Support/Vault.php":
            problems.append(f"{path}:{number}: B9: the panel seals in app/Support/Vault.php only")
        if ASKS_A_SERVER.search(text):
            problems.append(f"{path}:{number}: B12: the panel asks no other server")

for folder in (PANEL, CONTROL / "routes", CONTROL / "resources/views"):
    for path in sorted(folder.rglob("*.php")) if folder.is_dir() else []:
        source = path.read_text()
        for found in STORES_A_REPLY.finditer(source) if path != REPLIES else ():
            line = source.count("\n", 0, found.start()) + 1
            problems.append(f"{path}:{line}: B11: only ReplyService stores a reply ({found[1]})")
        for found in CANCELS_A_REPLY.finditer(source) if path != CANCELS else ():
            line = source.count("\n", 0, found.start()) + 1
            problems.append(f"{path}:{line}: B11: only InboxService cancels a reply")
        for found in CHANGES_A_REPLY.finditer(source):
            line = source.count("\n", 0, found.start()) + 1
            problems.append(f"{path}:{line}: B11: a reply changes through a function only")
        for found in PHP_LOG.finditer(source):
            line = source.count("\n", 0, found.start()) + 1
            for name in sorted(set(php_private_names(php_call(source, found.start())))):
                problems.append(f"{path}:{line}: B13: a log call of the panel mentions {name}")

for path in [*(found for folder in PAGE for found in sorted(folder.rglob("*"))), *PAGE_FILES]:
    for number, text in enumerate(path.read_text().splitlines() if path.is_file() else [], 1):
        if ADDRESS.search(text):
            problems.append(f"{path}:{number}: B12: the inbox's page names another server")

for problem in dict.fromkeys(problems):
    print(problem)
if problems:
    print(
        "Architecture violation (check 6): see specs/020-cm-m1-messaging-core/contracts/"
        "messaging-core.md B1–B6, specs/021-pf-m4a-public-ingress/contracts/ingress.md B7, B8, "
        "specs/022-pf-m4b-channels-and-secrets/contracts/vault.md B9, B10 and "
        "specs/023-cm-m2-whatsapp-channel/contracts/asking-meta.md G1, N1 and "
        "specs/024-cm-m3-unified-inbox/contracts/working-together.md N2, N4 (B11–B13).",
        file=sys.stderr,
    )
    sys.exit(1)
print("  OK: the messaging code keeps its boundaries, and its log calls name no private value")
print("  OK: the public webhook service loads only its short list")
print("  OK: a secret is sealed and opened in one place each")
print("  OK: one folder calls Meta, and only the worker loads it")
print("  OK: in the panel one service stores a reply and one cancels it, and the inbox asks no other server")
PYEOF
