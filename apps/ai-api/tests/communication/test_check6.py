"""Check 6 (CM-M1-E7; FR-1234; specs/020 contracts/messaging-core.md B). Each probe plants files in
a scratch tree that mirrors the repository's layout, as `test_check5.py` does.

Amended by CM-M2 (2026-12-30), specs/023 asking-meta.md G1: Meta's address is only in the folder of
its channel, and no longer anywhere among the channels."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
CHECK6 = REPO_ROOT / "scripts" / "check_communication.sh"

APP = "apps/ai-api/app"
DOMAIN = f"{APP}/domain/communication/probe.py"
APPLICATION = f"{APP}/application/communication/probe.py"
CHANNEL = f"{APP}/providers/channels/probe.py"
META = f"{APP}/providers/channels/whatsapp_cloud/probe.py"
TASKS = f"{APP}/workers/tasks/channels.py"
LOG = "import logging\nlogger = logging.getLogger(__name__)\n"


def _check(root: Path, files: dict[str, str]) -> subprocess.CompletedProcess[str]:
    for rel_path, content in files.items():
        path = root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return subprocess.run(
        ["bash", str(CHECK6), str(root)], capture_output=True, text=True, timeout=60
    )


def test_the_repository_passes_and_check_sh_runs_it() -> None:
    result = subprocess.run(
        ["bash", str(CHECK6)], cwd=REPO_ROOT, capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "./scripts/check_communication.sh" in (REPO_ROOT / "scripts" / "check.sh").read_text()


@pytest.mark.parametrize(
    "files",
    [
        {APPLICATION: "from app.domain.communication.events import Accepted\n"},
        {APPLICATION: "from app.application.platform.tenancy import tenant_transaction\n"},
        {APPLICATION: "from app.infrastructure.db import make_engine\n"},
        {META: 'import httpx\nURL = "https://graph.facebook.com/v23.0"\n'},
        {f"{APP}/main.py": "from app.application.communication import health\n"},
        {TASKS: "from app.application.moderation.text import normalize\n"},
        {
            APPLICATION: LOG + "logger.error(\n    'failed (%s)',\n    type(exc).__name__,\n"
            "    extra={'event_id': 1},\n)\n"
        },
        {DOMAIN: "import re\nfrom datetime import datetime\n"},
        # Not messaging code: check 4 is for moderation.
        {f"{APP}/application/other.py": LOG + "logger.info(body)\n"},
    ],
    ids=lambda files: next(iter(files.values()))[:40],
)
def test_allowed(tmp_path: Path, files: dict[str, str]) -> None:
    result = _check(tmp_path, files)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("path", "source", "found"),
    [
        (APPLICATION, "from app.application.moderation.text import normalize\n", ":1: B1"),
        (DOMAIN, "import app.application.gateway\n", ":1: B1"),
        (CHANNEL, "from app.providers.telegram import client\n", ":1: B1"),
        (APPLICATION, "def f():\n    from app.application import health_parts\n", ":2: B1"),
        (
            f"{APP}/application/moderation/probe.py",
            "from app.application.communication.dispatch import dispatch\n",
            ":1: B2",
        ),
        (f"{APP}/domain/probe.py", "import app.domain.communication.policy\n", ":1: B2"),
        (f"{APP}/api/v1/probe.py", "from app.application import communication\n", ":1: B2"),
        (f"{APP}/providers/llm/probe.py", "from app.providers import channels\n", ":1: B2"),
        (f"{APP}/workers/probe.py", 'U = "https://graph.facebook.com"\n', ":1: B3"),
        (CHANNEL, 'U = "https://graph.facebook.com"\n', ":1: B3"),
        (APPLICATION, 'U = "https://lookaside.fbsbx.com"\n', ":1: B3"),
        (APPLICATION, "import pywa\n", ":1: B3"),
        ("apps/ai-control/app/Probe.php", "<?php\n'https://graph.instagram.com';\n", ":2: B3"),
        (APPLICATION, LOG + "logger.info('got %s', body)\n", ":3: B4"),
        (APPLICATION, LOG + "logger.info(\n    f'got {row.text}'\n)\n", ":3: B4"),
        (APPLICATION, LOG + "logger.error('x', extra={'external_id': 1})\n", ":3: B4"),
        (APPLICATION, LOG + "logger.error('failed: %s', exc)\n", ":3: B4"),
        (APPLICATION, LOG + "logger.error('failed', exc_info=True)\n", ":3: B4"),
        (TASKS, LOG + "logger.exception('failed')\n", ":3: B4"),
        (DOMAIN, "from sqlalchemy import text\n", ":1: B5"),
        (DOMAIN, "from datetime import datetime\nNOW = datetime.now()\n", ":2: B5"),
    ],
)
def test_refused(tmp_path: Path, path: str, source: str, found: str) -> None:
    result = _check(tmp_path, {path: source})
    assert result.returncode == 1, result.stdout
    assert f"{path}{found}" in result.stdout
    assert "Architecture violation (check 6)" in result.stderr


# --- PF-M4a (2026-12-27): the public webhook service (specs/021 contracts/ingress.md B7, B8) ---

INGRESS = f"{APP}/ingress_main.py"
VAULT = f"{APP}/infrastructure/vault.py"
INBOX = f"{APP}/application/communication/inbox.py"
WEBHOOK = f"{APP}/providers/channels/meta_webhook.py"
LOADS_INBOX = "from app.application.communication.inbox import record_inbound\n"


@pytest.mark.parametrize(
    "files",
    [
        {INGRESS: "import asyncio\nimport uvicorn\nfrom starlette.requests import Request\n"},
        {INGRESS: LOADS_INBOX, INBOX: "import json\nfrom sqlalchemy import text\n"},
        {INGRESS: LOG + "logger.error('not stored (%s)', type(exc).__name__)\n"},
        # The same import is fine where the service does not reach it.
        {INGRESS: LOADS_INBOX, INBOX: "", f"{APP}/main.py": "import redis\nimport httpx\n"},
    ],
    ids=["libraries", "the inbox", "the class of an error", "somebody else"],
)
def test_the_public_service_may(tmp_path: Path, files: dict[str, str]) -> None:
    result = _check(tmp_path, files)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("files", "found"),
    [
        ({INGRESS: "import redis\n"}, f"{INGRESS}:1: B7"),
        ({INGRESS: "def f():\n    import httpx\n"}, f"{INGRESS}:2: B7"),
        ({INGRESS: "from app.infrastructure.config import load_settings\n"}, f"{INGRESS}:1: B7"),
        ({INGRESS: "from app.application import gateway\n"}, f"{INGRESS}:1: B7"),
        ({INGRESS: "import app.application.moderation.text\n"}, f"{INGRESS}:1: B7"),
        # Through a module that it may load, and through a package's own file.
        ({INGRESS: LOADS_INBOX, INBOX: "import dramatiq\n"}, f"{INBOX}:1: B7"),
        (
            {INGRESS: LOADS_INBOX, INBOX: "from app.infrastructure.db import make_engine\n"},
            f"{INBOX}:1: B7",
        ),
        (
            {INGRESS: LOADS_INBOX, INBOX: "", f"{APP}/application/__init__.py": "import httpx\n"},
            f"{APP}/application/__init__.py:1: B7",
        ),
        ({INGRESS: LOG + "logger.info('at %s', request.scope['path'])\n"}, f"{INGRESS}:3: B8"),
        ({INGRESS: LOG + "logger.info('with %s', app_secret)\n"}, f"{INGRESS}:3: B8"),
        ({INGRESS: LOG + "logger.exception('failed')\n"}, f"{INGRESS}:3: B8"),
        ({INGRESS: "print('x')\n"}, f"{INGRESS}:1: B8"),
        (
            {
                INGRESS: "from app.providers.channels.meta_webhook import signer\n",
                WEBHOOK: LOG + "logger.info(headers)\n",
            },
            f"{WEBHOOK}:3: B8",
        ),
    ],
)
def test_the_public_service_may_not(tmp_path: Path, files: dict[str, str], found: str) -> None:
    result = _check(tmp_path, files)
    assert result.returncode == 1, result.stdout
    assert found in result.stdout


# --- PF-M4b (2026-12-28): secrets are sealed and opened in one place each (specs/022
# contracts/vault.md B9, B10, O4) ---

OPENS = "from app.infrastructure.vault import KeyRing\n"
SEALS = "<?php\n\n$x = sodium_crypto_box_seal($value, $key);\n"


@pytest.mark.parametrize(
    "files",
    [
        {VAULT: "from nacl.public import SealedBox\n", INGRESS: OPENS},
        {TASKS: OPENS, f"{APP}/scripts/vault_keys.py": OPENS + "import nacl.public\n"},
        {f"{APP}/application/communication/{name}.py": OPENS
         for name in ("addresses", "upkeep", "credentials")},
        {"apps/ai-control/app/Support/Vault.php": SEALS},
    ],
    ids=["the public service", "tasks and the key script", "the messaging code", "the panel"],
)
def test_who_may_open_and_seal(tmp_path: Path, files: dict[str, str]) -> None:
    result = _check(tmp_path, files)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("path", "source", "found"),
    [
        (f"{APP}/main.py", OPENS, ":1: B9"),
        (f"{APP}/telegram_main.py", OPENS, ":1: B9"),
        (f"{APP}/scheduler_main.py", "from app.infrastructure import vault\n", ":1: B9"),
        (f"{APP}/application/health_recorder.py", OPENS, ":1: B9"),
        (f"{APP}/workers/main.py", OPENS, ":1: B9"),
        (APPLICATION, OPENS, ":1: B9"),
        (TASKS, "from nacl.public import SealedBox\n", ":1: B9"),
        (APPLICATION, "import nacl.secret\n", ":1: B9"),
        (INGRESS, "from nacl.public import SealedBox\n", ":1: B9"),
        ("apps/ai-control/app/Services/SecretService.php", SEALS, ":3: B9"),
        (APPLICATION, LOG + "logger.info('got %s', token)\n", ":3: B10"),
        (TASKS, LOG + "logger.info('got', extra={'sealed': row.sealed})\n", ":3: B10"),
        (APPLICATION, LOG + "logger.error('with %s', self.app_secret)\n", ":3: B10"),
        (INGRESS, LOG + "logger.info('at %s', path_key)\n", ":3: B8"),
    ],
)
def test_nobody_else_opens_seals_or_logs_a_secret(
    tmp_path: Path, path: str, source: str, found: str
) -> None:
    result = _check(tmp_path, {path: source})
    assert result.returncode == 1, result.stdout
    # B10 adds names to B4's list, and is reported as B4.
    assert f"{path}{found.replace('B10', 'B4')}" in result.stdout


# --- CM-M2 (2026-12-30): who calls Meta, and what its log calls may name (specs/023
# contracts/asking-meta.md G1, G3, N1, N3; FR-1552) ---

ASKS = "from app.providers.channels.whatsapp_cloud import graph\n"


@pytest.mark.parametrize(
    "path", [META, APPLICATION, TASKS, f"{APP}/providers/channels/registry.py"]
)
def test_who_may_call_meta(tmp_path: Path, path: str) -> None:
    result = _check(tmp_path, {path: ASKS})
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("path", "source", "found"),
    [
        (f"{APP}/main.py", ASKS, ":1: N1"),
        (f"{APP}/scheduler_main.py", ASKS, ":1: N1"),
        (f"{APP}/scripts/probe.py", ASKS.replace("import graph", "import send"), ":1: N1"),
        (f"{APP}/application/health_service.py", ASKS, ":1: N1"),
        (CHANNEL, ASKS, ":1: N1"),
        (INGRESS, ASKS, ":1: B7"),
        (f"{APP}/application/communication/files.py", OPENS, ":1: B9"),
        (META, "from sqlalchemy import text\nimport app.application.moderation.text\n", ":2: B1"),
        *(
            (META, LOG + f"logger.warning('failed', extra={{'x': {private}}})\n", ":3: B4")
            for private in (
                "url", "request.url", "query", "pin", "phone", "row.display_phone", "found.name",
                "verified_name", "file.file_name", "credentials", "credentials.token",
            )
        ),
        (META, LOG + "logger.error('failed: %s', exc)\n", ":3: B4"),
    ],
)  # fmt: skip
def test_nobody_else_calls_meta_or_logs_a_call(
    tmp_path: Path, path: str, source: str, found: str
) -> None:
    result = _check(tmp_path, {path: source})
    assert result.returncode == 1, result.stdout
    assert f"{path}{found}" in result.stdout


def test_the_one_module_more_that_opens_secrets(tmp_path: Path) -> None:
    result = _check(tmp_path, {f"{APP}/application/communication/meta_questions.py": OPENS})
    assert result.returncode == 0, result.stdout + result.stderr


# --- CM-M3 (2027-01-01): the inbox in the panel (specs/024 contracts/working-together.md N2, N4 and
# inbox-page.md N1, N2; FR-1648, FR-1649, SC-1611) ---

PANEL = "apps/ai-control"
REPLIES = f"{PANEL}/app/Services/ReplyService.php"
SERVICE = f"{PANEL}/app/Services/InboxService.php"
VIEW = f"{PANEL}/resources/views/filament/inbox/row.blade.php"
STYLE = f"{PANEL}/public/css/inbox.css"
SCRIPT = f"{PANEL}/public/js/inbox.js"
STORES = "<?php\n\nDB::scalar('SELECT {}(?, ?)', [1, 2]);\n"


@pytest.mark.parametrize(
    "files",
    [
        {REPLIES: STORES.format("reply_to_conversation") + STORES.format("enqueue_outbound")[6:]},
        {SERVICE: "<?php\n\n/** The function `enqueue_outbound` adds it. */\n"},
        {SERVICE: STORES.format("cancel_outbound")},
        {SERVICE: "<?php\nDB::select('SELECT o.body FROM outbound_messages o');\n"},
        {VIEW: '<svg xmlns="http://www.w3.org/2000/svg"></svg>\n<a href="{{ $place }}">Map</a>\n'},
        {SCRIPT: "// A note. See news-and-load.md\nfetch(url) // and again\nconst half = 1 / 2\n"},
        {STYLE: "/* 1 // 2 */\n.inbox { background: url('/images/paper.png'); }\n"},
        {SERVICE: "<?php\nLog::error('Not saved.', ['rule' => $rule, 'id' => $id]);\n"},
        {SERVICE: "<?php\nLog::warning('no', ['kind' => $e::class, 'at' => $e->getCode()]);\n"},
        # Not log calls, and not in a log call.
        {SERVICE: "<?php\n$a->info($name); $this->report($body);\nLog::info('a'); $b = $body;\n"},
        # An address that somebody may open is no question to another server.
        {SERVICE: "<?php\n$map = 'https://www.openstreetmap.org/?mlat=1';\n"},
    ],
    ids=[
        "the one service", "a comment", "the one that cancels", "a question",
        "a namespace and a link", "a script", "a stylesheet", "a rule and a number",
        "the class of an error", "no log call", "a link",
    ],
)  # fmt: skip
def test_the_inbox_may(tmp_path: Path, files: dict[str, str]) -> None:
    result = _check(tmp_path, files)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("path", "source", "found"),
    [
        (SERVICE, STORES.format("reply_to_conversation"), ":3: B11"),
        (f"{PANEL}/app/Livewire/Part.php", STORES.format("enqueue_outbound"), ":3: B11"),
        (f"{PANEL}/app/Console/Send.php", '<?php\n"SELECT enqueue_outbound (?)";\n', ":2: B11"),
        (f"{PANEL}/routes/web.php", STORES.format("reply_to_conversation"), ":3: B11"),
        (REPLIES, STORES.format("cancel_outbound"), ":3: B11"),
        (SERVICE, "<?php\n\"UPDATE  outbound_messages SET send_state = ?\";\n", ":2: B11"),
        (SERVICE, "<?php\nDB::table('outbound_messages')->update([]);\n", ":2: B11"),
        (SERVICE, "<?php\nOutboundMessage::query()\n  ->whereKey(1)->update([]);\n", ":2: B11"),
        (VIEW, '<p>\n<img src="https://example.test/a.png">\n', ":2: B12"),
        (VIEW, "<script src='//cdn.example.test/a.js'></script>\n", ":1: B12"),
        (VIEW, "<img src=//example.test/a.png>\n", ":1: B12"),
        (VIEW.replace("row", "parts/field"), "http://a.test", ":1: B12"),
        (STYLE, "@import url(//fonts.example.test/a.css);\n", ":1: B12"),
        (STYLE, ".a {\n  background: url(HTTPS://example.test/a.png);\n}\n", ":2: B12"),
        (SCRIPT, "new WebSocket('wss://example.test')\n", ":1: B12"),
        (SCRIPT, "fetch(`//example.test/${id}`)\n", ":1: B12"),
        (SERVICE, "<?php\nHttp::post($address);\n", ":2: B12"),
        (SERVICE, "<?php\nnew \\GuzzleHttp\\Client;\n", ":2: B12"),
        (SERVICE, "<?php\n$h = curl_init();\n", ":2: B12"),
        (SERVICE, "<?php\n$x = file_get_contents('https://example.test');\n", ":2: B12"),
        *(
            (SERVICE, f"<?php\nLog::info('got', [\n    'x' => {private},\n]);\n", ":2: B13")
            for private in (
                "$body", "$message->text", "$this->searched", "$row['file_name']", "$note", "$e",
                "$number->display_phone", "$contact->displayName", "$file->getClientOriginalName()",
                "$e->getMessage()", '"for {$name}"',
            )
        ),
        (SERVICE, "<?php\nLog::info('x', ['phone' => 1]);\n", ":2: B13"),
        (SERVICE, "<?php\nLog::channel('a')->error(f(')'), ['x' => $body]);\n", ":2: B13"),
        (SERVICE, "<?php\nlogger($body);\n", ":2: B13"),
        (SERVICE, "<?php\n\\logger()->warning('x', ['x' => $body]);\n", ":2: B13"),
        (SERVICE, "<?php\nreport($e);\n", ":2: B13"),
        (SERVICE, "<?php\nerror_log($text);\n", ":2: B13"),
        (f"{PANEL}/app/Http/Controllers/InboxNews.php", "<?php\nLog::debug($phone);\n", ":2: B13"),
    ],
)  # fmt: skip
def test_the_inbox_may_not(tmp_path: Path, path: str, source: str, found: str) -> None:
    result = _check(tmp_path, {path: source})
    assert result.returncode == 1, result.stdout
    assert f"{path}{found}" in result.stdout
