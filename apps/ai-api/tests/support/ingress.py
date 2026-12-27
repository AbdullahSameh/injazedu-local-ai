"""The public webhook service for tests: its secrets in a folder, and signed calls to it."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx

APP_SECRET, VERIFY_TOKEN = "planted-app-secret", "planted-verify-token"
PATH = "/webhooks/whatsapp_cloud"


def open_channel(folder: Path, app_secret: str = APP_SECRET, token: str = VERIFY_TOKEN) -> None:
    channel = folder / "whatsapp_cloud"
    channel.mkdir(parents=True, exist_ok=True)
    (channel / "app_secret").write_text(app_secret + "\n")
    (channel / "verify_token").write_text(token)


def signed(body: bytes, secret: str = APP_SECRET) -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {"X-Hub-Signature-256": f"sha256={digest}"}


def client(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://ingress")


async def pieces(body: bytes, size: int = 65_536) -> AsyncIterator[bytes]:
    """A body without a declared length."""
    for start in range(0, len(body), size):
        yield body[start : start + size]
