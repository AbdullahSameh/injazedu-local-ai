"""CM-M2 T1548 (FR-1537, FR-1538, SC-1505; specs/023 contracts/sending.md O1, O2, U, N1): the file
of a reply goes to the provider first, and the message follows."""

from __future__ import annotations

import asyncio
import hashlib
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from app.application.communication import reply_files as module
from app.application.communication import rules
from app.application.communication.dispatch import DueReply
from app.application.platform.tenancy import TenantSubjectMismatch
from app.domain.communication.events import Rejected, Uploaded
from app.domain.platform.tenancy import TenantId
from app.infrastructure.media_store import LocalMediaStore, LocalUploads
from sqlalchemy.exc import OperationalError

from tests.communication.conftest import PNG, World

PDF = ("application/pdf", "plan.pdf", b"%PDF-1.7 a plan")
BUSY = Rejected("131016", True, True)
TOO_FAST = Rejected("130429", True, True, retry_after_s=30, waits="THROUGHPUT")


@pytest.fixture
def talk(world: World) -> World:
    world.write()
    return world


def _in_uploads(world: World) -> list[Path]:
    assert world.uploads is not None
    return [path for path in world.uploads.rglob("*") if path.is_file()]


def _in_store(world: World) -> list[bytes]:
    assert world.media is not None
    return [path.read_bytes() for path in world.media.rglob("*") if path.is_file()]


def _ready_again(world: World, reply: int) -> None:
    world.rows("UPDATE outbound_messages SET not_before = now() WHERE id = :o", o=reply)


def _uploads_handed_out(world: World) -> list[int]:
    before = len(world.handed_uploads)
    world.dispatch()
    return [reply for _, reply in world.handed_uploads[before:]]


def test_a_file_and_then_its_message(talk: World) -> None:
    """O1, U1, U2, U5."""
    reply = talk.reply("Here is the plan", kind="media", file=PDF)
    assert len(_in_uploads(talk)) == 1
    parts, replies = talk.dispatch()
    assert (parts, replies, talk.handed_uploads) == ([], [], [(1, reply)])

    assert talk.upload(reply) == [DueReply(reply)]
    assert talk.channel.uploads == [PDF[2]] and talk.channel.calls == []
    # It is in the media store now, under the key that the panel wrote.
    assert (_in_uploads(talk), _in_store(talk)) == ([], [PDF[2]])
    row = talk.outbound(reply)
    assert (row.send_state, row.attempts, row.upload_claimed_at) == ("queued", 0, None)
    assert row.provider_media_id and row.media_storage_key.startswith("tenants/1/media/")

    talk.send(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.attempts) == ("accepted", 1)
    (request,) = talk.channel.calls
    assert request.text == "Here is the plan" and request.file is not None
    file = request.file
    assert (file.mime_type, file.name) == PDF[:2]
    assert file.provider_media_id == row.provider_media_id
    # O2: the rules were asked twice.
    assert talk.one("SELECT count(*) FROM policy_decisions WHERE verdict = 'allow'") == 2


def test_the_message_does_not_leave_before_its_file(talk: World) -> None:
    reply = talk.reply(None, kind="media")
    talk.send(reply)
    assert talk.outbound(reply).send_state == "queued" and talk.channel.calls == []
    assert talk.count("policy_decisions") == 0


def test_a_text_has_no_upload(talk: World) -> None:
    reply = talk.reply()
    talk.upload(reply)
    assert talk.channel.uploads == [] and talk.outbound(reply).attempts == 0


def test_a_templates_picture(talk: World) -> None:
    parts = [{"type": "HEADER", "format": "IMAGE"}, {"type": "BODY", "text": "Hello."}]
    picture = ("image/png", "a.png", PNG)
    template = talk.template(components=parts)
    reply = talk.reply(kind="template", template=template, file=picture)
    talk.upload(reply)
    talk.send(reply)
    (request,) = talk.channel.calls
    assert request.template is not None and request.file is not None
    # And one that goes with the wrong kind does not even start.
    wrong = talk.reply(kind="template", template=template, file=PDF)
    talk.upload(wrong)
    assert talk.outbound(wrong).error_code == "TEMPLATE_VALID"
    assert len(talk.channel.uploads) == 1


# --- N1: no upload without an `allow` ---


def test_a_refused_reply_uploads_nothing(talk: World) -> None:
    reply = talk.reply(None, kind="media")
    talk.rows("UPDATE channel_accounts SET sending_enabled = false")
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code, row.attempts) == ("blocked", "ACCOUNT", 0)
    assert talk.channel.uploads == [] and len(_in_uploads(talk)) == 1


def test_a_suspended_organisation_uploads_nothing(second: World) -> None:
    """O6."""
    second.write()
    reply = second.reply(kind="media", file=PDF)
    second.dispatch()
    second.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    assert second.upload(reply) == []
    assert second.channel.uploads == []
    row = second.outbound(reply)
    assert (row.send_state, row.attempts, row.upload_claimed_at) == ("queued", 0, None)


def test_an_upload_whose_outcome_is_stored_at_the_second_try(
    talk: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """U5: as for a reply. Otherwise it would hold one of the organisation's two places."""
    reply = talk.reply(kind="media", file=PDF)
    settle, tries = module._settle, []

    def fails_once(*args: Any) -> None:
        tries.append(1)
        if len(tries) == 1:
            raise OperationalError("COMMIT", {}, ConnectionError())
        settle(*args)

    monkeypatch.setattr(module, "_settle", fails_once)
    assert talk.upload(reply) == [DueReply(reply)]
    assert len(tries) == 2 and len(talk.channel.uploads) == 1


def test_the_rules_are_asked_again_after_the_upload(talk: World) -> None:
    """D-CM-55: a stop that comes while the file is on its way."""
    reply = talk.reply(None, kind="media")
    talk.upload(reply)
    talk.write("stop all")
    talk.send(reply)
    assert (talk.outbound(reply).send_state, talk.channel.calls) == ("blocked", [])


def test_an_upload_that_has_to_wait(talk: World) -> None:
    """D1 for uploads: the rule, and Meta's answer."""
    talk.channel.upload_outcomes = [TOO_FAST]
    reply = talk.reply(None, kind="media")
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.waiting_rule, row.attempts) == ("queued", "THROUGHPUT", 0)
    assert (row.upload_claimed_at, row.dispatched_at) == (None, None)
    assert _uploads_handed_out(talk) == []
    _ready_again(talk, reply)
    assert _uploads_handed_out(talk) == [reply]
    assert talk.upload(reply) == [DueReply(reply)]
    assert talk.outbound(reply).waiting_rule is None


# --- U2, U3: the file itself ---


@pytest.mark.parametrize(
    "file",
    [
        ("application/pdf", "plan.pdf", b"MZ\x90 a program"),
        ("application/pdf", "plan.exe", b"%PDF-1.7"),
        ("video/mp4", "film.mp4", b"\0\0\0\x18ftypmp42"),
        ("text/plain", "a.txt", b"zero\0"),
        ("image/png", "big.png", PNG + b"x" * (5 * 1024 * 1024)),
    ],
    ids=["a program", "its ending", "a video", "a zero byte", "too large"],
)
def test_a_file_that_is_not_allowed(talk: World, file: tuple[str, str, bytes]) -> None:
    """The panel has looked before. This is for one that says it did."""
    reply = talk.reply(None, kind="media", file=file)
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code) == ("rejected", "file_not_allowed")
    assert talk.channel.uploads == [] and row.finished_at is not None


def _gone(path: Path) -> None:
    path.unlink()


def _changed(path: Path) -> None:
    path.write_bytes(b"%PDF-1.7 b plan")


def _longer(path: Path) -> None:
    path.write_bytes(path.read_bytes() + b"!")


@pytest.mark.parametrize("change", [_gone, _changed, _longer])
def test_a_file_that_is_gone_or_another_one(talk: World, change: Callable[[Path], None]) -> None:
    reply = talk.reply(None, kind="media", file=PDF)
    change(_in_uploads(talk)[0])
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code) == ("rejected", "file_missing")
    assert talk.channel.uploads == [] and _in_store(talk) == []


def test_a_link_in_place_of_a_file(talk: World, tmp_path: Path) -> None:
    """The panel writes that folder, and `ai-media` has more in reach than the panel."""
    reply = talk.reply(None, kind="media", file=PDF)
    (path,) = _in_uploads(talk)
    (tmp_path / "secret").write_bytes(PDF[2])
    path.unlink()
    path.symlink_to(tmp_path / "secret")
    talk.upload(reply)
    assert talk.channel.uploads == [] and _in_store(talk) == []


def test_a_linked_folder_and_a_pipe(tmp_path: Path) -> None:
    """D5. Neither is followed, read, waited for or tidied."""
    uploads, one = LocalUploads(tmp_path / "uploads"), TenantId(1)
    name = hashlib.sha256(b"theirs").hexdigest()
    old = tmp_path / "elsewhere" / name
    old.parent.mkdir()
    old.write_bytes(b"theirs")
    os.utime(old, (0, 0))
    (tmp_path / "uploads").mkdir()
    (tmp_path / "uploads" / "1").symlink_to(old.parent)
    with pytest.raises(FileNotFoundError):
        uploads.open(one, name)
    uploads.remove(one, name)
    assert uploads.tidy() == 0 and old.exists()
    (tmp_path / "uploads" / "1").unlink()
    (tmp_path / "uploads" / "1").mkdir()
    os.mkfifo(tmp_path / "uploads" / "1" / name)
    with pytest.raises(FileNotFoundError):  # And it does not wait for somebody to write.
        uploads.open(one, name)


def test_the_same_file_again(talk: World) -> None:
    """U2: the store has it already, and nothing is read from the panel's folder."""
    first = talk.reply(None, kind="media", file=PDF)
    talk.upload(first)
    talk.send(first)
    second = talk.reply(None, kind="media", file=PDF)
    (left,) = _in_uploads(talk)
    left.unlink()
    talk.upload(second)
    talk.send(second)
    assert [talk.outbound(each).send_state for each in (first, second)] == ["accepted"] * 2
    assert len(_in_store(talk)) == 1 and talk.channel.uploads == [PDF[2]] * 2


def test_the_disk_is_full(talk: World, monkeypatch: pytest.MonkeyPatch) -> None:
    async def full(*_: Any, **__: Any) -> None:
        raise OSError(28, "No space left on device")

    reply = talk.reply(None, kind="media", file=PDF)
    monkeypatch.setattr(LocalMediaStore, "put", full)
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code, row.attempts) == ("queued", "error", 1)
    assert len(_in_uploads(talk)) == 1
    monkeypatch.undo()
    _ready_again(talk, reply)
    assert talk.upload(reply) == [DueReply(reply)]


def test_the_disk_is_nearly_full(talk: World, monkeypatch: pytest.MonkeyPatch) -> None:
    """U2. It is the database's disk too. A file that is in the store already still leaves."""
    first = talk.reply(None, kind="media", file=PDF)
    talk.upload(first)
    talk.send(first)
    monkeypatch.setattr(LocalMediaStore, "has_room", lambda _: False)
    again = talk.reply(None, kind="media", file=PDF)
    talk.upload(again)
    talk.send(again)
    assert talk.outbound(again).send_state == "accepted"
    reply = talk.reply(None, kind="media", file=("image/png", "a.png", PNG))
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code, row.attempts) == ("queued", "disk_full", 1)
    assert talk.one("SELECT max(not_before) > now() + interval '4 minutes' FROM outbound_messages")
    assert len(_in_store(talk)) == 1
    monkeypatch.undo()
    _ready_again(talk, reply)
    assert talk.upload(reply) == [DueReply(reply)]


# --- U5: a failed upload ---


@pytest.mark.parametrize("trouble", [BUSY, RuntimeError("the line to +966500000000 broke")])
def test_a_failed_upload_is_tried_again(talk: World, trouble: Any) -> None:
    """Nothing was sent, so it follows 020's pauses and its five tries."""
    talk.channel.upload_outcomes = [trouble] * 5
    reply = talk.reply(None, kind="media")
    for number, pause in enumerate((10, 30, 60, 120), start=1):
        talk.upload(reply)
        row = talk.outbound(reply)
        assert (row.send_state, row.attempts, row.upload_claimed_at) == ("queued", number, None)
        waits = talk.one("SELECT extract(epoch FROM not_before - now()) FROM outbound_messages")
        assert pause - 3 < waits <= pause
        _ready_again(talk, reply)
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.attempts) == ("rejected", 5) and talk.channel.calls == []


def test_the_message_has_all_its_tries(talk: World) -> None:
    """U5: they start again after a good upload."""
    talk.channel.upload_outcomes = [BUSY] * 4 + [Uploaded("900")]
    talk.channel.outcomes = [BUSY] * 4
    reply = talk.reply(None, kind="media")
    for _ in range(5):
        talk.upload(reply)
        _ready_again(talk, reply)
    for _ in range(5):
        talk.send(reply)
        _ready_again(talk, reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.attempts, row.provider_media_id) == ("accepted", 5, "900")


def test_a_final_refusal(talk: World) -> None:
    talk.channel.upload_outcomes = [Rejected("131053", False, True)]
    reply, following = talk.reply(None, kind="media"), talk.reply("and a text")
    assert talk.upload(reply) == [DueReply(following)]
    assert talk.outbound(reply).error_code == "131053"


def test_no_token_and_no_call(talk: World) -> None:
    def none(*_: Any) -> Any:
        raise RuntimeError("no token")

    talk.credentials_for = none
    reply = talk.reply(None, kind="media")
    talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.error_code) == ("queued", "no_secret")
    assert talk.channel.uploads == []


# --- U4 and O3: once at a time, and in order ---


async def test_two_workers_upload_once(talk: World) -> None:
    reply = talk.reply(None, kind="media")
    await asyncio.gather(*(asyncio.to_thread(talk.upload, reply) for _ in range(4)))
    assert len(talk.channel.uploads) == 1
    assert talk.outbound(reply).provider_media_id is not None


class Killed(BaseException):
    """What a stopped process looks like to the code."""


@pytest.mark.parametrize("step", ["_uploaded", "_settle", "_stored", "_allowed"])
def test_a_death_while_uploading(
    talk: World, monkeypatch: pytest.MonkeyPatch, step: str
) -> None:
    """The reply is claimed for eleven minutes. Then somebody else uploads it, which does no harm if
    the first upload had arrived."""

    def die(*_: Any) -> None:
        raise Killed

    reply = talk.reply(None, kind="media")
    talk.dispatch()
    with monkeypatch.context() as patch:
        patch.setattr(module, step, die)
        with pytest.raises(Killed):
            talk.upload(reply)
    row = talk.outbound(reply)
    assert (row.send_state, row.attempts, row.provider_media_id) == ("queued", 1, None)
    talk.age("outbound_messages", reply, dispatched_at=300)
    assert _uploads_handed_out(talk) == []
    talk.age("outbound_messages", reply, dispatched_at=400, upload_claimed_at=661)
    assert _uploads_handed_out(talk) == [reply]
    assert talk.upload(reply) == [DueReply(reply)]


def test_a_death_before_it_is_taken(talk: World, monkeypatch: pytest.MonkeyPatch) -> None:
    def die(*_: Any) -> None:
        raise Killed

    reply = talk.reply(None, kind="media")
    with monkeypatch.context() as patch:
        patch.setattr(rules, "_record", die)
        with pytest.raises(Killed):
            talk.upload(reply)
    assert (talk.outbound(reply).attempts, talk.count("policy_decisions")) == (0, 0)
    assert talk.upload(reply) == [DueReply(reply)]


def test_an_upload_holds_what_was_written_after_it(talk: World) -> None:
    """O3."""
    first, second = talk.reply(None, kind="media"), talk.reply("and a text")
    assert (_uploads_handed_out(talk), talk.dispatch()[1]) == ([first], [])
    talk.send(second)
    assert talk.channel.calls == []
    assert talk.upload(first) == [DueReply(first)]
    assert talk.send(first) == second


def test_an_upload_that_the_queue_kept_too_long(talk: World) -> None:
    """Handed out twice, and the first one is still at it."""
    reply = talk.reply(None, kind="media")
    talk.rows("UPDATE outbound_messages SET upload_claimed_at = now(), attempts = 1")
    assert talk.upload(reply) == [] and talk.channel.uploads == []


def test_two_uploads_of_an_organisation_at_a_time(world: World, second: World) -> None:
    """O5. Texts do not wait for them."""
    replies = []
    for number in range(4):
        world.person = {"wa_bsuid": f"SA.upload{number}"}
        world.write()
        replies.append(world.reply(None, kind="media"))
    world.person = {"wa_bsuid": "SA.text"}
    world.write()
    answer = world.reply("a text")
    second.write()
    theirs = second.reply(None, kind="media")
    assert world.dispatch()[1] == [(1, answer)]
    assert world.handed_uploads == [(1, replies[0]), (1, replies[1]), (second.tenant, theirs)]
    assert _uploads_handed_out(world) == []
    # A long one still counts after its minute on the list.
    world.rows("UPDATE outbound_messages SET upload_claimed_at = now() WHERE id = :o", o=replies[0])
    for reply in replies[:2]:
        world.age("outbound_messages", reply, dispatched_at=61)
    assert _uploads_handed_out(world) == [replies[1]]


def test_another_organisations_file(world: World, second: World) -> None:
    second.write()
    theirs = second.reply(None, kind="media")
    with pytest.raises(TenantSubjectMismatch):
        world.upload(theirs)
    assert second.outbound(theirs).attempts == 0


# --- F9: what nobody took ---


def test_old_files_are_removed(tmp_path: Path) -> None:
    """A reply may wait a day for its turn, so its file stays for two."""
    uploads = LocalUploads(tmp_path)
    (tmp_path / "1").mkdir()
    names = {hours: hashlib.sha256(str(hours).encode()).hexdigest() for hours in (0, 25, 47, 49)}
    for hours, name in names.items():
        path = tmp_path / "1" / name
        path.write_bytes(b"x")
        then = time.time() - hours * 3600
        os.utime(path, (then, then))
    assert uploads.tidy() == 1
    left = {path.name for path in (tmp_path / "1").iterdir()}
    assert left == {names[hours] for hours in (0, 25, 47)}


@pytest.mark.parametrize("name", ["../../etc/passwd", "", "A" * 64, "0" * 63, "0" * 64 + "\n"])
def test_a_name_that_is_no_hash(tmp_path: Path, name: str) -> None:
    with pytest.raises(ValueError):
        LocalUploads(tmp_path).open(TenantId(1), name)
