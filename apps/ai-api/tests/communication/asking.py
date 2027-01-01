"""An organisation that asks Meta, for the tests of CM-M2 (specs/023 contracts/asking-meta.md Q).
The fixtures `keys` and `asking` are in `conftest.py`."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from app.application.communication.credentials import credentials_for
from app.application.communication.meta_questions import answer_question, ask
from app.application.platform.tenancy import tenant_transaction
from app.domain.platform.tenancy import TenantId
from app.infrastructure.vault import KeyRing, seal
from app.providers.channels.whatsapp_cloud.account import PERMISSIONS
from app.providers.channels.whatsapp_cloud.channel import WhatsAppCloud
from sqlalchemy import Row, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.support import channel_rows
from tests.support.channel_rows import Connected, TestKey
from tests.support.fake_channel import business_of
from tests.support.scripted_meta import ScriptedMeta

if TYPE_CHECKING:
    from tests.communication.conftest import World

PIN = "471100"
WORKER = TestKey("worker")


@dataclass
class Asking:
    """An organisation's account, with everything that a question needs, and Meta beside it."""

    world: World
    to: Connected
    app_id: str
    meta: ScriptedMeta
    keys: KeyRing
    following: list[int] = field(default_factory=list)

    @property
    def tenant(self) -> TenantId:
        return TenantId(self.to.tenant)

    def add(self, kind: str = "connection", *, number: int | None = None, pin: str = PIN) -> int:
        """As the panel does it for a person."""
        with self.world.migrator.begin() as conn:
            sealed = {}
            if kind == "register":
                key = channel_rows.add_key(conn, WORKER)
                sealed = {"sealed_pin": seal(WORKER.public, pin.encode()), "pin_key_id": key}
            return channel_rows.insert(
                conn, "meta_questions", tenant_id=self.tenant, connection_id=self.to.connection,
                kind=kind, channel_account_id=number, asked_by_user_id=self.world.agent, **sealed,
            )  # fmt: skip

    def ask(self, kind: str = "connection", *, at_once: bool = False) -> int:
        """As a job does it."""
        with (
            self.world.app.connect() as conn,
            tenant_transaction(conn, self.tenant),
        ):
            ask(conn, self.tenant, self.to.connection, kind, at_once=at_once)
        return int(self.world.one(
            "SELECT id FROM meta_questions WHERE connection_id = :c AND kind = :k"
            " AND asked_by_user_id IS NULL", c=self.to.connection, k=kind,
        ))  # fmt: skip

    async def answer_async(self, question: int, tenant: TenantId | None = None) -> list[int]:
        """Returns the organisation's next questions."""
        engine = create_async_engine(self.world.app_url, poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                return await answer_question(
                    conn, tenant or self.tenant, question, self.keys, lambda: self.meta
                )
        finally:
            await engine.dispose()

    def answer(self, question: int, tenant: TenantId | None = None) -> Row[Any]:
        self.following += asyncio.run(self.answer_async(question, tenant))
        return self.question(question)

    def question(self, question: int) -> Row[Any]:
        return self.world.rows("SELECT * FROM meta_questions WHERE id = :id", id=question)[0]

    @property
    def state(self) -> Row[Any] | None:
        rows = self.world.rows(
            "SELECT * FROM meta_connection_state WHERE connection_id = :c", c=self.to.connection
        )
        return rows[0] if rows else None

    def handed_out(self) -> list[int]:
        """By whoever answered since the last time, and by a pass of the dispatcher."""
        found, self.following = self.following, []
        before = len(self.world.questions)
        self.world.dispatch()
        return found + [question for _, question in self.world.questions[before:]]

    def good(self, **number: Any) -> str:
        """Meta knows the token, the account and one number, whose ID is returned."""
        waba, number_id = self.to.waba_id, channel_rows.digits()
        self.meta.on("GET", "/debug_token", {"data": {
            "app_id": self.app_id, "is_valid": True, "expires_at": 0, "scopes": list(PERMISSIONS),
        }})  # fmt: skip
        self.meta.on("GET", f"/{waba}", {
            "id": waba, "name": "Shop", "ownership_type": "SELF",
            "account_review_status": "APPROVED",
            "health_status": {"entities": [
                {"entity_type": "WABA", "can_send_message": "AVAILABLE"},
            ]},
        })  # fmt: skip
        self.meta.on("GET", f"/{waba}/phone_numbers", {"data": [{
            "id": number_id, "display_phone_number": "+1 631-555-5555", "verified_name": "Shop",
            "status": "CONNECTED", "host_platform": "CLOUD_API", "quality_rating": "GREEN",
            **number,
        }]})  # fmt: skip
        self.meta.on("GET", f"/{waba}/subscribed_apps", {"data": [
            {"whatsapp_business_api_data": {"id": self.app_id}}
        ]})  # fmt: skip
        return number_id

    def history(self) -> list[str]:
        return [
            row.action
            for row in self.world.rows(
                "SELECT action FROM audit_events WHERE tenant_id = :t AND actor_kind = 'system'"
                " AND id > :start ORDER BY id", t=self.tenant, start=self._start,
            )
        ]  # fmt: skip

    def __post_init__(self) -> None:
        self._start = self.world.one("SELECT coalesce(max(id), 0) FROM audit_events")


def with_number(asking: Asking) -> Asking:
    """The account is connected, and has a number that sends. Meta's answers are the good ones, and
    `world` is this number's: its customers, its replies."""
    world = asking.world
    external = asking.good()
    waba = business_of(external)
    for path in ("", "/phone_numbers", "/subscribed_apps"):
        asking.meta.move(f"/{asking.to.waba_id}{path}", f"/{waba}{path}")
    with world.migrator.begin() as conn:
        conn.execute(
            text("UPDATE whatsapp_accounts SET waba_id = :w WHERE id = :a"),
            {"w": waba, "a": asking.to.account},
        )
        channel_rows.confirm(conn, asking.to.account)
        number = channel_rows.add_number(
            conn, asking.tenant, asking.to.account, external_id=external
        )
    world.account, world.external_id, world.meta_app = number, external, asking.to.app
    # It sends as the real one, and its customers write in the tests' own format.
    channel, tests = WhatsAppCloud(lambda: asking.meta), world.channel
    channel.places, channel.parse = tests.places, tests.parse  # type: ignore[method-assign]
    world.channel = channel  # type: ignore[assignment]
    world.credentials_for = lambda conn, tenant, account: credentials_for(
        conn, tenant, account, asking.keys
    )
    asking.to = replace(asking.to, waba_id=waba)
    return asking


def new_asking(world: World, tenant: TenantId, keys: KeyRing) -> Asking:
    with world.migrator.begin() as conn:
        to = channel_rows.connected(conn, tenant)
        channel_rows.add_secret(conn, "app_secret", "app secret", app=to.app, tenant=tenant)
        app_id = conn.scalar(text("SELECT meta_app_id FROM meta_apps WHERE id = :a"), {"a": to.app})
    return Asking(world, to, str(app_id), ScriptedMeta(), keys)
