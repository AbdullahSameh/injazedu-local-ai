"""One delivery (CM-M1-A1; FR-1203…FR-1209, SC-1201; specs/020 contracts/messaging-core.md P, C).

Amended by PF-M4b (2026-12-28), 022 contracts/deliveries.md C: a delivery is processed in parts, one
per place, each with its own state and tries. The last section is new.
Amended by CM-M2 (2026-12-30), 023 contracts/receiving.md I, W: whose number it is, and news.
"""

from __future__ import annotations

import itertools
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from tests.communication.conftest import World, add_account
from tests.support import channel_rows
from tests.support.fake_channel import (
    business_of,
    deliveries,
    delivery,
    message,
    new_id,
    reaction,
    status,
)
from tests.support.runbook import statement

BAD_PERSON = {"martian": "x"}  # The database knows no such kind of address.


def _stored(world: World) -> dict[str, int]:
    return {
        table: world.count(table)
        for table in (
            "contacts", "contact_identities", "channel_threads", "conversations",
            "conversation_events", "messages", "message_attachments", "contact_consents",
            "message_status_events",
        )
    }  # fmt: skip


def test_a_first_message_makes_a_person_and_a_conversation(world: World) -> None:
    wrote = datetime.now(UTC) - timedelta(minutes=5)
    event = world.receive(message(world.person, "عندي مشكلة في الدخول", when=wrote, name="Sara"))

    row = world.rows("SELECT * FROM messages")[0]
    assert (row.direction, row.origin, row.kind) == ("in", "customer", "text")
    assert row.text == "عندي مشكلة في الدخول"
    assert abs(row.provider_ts - wrote) < timedelta(milliseconds=1)
    assert row.inbound_event_id == event
    assert world.one("SELECT display_name FROM contacts") == "Sara"
    identities = world.rows("SELECT kind, value FROM contact_identities ORDER BY id")
    assert {row.kind: row.value for row in identities} == world.person
    conversation = world.rows("SELECT * FROM conversations")[0]
    assert (conversation.status, conversation.opened_at) == ("open", row.provider_ts)
    assert world.one("SELECT last_inbound_at FROM channel_threads") == row.provider_ts
    events = world.rows("SELECT kind, actor_kind, payload FROM conversation_events ORDER BY id")
    assert [tuple(e) for e in events] == [
        ("opened", "customer", {}),
        ("message_received", "customer", {"message_id": row.id}),
    ]
    done = world.event(event)
    assert (done.state, done.parse_complete, done.parts_expected) == ("processed", True, 1)
    assert world.part(event).attempts == 1
    assert (done.process_error, done.body is not None) == (None, True)


@pytest.mark.parametrize("order", list(itertools.permutations(range(3))))
def test_every_kind_three_times_in_every_order(world: World, order: tuple[int, ...]) -> None:
    """A1, SC-1201: the same items in deliveries of their own, so only the items repeat."""
    first = message(world.person, "question", files=[{"provider_media_id": "f"}], id=new_id())
    stop = message(world.person, "stop all", id=new_id())
    items = [first, reaction(first["id"], "👍"), stop]
    world.receive(first)  # The reaction needs its message, whatever the order.
    for _ in range(3):
        for index in order:
            world.record(delivery(world.external_id, items[index], {"type": "echo"}))
            event = world.record(
                delivery(world.external_id, items[index], status(new_id(), "read"))
            )
            world.process(event)
    stored = _stored(world)
    assert stored["messages"] == 3
    assert stored["message_attachments"] == 1
    assert stored["contact_consents"] == 3
    assert (stored["contacts"], stored["conversations"]) == (1, 1)
    kinds = [row.kind for row in world.rows("SELECT kind FROM conversation_events")]
    assert (kinds.count("message_received"), kinds.count("opened")) == (2, 1)


def test_the_same_delivery_processed_again_changes_nothing(world: World) -> None:
    event = world.receive(message(world.person), message(world.person, "again"))
    before = _stored(world)
    for _ in range(3):
        world.rows(
            "UPDATE inbound_event_parts"
            " SET state = 'pending', processed_at = NULL, parse_complete = NULL"
        )
        world.process(event)
    assert _stored(world) == before
    world.process(event)  # Processed: not even a try.
    assert world.part(event).attempts == 4


def test_a_person_known_by_phone_keeps_both_addresses(world: World) -> None:
    phone, bsuid = {"phone": world.person["phone"]}, {"wa_bsuid": world.person["wa_bsuid"]}
    world.receive(message(phone))
    world.receive(message(world.person))
    world.receive(message(bsuid))
    assert _stored(world)["contacts"] == 1
    assert _stored(world)["contact_identities"] == 2
    assert (_stored(world)["channel_threads"], _stored(world)["conversations"]) == (1, 1)


def test_two_known_people_are_never_merged(world: World) -> None:
    """Core N6: the strongest address decides. Amended by CM-M2, 023 I2: the number goes with it."""
    world.receive(message({"phone": "1"}, "from the phone", name="Phone"))
    world.receive(message({"wa_bsuid": "SA.x"}, "from the id", name="Id"))
    world.receive(message({"wa_bsuid": "SA.x", "phone": "1"}, "from both", name="Id"))
    assert _stored(world)["contacts"] == 2
    owners = world.rows("""
        SELECT i.kind, c.display_name, i.retired_reason FROM contact_identities i
        JOIN contacts c ON c.id = i.contact_id ORDER BY i.id
    """)
    assert [tuple(row) for row in owners] == [
        ("phone", "Phone", "taken"), ("wa_bsuid", "Id", None), ("phone", "Id", None),
    ]  # fmt: skip
    thread = world.one("""
        SELECT c.display_name FROM messages m JOIN conversations v ON v.id = m.conversation_id
        JOIN channel_threads t ON t.id = v.thread_id
        JOIN contact_identities i ON i.id = t.contact_identity_id
        JOIN contacts c ON c.id = i.contact_id WHERE m.text = 'from both'
    """)
    assert thread == "Id"


def test_the_same_person_on_two_numbers_is_two_contacts(world: World) -> None:
    """Policy L2, as documented."""
    world.write()
    world.account, world.external_id = add_account(world.migrator, world.tenant)
    world.write()
    assert (_stored(world)["contacts"], _stored(world)["conversations"]) == (2, 2)


def test_a_new_name_replaces_the_old_and_no_name_changes_nothing(world: World) -> None:
    for name, shown in (("Sara", "Sara"), (None, "Sara"), ("Sara A.", "Sara A.")):
        world.write(name=name)
        assert world.one("SELECT display_name FROM contacts") == shown


# --- Time and order ---


def test_a_late_message_counts_by_its_own_time(world: World) -> None:
    world.write("newer")
    last = world.one("SELECT last_inbound_at FROM channel_threads")
    world.write("older", ago=timedelta(hours=5))
    assert world.one("SELECT last_inbound_at FROM channel_threads") == last
    texts = world.rows("SELECT text FROM messages ORDER BY provider_ts")
    assert [row.text for row in texts] == ["older", "newer"]


def test_a_time_in_the_future_counts_as_the_arrival(world: World) -> None:
    event = world.receive(message(world.person, when=datetime.now(UTC) + timedelta(days=3)))
    row = world.rows("SELECT provider_ts, received_at FROM messages")[0]
    assert row.provider_ts == row.received_at == world.event(event).received_at


def test_the_conversation_reopens_or_a_new_one_starts(world: World) -> None:
    world.write()
    first = world.conversation
    for hours, reopened in ((71, True), (73, False)):
        world.rows(
            "UPDATE conversations SET status = 'resolved',"
            " resolved_at = now() - make_interval(hours => :h) WHERE id = :c",
            h=hours, c=world.conversation,
        )  # fmt: skip
        world.write()
        assert (world.conversation == first) is reopened
    assert world.one("SELECT count(*) FROM conversations WHERE status = 'open'") == 1


def test_a_repeated_message_does_not_reopen_its_conversation(world: World) -> None:
    """C4. Without the look before everything else, a retry of the provider would."""
    item = message(world.person, "STOP")
    world.receive(item)
    world.rows("UPDATE conversations SET status = 'resolved', resolved_at = now()")
    before = _stored(world)
    event = world.receive(item, status(new_id(), "sent"))
    assert world.event(event).state == "processed"
    assert world.one("SELECT status FROM conversations") == "resolved"
    assert _stored(world) == {**before, "message_status_events": 1}


# --- All or nothing ---


def test_an_error_leaves_nothing_and_the_fifth_try_is_the_last(world: World) -> None:
    event = world.record(
        delivery(world.external_id, message(world.person), message(BAD_PERSON),
                 message(world.person, "third"))
    )  # fmt: skip
    for tries in range(1, 6):
        world.process(event)
        row = world.part(event)
        assert set(_stored(world).values()) == {0}
        assert (row.attempts, row.process_error) == (tries, "error")
        assert row.state == world.event(event).state == ("failed" if tries == 5 else "pending")
    world.process(event)
    assert world.part(event).attempts == 5
    assert world.event(event).process_error == "error"
    assert world.event(event).processed_at is None
    assert world.event(event).body is not None


def test_a_delivery_that_killed_the_worker_each_time_stops_too(world: World) -> None:
    """P1: five tries were counted and none came to its end."""
    event = world.record(delivery(world.external_id, message(world.person)))
    world.split()
    world.rows("UPDATE inbound_event_parts SET attempts = 5")
    world.process(event)
    row = world.part(event)
    assert (row.state, row.process_error, row.attempts) == ("failed", "error", 6)
    assert _stored(world)["messages"] == 0


def test_an_error_that_passes_is_forgotten(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    event = world.record(delivery(world.external_id, message(world.person)))
    world.split()
    with monkeypatch.context() as patch:
        patch.setattr(world.channel, "parse", lambda body: 1 / 0)
        world.process(event)
    assert world.part(event).process_error == "error"
    world.process(event)
    row = world.part(event)
    assert (row.state, row.process_error, row.attempts) == ("processed", None, 2)
    assert (world.event(event).state, world.event(event).process_error) == ("processed", None)


# --- Organisations and accounts ---


def test_a_delivery_in_the_wrong_organisation_is_refused(world: World, second: World) -> None:
    """P3, ISS-64, MTD-19: a forged pair of organisation and part."""
    event = world.record(delivery(second.external_id, message(world.person)))
    world.split()
    world.process_part(second.part(event).id)
    assert set(_stored(world).values()) == {0}
    assert (world.event(event).state, second.part(event).attempts) == ("pending", 0)
    second.process(event)
    assert world.event(event).state == "processed"
    assert world.one("SELECT DISTINCT tenant_id FROM messages") == second.tenant


def test_a_partly_unknown_delivery_can_be_processed_again(world: World) -> None:
    """P4, as 022 U3 says it: the next look finds the owner. No row is reset for it."""
    later = "77777"
    event = world.record(
        deliveries(
            delivery(world.external_id, message(world.person, "known")),
            delivery(later, message(world.person, "unknown")),
        )
    )
    world.process(event)
    assert world.one("SELECT text FROM messages") == "known"
    row = world.event(event)
    assert (row.state, row.process_error) == ("unroutable", "unknown_account")

    with world.migrator.begin() as conn:
        waba = channel_rows.add_waba(conn, world.tenant, waba_id=business_of(later))
        channel_rows.connect(conn, world.tenant, waba, world.meta_app)
        channel_rows.add_number(conn, world.tenant, waba, external_id=later)
    world.age("inbound_events", event, dispatched_at=3601)
    world.split()
    world.process(event)
    assert world.event(event).state == "processed"
    texts = world.rows("SELECT text FROM messages ORDER BY id")
    assert [row.text for row in texts] == ["known", "unknown"]


# --- Kinds ---


def test_a_reaction_stays_with_its_message_and_moves_nothing(world: World) -> None:
    """EC-14, C7."""
    number = world.write(ago=timedelta(hours=30))
    world.rows("UPDATE conversations SET status = 'resolved', resolved_at = now()")
    before = world.one("SELECT last_inbound_at FROM channel_threads")
    event = world.receive(reaction(number, "👍"))
    row = world.rows("SELECT * FROM messages WHERE kind = 'reaction'")[0]
    target = world.one("SELECT id FROM messages WHERE kind = 'text'")
    assert (row.text, row.reply_to_message_id) == ("👍", target)
    assert world.one("SELECT status FROM conversations") == "resolved"
    assert world.one("SELECT last_inbound_at FROM channel_threads") == before
    assert world.event(event).parse_complete

    # Taken back: a second row without a sign.
    world.receive(reaction(number, None))
    assert world.one("SELECT text FROM messages ORDER BY id DESC LIMIT 1") is None


def test_a_reaction_to_a_message_we_do_not_have(world: World) -> None:
    event = world.receive(reaction("unknown", "👍"))
    assert world.count("messages") == 0
    assert (world.event(event).state, world.event(event).parse_complete) == ("processed", False)


@pytest.mark.parametrize(
    "item",
    [
        {"type": "hologram"},
        {"type": "echo"},
        {"type": "postback"},
    ],
    ids=lambda item: item["type"],
)
def test_a_kind_for_later_keeps_its_delivery(world: World, item: dict[str, Any]) -> None:
    """FR-1205: such a body is never purged. What is known beside it is applied."""
    event = world.receive(message(world.person), item)
    assert world.count("messages") == 1
    assert (world.event(event).state, world.event(event).parse_complete) == ("processed", False)


def test_an_unknown_content_is_shown_as_unsupported(world: World) -> None:
    event = world.receive(message(world.person, "x", kind="hologram"))
    row = world.rows("SELECT * FROM messages")[0]
    assert (row.kind, row.text, row.unsupported_type) == ("unsupported", None, "hologram")
    assert not world.event(event).parse_complete
    assert world.one("SELECT status FROM conversations") == "open"


def test_files_wait_for_their_download(world: World) -> None:
    files = [
        {"provider_media_id": "m1", "mime_type": "image/png", "size_bytes": 9, "sha256": "ab",
         "name": "receipt.png"},
        {"provider_media_id": "m2"},
    ]  # fmt: skip
    event = world.receive(message(world.person, "a caption", kind="image", files=files))
    rows = world.rows("SELECT * FROM message_attachments ORDER BY id")
    assert [(row.provider_media_id, row.file_name) for row in rows] == [
        ("m1", "receipt.png"), ("m2", None),
    ]  # fmt: skip
    assert {(row.download_state, row.attempts, row.storage_key) for row in rows} == {
        ("pending", 0, None)
    }
    assert world.one("SELECT text FROM messages") == "a caption"
    assert world.event(event).parse_complete


def test_an_answer_to_a_message(world: World) -> None:
    number = world.write("first")
    complete = world.receive(message(world.person, "second", reply_to=number))
    unknown = world.receive(message(world.person, "third", reply_to="gone"))
    rows = world.rows("SELECT id, reply_to_message_id FROM messages ORDER BY id")
    assert [row.reply_to_message_id for row in rows] == [None, rows[0].id, None]
    # The body is the only place that still names the message we do not have.
    assert world.event(complete).parse_complete
    assert not world.event(unknown).parse_complete


def test_messages_that_cannot_be_read_are_counted_and_said(
    world: World, second: World, caplog: pytest.LogCaptureFixture
) -> None:
    """023 P9: nobody sees them in a conversation, so System health says it. Each place its own."""
    lost = {"type": "lost"}
    event = world.record(deliveries(
        delivery(world.external_id, message(world.person), lost, lost),
        delivery(second.external_id, message(second.person)),
    ))  # fmt: skip
    with caplog.at_level("WARNING"):
        for tenant, part in world.dispatch()[0]:
            world.process_part(part, tenant=tenant)
    rows = world.rows(
        "SELECT tenant_id, state, parse_complete, unreadable_messages FROM inbound_event_parts"
        " WHERE event_id = :e ORDER BY tenant_id", e=event,
    )  # fmt: skip
    assert [tuple(row) for row in rows] == [
        (world.tenant, "processed", False, 2), (second.tenant, "processed", False, 0),
    ]  # fmt: skip
    assert world.count("messages") == 2
    (said,) = [record for record in caplog.records if "could not be read" in record.message]
    assert (said.tenant_id, said.row_count) == (world.tenant, 2)  # type: ignore[attr-defined]


def test_the_runbook_reads_messages_again(world: World) -> None:
    """§7 there: what failed or could not be read, once the code can. Nothing arrives twice."""
    first = world.record(delivery(world.external_id, message(world.person), {"type": "lost"}))
    ((_, part),) = world.dispatch()[0]
    world.process_part(part)
    second = world.record(delivery(world.external_id, message(world.person)))
    world.dispatch()
    world.rows(
        "UPDATE inbound_event_parts SET state = 'failed', process_error = 'error', attempts = 5"
        " WHERE event_id = :e", e=second,
    )  # fmt: skip
    world.rows("SELECT settle_inbound_event(:e)", e=second)
    assert world.one("SELECT state FROM inbound_events WHERE id = :e", e=second) == "failed"
    with world.migrator.begin() as conn:
        assert conn.execute(text(statement("UPDATE inbound_event_parts"))).rowcount == 2
    parts = world.dispatch()[0]
    assert len(parts) == 2
    for _, part in parts:
        world.process_part(part)
    assert world.count("messages") == 2
    states = world.rows("SELECT id, state FROM inbound_events ORDER BY id")
    assert [tuple(row) for row in states] == [(first, "processed"), (second, "processed")]


@pytest.mark.parametrize(
    "content", ["", None, "مرحبا 👋\nline two", "नमस्ते", "a\u0000b", "x" * 70_000]
)
def test_any_text_is_stored(world: World, content: str | None) -> None:
    world.write(content)
    stored = world.one("SELECT text FROM messages")
    assert stored == (content.replace("\u0000", "") if content else content)


# --- News (CM-M2, 023 W; FR-1529) ---


def _asked(world: World) -> dict[tuple[int, str], bool]:
    """The job's questions: for which connection, about what, and whether each is still open."""
    rows = world.rows("SELECT * FROM meta_questions WHERE asked_by_user_id IS NULL ORDER BY id")
    return {(row.connection_id, row.kind): row.answered_at is None for row in rows}


def _connection(world: World) -> int:
    """The number's one connection, which gets a token here."""
    with world.migrator.begin() as conn:
        token = channel_rows.add_token(conn, world.tenant, world.meta_app)
    return int(
        world.one(
            """
            UPDATE whatsapp_connections c SET token_id = :token FROM channel_accounts n
            WHERE n.id = :a AND c.whatsapp_account_id = n.whatsapp_account_id RETURNING c.id
            """,
            a=world.account, token=token,
        )
    )  # fmt: skip


@pytest.mark.parametrize(
    ("news", "about"),
    [("account_update", "connection"), ("quality_update", "connection"),
     ("template_status", "templates")],
)  # fmt: skip
@pytest.mark.parametrize("with_number", [True, False])
def test_news_is_only_a_reason_to_ask(
    world: World, news: str, about: str, with_number: bool
) -> None:
    """W2: the delivery is fully read, and nothing else has changed."""
    connection = _connection(world)
    before = world.rows("SELECT * FROM whatsapp_accounts")
    item = {"type": news}
    if with_number:
        event = world.receive(item, item)
    else:
        event = world.record(delivery(None, item, item, business=business_of(world.external_id)))
        world.process(event)
    assert _asked(world) == {(connection, about): True}
    assert (world.event(event).state, world.event(event).parse_complete) == ("processed", True)
    assert world.rows("SELECT * FROM whatsapp_accounts") == before
    assert set(_stored(world).values()) == {0}


def test_news_asks_through_the_app_that_signed_it_and_nobody_else(
    world: World, second: World
) -> None:
    """W2: during a move there are two connections, and one has another app."""
    connection, _ = _connection(world), _connection(second)
    account = world.one(
        "SELECT whatsapp_account_id FROM channel_accounts WHERE id = :a", a=world.account
    )
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, world.tenant)
        token = channel_rows.add_token(conn, world.tenant, app)
        moved = channel_rows.connect(
            conn, world.tenant, account, app, token=token, for_sending=False
        )
    world.receive({"type": "account_update"})
    assert _asked(world) == {(connection, "connection"): True}
    event = world.record(delivery(world.external_id, {"type": "template_status"}), meta_app=app)
    world.process(event)
    assert _asked(world) == {(connection, "connection"): True, (moved, "templates"): True}


def test_a_flood_of_news_asks_once_a_minute(world: World) -> None:
    """Q5 of asking-meta."""
    connection = _connection(world)
    world.receive({"type": "account_update"})
    world.rows("UPDATE meta_questions SET taken_at = now(), answered_at = now(), code = 'ok'")
    for _ in range(3):
        world.receive({"type": "account_update"}, message(world.person))
    assert _asked(world) == {(connection, "connection"): True}
    pause = world.one("SELECT extract(epoch FROM not_before - now()) FROM meta_questions")
    assert 50 < pause <= 60


def test_news_of_an_account_without_a_token_asks_nobody(world: World) -> None:
    event = world.receive({"type": "account_update"})
    assert _asked(world) == {} and world.event(event).parse_complete
