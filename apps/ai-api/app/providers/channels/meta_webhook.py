"""The two proofs of a Meta webhook: the first call's token and every delivery's signature
(PF-M4a; specs/021 contracts/ingress.md V; research F76).

Standard library only, because the public service loads it. CM-M2's WhatsApp channel uses the same
functions for its `verify_handshake` and `verify_signature`.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from collections.abc import Mapping, Sequence

SIGNATURE_HEADER = "x-hub-signature-256"
_CLAIM = re.compile(r"sha256=([0-9a-f]{64})")


def claimed_signature(headers: Sequence[str]) -> str | None:
    """V1: the signature a delivery claims, from every header of that name. None if it is missing,
    doubled or malformed."""
    if len(headers) != 1 or not (claim := _CLAIM.fullmatch(headers[0])):
        return None
    return claim[1]


def signer(app_secret: bytes) -> hmac.HMAC:
    """V2: feed it the body's bytes as they arrive."""
    # V4: nothing may match an empty secret, so a random one takes its place.
    return hmac.new(app_secret or secrets.token_bytes(32), digestmod=hashlib.sha256)


def signature_matches(mac: hmac.HMAC, claimed: str) -> bool:
    return hmac.compare_digest(mac.hexdigest(), claimed)


def answer_handshake(query: Mapping[str, str], verify_token: str) -> str | None:
    """The challenge to send back, or None."""
    token = query.get("hub.verify_token", "")
    matches = hmac.compare_digest(token.encode(), verify_token.encode())
    if query.get("hub.mode") != "subscribe" or not verify_token or not matches:
        return None
    return query.get("hub.challenge")
