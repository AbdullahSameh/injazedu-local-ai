"""The Messaging line of System health (FR-1235; specs/020 contracts/messaging-core.md H2, H3)."""

from __future__ import annotations

from dataclasses import asdict

import pytest
from app.application.communication.health import MessagingCounts, check, count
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


def _access_token(world: World, ends: str, *, used: bool = True, tenant: int = ONE) -> int:
    with world.migrator.begin() as conn:
        app = channel_rows.add_app(conn, tenant)
        token = channel_rows.add_token(conn, tenant, app)
        secret = channel_rows.add_secret(conn, "access_token", "t", token=token, tenant=tenant)
        if used:
            waba = channel_rows.add_waba(conn, tenant)
            channel_rows.connect(conn, tenant, waba, app, token=token)
    today = "(now() AT TIME ZONE 'Asia/Riyadh')::date"
    world.rows(f"UPDATE vault_secrets SET expires_on = {today} + {ends} WHERE id = :s", s=secret)
    return secret


@pytest.mark.parametrize(
    ("ends", "counts"), [("15", 0), ("14", 1), ("0", 1), ("-1", 1), ("NULL::integer", 0)]
)
def test_an_access_token_that_ends(world: World, ends: str, counts: int) -> None:
    """022 H3, FR-1421."""
    secret = _access_token(world, ends)
    found = _count(world)
    assert found == MessagingCounts(tokens_ending=counts)
    assert found.needs_attention is bool(counts)
    with world.migrator.begin() as conn:
        channel_rows.end_secret(conn, secret)
    assert _count(world) == MessagingCounts()


def test_tokens_of_every_organisation_that_an_account_uses(world: World, second: World) -> None:
    _access_token(world, "3")
    _access_token(world, "3", tenant=second.tenant)
    _access_token(world, "3", used=False)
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


async def test_the_probe_reads_the_same(world: World) -> None:
    world.record(delivery(world.external_id, message(world.person, "a secret")))
    engine = create_async_engine(role_url("ai_app"))
    try:
        found = await check(engine)
    finally:
        await engine.dispose()
    assert found.events_waiting == 1
    # Counts and ages only.
    assert all(type(value) is int for value in asdict(found).values())
