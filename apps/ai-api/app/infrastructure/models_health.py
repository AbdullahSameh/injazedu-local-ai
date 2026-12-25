"""PF-M3.2: the present state of each part of the system (revision 0017). Platform-level."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.infrastructure.models import metadata

system_health = sa.Table(
    "system_health",
    metadata,
    sa.Column("part", sa.Text, primary_key=True),
    sa.Column("state", sa.Text, nullable=False),
    sa.Column("notes", JSONB, nullable=False, server_default=sa.text("'[]'")),
    sa.Column("since", sa.DateTime(timezone=True), nullable=False),
    sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("fresh_until", sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("part ~ '^[a-z_]+$'", name="system_health_part_check"),
    sa.CheckConstraint(
        "state IN ('working', 'unknown', 'attention', 'stopped')", name="system_health_state_check"
    ),
    sa.CheckConstraint("jsonb_typeof(notes) = 'array'", name="system_health_notes_check"),
    sa.CheckConstraint(
        "since <= checked_at AND checked_at < fresh_until", name="ck_health_times"
    ),
)
