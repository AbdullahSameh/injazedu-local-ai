"""What the messaging tables refuse (FR-1201, FR-1208, FR-1231, SC-1211; specs/020 data-model.md
§1–§4), as the migrator, whom no privilege stops."""

from __future__ import annotations

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation, UniqueViolation
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.platform.conftest import add_user
from tests.platform.messaging_rows import Rows, one_of_each


@pytest.fixture
def mine(migrator: Connection) -> Rows:
    return one_of_each(migrator, add_user(migrator, "cm-one"))


@pytest.fixture
def theirs(migrator: Connection) -> Rows:
    tenant = migrator.scalar(text("SELECT create_tenant('cm-c-two', 'Two', 'ar', 'UTC', true)"))
    return one_of_each(migrator, add_user(migrator, "cm-two"), tenant=tenant, tag="two")


def _error(conn: Connection, sql: str, **params: object) -> BaseException | None:
    with pytest.raises(DBAPIError) as error, conn.begin_nested():
        conn.execute(text(sql), params)
    return error.value.orig


BAD = [
    ("inbound_events", "provider = 'smoke_signals'"),
    ("inbound_events", "body_sha256 = 'abc'"),
    ("inbound_events", "signature_ok = false"),
    ("inbound_events", "body = NULL"),  # Without the time of its purge.
    ("inbound_events", "body_purged_at = now()"),
    ("inbound_events", "state = 'lost'"),
    ("inbound_events", "state = 'processed'"),  # Without its time and result.
    ("inbound_events", "state = 'failed'"),  # Without a reason.
    ("inbound_events", "process_error = 'it broke'"),
    ("inbound_events", "processed_at = now()"),
    ("inbound_events", "attempts = -1"),
    ("channel_accounts", "provider = 'fax'"),
    ("channel_accounts", "status = 'busy'"),
    ("channel_accounts", "reopen_window_hours = -1"),
    ("channel_accounts", "reopen_window_hours = 721"),
    ("contacts", "merged_into_id = id"),
    ("contact_identities", "kind = 'email'"),
    ("contact_consents", "purpose = 'everything'"),
    ("contact_consents", "action = 'maybe'"),
    ("contact_consents", "source = 'agent'"),  # Without a person.
    ("contact_consents", "source = 'rumour'"),
    ("contact_consents", "evidence_ref = 'they said so on the phone'"),
    ("conversations", "status = 'closed'"),
    ("conversations", "status = 'resolved'"),  # Without a time.
    ("conversations", "resolved_at = now()"),
    ("conversations", "priority = 'urgent'"),
    ("conversation_events", "kind = 'shouted'"),
    ("conversation_events", "actor_kind = 'user'"),  # Without a person.
    ("messages", "direction = 'out'"),  # From a customer.
    ("messages", "origin = 'agent'"),
    ("messages", "kind = 'fax'"),
    ("message_attachments", "download_state = 'lost'"),
    ("message_attachments", "last_error = 'could not read the file'"),
    ("outbound_messages", "origin = 'system'"),  # With an author.
    ("outbound_messages", "author_user_id = NULL"),
    ("outbound_messages", "purpose = 'fun'"),
    ("outbound_messages", "kind = 'media'"),  # Without a file.
    ("outbound_messages", "kind = 'template'"),  # With a text and without a template.
    ("outbound_messages", "body = NULL"),
    ("outbound_messages", "body = ''"),
    ("outbound_messages", "body = repeat('x', 4097)"),
    ("outbound_messages", "send_state = 'sent'"),
    ("outbound_messages", "send_state = 'accepted'"),  # Without the provider's number.
    ("outbound_messages", "delivery_state = 'seen'"),
    ("outbound_messages", "error_code = 'Message to a number failed'"),
    ("message_status_events", "status = 'accepted'"),
    ("message_status_events", "error_code = 'it did not work'"),
    ("policy_decisions", "verdict = 'perhaps'"),
    ("policy_decisions", "verdict = 'deny'"),  # Without a rule.
    ("policy_decisions", "rule_codes = '{WINDOW}'"),  # Allowed, with one.
    ("message_templates", "category = 'gossip'"),
]


@pytest.mark.parametrize(("table", "change"), BAD, ids=[f"{t}: {c}" for t, c in BAD])
def test_a_bad_value_is_refused(migrator: Connection, mine: Rows, table: str, change: str) -> None:
    error = _error(migrator, f"UPDATE {table} SET {change} WHERE id = :id", id=mine.ids[table])
    assert isinstance(error, CheckViolation)


def test_a_reply_has_its_text_in_one_place(migrator: Connection, mine: Rows) -> None:
    """EC-8."""
    error = _error(
        migrator,
        "UPDATE messages SET direction = 'out', origin = 'agent', outbound_message_id = :o"
        " WHERE id = :id",
        o=mine.ids["outbound_messages"], id=mine.ids["messages"],
    )  # fmt: skip
    assert "ck_message_one_copy" in str(error)


@pytest.mark.parametrize(
    ("statement", "constraint"),
    [
        (
            "INSERT INTO conversations (tenant_id, thread_id, opened_at)"
            " SELECT tenant_id, thread_id, now() FROM conversations WHERE id = :conversations",
            "uq_conversation_unresolved",
        ),
        (
            "INSERT INTO inbound_events (provider, body_sha256, body, signature_ok)"
            " SELECT provider, body_sha256, '{}', true FROM inbound_events"
            " WHERE id = :inbound_events",
            "uq_inbound_event_body",
        ),
        (
            "INSERT INTO contact_identities"
            " (tenant_id, contact_id, channel_account_id, kind, value)"
            " SELECT tenant_id, contact_id, channel_account_id, kind, value"
            " FROM contact_identities WHERE id = :contact_identities",
            "uq_contact_identity",
        ),
        (
            "INSERT INTO labels (tenant_id, name, color)"
            " SELECT tenant_id, name, 'blue' FROM labels WHERE id = :labels",
            "uq_label_name",
        ),
    ],
)
def test_what_exists_once(
    migrator: Connection, mine: Rows, statement: str, constraint: str
) -> None:
    used = {k: v for k, v in mine.ids.items() if f":{k}" in statement}
    error = _error(migrator, statement, **used)
    assert isinstance(error, UniqueViolation) and constraint in str(error)


def test_one_provider_account_belongs_to_one_organisation(
    migrator: Connection, mine: Rows, theirs: Rows
) -> None:
    """MTD-03: the only key across organisations. Amended by PF-M4b (2026-12-28), 022 data-model §1:
    on WhatsApp the confirmed account is it (`test_channel_constraints.py`); elsewhere as before."""
    migrator.execute(text("UPDATE channel_accounts SET provider = 'messenger'"))
    error = _error(
        migrator,
        "UPDATE channel_accounts SET external_id = 'one' WHERE id = :id",
        id=theirs.ids["channel_accounts"],
    )
    assert "uq_channel_account_route" in str(error)


def test_no_row_points_into_another_organisation(
    migrator: Connection, mine: Rows, theirs: Rows
) -> None:
    """SC-1211: every foreign key between the tables, one by one."""
    keys = migrator.execute(
        text("""
        SELECT c.conrelid::regclass::text AS child, c.confrelid::regclass::text AS parent,
               (SELECT attname FROM pg_attribute
                WHERE attrelid = c.conrelid AND attnum = c.conkey[2]) AS column
        FROM pg_constraint c
        WHERE c.contype = 'f' AND cardinality(c.conkey) = 2
          AND c.conrelid::regclass::text = ANY (:tables)
        """),
        {"tables": list(mine.ids)},
    ).all()
    assert len(keys) == 25
    # A reply with a template, and a message of ours, so that every key can be pointed elsewhere.
    migrator.execute(
        text("UPDATE messages SET direction = 'out', origin = 'agent', text = NULL WHERE id = :m"),
        {"m": mine.ids["messages"]},
    )
    migrator.execute(
        text("""
        UPDATE outbound_messages SET kind = 'template', body = NULL, message_template_id = :t
        WHERE id = :o
        """),
        {"t": mine.ids["message_templates"], "o": mine.ids["outbound_messages"]},
    )
    for key in keys:
        error = _error(
            migrator,
            f"UPDATE {key.child} SET {key.column} = :theirs WHERE id = :mine",
            theirs=theirs.ids[key.parent], mine=mine.ids[key.child],
        )  # fmt: skip
        assert isinstance(error, ForeignKeyViolation), key


def test_an_address_is_hashed_and_forgotten_with_it(migrator: Connection, mine: Rows) -> None:
    row = text("SELECT value_hash, contact_identity_hash('phone', '1') FROM contact_identities")
    stored, expected = migrator.execute(row).one()
    assert stored == expected and len(stored) == 64
    migrator.execute(text("UPDATE contact_identities SET value = NULL"))
    assert migrator.execute(row).one()[0] is None
