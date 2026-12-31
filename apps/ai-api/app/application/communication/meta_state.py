"""What Meta said about an account, as it is stored (CM-M2, FR-1501, FR-1549, FR-1554; specs/023
contracts/asking-meta.md A, B, data-model.md §1). Everything else reads it here: the page, the
sending rules, and the triggers that confirm an account.

The caller holds the organisation's context, and asks about one connection at a time.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, Row, text

from app.application.communication.history import record
from app.domain.platform.tenancy import TenantId
from app.providers.channels.whatsapp_cloud.account import AccountAnswer, Number, TokenAnswer
from app.providers.channels.whatsapp_cloud.templates import Template


@dataclass(frozen=True)
class AskedAbout:
    """With which values a question was asked (Q3). `decides`: replies go through this connection,
    and its account is connected, so a change is one of the account (B4, B6). `lists`: what it
    leaves out is not there. An account that is not connected yet has no such connection (A5)."""

    connection_id: int
    whatsapp_account_id: int
    waba_id: str
    decides: bool
    lists: bool
    app_secret_id: int
    token_id: int
    token_secret_id: int


def store_try(conn: Connection, tenant_id: TenantId, connection_id: int, code: str) -> None:
    """A1: what brought no clear answer. The last clear one stays, with its time."""
    conn.execute(
        text("""
        INSERT INTO meta_connection_state (tenant_id, connection_id, tried_at, tried_code)
        VALUES (:t, :c, now(), :code)
        ON CONFLICT ON CONSTRAINT uq_meta_connection_state
        DO UPDATE SET tried_at = excluded.tried_at, tried_code = excluded.tried_code
        """),
        {"t": tenant_id, "c": connection_id, "code": code},
    )


def store_answer(
    conn: Connection, tenant_id: TenantId, asked: AskedAbout, answer: AccountAnswer
) -> None:
    if not answer.clear:
        store_try(conn, tenant_id, asked.connection_id, answer.code)
        return
    before = conn.execute(
        text("""
        SELECT s.*, now() AS now FROM (SELECT) one LEFT JOIN meta_connection_state s
          ON s.tenant_id = :t AND s.connection_id = :c
        """),
        {"t": tenant_id, "c": asked.connection_id},
    ).one()
    _store_state(conn, tenant_id, asked, answer, before)
    if answer.token is not None:
        _store_token(conn, tenant_id, asked, answer.token)
    if answer.numbers is not None and asked.lists:
        store_numbers(
            conn, tenant_id, asked.whatsapp_account_id, answer.numbers, answer.all_numbers
        )


def _store_state(
    conn: Connection,
    tenant_id: TenantId,
    asked: AskedAbout,
    answer: AccountAnswer,
    before: Row[tuple[object, ...]],
) -> None:
    now: datetime = before.now
    # What was said about another account counts for this one no more.
    same = before.waba_id == asked.waba_id
    row: dict[str, object] = {
        "secret_id": asked.token_secret_id,
        "waba_id": asked.waba_id,
        "code": answer.code,
        "answered_at": now,
        "tried_at": now,
        "tried_code": answer.code,
    }
    shown = {
        "name": answer.name,
        "ownership_type": answer.ownership_type,
        "review_status": answer.review_status,
        "verification_status": answer.verification_status,
    }
    if not any(shown.values()) and same:
        # Meta did not show the account this time.
        shown = {name: getattr(before, name) for name in shown}
    row |= shown
    subscribed = answer.subscribed
    if subscribed is None:
        subscribed = same and bool(before.subscribed)
    row["subscribed"] = subscribed
    row["subscribed_at"] = (before.subscribed_at if same else None) or (now if subscribed else None)
    reason = None if answer.code == "ok" else answer.code
    was = before.blocked_reason if same else None
    row["blocked_reason"] = reason
    row["blocked_since"] = reason and ((was and before.blocked_since) or now)
    wants_payment = before.payment_needed_since if same else None
    if answer.payment_needed:
        wants_payment = wants_payment or now
    elif answer.code == "ok":
        wants_payment = None
    row["payment_needed_since"] = wants_payment
    names, marks = ", ".join(row), ", ".join(f":{name}" for name in row)
    changes = ", ".join(f"{name} = excluded.{name}" for name in row)
    conn.execute(
        text(f"""
        INSERT INTO meta_connection_state (tenant_id, connection_id, {names})
        VALUES (:t, :c, {marks})
        ON CONFLICT ON CONSTRAINT uq_meta_connection_state DO UPDATE SET {changes}
        """),
        {"t": tenant_id, "c": asked.connection_id, **row},
    )
    if reason is None and (was is not None or before.secret_id != asked.token_secret_id):
        wake_files(conn, tenant_id, asked.whatsapp_account_id)
    if asked.decides and reason != was:
        account = ("whatsapp_account", asked.whatsapp_account_id)
        if reason is None:
            record(conn, tenant_id, "whatsapp_account.released", *account)
        else:
            record(conn, tenant_id, "whatsapp_account.blocked", *account, reason=reason)


def store_payment_needed(conn: Connection, tenant_id: TenantId, number_id: int) -> None:
    """sending.md E: Meta refused a reply because nobody pays for it. It ends with an answer that
    finds the account in order (A6)."""
    conn.execute(
        text("""
        UPDATE meta_connection_state s SET payment_needed_since = now()
        FROM channel_readiness r
        WHERE r.tenant_id = :t AND r.channel_account_id = :n AND s.tenant_id = :t
          AND s.connection_id = r.connection_id AND s.payment_needed_since IS NULL
        """),
        {"t": tenant_id, "n": number_id},
    )


def store_templates(
    conn: Connection,
    tenant_id: TenantId,
    asked: AskedAbout,
    templates: Iterable[Template],
    complete: bool,
) -> None:
    """M1: one row for each version, so a sent message keeps its words (D-CM-33)."""
    ids = {"t": tenant_id, "a": asked.whatsapp_account_id}
    rows = {
        (each.name, each.language): {
            **ids, "id": each.meta_template_id, "name": each.name, "language": each.language,
            "category": each.category, "components": json.dumps(each.components),
            "form": each.value_form, "hash": each.content_hash, "status": each.status,
            "quality": each.quality,
        }
        for each in templates
    }  # fmt: skip
    # Two connections of one account may be read at the same time.
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('meta:templates:' || :a, 0))"),
        {"a": str(asked.whatsapp_account_id)},
    )
    if rows:
        values = [rows[key] for key in sorted(rows)]
        conn.execute(
            text("""
            UPDATE message_templates SET replaced_at = now()
            WHERE tenant_id = :t AND whatsapp_account_id = :a AND name = :name
              AND language = :language AND replaced_at IS NULL AND content_hash <> :hash
            """),
            values,
        )
        conn.execute(
            text("""
            INSERT INTO message_templates (
                tenant_id, whatsapp_account_id, meta_template_id, name, language, category,
                components, value_form, content_hash, status, quality)
            VALUES (:t, :a, :id, :name, :language, :category, CAST(:components AS jsonb), :form,
                    :hash, :status, :quality)
            ON CONFLICT (tenant_id, whatsapp_account_id, name, language) WHERE replaced_at IS NULL
            DO UPDATE SET status = excluded.status, quality = excluded.quality, synced_at = now()
            """),
            values,
        )
    if complete and asked.lists:
        conn.execute(
            text("""
            UPDATE message_templates m SET status = 'DELETED', synced_at = now()
            WHERE m.tenant_id = :t AND m.whatsapp_account_id = :a AND m.replaced_at IS NULL
              AND m.status <> 'DELETED' AND NOT EXISTS (
                  SELECT FROM unnest(CAST(:names AS text[]), CAST(:languages AS text[]))
                      AS seen (name, language)
                  WHERE seen.name = m.name AND seen.language = m.language)
            """),
            {**ids, "names": [name for name, _ in rows],
             "languages": [language for _, language in rows]},
        )  # fmt: skip
    conn.execute(
        text("""
        INSERT INTO meta_connection_state (tenant_id, connection_id, tried_code, templates_read_at)
        VALUES (:t, :c, 'ok', now())
        ON CONFLICT ON CONSTRAINT uq_meta_connection_state
        DO UPDATE SET templates_read_at = excluded.templates_read_at
        """),
        {"t": tenant_id, "c": asked.connection_id},
    )


def wake_files(conn: Connection, tenant_id: TenantId, whatsapp_account_id: int) -> None:
    """receiving.md F6: with a new token, or when Meta releases the account, no file waits for its
    pause."""
    conn.execute(
        text("""
        UPDATE message_attachments a SET not_before = now()
        FROM messages m
        JOIN channel_accounts n ON n.tenant_id = m.tenant_id AND n.id = m.channel_account_id
        WHERE a.tenant_id = :t AND a.download_state = 'pending' AND a.not_before > now()
          AND m.tenant_id = a.tenant_id AND m.id = a.message_id AND n.whatsapp_account_id = :w
        """),
        {"t": tenant_id, "w": whatsapp_account_id},
    )


def _store_token(
    conn: Connection, tenant_id: TenantId, asked: AskedAbout, token: TokenAnswer
) -> None:
    """A4. It counts only while this value is the current one, and so does what became of a try to
    renew it."""
    conn.execute(
        text("""
        UPDATE channel_tokens SET
            checked_secret_id = :s, checked_at = now(), expires_at = :until, never_ends = :never,
            renewal_tried_at = CASE WHEN checked_secret_id = :s THEN renewal_tried_at END,
            renewal_code = CASE WHEN checked_secret_id = :s THEN renewal_code END
        WHERE tenant_id = :t AND id = :k
        """),
        {"t": tenant_id, "k": asked.token_id, "s": asked.token_secret_id,
         "until": token.expires_at, "never": token.never_ends},
    )  # fmt: skip


def store_numbers(
    conn: Connection,
    tenant_id: TenantId,
    whatsapp_account_id: int,
    numbers: Iterable[Number],
    complete: bool,
) -> None:
    """A5. The numbers that the organisation has connected get an entry when WhatsApp blocks one,
    or takes it off its list, and when it comes back."""
    ids = {"t": tenant_id, "a": whatsapp_account_id}
    before = _held(conn, tenant_id, whatsapp_account_id)
    seen = {number.external_id: number for number in numbers}
    if seen:
        conn.execute(
            text("""
            INSERT INTO meta_numbers (
                tenant_id, whatsapp_account_id, external_id, display_phone, verified_name, status,
                host_platform, quality, people_limit, unlimited, registered, blocked_reason,
                blocked_since)
            VALUES (:t, :a, :id, :phone, :name, :status, :platform, :quality, :limit, :unlimited,
                    :registered, CASE WHEN :blocked THEN 'number_blocked' END,
                    CASE WHEN :blocked THEN now() END)
            ON CONFLICT ON CONSTRAINT uq_meta_number DO UPDATE SET
                display_phone = excluded.display_phone, verified_name = excluded.verified_name,
                status = excluded.status, host_platform = excluded.host_platform,
                quality = excluded.quality, people_limit = excluded.people_limit,
                unlimited = excluded.unlimited, registered = excluded.registered,
                blocked_reason = excluded.blocked_reason,
                blocked_since = CASE WHEN excluded.blocked_reason IS NOT NULL
                    THEN coalesce(meta_numbers.blocked_since, now()) END,
                listed = true, seen_at = now()
            """),
            [
                {**ids, "id": n.external_id, "phone": n.display_phone, "name": n.verified_name,
                 "status": n.status, "platform": n.host_platform, "quality": n.quality,
                 "limit": n.people_limit, "unlimited": n.unlimited, "registered": n.registered,
                 "blocked": n.blocked}
                for _, n in sorted(seen.items())
            ],
        )  # fmt: skip
    if complete:
        conn.execute(
            text("""
            UPDATE meta_numbers SET listed = false
            WHERE tenant_id = :t AND whatsapp_account_id = :a AND listed
              AND external_id <> ALL (CAST(:seen AS text[]))
            """),
            {**ids, "seen": list(seen)},
        )
    after = _held(conn, tenant_id, whatsapp_account_id)
    for number_id, held in after.items():
        if held != before.get(number_id, held):
            action = "channel_number.blocked" if held else "channel_number.released"
            record(conn, tenant_id, action, "channel_number", number_id)


def _held(conn: Connection, tenant_id: TenantId, whatsapp_account_id: int) -> dict[int, bool]:
    """Our numbers of this account, and which of them WhatsApp holds back. The same words as in the
    view `channel_readiness`."""
    rows = conn.execute(
        text("""
        SELECT n.id, m.blocked_reason IS NOT NULL OR NOT m.listed AS held
        FROM channel_accounts n
        JOIN meta_numbers m ON m.tenant_id = n.tenant_id
         AND m.whatsapp_account_id = n.whatsapp_account_id AND m.external_id = n.external_id
        WHERE n.tenant_id = :t AND n.whatsapp_account_id = :a AND n.confirmed_at IS NOT NULL
          AND n.status <> 'disconnected' ORDER BY n.id
        """),
        {"t": tenant_id, "a": whatsapp_account_id},
    )
    return {row.id: row.held for row in rows}
