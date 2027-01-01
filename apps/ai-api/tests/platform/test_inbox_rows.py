"""CM-M3 T1702: the rows that the inbox's tests stand on are rows that the database takes."""

from sqlalchemy import Connection, text

from tests.platform import inbox_rows as rows
from tests.platform.conftest import add_user


def test_each_kind_of_row_can_be_made(migrator: Connection) -> None:
    agent = add_user(migrator, "inbox-rows-agent")
    number, other = rows.add_number(migrator), rows.add_number(migrator)
    talk = rows.talk(migrator, number, ago=600, holder=agent)
    rows.talk(migrator, other, contact=talk.contact, status="resolved")

    late = rows.wrote(migrator, talk, ago=500, received=5)
    seconds = migrator.scalar(
        text("SELECT extract(epoch FROM received_at - provider_ts) FROM messages WHERE id = :i"),
        {"i": late},
    )
    assert seconds == 495

    states = ("queued", "sending", "accepted", "rejected", "blocked", "unknown", "cancelled")
    for state in states:
        rows.replied(migrator, talk, agent, state=state)
    rows.replied(migrator, talk, None)
    found = migrator.execute(
        text("""
            SELECT o.send_state, o.origin, count(m.id) FROM outbound_messages o
            LEFT JOIN messages m ON m.outbound_message_id = o.id
            WHERE o.conversation_id = :c GROUP BY o.id ORDER BY o.id
        """),
        {"c": talk.conversation},
    ).all()
    assert [tuple(row) for row in found] == [
        *((state, "agent", int(state == "accepted")) for state in states),
        ("accepted", "system", 1),
    ]

    rows.noted(migrator, talk, agent)
    rows.happened(migrator, talk, "opened")
    rows.said(migrator, talk, "opt_in", message=late, ago=50, recorded_by=agent)
    rows.said(migrator, talk, message=late)
    verdict = migrator.scalar(
        text("SELECT action FROM contact_consent_state(1, :c, :n) WHERE purpose = 'marketing'"),
        {"c": talk.contact, "n": number},
    )
    assert verdict == "opt_out"
    assert rows.sent_file(migrator, talk) and rows.sent_file(migrator, talk, state="pending")
