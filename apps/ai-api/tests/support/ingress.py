"""The public webhook service for tests: an address with its secrets, and signed calls to it.

Amended by PF-M4b (2026-12-28): the secrets are sealed in the database, and the service gets a key.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from app.ingress_main import Ingress
from sqlalchemy import Connection, Engine, text
from sqlalchemy.engine import URL

from tests.support import channel_rows
from tests.support.channel_rows import TestKey

APP_SECRET, VERIFY_TOKEN = "planted-app-secret", "planted-verify-token"
CHANNEL_PATH = "/webhooks/whatsapp_cloud"


@dataclass(frozen=True)
class OpenedAddress:
    id: int
    app: int
    path: str
    app_secret: int
    verify_token: int


def open_address(
    conn: Connection,
    app: int,
    *,
    app_secret: str = APP_SECRET,
    token: str = VERIFY_TOKEN,
    tenant: int | None = None,
    receiving: bool = True,
) -> OpenedAddress:
    """The main address of an app that has no secret yet; `tenant` makes a dedicated one."""
    address, key = channel_rows.add_address(conn, app, tenant=tenant, receiving=receiving)
    owner = conn.scalar(text("SELECT owner_tenant_id FROM meta_apps WHERE id = :a"), {"a": app})
    first = channel_rows.add_secret(conn, "app_secret", app_secret, app=app, tenant=owner)
    second = channel_rows.add_secret(
        conn, "verify_token", token, address=address, tenant=tenant or owner
    )
    return OpenedAddress(address, app, f"{CHANNEL_PATH}/{key}", first, second)


def new_address(migrator: Engine, app: int, **kwargs: Any) -> OpenedAddress:
    with migrator.begin() as conn:
        return open_address(conn, app, **kwargs)


def service(url: URL, folder: Path) -> Ingress:
    """With the test key of `ingress` in its folder."""
    TestKey("ingress").write(folder)
    return Ingress(url.render_as_string(hide_password=False), folder)


def signed(body: bytes, secret: str = APP_SECRET) -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {"X-Hub-Signature-256": f"sha256={digest}"}


def client(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://ingress")


async def pieces(body: bytes, size: int = 65_536) -> AsyncIterator[bytes]:
    """A body without a declared length."""
    for start in range(0, len(body), size):
        yield body[start : start + size]
