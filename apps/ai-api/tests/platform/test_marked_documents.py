"""A customer's identity document or payment receipt, marked by a person (FR-1636, FR-1638, FR-1639,
SC-1607; specs/024 contracts/files.md M, data-model.md §4, §7)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Row, text
from sqlalchemy.exc import DBAPIError

from tests.platform import inbox_rows as rows
from tests.platform.conftest import add_user
from tests.platform.inbox_rows import Talk
from tests.support.channel_rows import insert

ORDINARY, MARKED = "channel_message_files", "channel_marked_files"


@pytest.fixture
def conn(migrator: Connection) -> Iterator[Connection]:
    migrator.execute(text("SELECT set_config('app.tenant_id', '1', true)"))
    yield migrator


@pytest.fixture
def agent(conn: Connection) -> int:
    user = add_user(conn, "marking")
    conn.execute(
        text("""
        INSERT INTO tenant_memberships (tenant_id, user_id, role_id)
        SELECT 1, :u, id FROM tenant_roles WHERE tenant_id = 1 AND template = 'agent'
        """),
        {"u": user},
    )
    return user


@pytest.fixture
def talk(conn: Connection) -> Talk:
    return rows.talk(conn, rows.add_number(conn))


def _mark(conn: Connection, file: int, kind: str | None, by: int) -> bool:
    return bool(
        conn.scalar(
            text("SELECT mark_document(1, :f, :k, :u)"), {"f": file, "k": kind, "u": by}
        )
    )  # fmt: skip


def _row(conn: Connection, file: int) -> Row[tuple[object, ...]]:
    return conn.execute(
        text(
            "SELECT sensitive_kind, marked_by_user_id, marked_at IS NOT NULL AS dated"
            " FROM message_attachments WHERE id = :f"
        ),
        {"f": file},
    ).one()


def _events(conn: Connection) -> list[tuple[object, ...]]:
    return [
        tuple(row)
        for row in conn.execute(
            text(
                "SELECT kind, actor_user_id, payload FROM conversation_events"
                " WHERE kind IN ('document_marked', 'mark_cleared') ORDER BY id"
            )
        )
    ]


def test_mark_change_and_clear(conn: Connection, agent: int, talk: Talk) -> None:
    """M1, M6. The history names the file by our own number, never by its name or its key."""
    file = rows.sent_file(conn, talk)
    boss = add_user(conn, "marking-boss")
    conn.execute(text("UPDATE users SET is_super_admin = true WHERE id = :u"), {"u": boss})
    before = conn.execute(
        text(
            "SELECT to_jsonb(a) - ARRAY['sensitive_kind', 'marked_by_user_id', 'marked_at']"
            " FROM message_attachments a WHERE id = :f"
        ),
        {"f": file},
    ).scalar_one()

    assert _mark(conn, file, "identity_document", agent)
    assert tuple(_row(conn, file)) == ("identity_document", agent, True)
    assert not _mark(conn, file, "identity_document", boss)
    assert _row(conn, file).marked_by_user_id == agent
    assert _mark(conn, file, "payment_receipt", boss)
    assert tuple(_row(conn, file)) == ("payment_receipt", boss, True)
    assert _mark(conn, file, None, boss)
    assert tuple(_row(conn, file)) == (None, None, False)
    assert not _mark(conn, file, None, boss)

    named = {"attachment_id": file}
    assert _events(conn) == [
        ("document_marked", agent, {**named, "document_kind": "identity_document"}),
        ("document_marked", boss, {**named, "document_kind": "payment_receipt"}),
        ("mark_cleared", boss, named),
    ]
    after = conn.execute(
        text(
            "SELECT to_jsonb(a) - ARRAY['sensitive_kind', 'marked_by_user_id', 'marked_at']"
            " FROM message_attachments a WHERE id = :f"
        ),
        {"f": file},
    ).scalar_one()
    assert after == before


def _refused(conn: Connection, file: int, kind: str, by: int, error: str) -> None:
    before = _events(conn)
    with pytest.raises(DBAPIError, match=error), conn.begin_nested():
        _mark(conn, file, kind, by)
    assert _events(conn) == before


def test_only_a_file_that_a_customer_sent_here(conn: Connection, agent: int, talk: Talk) -> None:
    """D-CM-101: what we send ourselves carries no mark."""
    reply = rows.replied(conn, talk, agent)
    ours = insert(
        conn, "message_attachments", tenant_id=1, provider_media_id="2", mime_type="image/png",
        download_state="pending", message_id=conn.scalar(
            text("SELECT id FROM messages WHERE outbound_message_id = :o"), {"o": reply}
        ),
    )  # fmt: skip
    second = int(
        conn.scalar(text("SELECT create_tenant('marks-two', 'Two', p_synthetic => true)")) or 0
    )
    there = rows.talk(conn, rows.add_number(conn, second), tenant=second)
    for wrong in (ours, rows.sent_file(conn, there), 0):
        _refused(conn, wrong, "payment_receipt", agent, "document_not_found")
    file = rows.sent_file(conn, talk)
    _refused(conn, file, "a secret", agent, "message_attachments_sensitive_kind_check")
    _refused(conn, file, "payment_receipt", add_user(conn, "marking-stranger"), "not_a_member")
    assert tuple(_row(conn, file)) == (None, None, False)


@pytest.mark.parametrize("state", ["pending", "expired", "rejected"])
def test_a_file_that_is_not_there_yet(
    conn: Connection, agent: int, talk: Talk, state: str
) -> None:
    """The caption already says what it is, and the mark is there before the file."""
    assert _mark(conn, rows.sent_file(conn, talk, state=state), "identity_document", agent)


# --- Retention ---


def _counts(conn: Connection, key: str) -> dict[str, int]:
    counted = conn.execute(text("SELECT * FROM retention_dry_run(:k)"), {"k": key})
    return dict(counted.tuples().all())


def test_no_file_is_in_both_classes(conn: Connection, agent: int, talk: Talk) -> None:
    """FR-1639: three files, one marked. A mark moves a file, and clearing brings it back."""
    files = [rows.sent_file(conn, talk) for _ in range(3)]
    recent = {"archived": 0, "within_period": 3}
    none = {"archived": 0, "within_period": 0}
    assert (_counts(conn, ORDINARY), _counts(conn, MARKED)) == (recent, none)
    _mark(conn, files[0], "payment_receipt", agent)
    assert _counts(conn, ORDINARY)["within_period"] == 2
    assert _counts(conn, MARKED)["within_period"] == 1

    # A year after the end, and not a year after they came.
    conn.execute(
        text("UPDATE message_attachments SET created_at = now() - interval '800 days'")
    )  # fmt: skip
    assert (_counts(conn, ORDINARY)["archived"], _counts(conn, MARKED)["archived"]) == (0, 0)
    for days, archived in ((364.99, (0, 0)), (365.01, (2, 1))):
        conn.execute(
            text(
                "UPDATE conversations SET status = 'resolved',"
                " resolved_at = now() - make_interval(secs => :s)"
            ),
            {"s": days * 86_400},
        )
        assert (
            _counts(conn, ORDINARY)["archived"], _counts(conn, MARKED)["archived"],
        ) == archived  # fmt: skip
    _mark(conn, files[0], None, agent)
    assert (_counts(conn, ORDINARY)["archived"], _counts(conn, MARKED)["archived"]) == (3, 0)


def test_both_are_registered_and_remove_nothing(conn: Connection, agent: int, talk: Talk) -> None:
    """Data-model §7. Neither is a class that purges, and nothing is approved (G21)."""
    file = rows.sent_file(conn, talk)
    _mark(conn, file, "identity_document", agent)
    found = conn.execute(
        text("""
        SELECT key, plan_row, action, columns, period_days, precondition, precondition_version,
               scope_approved_at
        FROM retention_classes WHERE table_name = 'message_attachments' ORDER BY key
        """)
    ).all()
    what = (["storage_key", "file_name"], 365)
    assert [tuple(row) for row in found] == [
        (MARKED, "7a", "archive", *what, "marked_message_conversation_closed", 1, None),
        (ORDINARY, "7", "archive", *what, "message_conversation_closed", 2, None),
    ]
    for key in (ORDINARY, MARKED):
        outcome = conn.execute(text("SELECT * FROM purge_content(:k, 10)"), {"k": key}).one()
        assert tuple(outcome) == ("refused", "not_purge_class", 0)
    assert conn.scalar(
        text("SELECT storage_key IS NOT NULL FROM message_attachments WHERE id = :f"), {"f": file}
    )


@pytest.mark.parametrize(
    ("key", "change"),
    [
        (ORDINARY, "precondition_version = 1"), (MARKED, "precondition_version = 2"),
        (MARKED, "clock_column = 'marked_at'"),
    ],
)  # fmt: skip
def test_another_scope_is_refused_and_not_miscounted(
    conn: Connection, key: str, change: str
) -> None:
    """The first version of the ordinary class counted marked files too."""
    with pytest.raises(DBAPIError, match="Unsupported precondition or scope"), conn.begin_nested():
        conn.execute(text(f"UPDATE retention_classes SET {change} WHERE key = :k"), {"k": key})
        _counts(conn, key)
