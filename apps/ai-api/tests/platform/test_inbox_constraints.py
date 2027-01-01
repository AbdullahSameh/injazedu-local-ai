"""What `0023` refuses whoever writes it: half a mark, a second reading position, a colour or a
length that no page offers (specs/024 data-model.md §1, §2). The trigger on a reply is in
`test_privileges_0023.py`."""

from __future__ import annotations

import pytest
from sqlalchemy import Connection
from sqlalchemy.exc import IntegrityError

from tests.platform import inbox_rows as rows
from tests.platform.conftest import add_user
from tests.support.channel_rows import insert


@pytest.fixture
def user(migrator: Connection) -> int:
    return add_user(migrator, "inbox-rules")


def _refused(conn: Connection, rule: str, table: str, /, **values: object) -> None:
    with pytest.raises(IntegrityError, match=rule), conn.begin_nested():
        insert(conn, table, tenant_id=1, **values)


def test_a_mark_is_whole_or_absent(migrator: Connection, user: int) -> None:
    message = rows.wrote(migrator, rows.talk(migrator, rows.add_number(migrator)))
    file = {"message_id": message, "provider_media_id": "1", "mime_type": "image/png"}
    whole = {
        "sensitive_kind": "payment_receipt", "marked_by_user_id": user, "marked_at": "2027-01-01",
    }  # fmt: skip
    for name in whole:
        _refused(
            migrator, "ck_attachment_mark", "message_attachments", **file,
            **{key: value for key, value in whole.items() if key != name},
        )  # fmt: skip
    _refused(
        migrator, "sensitive_kind_check", "message_attachments", **file,
        **{**whole, "sensitive_kind": "a_secret"},
    )  # fmt: skip
    insert(migrator, "message_attachments", tenant_id=1, **file, **whole)


def test_one_reading_position_for_each_person(migrator: Connection, user: int) -> None:
    talk = rows.talk(migrator, rows.add_number(migrator))
    seen = {"conversation_id": talk.conversation, "last_message_id": rows.wrote(migrator, talk)}
    insert(migrator, "conversation_reads", tenant_id=1, user_id=user, **seen)
    _refused(migrator, "uq_conversation_read", "conversation_reads", user_id=user, **seen)
    other = add_user(migrator, "inbox-other")
    insert(migrator, "conversation_reads", tenant_id=1, user_id=other, **seen)
    # A message that this organisation does not have.
    _refused(
        migrator, "last_message_id_fkey", "conversation_reads",
        user_id=add_user(migrator, "inbox-third"), **{**seen, "last_message_id": 0},
    )  # fmt: skip


def test_labels_and_quick_replies(migrator: Connection, user: int) -> None:
    label = {"name": "ن" * 40, "color": "pink"}
    insert(migrator, "labels", tenant_id=1, **label)
    _refused(migrator, "labels_color_check", "labels", **{**label, "name": "a", "color": "#fff"})
    for name in ("", "a" * 41):
        _refused(migrator, "labels_name_check", "labels", **{**label, "name": name})
    reply = {"title": "ر" * 80, "body": "ن" * 4096, "created_by_user_id": user}
    insert(migrator, "quick_replies", tenant_id=1, **reply)
    for column, longest in (("title", 80), ("body", 4096)):
        for value in ("", "a" * (longest + 1)):
            _refused(
                migrator, f"quick_replies_{column}_check", "quick_replies",
                **{**reply, column: value},
            )  # fmt: skip
