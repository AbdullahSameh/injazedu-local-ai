"""What follows each outcome of sending a reply (CM-M1-E5; specs/020 contracts/messaging-core.md
O4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.domain.communication.events import Rejected, Unknown, clean_code

MAX_ATTEMPTS = 5
# FR-1216: the pause after the first, second, third and fourth attempt.
PAUSES_S: tuple[int, ...] = (10, 30, 60, 120)
# FR-1217: a reply that is "being sent" for longer has an unknown outcome.
STALE_SENDING_S = 120
SEND_TIMEOUT_S = 30.0


@dataclass(frozen=True)
class NextStep:
    state: Literal["queued", "rejected", "unknown"]
    error_code: str | None
    pause_s: int = 0


def after(outcome: Rejected | Unknown, attempts: int) -> NextStep:
    """Another try needs both: the provider allows one, and nothing can have been sent."""
    if isinstance(outcome, Unknown):
        return NextStep("unknown", clean_code(outcome.reason))
    code = clean_code(outcome.code)
    if not (outcome.retryable and outcome.provably_not_sent) or attempts >= MAX_ATTEMPTS:
        return NextStep("rejected", code)
    pause = PAUSES_S[min(attempts, len(PAUSES_S)) - 1]
    return NextStep("queued", code, max(outcome.retry_after_s or 0, pause))
