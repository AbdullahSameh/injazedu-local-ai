"""The lines Messaging and Channel files of System health (FR-1235; specs/020
contracts/messaging-core.md H2, H3).

Amended by CM-M2 (2026-12-30), 023 FR-1551, D-CM-50: Meta says when a token ends, to the second. And
T1562 (Panel S1, S3, S4): what Meta blocks, a wrong app secret, a limit, and the files.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import pytest
from app.application.communication.health import (
    FileCounts,
    MessagingCounts,
    check,
    check_files,
    count,
    count_files,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from tests.communication.conftest import ONE, World, role_url
from tests.support import channel_rows
from tests.support.fake_channel import delivery, message


def _count(world: World) -> MessagingCounts:
    with world.app.connect() as conn:
        return count(conn)


def test_an_empty_system_is_quiet(world: World) -> None:
    assert _count(world) == MessagingCounts()
    assert not _count(world).needs_attention


@pytest.mark.parametrize(("seconds", "attention"), [(60, False), (118, False), (125, True)])
def test_a_waiting_delivery(world: World, seconds: int, attention: bool) -> None:
    event = world.record(delivery(world.external_id, message(world.person)))
    world.age("inbound_events", event, received_at=seconds)
    found = _count(world)
    assert found.events_waiting == 1
    assert seconds <= found.events_oldest_s <= seconds + 2
    assert found.needs_attention is attention


@pytest.mark.parametrize(
    ("state", "error", "field"),
    [("failed", "error", "events_failed"), ("unroutable", "unknown_account", "events_unroutable")],
)
def test_a_delivery_that_needs_somebody(world: World, state: str, error: str, field: str) -> None:
    world.record(delivery("nobody"))
    world.rows("UPDATE inbound_events SET state = :s, process_error = :e", s=state, e=error)
    found = _count(world)
    assert found == MessagingCounts(**{field: 1})
    assert found.needs_attention


def test_an_unowned_delivery_counts_for_seven_days(world: World) -> None:
    """022 U4. Also while another place of it is still being processed."""
    event = world.record(delivery("nobody"))
    world.split()
    assert _count(world) == MessagingCounts(events_unroutable=1)
    world.age("inbound_events", event, received_at=6.9 * 86400)
    assert _count(world).events_unroutable == 1
    world.age("inbound_events", event, received_at=0.2 * 86400)
    assert _count(world) == MessagingCounts()
    world.rows(
        "UPDATE inbound_events SET state = 'pending', process_error = NULL, received_at = now()"
    )
    assert _count(world).events_unroutable == 1


def test_a_failed_delivery_counts_for_seven_days(world: World) -> None:
    """022 U4: nobody can clear it, and whoever has an app of their own can cause it (review R9)."""
    event = world.record(delivery("nobody"))
    world.rows("UPDATE inbound_events SET state = 'failed', process_error = 'bad_body'")
    assert _count(world) == MessagingCounts(events_failed=1)
    world.age("inbound_events", event, received_at=7.1 * 86400)
    assert _count(world) == MessagingCounts()


def _access_token(world: World, ends: int | None, *, used: bool = True, tenant: int = ONE) -> int:
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, tenant)
        token = channel_rows.add_token(conn, tenant, app)
        secret = channel_rows.add_secret(conn, "access_token", "t", token=token, tenant=tenant)
        if used:
            waba = channel_rows.add_waba(conn, tenant)
            channel_rows.connect(conn, tenant, waba, app, token=token)
    world.rows(
        "UPDATE channel_tokens SET checked_secret_id = :s, checked_at = now(),"
        " expires_at = now() + make_interval(days => CAST(:ends AS integer)) WHERE id = :k",
        s=secret, k=token, ends=ends,
    )  # fmt: skip
    return secret


@pytest.mark.parametrize(
    ("ends", "counts"), [(15, 0), (14, 1), (0, 1), (-1, 1), (None, 0)]
)
def test_an_access_token_that_ends(world: World, ends: int | None, counts: int) -> None:
    """022 H3, FR-1421. A value that was entered since the answer is not known to end."""
    secret = _access_token(world, ends)
    found = _count(world)
    assert found == MessagingCounts(tokens_ending=counts)
    assert found.needs_attention is bool(counts)
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, secret)
    assert _count(world) == MessagingCounts()


def test_tokens_of_every_organisation_that_an_account_uses(world: World, second: World) -> None:
    _access_token(world, 3)
    _access_token(world, 3, tenant=second.tenant)
    _access_token(world, 3, used=False)
    assert _count(world) == MessagingCounts(tokens_ending=2)
    world.rows("UPDATE whatsapp_connections SET ended_at = now() WHERE tenant_id = 1")
    assert _count(world) == MessagingCounts(tokens_ending=1)


def test_a_secret_that_its_service_cannot_open(world: World) -> None:
    """022 H3: a secret counts once, whoever cannot open it, and only while it is in use."""
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, ONE)
        secret = channel_rows.add_secret(conn, "app_secret", "value", app=app, tenant=ONE)

    def check(reader: str, opens: bool) -> None:
        world.rows(
            "INSERT INTO vault_checks VALUES (:s, :r, :o, now())"
            " ON CONFLICT (secret_id, reader) DO UPDATE SET opens = excluded.opens",
            s=secret, r=reader, o=opens,
        )  # fmt: skip

    check("ingress", True)
    check("worker", True)
    assert _count(world) == MessagingCounts()
    check("ingress", False)
    check("worker", False)
    found = _count(world)
    assert found == MessagingCounts(secrets_unreadable=1) and found.needs_attention
    world.rows("UPDATE vault_secrets SET valid_until = now() + interval '1 day'")
    assert _count(world).secrets_unreadable == 1
    world.rows("UPDATE vault_secrets SET valid_until = now()")
    assert _count(world).secrets_unreadable == 0


def test_a_processed_delivery_is_not_counted(world: World) -> None:
    world.write()
    assert _count(world) == MessagingCounts()


def test_replies_of_every_organisation(world: World, second: World) -> None:
    """H3: each in its own context."""
    for each in (world, second):
        each.write()
        reply = each.reply()
        each.age("outbound_messages", reply, not_before=130)
    found = _count(world)
    assert found.sends_waiting == 2
    assert 130 <= found.sends_oldest_s <= 133
    assert found.needs_attention


def test_a_reply_for_later_is_not_waiting(world: World) -> None:
    world.write()
    world.age("outbound_messages", world.reply(), not_before=-60)
    assert _count(world) == MessagingCounts()


@pytest.mark.parametrize(("hours", "seen"), [(1, True), (23.9, True), (24.1, False)])
def test_a_reply_that_was_not_confirmed(world: World, hours: float, seen: bool) -> None:
    world.write()
    reply = world.reply()
    world.rows(
        "UPDATE outbound_messages SET send_state = 'unknown', finished_at = now() WHERE id = :o",
        o=reply,
    )
    world.age("outbound_messages", reply, finished_at=hours * 3600)
    found = _count(world)
    assert (found.sends_unconfirmed, found.needs_attention) == (int(seen), seen)


# --- CM-M2: what Meta says (023 Panel S3, S4) ---


def _lost(world: World, reason: str, *, tenant: int = ONE, app: int = 0, **how: bool) -> int:
    """An account that Meta blocks for this reason. Returns its connection."""
    with world.migrator.begin() as conn:
        waba = channel_rows.add_waba(conn, tenant, confirmed=how.get("confirmed", True))
        app = app or channel_rows.add_app(conn, tenant)
        connection = channel_rows.connect(
            conn, tenant, waba, app, for_sending=how.get("for_sending", True)
        )
        channel_rows.insert(
            conn, "meta_connection_state", tenant_id=tenant, connection_id=connection,
            tried_code=reason, blocked_reason=reason, blocked_since=datetime.now(UTC),
        )  # fmt: skip
    return connection


def test_a_blocked_account(world: World, second: World) -> None:
    connection = _lost(world, "token_invalid")
    _lost(world, "account_disabled", tenant=second.tenant)
    found = _count(world)
    assert found == MessagingCounts(accounts_blocked=2) and found.needs_attention
    world.rows("UPDATE whatsapp_connections SET ended_at = now() WHERE id = :c", c=connection)
    assert _count(world) == MessagingCounts(accounts_blocked=1)
    world.rows("UPDATE whatsapp_accounts SET suspended_at = now() WHERE tenant_id <> 1")
    assert _count(world) == MessagingCounts()


@pytest.mark.parametrize("how", ["confirmed", "for_sending"])
def test_what_blocks_no_account(world: World, how: str) -> None:
    """023 B4, B6: one that is not connected yet, and a connection that no reply goes through."""
    _lost(world, "token_invalid", **{how: False})
    assert _count(world) == MessagingCounts()


def _signatures(world: World, app: int, **status: Any) -> None:
    """How the public service sees an address of this app. Ages in seconds."""
    seen = {"wrong": 10, "last": 3700, "checked": 0, "receiving": True, **status}
    with world.migrator.begin() as conn:
        address = channel_rows.add_address(conn, app, receiving=seen["receiving"])[0]
    world.rows(
        "INSERT INTO webhook_address_status (address_id, signatures_refused_1h, last_delivery_at,"
        " checked_at) VALUES (:a, :wrong, now() - make_interval(secs => :last),"
        " now() - make_interval(secs => :checked))",
        a=address, wrong=seen["wrong"], last=seen["last"], checked=seen["checked"],
    )  # fmt: skip


def test_a_wrong_app_secret_is_one_app(world: World, second: World) -> None:
    """023 S4: by the question or by the signatures, and for however many accounts."""
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn)
        for tenant in (ONE, second.tenant):
            channel_rows.give(conn, tenant, app)
    for tenant in (ONE, second.tenant):
        _lost(world, "wrong_app_secret", tenant=tenant, app=app, confirmed=False)
    assert _count(world) == MessagingCounts(app_secrets_wrong=1)
    _signatures(world, app)
    found = _count(world)
    assert found == MessagingCounts(app_secrets_wrong=1) and found.needs_attention
    with world.migrator.begin() as conn:
        other = channel_rows.add_app(conn)
    _signatures(world, other)
    assert _count(world).app_secrets_wrong == 2
    world.rows("UPDATE meta_apps SET enabled = false")
    assert _count(world) == MessagingCounts()


@pytest.mark.parametrize(
    ("status", "doubted"),
    [
        ({}, True),
        ({"wrong": 9}, False),
        # SC-1507: strangers beside normal traffic, and at an address that never worked.
        ({"wrong": 5_000, "last": 3500}, False),
        ({"wrong": 5_000, "last": None}, False),
        ({"last": 24.9 * 3600}, True),
        ({"last": 25.1 * 3600}, False),
        # It takes nothing now, so nothing right can come.
        ({"receiving": False}, False),
        # The public service says nothing any more.
        ({"checked": 400}, False),
    ],
)
def test_signatures_that_speak_against_the_secret(
    world: World, status: dict[str, Any], doubted: bool
) -> None:
    _signatures(world, world.meta_app, **status)
    assert _count(world) == MessagingCounts(app_secrets_wrong=int(doubted))


@pytest.mark.parametrize(
    ("over", "checked", "counts"), [(True, 0, 1), (False, 0, 0), (True, 400, 0)]
)
def test_an_app_over_its_limit(world: World, over: bool, checked: int, counts: int) -> None:
    """023 X2: a count that is too old limits nobody."""
    world.rows(
        "INSERT INTO meta_app_load (app_id, deliveries_24h, bytes_24h, over_since, checked_at)"
        " VALUES (:a, 1, 1, CASE WHEN :over THEN now() END, now() - make_interval(secs => :s))",
        a=world.meta_app, over=over, s=checked,
    )  # fmt: skip
    found = _count(world)
    assert found == MessagingCounts(apps_over_limit=counts)
    assert found.needs_attention is bool(counts)


def test_a_reply_that_waits_for_whatsapps_limit(world: World) -> None:
    """023 S3: it is not late, and nobody has to do anything. If nobody takes it afterwards, it
    is."""
    world.write()
    reply = world.reply()
    world.rows(
        "UPDATE outbound_messages SET waiting_rule = 'THROUGHPUT', waiting_since = now(),"
        " not_before = now() + interval '1 hour' WHERE id = :o", o=reply,
    )  # fmt: skip
    found = _count(world)
    assert found == MessagingCounts(replies_deferred=1) and not found.needs_attention
    world.age("outbound_messages", reply, not_before=3600 + 130)
    found = _count(world)
    assert (found.replies_deferred, found.sends_waiting, found.needs_attention) == (0, 1, True)


# --- CM-M2: the files (023 Panel S1, S3) ---


def _files(world: World) -> FileCounts:
    with world.app.connect() as conn:
        return count_files(conn)


def _file(world: World, *, ago: int = 0, **changes: Any) -> int:
    """A customer's file that waits since then, at a number with a token."""
    with world.migrator.begin() as conn:
        connection = conn.execute(
            text("""
            SELECT c.id, c.app_id, c.token_id FROM whatsapp_connections c
            JOIN channel_accounts n ON n.whatsapp_account_id = c.whatsapp_account_id
            WHERE n.id = :n
            """),
            {"n": world.account},
        ).one()
        if connection.token_id is None:
            token = channel_rows.add_token(conn, world.tenant, connection.app_id)
            channel_rows.add_secret(conn, "access_token", "t", token=token, tenant=world.tenant)
            conn.execute(
                text("UPDATE whatsapp_connections SET token_id = :k WHERE id = :c"),
                {"k": token, "c": connection.id},
            )
    world.write(kind="document", files=[{"provider_media_id": channel_rows.digits()}])
    file = int(world.one("SELECT max(id) FROM message_attachments"))
    world.age("message_attachments", file, not_before=ago)
    for name, value in changes.items():
        world.rows(f"UPDATE message_attachments SET {name} = :v WHERE id = :f", v=value, f=file)
    return file


@pytest.mark.parametrize(("ago", "attention"), [(0, False), (598, False), (605, True)])
def test_a_file_that_waits(world: World, ago: int, attention: bool) -> None:
    _file(world, ago=ago)
    _file(world, ago=-60)  # Its next try is later.
    found = _files(world)
    assert (found.files_waiting, found.files_lost, found.without_room) == (1, 0, 0)
    assert ago <= found.files_oldest_s <= ago + 2 and found.needs_attention is attention


def test_files_of_every_organisation_also_of_a_suspended_one(world: World, second: World) -> None:
    """023 F10."""
    _file(world)
    _file(second)
    second.rows("UPDATE tenants SET status = 'suspended' WHERE id = :t", t=second.tenant)
    assert _files(world).files_waiting == 2


@pytest.mark.parametrize(
    "change",
    [
        "UPDATE whatsapp_accounts SET suspended_at = now()",
        "UPDATE meta_apps SET enabled = false",
        "UPDATE vault_secrets SET ended_at = now(), end_reason = 'revoked'",
        "INSERT INTO meta_connection_state (tenant_id, connection_id, tried_code, blocked_reason,"
        " blocked_since) SELECT tenant_id, id, 'no_access', 'no_access', now()"
        " FROM whatsapp_connections",
    ],
)
def test_a_file_without_an_access_is_not_late(world: World, change: str) -> None:
    """The account has its own warning, and nobody here could fetch it."""
    _file(world, ago=9999)
    world.rows(change)
    assert _files(world) == FileCounts()


def test_a_disk_that_is_nearly_full(world: World) -> None:
    file = _file(world, ago=-600, last_error="disk_full")
    found = _files(world)
    assert found == FileCounts(without_room=1) and found.needs_attention
    world.rows("UPDATE message_attachments SET download_state = 'stored' WHERE id = :f", f=file)
    assert _files(world) == FileCounts()


def test_a_file_at_a_server_that_we_do_not_know(world: World) -> None:
    """023 F5: only a new version of ours can fetch it, so somebody must know."""
    file = _file(world, ago=-600, last_error="unknown_server")
    found = _files(world)
    assert found == FileCounts(unknown_server=1) and found.needs_attention
    world.rows("UPDATE message_attachments SET download_state = 'stored' WHERE id = :f", f=file)
    assert _files(world) == FileCounts()


@pytest.mark.parametrize("status", ["active", "suspended"])
def test_a_message_that_could_not_be_read_counts_for_seven_days(
    world: World, second: World, status: str
) -> None:
    """023 P9."""
    second.write()
    second.rows("UPDATE inbound_event_parts SET unreadable_messages = 3")
    second.rows("UPDATE tenants SET status = :s WHERE id = :t", s=status, t=second.tenant)
    found = _count(world)
    assert found == MessagingCounts(messages_unreadable=3) and found.needs_attention
    second.rows("UPDATE inbound_event_parts SET processed_at = now() - interval '7 days 1 second'")
    assert _count(world) == MessagingCounts()


@pytest.mark.parametrize("state", ["expired", "rejected"])
def test_a_lost_file_counts_for_seven_days(world: World, state: str) -> None:
    file = _file(world, download_state=state)
    found = _files(world)
    assert found == FileCounts(files_lost=1) and not found.needs_attention
    world.age("message_attachments", file, not_before=7.1 * 86400)
    assert _files(world) == FileCounts()


async def test_the_probe_reads_the_same(world: World) -> None:
    world.record(delivery(world.external_id, message(world.person, "a secret")))
    engine = create_async_engine(role_url("ai_app"))
    try:
        found = await check(engine)
        files = await check_files(engine)
    finally:
        await engine.dispose()
    assert found.events_waiting == 1
    # Counts and ages only.
    assert all(type(value) is int for value in (asdict(found) | asdict(files)).values())
