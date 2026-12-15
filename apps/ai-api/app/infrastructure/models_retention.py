"""PF-M6b registry and append-only audit record (revision 0014)."""

import sqlalchemy as sa

from app.infrastructure.models import metadata

retention_classes = sa.Table(
    "retention_classes",
    metadata,
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("plan_row", sa.Text, nullable=False),
    sa.Column("category", sa.Text, nullable=False),
    sa.Column("action", sa.Text, nullable=False),
    sa.Column("table_name", sa.Text, nullable=False),
    sa.Column("columns", sa.ARRAY(sa.Text), nullable=False),
    sa.Column("purged_at_column", sa.Text),
    sa.Column("marker_column", sa.Text),
    sa.Column("clock_column", sa.Text, nullable=False),
    sa.Column("period_days", sa.Integer, nullable=False),
    sa.Column("precondition", sa.Text),
    sa.Column("precondition_version", sa.Integer),
    sa.Column(
        "scope_sha256",
        sa.Text,
        sa.Computed(
            "retention_scope_sha256(action, table_name, columns, purged_at_column, "
            "marker_column, clock_column, period_days, precondition, precondition_version)",
            persisted=True,
        ),
        nullable=False,
    ),
    sa.Column("scope_approved_sha256", sa.Text),
    sa.Column("scope_approved_by", sa.Text),
    sa.Column("scope_approved_at", sa.DateTime(timezone=True)),
    sa.Column("first_run_confirmed_sha256", sa.Text),
    sa.Column("first_run_confirmed_by", sa.Text),
    sa.Column("first_run_confirmed_at", sa.DateTime(timezone=True)),
    sa.Column("first_run_confirmed_count", sa.BigInteger),
    sa.Column("enabled_at", sa.DateTime(timezone=True)),
    sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    ),
    sa.CheckConstraint("key ~ '^[a-z0-9_]+$'", name="ck_retention_key"),
    sa.CheckConstraint(
        "category IN ('customer_data', 'conversation_history', 'raw_payloads', 'media', "
        "'technical_logs', 'analytics', 'staff_accounts', 'evaluation_sets')",
        name="ck_retention_category",
    ),
    sa.CheckConstraint("action IN ('archive', 'purge')", name="ck_retention_action"),
    sa.CheckConstraint(
        "cardinality(columns) > 0 AND array_position(columns, NULL) IS NULL",
        name="ck_retention_columns",
    ),
    sa.CheckConstraint("period_days > 0", name="ck_retention_period"),
    sa.CheckConstraint(
        "(precondition IS NULL) = (precondition_version IS NULL)", name="ck_retention_precondition"
    ),
    sa.CheckConstraint(
        "(action = 'purge' AND purged_at_column IS NOT NULL AND marker_column IS NULL) OR "
        "(action = 'archive' AND purged_at_column IS NULL)",
        name="ck_retention_action_shape",
    ),
    sa.CheckConstraint(
        "num_nonnulls(scope_approved_sha256, scope_approved_by, scope_approved_at) IN (0,3)",
        name="ck_retention_approval",
    ),
    sa.CheckConstraint(
        "num_nonnulls(first_run_confirmed_sha256, first_run_confirmed_by, "
        "first_run_confirmed_at, first_run_confirmed_count) IN (0,4)",
        name="ck_retention_confirmation",
    ),
    sa.CheckConstraint(
        "first_run_confirmed_sha256 IS NULL OR action = 'purge'",
        name="ck_retention_confirm_needs_purge",
    ),
)

purge_events = sa.Table(
    "purge_events",
    metadata,
    sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
    sa.Column("class_key", sa.Text, sa.ForeignKey("retention_classes.key"), nullable=False),
    sa.Column("table_name", sa.Text, nullable=False),
    sa.Column("columns", sa.ARRAY(sa.Text), nullable=False),
    sa.Column("scope_sha256", sa.Text, nullable=False),
    sa.Column("outcome", sa.Text, nullable=False),
    sa.Column("reason", sa.Text),
    sa.Column("batch_limit", sa.Integer, nullable=False),
    sa.Column("row_count", sa.Integer, nullable=False),
    sa.Column("min_row_id", sa.BigInteger),
    sa.Column("max_row_id", sa.BigInteger),
    sa.Column(
        "occurred_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.clock_timestamp(),
    ),
    sa.CheckConstraint("outcome IN ('purged','refused')", name="ck_purge_outcome"),
    sa.CheckConstraint(
        "(outcome = 'purged' AND reason IS NULL) OR "
        "(outcome = 'refused' AND reason IS NOT NULL AND reason IN ("
        "'not_purge_class','not_enabled','scope_not_approved','first_run_not_confirmed',"
        "'precondition_mismatch','unknown_precondition'))",
        name="ck_purge_reason",
    ),
    sa.CheckConstraint("batch_limit BETWEEN 1 AND 10000", name="ck_purge_limit"),
    sa.CheckConstraint(
        "row_count >= 0 AND (outcome <> 'refused' OR row_count = 0)", name="ck_purge_count"
    ),
    sa.CheckConstraint(
        "(row_count = 0 AND min_row_id IS NULL AND max_row_id IS NULL) OR "
        "(row_count > 0 AND min_row_id IS NOT NULL AND max_row_id IS NOT NULL "
        "AND min_row_id <= max_row_id)",
        name="ck_purge_range",
    ),
)
sa.Index("ix_purge_events_class_time", purge_events.c.class_key, purge_events.c.occurred_at.desc())
