"""The one way a delivery is stored (CM-M1, PF-M4-E2; specs/020 contracts/messaging-core.md I)."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from typing import Any

from sqlalchemy import Connection, text

from app.domain.communication.events import Provider, UnreadableBody

# `jsonb` refuses both, and any sender can put them into a message (research F72).
_REFUSED = re.compile("[\x00\ud800-\udfff]")


def record_inbound(conn: Connection, provider: Provider, raw_body: bytes) -> bool:
    """I1: store a delivery whose signature the caller found valid (I2). False when it is already
    stored. The caller commits before it answers the provider. The hash is of the bytes received,
    so a repeated delivery is found whatever was removed from it."""
    try:
        body = json.dumps(_storable(json.loads(raw_body)), allow_nan=False)
    except (ValueError, RecursionError):
        raise UnreadableBody from None
    stored = conn.scalar(
        text("""
        INSERT INTO inbound_events (provider, body_sha256, body, signature_ok)
        VALUES (:provider, :sha256, CAST(:body AS jsonb), true)
        ON CONFLICT ON CONSTRAINT uq_inbound_event_body DO NOTHING RETURNING id
        """),
        {"provider": provider, "sha256": sha256(raw_body).hexdigest(), "body": body},
    )
    return stored is not None


def _storable(value: Any) -> Any:
    if isinstance(value, str):
        return _REFUSED.sub("", value)
    if isinstance(value, list):
        return [_storable(item) for item in value]
    if isinstance(value, dict):
        return {_storable(key): _storable(item) for key, item in value.items()}
    return value
