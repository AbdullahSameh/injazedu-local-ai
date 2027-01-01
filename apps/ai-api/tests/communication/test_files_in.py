"""Customers' files (CM-M2-E3; FR-1531…FR-1534, SC-1503; specs/023 contracts/receiving.md F1–F7,
F10): what is announced and nothing else, from Meta's own servers, once, and never in the way."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from app.application.communication import files as module
from app.application.communication.files import due_files, fetch_file
from app.application.communication.meta_state import AskedAbout, store_answer
from app.application.platform.tenancy import TenantSubjectMismatch, tenant_transaction
from app.domain.platform.media import media_key
from app.domain.platform.tenancy import TenantId
from app.infrastructure.media_store import LocalMediaStore
from app.providers.channels.whatsapp_cloud.account import AccountAnswer
from app.providers.channels.whatsapp_cloud.channel import WhatsAppCloud
from sqlalchemy import Connection, Row, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from tests.communication.conftest import CREDENTIALS, World, role_url
from tests.support import channel_rows
from tests.support.runbook import statement
from tests.support.scripted_meta import (
    FILES,
    BreakOff,
    Dripping,
    NoConnection,
    Raw,
    Redirect,
    Refuse,
    ScriptedMeta,
    Silence,
    Slow,
)

CONTENT = b"%PDF-1.7 a receipt " * 5_000
HASH = sha256(CONTENT).hexdigest()
ADDRESS = f"https://{FILES}/whatsapp_business/attachments/?mid=77&ext=1&hash=abc"
PATH = f"{FILES}/whatsapp_business/attachments/"


@dataclass
class Store(LocalMediaStore):
    """The real one, on a disk that the test can fill."""

    root: Path
    room: bool = True

    def __post_init__(self) -> None:
        super().__init__(self.root)

    def has_room(self) -> bool:
        return self.room

    def files(self) -> list[str]:
        found = (path for path in self.root.rglob("*") if path.is_file())
        return sorted(str(path.relative_to(self.root)) for path in found)


@dataclass
class Fetching:
    world: World
    meta: ScriptedMeta
    store: Store
    waba: int
    connection: int
    secret: int
    credentials: list[int] = field(default_factory=list)

    def arrives(self, *, ago: timedelta = timedelta(0), **file: Any) -> int:
        """A message with a file; the row of the file."""
        file = {"provider_media_id": channel_rows.digits(), **file}
        self.world.write("a caption", kind="document", files=[file], ago=ago)
        return int(self.world.one("SELECT max(id) FROM message_attachments"))

    def row(self, file: int) -> Row[Any]:
        return self.world.rows("SELECT * FROM message_attachments WHERE id = :f", f=file)[0]

    def offers(self, file: int, *answers: Any, content: Any = None, **about: Any) -> None:
        """What Meta says about a file, and what comes when it is fetched."""
        said = {
            "messaging_product": "whatsapp", "url": ADDRESS, "mime_type": "application/pdf",
            "sha256": HASH, "file_size": len(CONTENT), "id": "1", **about,
        }  # fmt: skip
        self.meta.on("GET", f"/{self.row(file).provider_media_id}", *(answers or (said,)))
        self.meta.on("GET", PATH, Raw(content=CONTENT) if content is None else content)

    def handed_out(self) -> list[int]:
        before = len(self.world.files)
        self.world.dispatch()
        return [file for _, file in self.world.files[before:]]

    async def fetch_async(self, file: int, tenant: TenantId | None = None) -> list[int]:
        engine = create_async_engine(role_url("ai_app"), poolclass=NullPool)
        channel = WhatsAppCloud(lambda: self.meta)

        def credentials_for(_: Connection, __: TenantId, number: int) -> Any:
            self.credentials.append(number)
            return CREDENTIALS

        try:
            async with engine.connect() as conn:
                return await fetch_file(
                    conn, tenant or self.world.tenant, file, {"whatsapp_cloud": channel},
                    credentials_for, self.store,
                )  # fmt: skip
        finally:
            await engine.dispose()

    def fetch(self, file: int, tenant: TenantId | None = None) -> list[int]:
        """As the worker does it, once it was handed out."""
        self.world.rows("UPDATE message_attachments SET claimed_at = now() WHERE id = :f", f=file)
        return asyncio.run(self.fetch_async(file, tenant))

    def questions(self) -> int:
        return int(self.world.one("SELECT count(*) FROM meta_questions WHERE kind = 'connection'"))


def _fetching(world: World, root: Path) -> Fetching:
    with world.migrator.begin() as conn:
        waba = conn.exec_driver_sql(
            f"SELECT whatsapp_account_id FROM channel_accounts WHERE id = {world.account}"
        ).scalar_one()
        token = channel_rows.add_token(conn, world.tenant, world.meta_app)
        secret = channel_rows.add_secret(
            conn, "access_token", f"token {token}", token=token, tenant=world.tenant
        )
        connection = conn.exec_driver_sql(
            f"UPDATE whatsapp_connections SET token_id = {token} WHERE whatsapp_account_id = {waba}"
            " RETURNING id"
        ).scalar_one()
    root.mkdir(exist_ok=True)
    return Fetching(world, ScriptedMeta(), Store(root), waba, connection, secret)


@pytest.fixture
def fetching(world: World, tmp_path: Path) -> Iterator[Fetching]:
    fetching = _fetching(world, tmp_path / "media")
    yield fetching
    fetching.meta.the_end()


# --- One file (F3) ---


def test_a_file_is_fetched_by_its_id_and_kept(fetching: Fetching) -> None:
    file = fetching.arrives(name="receipt.pdf", sha256=HASH)
    fetching.offers(file)
    assert fetching.handed_out() == [file] and fetching.handed_out() == []
    assert asyncio.run(fetching.fetch_async(file)) == []

    row = fetching.row(file)
    key = media_key(fetching.world.tenant, HASH)
    assert (row.download_state, row.storage_key, row.sha256) == ("stored", key, HASH)
    assert (row.size_bytes, row.mime_type) == (len(CONTENT), "application/pdf")
    assert (row.attempts, row.last_error, row.claimed_at) == (1, None, None)
    assert fetching.store.open(fetching.world.tenant, key).read() == CONTENT
    assert fetching.store.files() == [key]
    # The number is named, so Meta gives nothing that was sent to another one.
    about, content = fetching.meta.calls
    assert about.path == f"/{row.provider_media_id}"
    assert about.query["phone_number_id"] == fetching.world.external_id
    assert "appsecret_proof" in about.query
    assert (content.host, content.token) == (FILES, CREDENTIALS.token.reveal())
    assert content.headers["accept-encoding"] == "identity"
    assert fetching.credentials == [fetching.world.account]


def test_the_same_task_twice_is_one_download(fetching: Fetching) -> None:
    file = fetching.arrives()
    fetching.offers(file)
    fetching.fetch(file)
    calls = len(fetching.meta.calls)
    fetching.fetch(file)
    assert len(fetching.meta.calls) == calls and fetching.row(file).attempts == 1


@pytest.mark.parametrize("said", [str(len(CONTENT)), None, "many"])
def test_a_size_as_text_or_none(fetching: Fetching, said: Any) -> None:
    file = fetching.arrives()
    fetching.offers(file, file_size=said)
    fetching.fetch(file)
    assert fetching.row(file).download_state == "stored"


# --- Never kept (F5: rejected) ---


@pytest.mark.parametrize("who", ["the delivery", "Meta"])
def test_another_hash_than_announced(fetching: Fetching, who: str) -> None:
    file = fetching.arrives(sha256="ab" * 32 if who == "the delivery" else HASH)
    fetching.offers(file, **({"sha256": "cd" * 32} if who == "Meta" else {}))
    fetching.fetch(file)
    row = fetching.row(file)
    assert (row.download_state, row.last_error) == ("rejected", "other_hash")
    assert row.storage_key is None and fetching.store.files() == []
    assert fetching.handed_out() == []
    # It says since when, for System health (Panel S3).
    assert row.not_before > row.created_at


def test_larger_than_announced(fetching: Fetching) -> None:
    file = fetching.arrives()
    fetching.offers(file, file_size=len(CONTENT) - 1, sha256=None)
    fetching.fetch(file)
    assert (fetching.row(file).download_state, fetching.row(file).last_error) == (
        "rejected", "too_large",
    )  # fmt: skip
    assert fetching.store.files() == []


def test_more_than_a_hundred_megabytes_is_not_even_begun(
    fetching: Fetching, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = fetching.arrives()
    fetching.offers(file, file_size=100 * 1024 * 1024 + 1)
    fetching.fetch(file)
    assert fetching.row(file).last_error == "too_large"
    # And without a size it ends where the limit is.
    monkeypatch.setattr(module, "MOST_BYTES", 1000)
    other = fetching.arrives()
    fetching.offers(other, file_size=None)
    fetching.fetch(other)
    assert (fetching.row(other).download_state, fetching.store.files()) == ("rejected", [])


@pytest.mark.parametrize(
    "address",
    [
        "https://evil.example/whatsapp_business/attachments/?mid=77",
        f"http://{FILES}/whatsapp_business/attachments/?mid=77",
        f"https://{FILES}.evil.example/x", f"https://{FILES}@evil.example/x",
        f"https://evil.example\\@{FILES}/x", f"https://user@{FILES}/x", f"https://{FILES}:8443/x",
        "https://127.0.0.1/x", "//evil.example/x", "https://[::1", "file:///etc/passwd",
    ],
)  # fmt: skip
def test_an_unknown_server_gets_nothing(
    fetching: Fetching, address: str, caplog: pytest.LogCaptureFixture
) -> None:
    """F4, D-CM-58: neither a call nor the token. It may be a new server of Meta, so the file waits
    for the version of ours that knows it."""
    file = fetching.arrives()
    fetching.offers(file, url=address)
    fetching.fetch(file)
    assert [call.host for call in fetching.meta.calls] == ["graph.facebook.com"]
    row = fetching.row(file)
    assert (row.download_state, row.last_error) == ("pending", "unknown_server")
    # The log names the server and nothing else of the address.
    (said,) = [each.getMessage() for each in caplog.records if "server" in each.getMessage()]
    assert said in {
        "a file's server is not known (evil.example)", f"a file's server is not known ({FILES})",
        f"a file's server is not known ({FILES}.evil.example)",
        "a file's server is not known (127.0.0.1)", "a file's server is not known (unreadable)",
    }  # fmt: skip
    for _ in range(6):
        fetching.fetch(file)
    assert fetching.row(file).download_state == "pending"


def test_the_runbook_fetches_files_again(fetching: Fetching) -> None:
    """§7 there: once the reason is gone, and only what Meta still has."""
    world, old, file = fetching.world, fetching.arrives(), fetching.arrives()
    world.rows(
        "UPDATE message_attachments SET download_state = 'rejected', last_error = 'too_large',"
        " attempts = 3"
    )
    world.rows(
        "UPDATE messages m SET received_at = now() - interval '8 days' FROM message_attachments a"
        " WHERE a.message_id = m.id AND a.id = :old", old=old,
    )  # fmt: skip
    with world.migrator.begin() as conn:
        assert conn.execute(text(statement("UPDATE message_attachments"))).rowcount == 1
    fetching.offers(file)
    assert file in fetching.handed_out()
    fetching.fetch(file)
    states = [fetching.row(each).download_state for each in (old, file)]
    assert states == ["rejected", "stored"]


# --- Not now (F5: pending) ---

NOT_NOW: dict[str, tuple[Any, Any, str, int]] = {
    # What Meta says about the file, what comes, the reason, and the questions about our access.
    "no answer": (Silence, None, "no_answer", 0),
    "no line": (NoConnection, None, "no_answer", 0),
    "refused": (Refuse(190, 401), None, "190", 1),
    "no right": (Refuse(10, 403), None, "10", 1),
    "too fast": (Refuse(80007), None, "80007", 0),
    "a strange answer": (Raw(content=b"<html>"), None, "no_answer", 0),
    "no address": ({"id": "1"}, None, "no_answer", 0),
    "a redirect": (None, Redirect("https://evil.example/x"), "http_302", 0),
    "not theirs": (None, Raw(401), "http_401", 1),
    "a fault": (None, Raw(500), "http_500", 0),
    "broken off": (None, BreakOff(CONTENT[:900]), "no_answer", 0),
    "too short": (None, Raw(content=CONTENT[:-1]), "no_answer", 0),
    "no line for the content": (None, NoConnection, "no_answer", 0),
}


@pytest.mark.parametrize("case", NOT_NOW.values(), ids=NOT_NOW)
def test_it_is_tried_again_later(fetching: Fetching, case: tuple[Any, Any, str, int]) -> None:
    about, content, reason, asked = case
    file = fetching.arrives()
    fetching.offers(file, *([] if about is None else [about]), content=content)
    fetching.fetch(file)
    row = fetching.row(file)
    assert (row.download_state, row.last_error, row.attempts) == ("pending", reason, 1)
    assert (row.storage_key, row.claimed_at, fetching.store.files()) == (None, None, [])
    assert fetching.questions() == asked
    assert fetching.handed_out() == []
    fetching.world.age("message_attachments", file, not_before=11)
    assert fetching.handed_out() == [file]


@pytest.mark.parametrize("answer", [Slow(60), Dripping(CONTENT, 60)], ids=["to begin", "to end"])
def test_too_slow(fetching: Fetching, monkeypatch: pytest.MonkeyPatch, answer: Any) -> None:
    monkeypatch.setattr(module, "BEGINS_S", 0.2)
    monkeypatch.setattr(module, "MB", len(CONTENT) * 100)
    file = fetching.arrives()
    fetching.offers(file, content=answer)
    fetching.fetch(file)
    assert (fetching.row(file).last_error, fetching.store.files()) == ("too_slow", [])


def test_a_large_file_has_more_time(fetching: Fetching, monkeypatch: pytest.MonkeyPatch) -> None:
    """F3: a minute, and a second for each megabyte."""
    monkeypatch.setattr(module, "BEGINS_S", 0.3)
    monkeypatch.setattr(module, "MB", len(CONTENT) / 2)
    file = fetching.arrives()
    fetching.offers(file, content=Dripping(CONTENT, 0.6))
    fetching.fetch(file)
    assert fetching.row(file).download_state == "stored"


def test_without_a_token(fetching: Fetching) -> None:
    file = fetching.arrives()

    async def fetch() -> None:
        engine = create_async_engine(role_url("ai_app"), poolclass=NullPool)
        async with engine.connect() as conn:
            channels: Any = {"whatsapp_cloud": WhatsAppCloud(lambda: fetching.meta)}
            await fetch_file(
                conn, fetching.world.tenant, file, channels, lambda *_: 1 / 0,  # type: ignore[arg-type,return-value]
                fetching.store,
            )  # fmt: skip
        await engine.dispose()

    assert fetching.handed_out() == [file]
    asyncio.run(fetch())
    assert (fetching.row(file).last_error, fetching.meta.calls) == ("no_secret", [])


def test_the_pauses_grow(fetching: Fetching) -> None:
    file = fetching.arrives()
    fetching.offers(file, Silence)
    pauses = []
    for _ in range(8):
        fetching.fetch(file)
        pauses.append(
            round(fetching.world.one(
                "SELECT extract(epoch FROM not_before - now()) FROM message_attachments"
            ), -1)
        )  # fmt: skip
    assert [int(pause) for pause in pauses] == [10, 30, 120, 600, 3600, 21600, 21600, 21600]


@pytest.mark.parametrize("gone", ["the id", "the address"])
def test_a_file_that_meta_does_not_have(fetching: Fetching, gone: str) -> None:
    """F5: it could also be our access, so it counts after the short pauses only."""
    file = fetching.arrives()
    if gone == "the id":
        fetching.offers(file, Refuse(100, more={"error_subcode": 33}))
    else:
        fetching.offers(file, content=Raw(404))
    for _ in range(5):
        fetching.fetch(file)
        assert (fetching.row(file).download_state, fetching.row(file).last_error) == (
            "pending", "not_found",
        )  # fmt: skip
    fetching.fetch(file)
    assert fetching.row(file).download_state == "expired"
    assert fetching.questions() == (gone == "the id")


def test_not_found_counts_only_twice_in_a_row(fetching: Fetching) -> None:
    """After many other troubles, the first such answer may still be about our access."""
    file = fetching.arrives()
    fetching.offers(file, *[Silence] * 7, Refuse(100), Silence, Refuse(100), Refuse(100))
    for _ in range(10):
        fetching.fetch(file)
        assert fetching.row(file).download_state == "pending"
    fetching.fetch(file)
    assert (fetching.row(file).download_state, fetching.row(file).last_error) == (
        "expired", "not_found",
    )  # fmt: skip


# --- When and how many (F2, F6, F7, F10) ---


def test_after_seven_days_it_is_over(fetching: Fetching) -> None:
    waiting, tried = fetching.arrives(), fetching.arrives()
    fetching.offers(tried, Refuse(190, 401))
    fetching.fetch(tried)
    fetching.world.rows("UPDATE message_attachments SET claimed_at = NULL")
    fetching.world.rows(
        "UPDATE messages SET received_at = received_at - interval '7 days 1 second'"
    )
    assert fetching.handed_out() == []
    rows = [fetching.row(file) for file in (waiting, tried)]
    assert [(row.download_state, row.last_error) for row in rows] == [
        ("expired", "too_late"), ("expired", "190"),
    ]  # fmt: skip


def test_two_at_a_time_and_the_next_at_once(
    fetching: Fetching, second: World, tmp_path: Path
) -> None:
    files = [fetching.arrives() for _ in range(4)]
    other = _fetching(second, tmp_path / "other")
    theirs = other.arrives()
    fetching.world.dispatch()
    assert fetching.world.files == [
        (fetching.world.tenant, files[0]), (fetching.world.tenant, files[1]),
        (second.tenant, theirs),
    ]  # fmt: skip
    fetching.offers(files[0])
    assert asyncio.run(fetching.fetch_async(files[0])) == [files[2]]
    assert fetching.handed_out() == []
    # Also after one that did not come.
    fetching.offers(files[1], Silence)
    assert asyncio.run(fetching.fetch_async(files[1])) == [files[3]]


def test_two_that_end_together_are_followed_by_two(fetching: Fetching) -> None:
    files = [fetching.arrives() for _ in range(8)]
    for file in files:
        fetching.offers(file)

    async def both(pair: list[int]) -> list[int]:
        found = await asyncio.gather(*(fetching.fetch_async(file) for file in pair))
        return sorted(file for each in found for file in each)

    pair = fetching.handed_out()
    seen = list(pair)
    while pair:
        pair = asyncio.run(both(pair))
        assert len(pair) <= 2
        seen += pair
    assert sorted(seen) == files


def test_a_worker_that_dies_in_the_middle(fetching: Fetching) -> None:
    """Its claim ends by itself, and the store has no half file."""
    file = fetching.arrives()
    fetching.offers(file, content=Slow(60))

    async def dies() -> None:
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(fetching.fetch_async(file), 0.5)

    assert fetching.handed_out() == [file]
    asyncio.run(dies())
    assert fetching.store.files() == [] and fetching.handed_out() == []
    assert (fetching.row(file).download_state, fetching.row(file).attempts) == ("pending", 1)
    fetching.world.age("message_attachments", file, claimed_at=module.CLAIMED_FOR_S + 1)
    assert fetching.handed_out() == [file]


def _answer(fetching: Fetching, code: str, secret: int) -> None:
    about = AskedAbout(fetching.connection, fetching.waba, "10001", True, True, 1, 1, secret)
    tenant = fetching.world.tenant
    with fetching.world.app.connect() as conn, tenant_transaction(conn, tenant):
        store_answer(conn, tenant, about, AccountAnswer(code))


def test_a_released_account_and_a_new_token_wake_the_files(fetching: Fetching) -> None:
    """F6, asking-meta B5."""
    file = fetching.arrives()
    fetching.offers(file, Refuse(190, 401))
    for _ in range(6):
        fetching.fetch(file)
    _answer(fetching, "token_invalid", fetching.secret)
    fetching.world.age("message_attachments", file, not_before=6 * 3600 + 1)
    assert fetching.handed_out() == []  # B3: they wait while Meta holds the account back.

    fetching.fetch(file)
    _answer(fetching, "ok", fetching.secret)
    assert fetching.handed_out() == [file]
    # The hourly good answer changes no pause.
    fetching.fetch(file)
    _answer(fetching, "ok", fetching.secret)
    assert fetching.handed_out() == []
    with fetching.world.migrator.begin() as conn:
        token = conn.exec_driver_sql("SELECT max(id) FROM channel_tokens").scalar_one()
        channel_rows.end_secret(conn, fetching.secret, "replaced")
        new = channel_rows.add_secret(
            conn, "access_token", "new", token=token, tenant=fetching.world.tenant
        )
    _answer(fetching, "ok", new)
    assert fetching.handed_out() == [file]


def test_no_file_while_the_disk_is_nearly_full(fetching: Fetching) -> None:
    """F7: it is not the file's fault, so no try is counted. Messages go on."""
    file = fetching.arrives()
    fetching.store.room = False
    fetching.fetch(file)
    row = fetching.row(file)
    assert (row.download_state, row.last_error, row.attempts) == ("pending", "disk_full", 0)
    assert fetching.meta.calls == [] and fetching.handed_out() == []
    fetching.world.write("still here")
    fetching.store.room = True
    fetching.offers(file)
    fetching.world.age("message_attachments", file, not_before=601)
    assert fetching.handed_out() == [file]
    fetching.fetch(file)
    assert fetching.row(file).download_state == "stored"


def test_a_suspended_organisation_gets_its_files(
    fetching: Fetching, second: World, tmp_path: Path
) -> None:
    """F10: Meta would delete them."""
    other = _fetching(second, tmp_path / "other")
    file = other.arrives()
    second.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    try:
        assert other.handed_out() == [file]
        other.offers(file)
        other.fetch(file)
        assert other.row(file).download_state == "stored"
    finally:
        second.rows("UPDATE tenants SET status = 'active' WHERE id = :t", t=second.tenant)
    other.meta.the_end()


def test_the_oldest_first(fetching: Fetching) -> None:
    files = [fetching.arrives(ago=timedelta(hours=hours)) for hours in (1, 3, 2)]
    assert fetching.handed_out() == files[:2]


def test_a_file_of_another_organisation(fetching: Fetching, second: World) -> None:
    file = fetching.arrives()
    with pytest.raises(TenantSubjectMismatch):
        fetching.fetch(file, second.tenant)
    assert fetching.row(file).attempts == 0
    with second.app.connect() as conn:
        assert due_files(conn, second.tenant) == []


def test_nothing_of_a_file_is_logged(fetching: Fetching, caplog: pytest.LogCaptureFixture) -> None:
    """N3."""
    caplog.set_level(logging.DEBUG)
    for answer in ({}, Refuse(190, 401), Silence):
        file = fetching.arrives(name="a private name.pdf")
        fetching.offers(file, *([answer] if answer else []))
        fetching.fetch(file)
    shown = " ".join(str(record.__dict__) for record in caplog.records)
    for private in (ADDRESS, FILES, "a private name", CREDENTIALS.token.reveal(), "graph.facebook"):
        assert private not in shown


def test_the_token_goes_to_two_servers_only(fetching: Fetching) -> None:
    """F4, with every answer of this file's cases."""
    for about, content, _, _ in NOT_NOW.values():
        file = fetching.arrives()
        fetching.offers(file, *([] if about is None else [about]), content=content)
        fetching.fetch(file)
    hosts: set[str] = {call.host for call in fetching.meta.calls if call.token}
    assert hosts == {"graph.facebook.com", FILES}
