"""No text, name, address, provider's number or error text in any log line (CM-M1-A6; FR-1234,
SC-1206; specs/020 contracts/messaging-core.md B4, B6, N2).
Amended by PF-M4b (2026-12-28): a delivery is processed in parts (022 deliveries C)."""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator

import pytest
from app.application.communication import dispatch as dispatch_module
from app.application.communication import sending
from app.application.platform.tenancy import TenantSubjectMismatch
from app.domain.communication.events import Rejected, Unknown
from app.infrastructure.logging import JsonFormatter
from app.workers.tasks import channels

from tests.communication.conftest import World
from tests.communication.test_recovery import NAMESPACE, Running, _finished, _until
from tests.communication.test_recovery import running as running
from tests.support.fake_channel import delivery, message, status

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
def lines(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Every logger's lines as production writes them, tracebacks included."""
    handler, root = Lines(), logging.getLogger()
    monkeypatch.setattr(root, "level", logging.INFO)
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
