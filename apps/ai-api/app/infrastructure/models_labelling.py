"""DE-M1a: rounds, strata, sampled bursts and labels (revision 0018, data-model §1–§5).

The checks live in the revision. Every row is an organisation's own.
"""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from app.infrastructure.models import metadata


def _table(name: str, *columns: sa.Column[Any]) -> sa.Table:
    return sa.Table(
        name,
        metadata,
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column("tenant_id", sa.BigInteger, nullable=False),
        *columns,
    )


label_rounds = _table(
    "label_rounds",
    sa.Column("number", sa.Integer, nullable=False),
    sa.Column("group_id", sa.BigInteger, nullable=False),
    sa.Column("first_day", sa.Date, nullable=False),
    sa.Column("last_day", sa.Date, nullable=False),
    sa.Column("size_open", sa.Integer, nullable=False),
    sa.Column("size_declined", sa.Integer, nullable=False),
    sa.Column("twice_each", sa.Integer, nullable=False),
    sa.Column("policy", sa.Text, nullable=False),
    sa.Column("guide_version", sa.Integer, nullable=False),
    sa.Column("seed", sa.BigInteger, nullable=False),
    sa.Column("status", sa.Text, nullable=False, server_default="requested"),
    sa.Column("failure", sa.Text),
    sa.Column("rule_version", sa.Integer),
    sa.Column("burst_gap_s", sa.Integer),
    sa.Column("without_text", sa.Integer),
    sa.Column("acknowledgements", sa.Integer),
    sa.Column("requested_by_user_id", sa.BigInteger, nullable=False),
    sa.Column(
        "requested_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.Column("drawn_at", sa.DateTime(timezone=True)),
    sa.Column("closed_by_user_id", sa.BigInteger),
    sa.Column("closed_at", sa.DateTime(timezone=True)),
)

label_strata = _table(
    "label_strata",
    sa.Column("round_id", sa.BigInteger, nullable=False),
    sa.Column("stratum", sa.Text, nullable=False),
    sa.Column("week", sa.SmallInteger, nullable=False),
    sa.Column("population", sa.Integer, nullable=False),
    sa.Column("sampled", sa.Integer, nullable=False),
)

label_samples = _table(
    "label_samples",
    sa.Column("round_id", sa.BigInteger, nullable=False),
    sa.Column("stratum_id", sa.BigInteger, nullable=False),
    sa.Column("subject_type", sa.Text, nullable=False),
    sa.Column("subject_id", sa.BigInteger, nullable=False),
    sa.Column("message_ids", ARRAY(sa.BigInteger), nullable=False),
    sa.Column("replied_to_ids", ARRAY(sa.BigInteger), nullable=False, server_default="{}"),
    sa.Column("earlier_ids", ARRAY(sa.BigInteger), nullable=False, server_default="{}"),
    sa.Column("labels_needed", sa.SmallInteger, nullable=False),
)

# Append-only for both runtime roles. The panel writes it, and this side only reads.
decision_labels = _table(
    "decision_labels",
    sa.Column("sample_id", sa.BigInteger, nullable=False),
    sa.Column("kind", sa.Text, nullable=False),
    sa.Column("needs_team", sa.Text, nullable=False),
    sa.Column("harm_if_missed", sa.Boolean),
    sa.Column("function", sa.Text, nullable=False),
    sa.Column("addressee", sa.Text, nullable=False),
    sa.Column("labeller_user_id", sa.BigInteger, nullable=False),
    sa.Column(
        "labelled_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
)
