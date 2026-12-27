"""The public webhook service's probe (PF-M4a; specs/021 contracts/ingress.md H1). Informational: it
never changes the overall verdict (H2).

The service may only add deliveries, so it cannot report anything by itself. It is asked, and the
time of the newest delivery is read here.
"""

from __future__ import annotations

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.application.health_service import ComponentReport, ComponentState

REQUIRED = False

URL = "http://ai-ingress:8080/health"

PROBE_TIMEOUT_S = 1.0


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
