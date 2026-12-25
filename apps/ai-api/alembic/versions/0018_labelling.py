"""DE-M1a labelling: rounds, strata, sampled bursts and append-only labels (DE-M1a-E1).

`specs/019-de-m1a-labelling/data-model.md` §1–§7 and §10; D-DE-01, D-DE-05…D-DE-10.
It only adds: four tables, one view, one feature and two permissions. No function, no trigger and
no GRANT. The migrator's default ACL gives both runtime roles every right on a new table, so the
REVOKEs take back what the design does not give (018 F46).
"""

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_TABLES = ("decision_labels", "label_samples", "label_strata", "label_rounds")
_CAPABILITIES = "('labels.create', 'label_rounds.manage')"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE label_rounds (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            number integer NOT NULL CHECK (number > 0),
            group_id bigint NOT NULL,
            first_day date NOT NULL,
            last_day date NOT NULL,
            size_open integer NOT NULL CHECK (size_open BETWEEN 50 AND 200),
            size_declined integer NOT NULL CHECK (size_declined BETWEEN 50 AND 200),
            twice_each integer NOT NULL CHECK (twice_each BETWEEN 0 AND 50),
            policy text NOT NULL CHECK (policy IN ('D_prime')),
            guide_version integer NOT NULL CHECK (guide_version > 0),
            seed bigint NOT NULL,
            status text NOT NULL DEFAULT 'requested'
                CHECK (status IN ('requested', 'ready', 'failed', 'closed')),
            failure text CHECK (failure IN ('nothing_to_label', 'error')),
            rule_version integer,
            burst_gap_s integer,
            without_text integer,
            acknowledgements integer,
            requested_by_user_id bigint NOT NULL REFERENCES users(id),
            requested_at timestamptz NOT NULL DEFAULT now(),
            drawn_at timestamptz,
            closed_by_user_id bigint REFERENCES users(id),
            closed_at timestamptz,
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_label_round_number UNIQUE (tenant_id, number),
            CONSTRAINT ck_label_round_days CHECK (last_day - first_day + 1 IN (7, 14, 21, 28)),
            CONSTRAINT ck_label_round_failure CHECK ((status = 'failed') = (failure IS NOT NULL)),
            CONSTRAINT ck_label_round_drawn CHECK (status <> 'ready' OR (
                drawn_at IS NOT NULL AND rule_version IS NOT NULL AND burst_gap_s IS NOT NULL
                AND without_text IS NOT NULL AND acknowledgements IS NOT NULL)),
            CONSTRAINT ck_label_round_closed CHECK (
                (status = 'closed') = (closed_at IS NOT NULL)
                AND (closed_at IS NULL) = (closed_by_user_id IS NULL))
        )
    """)
    # FR-1102: one round per organisation is open at a time. The panel turns the refusal into words.
    op.execute("""
        CREATE UNIQUE INDEX uq_label_round_open ON label_rounds (tenant_id)
        WHERE status IN ('requested', 'ready')
    """)
    op.execute("""
        CREATE TABLE label_strata (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            round_id bigint NOT NULL,
            stratum text NOT NULL CHECK (stratum IN (
                'open_mention', 'open_exchange', 'open_reply', 'open_rest',
                'declined_ack', 'declined_replied', 'declined_rest')),
            week smallint NOT NULL CHECK (week BETWEEN 1 AND 4),
            population integer NOT NULL,
            sampled integer NOT NULL,
            UNIQUE (tenant_id, id),
            UNIQUE (tenant_id, round_id, id),
            CONSTRAINT uq_label_stratum UNIQUE (tenant_id, round_id, stratum, week),
            -- An empty sample from a stratum with bursts would have no weight (FR-1110).
            CONSTRAINT ck_label_stratum_counts CHECK (
                population >= 0 AND sampled BETWEEN 0 AND population
                AND (population = 0 OR sampled > 0)),
            FOREIGN KEY (tenant_id, round_id) REFERENCES label_rounds (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE label_samples (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            round_id bigint NOT NULL,
            stratum_id bigint NOT NULL,
            subject_type text NOT NULL CHECK (subject_type IN ('telegram_burst')),
            subject_id bigint NOT NULL,
            message_ids bigint[] NOT NULL CHECK (cardinality(message_ids) > 0),
            replied_to_ids bigint[] NOT NULL DEFAULT '{}',
            earlier_ids bigint[] NOT NULL DEFAULT '{}' CHECK (cardinality(earlier_ids) <= 5),
            labels_needed smallint NOT NULL CHECK (labels_needed IN (1, 2)),
            UNIQUE (tenant_id, id),
            CONSTRAINT uq_label_sample UNIQUE (tenant_id, round_id, subject_type, subject_id),
            FOREIGN KEY (tenant_id, round_id, stratum_id)
                REFERENCES label_strata (tenant_id, round_id, id)
        )
    """)
    op.execute("""
        CREATE TABLE decision_labels (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id bigint NOT NULL REFERENCES tenants(id),
            sample_id bigint NOT NULL,
            kind text NOT NULL CHECK (kind IN ('label', 'settlement')),
            needs_team text NOT NULL CHECK (needs_team IN ('yes', 'no', 'unclear')),
            harm_if_missed boolean,
            function text NOT NULL CHECK (function IN (
                'asking', 'discussion', 'informing', 'social', 'offering', 'other')),
            addressee text NOT NULL CHECK (addressee IN (
                'the_team', 'a_member', 'outside_institution', 'unclear')),
            labeller_user_id bigint NOT NULL REFERENCES users(id),
            labelled_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (tenant_id, id),
            CONSTRAINT ck_label_harm CHECK ((needs_team = 'yes') = (harm_if_missed IS NOT NULL)),
            FOREIGN KEY (tenant_id, sample_id) REFERENCES label_samples (tenant_id, id)
        )
    """)
    op.execute("""
        CREATE INDEX ix_decision_labels_sample ON decision_labels (tenant_id, sample_id, id)
    """)

    # FR-1121: the one definition of agreement. A person's newest label counts, and a settlement
    # decides the answer without changing whether the two labels agreed.
    op.execute("""
        CREATE VIEW decision_label_results AS
        WITH latest AS (
            SELECT DISTINCT ON (tenant_id, sample_id, labeller_user_id)
                   tenant_id, sample_id, needs_team, harm_if_missed
            FROM decision_labels WHERE kind = 'label'
            ORDER BY tenant_id, sample_id, labeller_user_id, id DESC
        ),
        votes AS (
            SELECT tenant_id, sample_id, count(*) AS labels,
                   count(DISTINCT ROW(needs_team, harm_if_missed)) AS answers,
                   min(needs_team) AS needs_team, bool_and(harm_if_missed) AS harm_if_missed
            FROM latest GROUP BY tenant_id, sample_id
        ),
        settled AS (
            SELECT DISTINCT ON (tenant_id, sample_id)
                   tenant_id, sample_id, needs_team, harm_if_missed
            FROM decision_labels WHERE kind = 'settlement'
            ORDER BY tenant_id, sample_id, id DESC
        ),
        judged AS (
            SELECT s.tenant_id, s.id AS sample_id, s.round_id, s.stratum_id, s.subject_type,
                   s.subject_id, s.labels_needed,
                   coalesce(v.labels, 0) AS labels, coalesce(v.answers, 0) AS answers,
                   CASE WHEN d.sample_id IS NOT NULL THEN 'settled'
                        WHEN v.answers > 1 THEN 'disagreed'
                        WHEN v.labels >= s.labels_needed THEN 'agreed'
                        ELSE 'waiting' END AS state,
                   coalesce(d.needs_team, v.needs_team) AS n,
                   CASE WHEN d.sample_id IS NOT NULL THEN d.harm_if_missed
                        ELSE v.harm_if_missed END AS h
            FROM label_samples s
            LEFT JOIN votes v ON v.tenant_id = s.tenant_id AND v.sample_id = s.id
            LEFT JOIN settled d ON d.tenant_id = s.tenant_id AND d.sample_id = s.id
        )
        SELECT tenant_id, sample_id, round_id, stratum_id, subject_type, subject_id,
               labels_needed, labels, answers, state,
               CASE WHEN state IN ('agreed', 'settled') THEN n END AS needs_team,
               CASE WHEN state IN ('agreed', 'settled') THEN h END AS harm_if_missed
        FROM judged
    """)

    # §6. The sampler draws, the panel labels, and neither changes what the other wrote.
    op.execute("REVOKE INSERT, DELETE, TRUNCATE ON label_rounds FROM ai_app")
    op.execute("REVOKE DELETE, TRUNCATE ON label_rounds FROM ai_control")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON label_strata, label_samples FROM ai_app")
    op.execute(
        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON label_strata, label_samples FROM ai_control"
    )
    op.execute("REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON decision_labels FROM ai_app")
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON decision_labels FROM ai_control")

    # §7. The feature, its two permissions, and 017 data-model §4's rule for a later permission.
    op.execute("""
        INSERT INTO features (key, label, registered_by, sort_order)
        VALUES ('labelling', 'Labelling', 'DE-M1a', 20)
    """)
    op.execute("""
        INSERT INTO tenant_features (tenant_id, feature_key, enabled) VALUES (1, 'labelling', true)
    """)
    op.execute("""
        INSERT INTO capabilities
            (key, label, is_governance, registered_by, sort_order, group_label, feature_key)
        VALUES
            ('labels.create', 'Label messages', false, 'DE-M1a', 230, 'Labelling', 'labelling'),
            ('label_rounds.manage', 'Manage label rounds', false, 'DE-M1a', 240, 'Labelling',
             'labelling')
    """)
    op.execute("""
        INSERT INTO capability_roles (capability_key, role, default_granted)
        VALUES ('labels.create', 'admin', true), ('label_rounds.manage', 'admin', true)
    """)
    op.execute("""
        INSERT INTO tenant_role_capabilities (tenant_id, role_id, capability_key)
        SELECT r.tenant_id, r.id, c.key
        FROM tenant_roles r
        CROSS JOIN (VALUES ('labels.create'), ('label_rounds.manage')) AS c (key)
        WHERE r.template = 'admin'
    """)


def downgrade() -> None:
    # EC-13: labels are people's work. The way back is the feature switch, never this step. The lock
    # keeps a label from arriving between the check and the drop.
    op.execute("LOCK TABLE decision_labels IN ACCESS EXCLUSIVE MODE")
    op.execute("""
        DO $$
        BEGIN
            IF EXISTS (SELECT FROM decision_labels) THEN
                RAISE EXCEPTION 'labels_exist: decision_labels holds labels; switch the feature off'
                    USING ERRCODE = 'check_violation';
            END IF;
        END $$
    """)
    op.execute("DROP VIEW decision_label_results")
    for table in _TABLES:
        op.execute(f"DROP TABLE {table}")
    # Custom roles lose both permissions too. Audit events written meanwhile stay.
    op.execute(f"DELETE FROM tenant_role_capabilities WHERE capability_key IN {_CAPABILITIES}")
    op.execute(f"DELETE FROM capability_roles WHERE capability_key IN {_CAPABILITIES}")
    op.execute(f"DELETE FROM capabilities WHERE key IN {_CAPABILITIES}")
    op.execute("DELETE FROM tenant_features WHERE feature_key = 'labelling'")
    op.execute("DELETE FROM features WHERE key = 'labelling'")
