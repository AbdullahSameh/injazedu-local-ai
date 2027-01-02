"""CM-M1 fixtures: one number of InjazEdu on the guarded test database, and the fake channel.

The code under test owns its transactions, so its rows are committed. `world` empties the messaging
tables afterwards; no other test leaves rows in them. Only the migrator may do that.

Amended by PF-M4b (2026-12-28): a number stands under a confirmed WhatsApp account that is connected
to a Meta app, which both organisations share, and a delivery is processed in parts.

Amended by CM-M2 (2026-12-30): the number is one of Meta's list, and a template is the account's.

Amended by CM-M3 (2027-01-01): what one person was shown refers to a message, so it goes first.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import logging
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from app.application.communication import dispatch as dispatching
from app.application.communication.dispatch import DueReply, HandOuts, dispatch
from app.application.communication.inbox import record_inbound
from app.application.communication.processing import Channels, process_part
from app.application.communication.reply_files import upload_file
from app.application.communication.sending import CredentialsFor, send_reply
from app.application.moderation.text import normalize
from app.domain.platform.media import media_key
from app.domain.platform.tenancy import TenantId
from app.infrastructure.media_store import LocalMediaStore, LocalUploads
from app.infrastructure.vault import KeyRing
from app.providers.channels.base import Credentials, Secret
from sqlalchemy import Connection, Engine, Row, create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.communication.asking import WORKER, Asking, new_asking
from tests.retention.conftest import APP_DIR
from tests.support import channel_rows
from tests.support.fake_channel import FakeChannel, business_of, delivery, message, new_id

ONE = TenantId(1)
PNG = b"\x89PNG\r\n\x1a\n" + b"a picture"
CREDENTIALS = Credentials("1", Secret("app secret"), Secret("token"))
# From the children up.
TABLES = (
    "conversation_reads",
    "meta_questions", "meta_connection_state", "meta_numbers", "meta_app_load",
    "quick_replies", "conversation_labels", "labels", "conversation_notes", "policy_decisions",
    "message_status_events", "message_attachments", "contact_consents", "conversation_events",
    "messages", "outbound_messages", "message_templates", "conversations", "channel_threads",
    "contact_identities", "contacts", "inbound_event_parts", "inbound_events", "vault_checks",
    "vault_sealed", "vault_secrets", "vault_keys", "webhook_address_status", "webhook_addresses",
    "whatsapp_connections", "channel_tokens", "channel_accounts", "whatsapp_accounts",
    "meta_app_access", "meta_apps",
)  # fmt: skip
_numbers = itertools.count(1)


def role_url(role: str) -> URL:
    url = make_url(os.environ["TEST_DATABASE_URL"])
    if role == "ai_migrator":
        return url
    return url.set(username=role, password=os.environ[f"{role.upper()}_PASSWORD"])


@pytest.fixture(scope="module")
def head() -> None:
    config = Config(str(APP_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(APP_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", os.environ["TEST_DATABASE_URL"].replace("%", "%%"))
    # Alembic's fileConfig disables every logger and replaces the root's handlers, and the suites
    # after this one read log lines.
    root = logging.getLogger()
    loggers = [x for x in root.manager.loggerDict.values() if isinstance(x, logging.Logger)]
    before = [(each, each.disabled) for each in loggers], root.handlers[:], root.level
    command.upgrade(config, "head")
    for each, disabled in before[0]:
        each.disabled = disabled
    root.handlers, root.level = before[1], before[2]


def _engine(role: str) -> Iterator[Engine]:
    engine = create_engine(role_url(role))
    yield engine
    engine.dispose()


@pytest.fixture(scope="module")
def app_engine(head: None) -> Iterator[Engine]:
    yield from _engine("ai_app")


@pytest.fixture(scope="module")
def control_engine(head: None) -> Iterator[Engine]:
    yield from _engine("ai_control")


@pytest.fixture(scope="module")
def ingress_engine(head: None) -> Iterator[Engine]:
    yield from _engine("ai_ingress")


@pytest.fixture(scope="module")
def migrator_engine(head: None) -> Iterator[Engine]:
    engine = create_engine(role_url("ai_migrator"))
    _empty(engine)  # Whatever a run that was stopped left behind.
    yield engine
    engine.dispose()


@dataclass
class World:
    """One organisation's number, a customer and an agent."""

    app: Engine
    migrator: Engine
    channel: FakeChannel
    tenant: TenantId = ONE
    external_id: str = ""
    account: int = 0
    meta_app: int = 0
    agent: int = 0
    person: dict[str, str] = field(default_factory=dict)
    credentials_for: CredentialsFor = lambda *_: CREDENTIALS
    questions: list[tuple[int, int]] = field(default_factory=list)
    """Every question to Meta that `dispatch` has handed out."""
    files: list[tuple[int, int]] = field(default_factory=list)
    """The same for customers' files."""
    handed_uploads: list[tuple[int, int]] = field(default_factory=list)
    """And for replies whose file goes first."""
    uploads: Path | None = None
    media: Path | None = None
    _splitting: Lock = field(default_factory=Lock)

    @property
    def app_url(self) -> URL:
        return role_url("ai_app")

    @property
    def channels(self) -> Channels:
        return {self.channel.provider: self.channel}

    # --- Rows ---

    def rows(self, sql: str, **params: Any) -> list[Row[Any]]:
        with self.migrator.begin() as conn:
            result = conn.execute(text(sql), params)
            return list(result.all()) if result.returns_rows else []

    def one(self, sql: str, **params: Any) -> Any:
        """The single value, or the single row when it has several columns."""
        (row,) = self.rows(sql, **params)
        return row[0] if len(row) == 1 else row

    def count(self, table: str) -> int:
        return int(self.one(f"SELECT count(*) FROM {table}"))

    def call(self, sql: str, **params: Any) -> Any:
        """A shared function, as the worker's login in this organisation's context."""
        with self.app.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(self.tenant)}
            )
            return conn.execute(text(f"SELECT * FROM {sql}"), {"t": self.tenant, **params}).all()

    # --- Receiving ---

    def record(
        self, body: dict[str, Any], *, provider: Any = None, meta_app: int | None = None,
        address: int | None = None,
    ) -> int:
        """`meta_app` 0 is a delivery that no app signed."""
        raw = json.dumps(body).encode()
        signer = self.meta_app if meta_app is None else meta_app or None
        with self.app.begin() as conn:
            record_inbound(conn, provider or self.channel.provider, raw, signer, address)
        return int(self.one("SELECT max(id) FROM inbound_events"))

    def process(self, event_id: int) -> None:
        """This organisation's parts of a delivery, which is split first if nobody has done it."""
        with self._splitting:
            if self.event(event_id).parts_expected is None:
                self.split()
        for part in self.parts(event_id):
            self.process_part(part.id)

    def split(self) -> None:
        """The dispatcher's first half, for every organisation, without handing anything out."""
        with self.app.connect() as conn:
            for tenant, places in dispatching._split(conn, self.channels).items():
                dispatching._parts(conn, tenant, places)

    def process_part(self, part_id: int, *, tenant: TenantId | None = None) -> None:
        with self.app.connect() as conn:
            process_part(conn, tenant or self.tenant, part_id, self.channels, normalize)

    def parts(self, event_id: int) -> list[Row[Any]]:
        return self.rows(
            "SELECT * FROM inbound_event_parts WHERE event_id = :e AND tenant_id = :t ORDER BY id",
            e=event_id, t=self.tenant,
        )  # fmt: skip

    def part(self, event_id: int) -> Row[Any]:
        """The last one: a part that was given back stays beside its successor."""
        return self.parts(event_id)[-1]

    def receive(self, *items: dict[str, Any]) -> int:
        """A delivery for this number, stored and processed."""
        event_id = self.record(delivery(self.external_id, *items))
        self.process(event_id)
        return event_id

    def write(
        self, content: str | None = "hello", *, ago: timedelta = timedelta(0), **kwargs: Any
    ) -> str:
        """The customer writes. Returns the provider's number of the message."""
        item = message(self.person, content, when=datetime.now(UTC) - ago, **kwargs)
        self.receive(item)
        return str(item["id"])

    def event(self, event_id: int) -> Row[Any]:
        return self.rows("SELECT * FROM inbound_events WHERE id = :id", id=event_id)[0]

    @property
    def conversation(self) -> int:
        return int(
            self.one("SELECT max(id) FROM conversations WHERE tenant_id = :t", t=self.tenant)
        )

    # --- Sending ---

    def reply(
        self,
        content: str | None = "an answer",
        *,
        origin: str = "agent",
        purpose: str = "service",
        kind: str = "text",
        template: int | None = None,
        params: dict[str, Any] | None = None,
        file: tuple[str, str, bytes] | None = None,
        request: str | None = None,
        conversation: int | None = None,
    ) -> int:
        """`file`: its type, its name and its content, which lands where the panel puts it. The
        text beside it is its caption."""
        mime, name, data = file or (None, None, b"")
        if kind == "media" and file is None:
            mime, name, data = "image/png", "picture.png", PNG
        key = None
        if mime is not None:
            sha256 = hashlib.sha256(data).hexdigest()
            key = media_key(self.tenant, sha256)
            if self.uploads is not None:
                target = self.uploads / str(self.tenant) / sha256
                target.parent.mkdir(exist_ok=True)
                target.write_bytes(data)
        ((outbound_id,),) = self.call(
            "enqueue_outbound(:t, :c, CAST(:r AS uuid), :origin, :author, :purpose, :kind, :body,"
            " :template, CAST(:params AS jsonb), :key, :mime, NULL, :name, :size)",
            c=conversation or self.conversation, r=request or str(uuid.uuid4()), origin=origin,
            author=self.agent if origin == "agent" else None, purpose=purpose, kind=kind,
            body=None if kind == "template" else content, template=template,
            params=None if params is None else json.dumps(params), key=key, mime=mime, name=name,
            size=len(data) if key else None,
        )  # fmt: skip
        return int(outbound_id)

    def template(
        self, category: str = "utility", *, components: list[Any] | None = None,
        status: str = "APPROVED",
    ) -> int:
        return int(
            self.one(
                "INSERT INTO message_templates (tenant_id, whatsapp_account_id, meta_template_id,"
                " name, language, category, status, components, content_hash)"
                " SELECT tenant_id, whatsapp_account_id, '1', :name, 'ar', :category, :status,"
                " CAST(:components AS jsonb), repeat('0', 64) FROM channel_accounts"
                " WHERE tenant_id = :t AND id = :a RETURNING id",
                t=self.tenant, a=self.account, name=f"follow_up_{next(_numbers)}",
                category=category, status=status, components=json.dumps(components or []),
            )
        )  # fmt: skip

    async def send_async(
        self, outbound_id: int, *, tenant: TenantId | None = None
    ) -> list[DueReply]:
        engine = create_async_engine(role_url("ai_app"), poolclass=NullPool)
        try:
            async with engine.connect() as conn:
                return await send_reply(
                    conn, tenant or self.tenant, outbound_id, self.channels, self.credentials_for
                )
        finally:
            await engine.dispose()

    def send(self, outbound_id: int, *, tenant: TenantId | None = None) -> int | None:
        """The one that is handed out next, if there is one."""
        following = asyncio.run(self.send_async(outbound_id, tenant=tenant))
        return following[0].id if following else None

    def upload(self, outbound_id: int) -> list[DueReply]:
        """What the file service does for a reply with a file."""
        assert self.uploads is not None and self.media is not None

        async def work() -> list[DueReply]:
            engine = create_async_engine(role_url("ai_app"), poolclass=NullPool)
            try:
                async with engine.connect() as conn:
                    return await upload_file(
                        conn, self.tenant, outbound_id, self.channels, self.credentials_for,
                        LocalMediaStore(self.media), LocalUploads(self.uploads),
                    )  # fmt: skip
            finally:
                await engine.dispose()

        return asyncio.run(work())

    def outbound(self, outbound_id: int) -> Row[Any]:
        return self.rows("SELECT * FROM outbound_messages WHERE id = :id", id=outbound_id)[0]

    def dispatch(self) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
        """What was handed out: parts of deliveries, and replies."""
        parts: list[tuple[int, int]] = []
        replies: list[tuple[int, int]] = []
        hand_out = HandOuts(
            part=lambda t, p: parts.append((t, p)),
            reply=lambda t, o: replies.append((t, o)),
            upload=lambda t, o: self.handed_uploads.append((t, o)),
            question=lambda t, q: self.questions.append((t, q)),
            file=lambda t, f: self.files.append((t, f)),
        )
        with self.app.connect() as conn:
            dispatch(conn, self.channels, hand_out)
        return parts, replies

    def age(self, table: str, row_id: int, **seconds: float) -> None:
        """Moves timestamps of a row into the past."""
        moved = ", ".join(f"{c} = {c} - make_interval(secs => {s})" for c, s in seconds.items())
        self.rows(f"UPDATE {table} SET {moved} WHERE id = :id", id=row_id)


def add_account(
    migrator: Engine, tenant: int, *, provider: str = "whatsapp_cloud", meta_app: int = 0
) -> tuple[int, str]:
    """A number, and its external id. On WhatsApp it is ready: see the note above."""
    with migrator.begin() as conn:
        if provider == "whatsapp_cloud":
            external_id = channel_rows.digits()
            app = meta_app or _shared_app(conn, tenant)
            waba = channel_rows.add_waba(conn, tenant, waba_id=business_of(external_id))
            channel_rows.connect(conn, tenant, waba, app)
            return channel_rows.add_number(conn, tenant, waba, external_id=external_id), external_id
        external_id = new_id("acc")
        account = conn.scalar(
            text("""
            INSERT INTO channel_accounts (tenant_id, provider, external_id, display_name,
                                          sending_enabled)
            VALUES (:t, :p, :e, 'Support', true) RETURNING id
            """),
            {"t": tenant, "p": provider, "e": external_id},
        )
    return int(account or 0), external_id


def _shared_app(conn: Connection, tenant: int) -> int:
    """One platform app for every organisation of a test."""
    app = conn.scalar(text("SELECT id FROM meta_apps WHERE owner_tenant_id IS NULL"))
    app = int(app or channel_rows.add_app(conn))
    held = text("SELECT count(*) FROM meta_app_access WHERE tenant_id = :t AND app_id = :a")
    if not conn.scalar(held, {"t": tenant, "a": app}):
        channel_rows.give(conn, tenant, app)
    return app


def _only_app(migrator: Engine) -> int:
    with migrator.connect() as conn:
        return int(conn.scalar(text("SELECT id FROM meta_apps")) or 0)


def add_agent(
    migrator: Engine, tenant: int, *, member: bool = True, role: str = "agent"
) -> int:
    with migrator.begin() as conn:
        user = conn.scalar(
            text("""
            INSERT INTO users (name, email, password) VALUES ('Agent', :email, 'x') RETURNING id
            """),
            {"email": f"cm-m1-{uuid.uuid4()}@example.test"},
        )
        if member:
            conn.execute(
                text("""
                INSERT INTO tenant_memberships (tenant_id, user_id, role_id)
                SELECT :t, :u, id FROM tenant_roles WHERE tenant_id = :t AND template = :r
                """),
                {"t": tenant, "u": user, "r": role},
            )
    return int(user)


def _empty(migrator: Engine) -> None:
    with migrator.begin() as conn:
        # Not TRUNCATE: it writes 18 new files each time, and these tables hold a few rows.
        conn.execute(text("UPDATE outbound_messages SET reply_to_message_id = NULL"))
        conn.execute(text("UPDATE channel_tokens SET checked_secret_id = NULL, checked_at = NULL"))
        for table in TABLES:
            if table == "whatsapp_accounts":
                channel_rows.remove_accounts(conn)
            else:
                conn.execute(text(f"DELETE FROM {table}"))
        conn.execute(text("DELETE FROM purge_events WHERE class_key = 'inbound_event_bodies'"))
        # What the worker wrote about them. PHP's tests of the history count what they find there.
        conn.execute(
            text("""
            DELETE FROM audit_events WHERE actor_kind = 'system'
            AND subject_type IN ('whatsapp_account', 'channel_number', 'vault_secret')
            """)
        )
        users = "(SELECT id FROM users WHERE email LIKE 'cm-m1-%@example.test')"
        conn.execute(text(f"DELETE FROM tenant_memberships WHERE user_id IN {users}"))
        conn.execute(text("DELETE FROM users WHERE email LIKE 'cm-m1-%@example.test'"))


@pytest.fixture
def world(app_engine: Engine, migrator_engine: Engine, tmp_path: Path) -> Iterator[World]:
    account, external_id = add_account(migrator_engine, ONE)
    uploads, media = tmp_path / "uploads", tmp_path / "media"
    uploads.mkdir()
    media.mkdir()
    number = next(_numbers)
    yield World(
        app=app_engine, migrator=migrator_engine, channel=FakeChannel(), external_id=external_id,
        account=account, agent=add_agent(migrator_engine, ONE), meta_app=_only_app(migrator_engine),
        person={"wa_bsuid": f"SA.{number}", "phone": f"+9665{number:08}"}, uploads=uploads,
        media=media,
    )  # fmt: skip
    _empty(migrator_engine)


@pytest.fixture
def panel(world: World, control_engine: Engine) -> World:
    """The same organisation, where `call` is the panel's login. `world` goes on as the worker."""
    return replace(world, app=control_engine)


@pytest.fixture
def second(world: World, migrator_engine: Engine) -> Iterator[World]:
    """The same in a second, synthetic organisation. It is removed afterwards, because older
    revisions refuse a downgrade while one exists."""
    slug = f"cm-two-{next(_numbers)}"
    with migrator_engine.begin() as conn:
        tenant = TenantId(
            conn.scalar(text("SELECT create_tenant(:s, 'Two', 'ar', 'UTC', true)"), {"s": slug})
        )
    account, external_id = add_account(migrator_engine, tenant)
    yield World(
        app=world.app, migrator=migrator_engine, channel=world.channel, tenant=tenant,
        external_id=external_id, account=account, agent=add_agent(migrator_engine, tenant),
        meta_app=world.meta_app, person=dict(world.person), uploads=world.uploads,
        media=world.media,
    )  # fmt: skip
    _empty(migrator_engine)
    with migrator_engine.begin() as conn:
        channel_rows.remove_tenant(conn, tenant)


@pytest.fixture
def keys(tmp_path: Path) -> KeyRing:
    WORKER.write(tmp_path)
    return KeyRing(tmp_path)


@pytest.fixture
def asking(world: World, keys: KeyRing) -> Iterator[Asking]:
    asking = new_asking(world, world.tenant, keys)
    yield asking
    asking.meta.the_end()
