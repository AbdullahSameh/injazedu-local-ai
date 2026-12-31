"""The one way a delivery is stored (CM-M1, PF-M4-E2; specs/020 contracts/messaging-core.md I).

The public webhook service runs this as `ai_ingress`, which may add a row and read nothing. So the
statement names no conflict target and returns no column (PF-M4a, specs/021 research F75).
"""

from __future__ import annotations

import json
import re
from hashlib import sha256
from itertools import islice
from typing import Any

from sqlalchemy import Connection, text

from app.domain.communication.events import Provider, UnreadableBody

# `jsonb` refuses both, and any sender can put them into a message (research F72).
_REFUSED = re.compile("[\x00\ud800-\udfff]")

# I4: how many values one delivery may hold. Meta puts at most 1,000 changes into one, with some
# twenty values each. In memory a value needs up to a hundred times its bytes, and since an
# organisation can have its own app, it can sign what it likes (022 research §8.4).
MAX_VALUES = 100_000
_QUOTE = ord('"')
# A text, or a sign that a value follows. What is inside a text is none. A text without an end is
# taken up to the end, so that the search never starts again from its middle.
_MARKS = re.compile(rb'"(?:[^"\\]++|\\.)*+(?:"|\\?\Z)|[,\[{]', re.DOTALL)


def record_inbound(
    conn: Connection,
    provider: Provider,
    raw_body: bytes,
    app_id: int | None = None,
    address_id: int | None = None,
) -> bool:
    """I1: store a delivery whose signature the caller found valid (I2). False when it is already
    stored. The caller commits before it answers the provider. The hash is of the bytes received,
    so a repeated delivery is found whatever was removed from it.

    `app_id` is the Meta app whose secret signed it, and `address_id` the address that was called
    (022 contracts/webhook-addresses.md D1). The same body through another app is another delivery:
    otherwise whoever owns an app could make the right one count as a repeat (FR-1429). Its size is
    kept for the limit of the app (CM-M2, 023 receiving.md X1)."""
    if _values(raw_body) > MAX_VALUES:
        raise UnreadableBody
    try:
        # Decoded here, because `json.loads` would also take UTF-16, which was not counted as such.
        # And written as it came: `\ud83d\ude00` for a face is three times as long. What was read
        # has no name, so its memory is free again while the database works.
        body = json.dumps(
            _storable(json.loads(raw_body.decode())), allow_nan=False, ensure_ascii=False
        )
    except (ValueError, RecursionError):
        raise UnreadableBody from None
    result = conn.execute(
        text("""
        INSERT INTO inbound_events (provider, body_sha256, body, body_bytes, signature_ok, app_id,
                                    address_id)
        VALUES (:provider, :sha256, CAST(:body AS jsonb), :bytes, true, :app, :address)
        ON CONFLICT DO NOTHING
        """),
        {"provider": provider, "sha256": sha256(raw_body).hexdigest(), "body": body,
         "bytes": len(raw_body), "app": app_id, "address": address_id},
    )  # fmt: skip
    return result.rowcount == 1


def _values(raw_body: bytes) -> int:
    """About how many values it holds if it is UTF-8, counted one by one and without reading it.

    A value has one sign and at most two texts, its name and itself. So the first three times as
    many marks say whether a body that is JSON holds more than allowed."""
    marks = islice(_MARKS.finditer(raw_body), 3 * MAX_VALUES + 2)
    return sum(raw_body[mark.start()] != _QUOTE for mark in marks)


def _storable(value: Any) -> Any:
    if isinstance(value, str):
        return _REFUSED.sub("", value)
    if isinstance(value, list):
        return [_storable(item) for item in value]
    if isinstance(value, dict):
        return {_storable(key): _storable(item) for key, item in value.items()}
    return value
