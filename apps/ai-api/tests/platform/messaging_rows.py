"""Rows for the tests of revision 0019, written with plain SQL (CM-M1).

Amended by CM-M2 (2026-12-30), 023 data-model §2, §3: since `0022` a template belongs to a WhatsApp
account, and only a number of Meta's list is taken, so that trigger is set aside here.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import Connection, text

from tests.support.channel_rows import set_aside

TABLES = (
    "inbound_events", "channel_accounts", "contacts", "contact_identities", "contact_consents",
    "channel_threads", "conversations", "conversation_events", "messages", "message_attachments",
    "outbound_messages", "message_status_events", "policy_decisions", "message_templates",
    "labels", "conversation_labels", "quick_replies", "conversation_notes",
)  # fmt: skip


@dataclass(frozen=True)
class Rows:
    """One row of every table, by table name. Since `0022` also one of `whatsapp_accounts`."""

    tenant: int
    user: int
    ids: dict[str, int]


def insert(conn: Connection, table: str, **values: object) -> int:
    columns = ", ".join(values)
    marks = ", ".join(f":{name}" for name in values)
    return int(
        conn.execute(
            text(f"INSERT INTO {table} ({columns}) VALUES ({marks}) RETURNING id"), values
        ).scalar_one()
    )


def one_of_each(conn: Connection, user: int, *, tenant: int = 1, tag: str = "one") -> Rows:
    """As the migrator. Every foreign key is used."""
    t = {"tenant_id": tenant}
    ids: dict[str, int] = {}
    ids["inbound_events"] = insert(
        conn, "inbound_events", provider="whatsapp_cloud", signature_ok=True, body="{}",
        body_sha256=(tag.encode().hex() + "0" * 64)[:64],
    )  # fmt: skip
    with set_aside(conn, "channel_accounts", "channel_number_rules"):
        ids["channel_accounts"] = insert(
            conn, "channel_accounts", **t, provider="whatsapp_cloud", external_id=tag,
            display_name="A",
        )  # fmt: skip
    ids["contacts"] = insert(conn, "contacts", **t, display_name="C")
    account = {"channel_account_id": ids["channel_accounts"]}
    contact = {"contact_id": ids["contacts"]}
    ids["contact_identities"] = insert(
        conn, "contact_identities", **t, **contact, **account, kind="phone", value="1"
    )
    ids["contact_consents"] = insert(
        conn, "contact_consents", **t, **contact, **account, purpose="service", action="opt_in",
        source="form", evidence_ref="form:1", occurred_at="2026-12-26",
    )  # fmt: skip
    ids["channel_threads"] = insert(
        conn, "channel_threads", **t, **account, contact_identity_id=ids["contact_identities"]
    )
    ids["conversations"] = insert(
        conn, "conversations", **t, thread_id=ids["channel_threads"], opened_at="2026-12-26"
    )
    talk = {"conversation_id": ids["conversations"]}
    ids["conversation_events"] = insert(
        conn, "conversation_events", **t, **talk, kind="opened", actor_kind="customer",
        occurred_at="2026-12-26",
    )  # fmt: skip
    ids["messages"] = insert(
        conn, "messages", **t, **talk, **account, direction="in", origin="customer", kind="text",
        text="x", provider_message_id="m", provider_ts="2026-12-26",
        inbound_event_id=ids["inbound_events"],
    )  # fmt: skip
    ids["message_attachments"] = insert(
        conn, "message_attachments", **t, message_id=ids["messages"]
    )
    template = {"name": "n", "language": "ar", "category": "utility", "status": "approved"}
    if conn.scalar(text("SELECT to_regclass('meta_numbers')")) is None:
        ids["message_templates"] = insert(conn, "message_templates", **t, **account, **template)
    else:
        ids["whatsapp_accounts"] = insert(
            conn, "whatsapp_accounts", **t, waba_id=f"{tenant:06}", name="A"
        )
        ids["message_templates"] = insert(
            conn, "message_templates", **t, whatsapp_account_id=ids["whatsapp_accounts"],
            meta_template_id="1", content_hash="0" * 64, **template,
        )  # fmt: skip
    ids["outbound_messages"] = insert(
        conn, "outbound_messages", **t, **talk, **account, origin="agent", author_user_id=user,
        client_request_id="00000000-0000-0000-0000-000000000001", purpose="service", kind="text",
        body="x", reply_to_message_id=ids["messages"],
    )  # fmt: skip
    ids["message_status_events"] = insert(
        conn, "message_status_events", **t, **account, provider_message_id="o", status="sent",
        outbound_message_id=ids["outbound_messages"], provider_ts="2026-12-26",
    )  # fmt: skip
    ids["policy_decisions"] = insert(
        conn, "policy_decisions", **t, outbound_message_id=ids["outbound_messages"],
        policy_version="policy_v1", verdict="allow", facts="{}",
    )  # fmt: skip
    ids["labels"] = insert(conn, "labels", **t, name="L", color="red")
    ids["conversation_labels"] = insert(
        conn, "conversation_labels", **t, **talk, label_id=ids["labels"], applied_by_user_id=user
    )
    ids["quick_replies"] = insert(conn, "quick_replies", **t, title="T", body="B")
    ids["conversation_notes"] = insert(
        conn, "conversation_notes", **t, **talk, body="N", author_user_id=user
    )
    assert set(ids) - {"whatsapp_accounts"} == set(TABLES)
    return Rows(tenant, user, ids)
