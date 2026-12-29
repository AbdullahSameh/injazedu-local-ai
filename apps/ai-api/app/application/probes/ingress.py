"""The public webhook service's probe (PF-M4a; specs/021 contracts/ingress.md H1). Informational: it
never changes the overall verdict (H2).

The service may only add deliveries, so it cannot report anything by itself. It is asked, and the
time of the newest delivery is read here.

PF-M4b (022 contracts/webhook-addresses.md T): it is also asked how each address and secret is.
"""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.health_service import ComponentReport, ComponentState

REQUIRED = False

URL = "http://ai-ingress:8080/health"
STATUS_URL = "http://ai-ingress:8080/status"

PROBE_TIMEOUT_S = 1.0


async def status(*, url: str = STATUS_URL, timeout_s: float = 5.0) -> Any:
    """022 T1, as the service tells it. Anything but its own report raises."""
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        answer = await client.get(url)
    answer.raise_for_status()
    return answer.json()


async def check(
    engine: AsyncEngine, *, url: str = URL, timeout_s: float = PROBE_TIMEOUT_S
) -> ComponentReport:
    try:
        # A little less than the whole probe has, so that "no answer" is this probe's own report.
        async with httpx.AsyncClient(timeout=timeout_s * 0.85) as client:
            answer = await client.get(url)
    except httpx.TransportError as exc:
        return ComponentReport(
            status=ComponentState.DOWN,
            required=REQUIRED,
            detail=type(exc).__name__,
            ingress={"answers": False},
        )
    # Anything but its own report, like the short refusal while it is full, raises: not checked.
    told = answer.json()
    found = {
        "answers": True,
        "can_store": told["can_store"] is True,
        "channels_open": int(told["channels_open"]),
        "signatures_refused_1h": int(told["signatures_refused_1h"]),
        "unreadable_1h": int(told["unreadable_1h"]),
        "last_delivery_age_s": None,
    }
    if not found["can_store"]:
        return ComponentReport(status=ComponentState.DOWN, required=REQUIRED, ingress=found)
    async with engine.connect() as conn:
        found["last_delivery_age_s"] = await conn.scalar(
            text("""
                SELECT greatest(0, extract(epoch FROM now() - received_at))::integer
                FROM inbound_events ORDER BY id DESC LIMIT 1
            """)
        )
    return ComponentReport(status=ComponentState.OK, required=REQUIRED, ingress=found)
