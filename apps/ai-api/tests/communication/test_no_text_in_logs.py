"""No text, name, address, provider's number or error text in any log line (CM-M1-A6; FR-1234,
SC-1206; specs/020 contracts/messaging-core.md B4, B6, N2).
Amended by PF-M4b (2026-12-28): a delivery is processed in parts (022 deliveries C).
Amended by CM-M2 (2026-12-30): the real channel, with a scripted Meta. No secret, no file name and
no address of a call either (FR-1552, SC-1514; 023 asking-meta.md N3, receiving.md N3)."""

from __future__ import annotations

import itertools
import json
import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from functools import partial
from hashlib import sha256
from typing import Any

import dramatiq
import pytest
from app.application.communication import dispatch as dispatch_module
from app.application.communication import sending
from app.application.platform.tenancy import TenantSubjectMismatch
from app.domain.communication.events import Rejected, Unknown
from app.infrastructure.logging import JsonFormatter
from app.infrastructure.media_store import LocalMediaStore, LocalUploads
from app.workers.tasks import channels

from tests.communication.asking import PIN, Asking, with_number
from tests.communication.conftest import World
from tests.communication.test_recovery import NAMESPACE, Running, _finished, _until
from tests.communication.test_recovery import running as running
from tests.support import channel_rows
from tests.support.fake_channel import delivery, message, status
from tests.support.scripted_meta import (
    FILES,
    GRAPH,
    NoConnection,
    Raw,
    Redirect,
    Refuse,
    Silence,
    example,
)

TEXT, NAME, NUMBER = "planted-words", "Planted Name", "wamid.planted"
PERSON = {"wa_bsuid": "SA.planted", "phone": "+966599999999"}
PLANTED = (TEXT, NAME, NUMBER, *PERSON.values(), "martian")


class Lines(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.setFormatter(JsonFormatter())
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(self.format(record))


@pytest.fixture
def lines(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> Iterator[list[str]]:
    """Every logger's lines as production writes them, tracebacks included."""
    handler, root = Lines(), logging.getLogger()
    caplog.set_level(logging.INFO)  # Not the attribute: loggers remember what they skipped.
    monkeypatch.setattr(root, "disabled", False)
    root.addHandler(handler)
    # Alembic's fileConfig disables the loggers that exist when it runs.
    for name in list(logging.root.manager.loggerDict):
        if name.startswith(("app.", "dramatiq")):
            monkeypatch.setattr(logging.getLogger(name), "disabled", False)
    yield handler.lines
    root.removeHandler(handler)


def _check(lines: list[str], *expected: str) -> None:
    for line in lines:
        assert not [word for word in PLANTED if word in line], line
    said = [json.loads(line)["message"] for line in lines]
    for words in expected:
        assert any(words in message for message in said), (words, said)


@pytest.fixture
def planted(world: World) -> World:
    world.person = dict(PERSON)
    world.receive(message(PERSON, TEXT, id=NUMBER, name=NAME))
    return world


def test_the_flows_that_work(planted: World, lines: list[str]) -> None:
    planted.receive(message(PERSON, "STOP", name=NAME))
    planted.write(TEXT, name=NAME)
    planted.send(planted.reply(TEXT))
    planted.receive(status(NUMBER, "failed", error=TEXT))
    _check(lines)


def test_a_database_error_repeats_the_row_and_is_not_logged(
    planted: World, lines: list[str]
) -> None:
    """F72: the error of the database names the values it refused."""
    event = planted.record(
        delivery(planted.external_id, message(PERSON, TEXT), message({"martian": NUMBER}, TEXT))
    )
    planted.process(event)
    assert planted.part(event).process_error == "error"
    _check(lines, "delivery not processed (IntegrityError)")
    assert json.loads(lines[-1])["part_id"] == planted.part(event).id


def test_a_channel_that_says_too_much(planted: World, lines: list[str]) -> None:
    planted.channel.outcomes = [
        RuntimeError(f"could not send {TEXT} to {PERSON['phone']}"), Unknown(TEXT), Rejected(TEXT),
    ]  # fmt: skip
    for _ in range(3):
        planted.send(planted.reply(TEXT))
    codes = planted.rows("SELECT error_code FROM outbound_messages ORDER BY id")
    assert [row.error_code for row in codes] == ["error", TEXT, TEXT]  # A code of allowed letters.
    _check(lines, "a channel failed while sending (RuntimeError)")


def test_the_other_failures(
    planted: World, second: World, lines: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    foreign = planted.record(delivery(second.external_id, message(PERSON, TEXT)))
    planted.split()
    planted.process_part(second.part(foreign).id)
    second.person = dict(PERSON)
    second.write(TEXT)
    with pytest.raises(TenantSubjectMismatch):
        planted.send(second.reply(TEXT))

    def broken(body: object) -> None:
        raise ValueError(f"cannot read {body}")

    planted.record(delivery(planted.external_id, message(PERSON, TEXT)))
    monkeypatch.setattr(planted.channel, "places", broken)
    planted.dispatch()
    monkeypatch.setattr(dispatch_module, "_due_replies", broken)
    _check(lines, "tenant_subject_mismatch", "delivery not readable (ValueError)")


def test_the_workers_own_lines(
    planted: World, running: Running, lines: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """B6: Dramatiq logs the text of any exception that leaves a task. None does."""

    def broken(*args: object) -> None:
        raise RuntimeError(f"{TEXT} {NUMBER}")

    planted.record(delivery(planted.external_id, message(PERSON, TEXT)))
    planted.reply(TEXT)
    monkeypatch.setattr(sending, "_take", broken)
    running.start()
    channels.request_dispatch()
    _until(_finished(planted, 2, 0), 20, lambda: None)
    _until(lambda: any("reply failed" in line for line in lines), 20, lambda: None)
    running.stop()
    _check(lines, "reply failed (RuntimeError)")
    assert running.broker.client.zcard(f"{NAMESPACE}:channel_outbound.XQ") == 0


# --- CM-M2: the real channel, and every task of the worker and of the file service ---

FILE = "planted-plan.pdf"
PDF = b"%PDF-1.7 " + TEXT.encode() * 100
FILE_PATH = f"{FILES}/planted-attachments/"
RENEWED = "EAAplanted-renewed"
TEMPLATE = "planted_template"
SAID = json.dumps({"error": {"code": 2, "message": TEXT}}).encode()
TROUBLE: dict[str, Any] = {
    "nothing": None,
    "a refusal": Refuse(100, details=TEXT, more={"error_user_msg": TEXT}),
    "the token": Refuse(190, 401, details=TEXT),
    "a broken server": Raw(500, SAID),
    "another language": Raw(200, TEXT.encode()),
    "silence": Silence,
    "no line": NoConnection,
    "another address": Redirect(f"https://{TEXT}.example/{TEXT}"),
    "a broken client": RuntimeError(f"https://{GRAPH}/?access_token={TEXT}"),
}


def _at_meta(line: Asking) -> dict[str, Any]:
    """Each address with its good answer. A number's own are in front of the account's."""
    waba, number, ids = line.to.waba_id, line.world.external_id, itertools.count(1)
    about = {"url": f"https://{FILE_PATH}?hash={TEXT}", "mime_type": "application/pdf",
             "sha256": sha256(PDF).hexdigest(), "file_size": len(PDF)}  # fmt: skip
    return {
        f"POST /{number}/messages": lambda call: {"messages": [{"id": f"{NUMBER}.{next(ids)}"}]},
        f"POST /{number}/media": {"id": "880077"},
        "GET /990077": about,
        f"GET {FILE_PATH}": Raw(content=PDF),
        f"GET /{waba}/message_templates": {"data": [{
            "id": "1", "name": TEMPLATE, "language": "ar", "status": "APPROVED",
            "category": "UTILITY", "components": [{"type": "BODY", "text": TEXT}],
        }]},
        "GET /oauth/access_token": {"access_token": RENEWED, "token_type": "bearer"},
        f"POST /{waba}/subscribed_apps": {"success": True},
        f"POST /{number}/register": {"success": True},
    }  # fmt: skip


@pytest.fixture
def line(asking: Asking, running: Running, monkeypatch: pytest.MonkeyPatch) -> Asking:
    """The worker's own tasks with a real number. Nothing is played but Meta."""
    world = with_number(asking).world
    del world.channel.places, world.channel.parse  # Back to the real format.
    assert world.uploads is not None and world.media is not None
    uploads, media = LocalUploads(world.uploads), LocalMediaStore(world.media)
    monkeypatch.setattr(channels, "CHANNELS", world.channels)
    monkeypatch.setattr(channels, "_credentials_for", world.credentials_for)
    monkeypatch.setattr(channels, "KeyRing", lambda: asking.keys)
    answer = partial(channels.answer_question, transport=lambda: asking.meta)
    monkeypatch.setattr(channels, "answer_question", answer)
    monkeypatch.setattr(channels, "LocalUploads", lambda: uploads)
    monkeypatch.setattr(channels, "LocalMediaStore", lambda: media)
    asking.answer(asking.ask())  # Meta knows the token, so that it can be renewed.
    return asking


def _arrives(line: Asking, kind: str, change: Callable[[dict[str, Any]], None]) -> None:
    """One of Meta's documented deliveries, with planted values, on the worker's whole way."""
    world = line.world
    body = example("messages" if kind != "failed" else "statuses", kind)
    (entry,) = body["entry"]
    value = entry["changes"][0]["value"]
    entry["id"], value["metadata"]["phone_number_id"] = line.to.waba_id, world.external_id
    change(value)
    event = world.record(body)
    channels.dispatch_channel_work.fn()
    for part in world.parts(event):
        channels.process_inbound_part.fn(world.tenant, part.id)
        assert world.part(event).process_error is None


def _from_a_person(value: dict[str, Any]) -> None:
    (person,), (item,) = value["contacts"], value["messages"]
    person["profile"]["name"] = NAME
    person["user_id"] = item["from_user_id"] = PERSON["wa_bsuid"]
    person["wa_id"] = item["from"] = PERSON["phone"].removeprefix("+")
    item["id"], item["timestamp"] = channel_rows.digits(), str(int(datetime.now(UTC).timestamp()))
    if "text" in item:
        item["text"]["body"] = TEXT
    else:
        item["document"].update(id="990077", caption=TEXT, filename=FILE, url=TEXT)


def _failed(value: dict[str, Any]) -> None:
    (item,) = value["statuses"]
    item["id"] = f"{NUMBER}.1"
    item["recipient_id"] = PERSON["phone"].removeprefix("+")
    item["errors"][0]["error_data"] = {"details": TEXT}


@pytest.mark.parametrize("trouble", TROUBLE)
def test_with_the_real_channel(line: Asking, lines: list[str], trouble: str) -> None:
    world, tenant, answers = line.world, line.tenant, _at_meta(line)
    for place, good in answers.items():
        method, path = place.split(" ")
        # A file's own server is asked only after Meta's good answer about the file.
        kept = TROUBLE[trouble] is None or path == "/990077"
        line.meta.on(method, path, good if kept else TROUBLE[trouble])

    _arrives(line, "text", _from_a_person)
    _arrives(line, "document", _from_a_person)
    template = world.template(components=[{"type": "BODY", "text": "{{1}}"}])
    for reply in (
        {}, {"kind": "template", "template": template, "params": {"body": [TEXT]}},
        {"kind": "media", "file": ("application/pdf", FILE, PDF)},
    ):  # fmt: skip
        outbound = world.reply(TEXT, **reply)
        if "file" in reply:
            channels.upload_reply_file.fn(tenant, outbound)
        channels.send_outbound.fn(tenant, outbound)
        # One that waits for its next try would hold those after it.
        world.rows(
            "UPDATE outbound_messages SET send_state = 'cancelled', finished_at = now()"
            " WHERE send_state = 'queued'"
        )
    file = int(world.one("SELECT id FROM message_attachments WHERE provider_media_id = '990077'"))
    for about in (answers["GET /990077"], TROUBLE[trouble]):
        if about is not None:
            line.meta.on("GET", "/990077", about)
            world.rows("UPDATE message_attachments SET claimed_at = now(), not_before = now()")
            channels.fetch_file.fn(tenant, file)
    _arrives(line, "failed", _failed)

    ends = datetime.now(UTC) + timedelta(days=5)
    world.rows("UPDATE channel_tokens SET expires_at = :at, never_ends = false", at=ends)
    for kind in ("templates", "renew", "subscribe", "register", "connection"):
        about = world.account if kind == "register" else None
        question = line.ask(kind) if kind == "renew" else line.add(kind, number=about)
        channels.ask_meta.fn(tenant, question)
        assert line.question(question).taken_at is not None, kind
        # The next one waits for one that ended without an answer.
        world.rows("UPDATE meta_questions SET taken_at = now() - interval '1 hour'")
    for task in (channels.vault_upkeep, channels.channel_upkeep, channels.tidy_files):
        task.fn()

    # Every address was really asked, and none of them, nothing sent with it, is in a line.
    calls = line.meta.calls
    assert {f"{c.method} {c.host if c.host == FILES else ''}{c.path}" for c in calls} >= set(
        answers
    )
    private = [TEMPLATE, FILE, RENEWED, "app secret", GRAPH, FILES, "appsecret_proof"]
    for call in calls:
        private += [call.path, *(value for value in call.query.values() if len(value) > 8)]
        private += [call.token] if call.token else []
    assert any(call.token and call.token != RENEWED for call in calls)
    for said in lines:
        assert not [word for word in private if word in said], said
        assert PIN not in said.split('"message": ')[1], said
    _check(lines)
    if trouble == "a broken client":
        _check(lines, "a channel failed", "question to Meta failed (RuntimeError)")


def test_a_task_that_breaks(
    line: Asking, lines: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """B6 for each task there is: whatever it was given or has read is not in its line."""

    def broken(*_: object) -> None:
        raise RuntimeError(f"{TEXT} {PERSON['phone']} https://{GRAPH}/{NUMBER}")

    for name in ("run_with_worker_connection", "run_with_worker_async_connection"):
        monkeypatch.setattr(channels, name, broken)
    monkeypatch.setattr(channels, "LocalUploads", broken)
    tasks = [task for task in vars(channels).values() if isinstance(task, dramatiq.Actor)]
    assert len(tasks) == 9
    for task in tasks:
        before = len(lines)
        task.fn(*range(1, task.fn.__code__.co_argcount + 1))
        assert lines[before:], task.actor_name
    assert all("failed (RuntimeError)" in said for said in lines)
    _check(lines)
