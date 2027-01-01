"""The statements that the operator copies from the production runbook, so a test runs the same."""

from __future__ import annotations

import re
from pathlib import Path

RUNBOOK = Path(__file__).resolve().parents[4] / "docs/runbooks/production-deployment.md"


def statement(begins: str) -> str:
    """The one SQL block of the runbook that begins so."""
    blocks = re.findall(r"```sql\n(.*?)```", RUNBOOK.read_text(), re.S)
    (found,) = [block for block in blocks if block.startswith(begins)]
    return str(found)
