"""Who may do what with CM-M2's tables, through each real login, with a statement for every cell
(FR-1502, FR-1555, SC-1510; specs/023 data-model.md §7). What changed on older tables is asked in
`test_privileges_0019.py`…`0021.py`."""

from __future__ import annotations

import pytest
from sqlalchemy import Connection, text

from tests.platform.test_privileges_0021 import (
    ALL,
    NOTHING,
    _may,
    check_cells,
)
from tests.platform.test_privileges_0021 import login as login

QUESTION = {"tenant_id", "connection_id", "channel_account_id", "kind", "asked_by_user_id"}
RIGHTS: dict[str, dict[str, tuple[bool, object, object, bool]]] = {
    "ai_control": {
        # It reads every column but the sealed PIN: below.
        "meta_questions": (True, QUESTION | {"sealed_pin", "pin_key_id"}, set(), False),
        "meta_connection_state": (True, set(), set(), False),
        "meta_numbers": (True, set(), set(), False),
        "meta_app_load": (True, set(), set(), False),
        "message_templates": (True, set(), set(), False),
        "doubted_app_secrets": (True, set(), set(), False),
    },
    "ai_app": {
        "meta_questions": (
            True, ALL,
            {"asked_at", "not_before", "handed_out_at", "taken_at", "answered_at", "code",
             "details", "sealed_pin", "pin_key_id"},
            False,
        ),
        "meta_connection_state": (True, ALL, ALL, False),
        "meta_numbers": (True, ALL, ALL, False),
        "meta_app_load": (True, ALL, ALL, False),
        "message_templates": (
            True, ALL, {"status", "quality", "synced_at", "replaced_at"}, False,
        ),
        "doubted_app_secrets": (True, set(), set(), False),
        "outbound_messages": (
            True, ALL,
            {"send_state", "delivery_state", "provider_message_id", "error_code", "attempts",
             "not_before", "dispatched_at", "claimed_at", "finished_at", "provider_media_id",
             "upload_claimed_at", "waiting_rule", "waiting_since", "outside_window"},
            False,
        ),
    },
    "ai_ingress": {},
}  # fmt: skip


@pytest.mark.parametrize(
    "table",
    ["meta_questions", "meta_connection_state", "meta_numbers", "meta_app_load",
     "message_templates", "doubted_app_secrets"],
)  # fmt: skip
def test_each_cell(login: tuple[str, Connection], table: str) -> None:
    role, conn = login
    check_cells(conn, table, RIGHTS[role].get(table, NOTHING))


def test_the_worker_changes_only_what_happened_to_a_reply(app_conn: Connection) -> None:
    check_cells(app_conn, "outbound_messages", RIGHTS["ai_app"]["outbound_messages"])


def test_the_panel_cannot_read_a_pin(control_conn: Connection) -> None:
    """D-CM-49: it may add one, and learns it by no other way."""
    add = (
        "INSERT INTO meta_questions (tenant_id, connection_id, kind, sealed_pin, pin_key_id)"
        " VALUES (1, 1, 'register', repeat('x', 60)::bytea, 1)"
    )
    for sql in (
        "SELECT * FROM meta_questions",
        "SELECT sealed_pin FROM meta_questions",
        "SELECT count(sealed_pin) FROM meta_questions",
        "SELECT id FROM meta_questions WHERE sealed_pin IS NULL",
        "SELECT q FROM meta_questions q",
        f"{add} RETURNING sealed_pin",
        "COPY meta_questions (sealed_pin) TO STDOUT",
    ):
        _may(control_conn, sql, False)


def test_the_panel_says_nothing_in_metas_name(control_conn: Connection) -> None:
    """FR-1502: an answer, a state, a list, a block, a confirmation of a number."""
    for sql in (
        "UPDATE meta_questions SET code = 'ok', answered_at = now()",
        "INSERT INTO meta_questions (tenant_id, connection_id, kind, code, answered_at)"
        " VALUES (1, 1, 'connection', 'ok', now())",
        "UPDATE meta_connection_state SET code = 'ok'",
        "UPDATE meta_connection_state SET blocked_reason = NULL, blocked_since = NULL",
        "UPDATE meta_numbers SET listed = true",
        "UPDATE channel_accounts SET confirmed_at = now()",
        "UPDATE channel_tokens SET never_ends = true",
        "INSERT INTO message_templates (tenant_id) VALUES (1)",
        "ALTER TABLE whatsapp_accounts DISABLE TRIGGER whatsapp_account_confirmed",
    ):
        with pytest.raises(Exception, match=r"permission denied|must be owner"):
            with control_conn.begin_nested():
                control_conn.execute(text(sql))
