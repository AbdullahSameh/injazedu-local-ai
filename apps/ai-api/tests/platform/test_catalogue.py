"""The catalogue, grantable pairs and default permissions (D-PF-43, FR-920)."""

# ruff: noqa: E501  (the expected table reads best one permission per line)

import pytest
from psycopg.errors import ForeignKeyViolation
from sqlalchemy import Connection, text
from sqlalchemy.exc import IntegrityError

# (key, label, group, feature, is_governance, telegram moderator starts with it). FR-920's order.
TELEGRAM = "telegram_moderation"
LABELLING = "labelling"
INBOX = ("Inbox", "inbox", False, False)
CHANNELS = "channels"
EXPECTED = [
    ("attention.view", "See the Live attention queue", "Attention", TELEGRAM, False, True),
    ("attention.manage", "Add or dismiss questions", "Attention", TELEGRAM, False, True),
    ("incidents.view", "See incidents", "Incidents", TELEGRAM, False, True),
    (
        "incidents.open",
        "Open one by hand, from a question or from a possible violation",
        "Incidents",
        TELEGRAM,
        False,
        True,
    ),
    ("incidents.acknowledge", "Acknowledge", "Incidents", TELEGRAM, False, True),
    ("incidents.resolve", "Resolve", "Incidents", TELEGRAM, False, True),
    ("incidents.close_false_positive", "Close as a false positive", "Incidents", TELEGRAM, False, True),
    ("possible_violations.view", "See possible violations", "Classification", TELEGRAM, False, True),
    ("classification_accuracy.view", "See classification accuracy", "Classification", TELEGRAM, False, False),
    ("alerts.view", "See alerts", "Alerts", TELEGRAM, False, True),
    ("alert_rules.view", "See alert rules", "Alerts", TELEGRAM, False, False),
    ("alert_rules.manage", "Create and edit alert rules", "Alerts", TELEGRAM, False, False),
    ("alert_destination.manage", "Choose or stop the alert group", "Alerts", TELEGRAM, False, False),
    ("telegram_groups.view", "See groups", "Groups", TELEGRAM, False, False),
    ("telegram_groups.manage", "Edit groups", "Groups", TELEGRAM, False, False),
    ("group_teams.manage", "Add, end or replace team members", "Groups", TELEGRAM, False, False),
    ("moderators.view", "See moderators", "Moderators", TELEGRAM, False, False),
    ("moderators.manage", "Create and edit moderators", "Moderators", TELEGRAM, False, False),
    ("members.manage", "Manage members", "Management", None, True, False),
    ("role_permissions.manage", "Manage roles", "Management", None, True, False),
    ("security.manage", "Choose the organisation's minimum sign-in", "Management", None, True, False),
    ("audit.view", "See the audit history", "Management", None, True, False),
    ("channels.manage", "Manage channels", "Management", CHANNELS, True, False),
    ("labels.create", "Label messages", "Labelling", LABELLING, False, False),
    ("label_rounds.manage", "Manage label rounds", "Labelling", LABELLING, False, False),
    ("inbox.view", "See conversations, phone numbers and files", *INBOX),
    ("inbox.reply", "Reply, and work in own and free conversations", *INBOX),
    ("inbox.assign", "Assign to others, and act in their conversations", *INBOX),
    ("inbox.agreements", "Take back a stop, and record an agreement to offers", *INBOX),
    ("inbox.marked_documents", "Open every marked document, and remove marks", *INBOX),
    ("inbox.manage", "Manage labels and quick replies", *INBOX),
]  # fmt: skip
REGISTERED_BY = {
    "members.manage": "PF-M3",
    "role_permissions.manage": "PF-M3",
    "audit.view": "PF-M3.2",
    "channels.manage": "PF-M4b",
    "labels.create": "DE-M1a",
    "label_rounds.manage": "DE-M1a",
    **{row[0]: "CM-M3" for row in EXPECTED if row[2] == "Inbox"},
}
AGENTS = ["inbox.view", "inbox.reply"]


def test_the_catalogue(without_php_tenant: None, migrator: Connection) -> None:
    """Amended by PF-M3.1 (2026-12-20), FR-953 and FR-920: 21 permissions, with groups and features.
    Amended by PF-M3.2 (2026-12-24), FR-1023: `audit.view` is the 22nd.
    Amended by DE-M1a (2026-12-25), FR-1126: labelling adds two, 24 in all.
    Amended by PF-M4b (2026-12-28), FR-1437: `channels.manage` is the 25th.
    Amended by CM-M3 (2027-01-01), FR-1650: the inbox adds six, 31 in all, and the Agent role starts
    with two of them."""
    assert migrator.execute(
        text("""
        SELECT key, label, group_label, feature_key, is_governance FROM capabilities
        ORDER BY sort_order
    """)
    ).all() == [row[:5] for row in EXPECTED]
    assert migrator.execute(
        text("""
        SELECT key, registered_by FROM capabilities ORDER BY sort_order
    """)
    ).all() == [(row[0], REGISTERED_BY.get(row[0], "PF-M3.1")) for row in EXPECTED]
    defaults = migrator.execute(
        text("""
        SELECT capability_key, role FROM capability_roles WHERE default_granted ORDER BY 1, 2
    """)
    ).all()
    assert defaults == sorted(
        [(row[0], "admin") for row in EXPECTED]
        + [(row[0], "telegram_moderator") for row in EXPECTED if row[5]]
        + [(key, "agent") for key in AGENTS]
    )
    assert not migrator.scalar(
        text("""
        SELECT count(*) FROM capability_roles r JOIN capabilities c ON c.key = r.capability_key
        WHERE c.is_governance AND r.role <> 'admin'
    """)
    )


def test_tenant_one_holds_its_starting_defaults(
    without_php_tenant: None, migrator: Connection
) -> None:
    """Amended by PF-M3.1 (2026-12-20), FR-953: the pairs live in tenant_role_capabilities."""
    assert not migrator.scalar(
        text("""
        SELECT count(*) FROM (
            SELECT r.template, d.capability_key
            FROM tenant_roles r JOIN capability_roles d ON d.role = r.template AND d.default_granted
            WHERE r.tenant_id = 1
            EXCEPT
            SELECT r.template, g.capability_key FROM tenant_role_capabilities g
            JOIN tenant_roles r ON r.tenant_id = g.tenant_id AND r.id = g.role_id
            WHERE g.tenant_id = 1
        ) AS missing
    """)
    )


@pytest.mark.parametrize("role", ["agent", "owner"])
def test_no_governance_pair(migrator: Connection, role: str) -> None:
    with pytest.raises(IntegrityError) as error:
        migrator.execute(
            text("""
            INSERT INTO tenant_role_permissions (tenant_id, capability_key, role, granted)
            VALUES (1, 'members.manage', :role, true)
        """),
            {"role": role},
        )
    assert isinstance(error.value.orig, ForeignKeyViolation)
