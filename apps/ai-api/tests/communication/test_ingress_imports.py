"""PF-M4-A4: what the public webhook service really loads, asked of a fresh process (FR-1309,
FR-1312; specs/021 contracts/ingress.md B7). Check 6 reads the source; this sees the libraries.

Amended by PF-M4b (2026-12-28): the open addresses and the vault (specs/022
contracts/webhook-addresses.md B7)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

NEVER = {
    "redis", "dramatiq", "httpx", "fastapi", "pydantic", "pydantic_settings", "alembic", "openai",
}  # fmt: skip


def test_a_fresh_process_loads_only_the_short_list() -> None:
    code = "import json, sys, app.ingress_main; print(json.dumps(sorted(sys.modules)))"
    out = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True, text=True, check=True, cwd=Path(__file__).parents[2], timeout=60,
    )  # fmt: skip
    loaded = json.loads(out.stdout)
    assert not NEVER & {name.split(".")[0] for name in loaded}
    folders = {
        "app", "app.application", "app.application.communication", "app.domain",
        "app.domain.communication", "app.infrastructure", "app.providers",
        "app.providers.channels",
    }  # fmt: skip
    assert {name for name in loaded if name.split(".")[0] == "app"} - folders == {
        "app.ingress_main", "app.application.communication.addresses",
        "app.application.communication.inbox", "app.domain.communication.events",
        "app.infrastructure.logging", "app.infrastructure.vault",
        "app.providers.channels.meta_webhook",
    }  # fmt: skip
