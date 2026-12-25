# Data Model: DE-M1a — revision `0018`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-DE-01…D-DE-15

`0018_labelling.py`, `down_revision = "0017"`. It only adds: four tables, one view, one feature, two permissions. No function,
no trigger, no GRANT. The DDL was tried on `injaz_ai_test` and rolled back (F56).

Every table has `id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY`, `tenant_id bigint NOT NULL REFERENCES tenants(id)` and
`UNIQUE (tenant_id, id)`. Foreign keys between them lead with `tenant_id`.

## 1. `label_rounds`

| Column | Type | Rule |
|---|---|---|
| `number` | `integer NOT NULL` | > 0; `uq_label_round_number (tenant_id, number)` |
| `group_id` | `bigint NOT NULL` | `telegram_chats.id`, no foreign key (legacy bridge) |
| `first_day`, `last_day` | `date NOT NULL` | Riyadh days, both included; 7, 14, 21 or 28 days |
| `size_open`, `size_declined` | `integer NOT NULL` | 50–200 |
| `twice_each` | `integer NOT NULL` | 0–50 |
| `policy` | `text NOT NULL` | `CHECK (policy IN ('D_prime'))` |
| `guide_version` | `integer NOT NULL` | > 0 |
| `seed` | `bigint NOT NULL` | from PHP's `random_int`, 1 to 2^53 |
| `status` | `text NOT NULL DEFAULT 'requested'` | `requested`, `ready`, `failed`, `closed` |
| `failure` | `text` | `nothing_to_label` or `error`; set exactly when `failed` |
| `rule_version`, `burst_gap_s`, `without_text`, `acknowledgements` | `integer` | facts of the draw; all set when `ready` |
| `requested_by_user_id` / `requested_at` | `bigint NOT NULL → users` / `timestamptz` | |
| `drawn_at` | `timestamptz` | set when `ready` |
| `closed_by_user_id` / `closed_at` | `bigint → users` / `timestamptz` | set together, exactly when `closed` |

`CREATE UNIQUE INDEX uq_label_round_open ON label_rounds (tenant_id) WHERE status IN ('requested', 'ready')` (FR-1102).

**States:** `requested → ready | failed` by `ai_app`; `requested | ready → closed` by `ai_control`. Each change is one guarded
`UPDATE … WHERE status = …`. `failed` and `closed` are final.

## 2. `label_strata`

| Column | Type | Rule |
|---|---|---|
| `round_id` | `bigint NOT NULL` | → `label_rounds` |
| `stratum` | `text NOT NULL` | `open_mention`, `open_exchange`, `open_reply`, `open_rest`, `declined_ack`, `declined_replied`, `declined_rest` |
| `week` | `smallint NOT NULL` | 1–4, from `first_day` |
| `population`, `sampled` | `integer NOT NULL` | N and n: `0 ≤ n ≤ N`, and `n > 0` when `N > 0` |

`UNIQUE (tenant_id, round_id, id)` for the key below, and `uq_label_stratum (tenant_id, round_id, stratum, week)`. A round has a
row for every stratum and week, zeros included.

## 3. `label_samples`

| Column | Type | Rule |
|---|---|---|
| `round_id`, `stratum_id` | `bigint NOT NULL` | together → `label_strata (tenant_id, round_id, id)` |
| `subject_type` | `text NOT NULL` | `CHECK (subject_type IN ('telegram_burst'))` |
| `subject_id` | `bigint NOT NULL` | `telegram_messages.id` of the burst's first message, no foreign key |
| `message_ids` | `bigint[] NOT NULL` | the burst, in order; at least one |
| `replied_to_ids` | `bigint[] NOT NULL DEFAULT '{}'` | stored messages the burst replied to, outside the burst |
| `earlier_ids` | `bigint[] NOT NULL DEFAULT '{}'` | at most 5 |
| `labels_needed` | `smallint NOT NULL` | 1 or 2 |

`uq_label_sample (tenant_id, round_id, subject_type, subject_id)`. The arrays hold `telegram_messages.id`. A Telegram message
number is unique only inside its group.

## 4. `decision_labels` (append-only)

| Column | Type | Rule |
|---|---|---|
| `sample_id` | `bigint NOT NULL` | → `label_samples` |
| `kind` | `text NOT NULL` | `label` (always blind) or `settlement` (never blind) |
| `needs_team` | `text NOT NULL` | `yes`, `no`, `unclear` |
| `harm_if_missed` | `boolean` | set exactly when `needs_team = 'yes'` |
| `function` | `text NOT NULL` | `asking`, `discussion`, `informing`, `social`, `offering`, `other` |
| `addressee` | `text NOT NULL` | `the_team`, `a_member`, `outside_institution`, `unclear` |
| `labeller_user_id` / `labelled_at` | `bigint NOT NULL → users` / `timestamptz NOT NULL DEFAULT now()` | |

`ix_decision_labels_sample (tenant_id, sample_id, id)`.

**Differences from decision plan §8** (dated note there): `round`, `stratum`, `weight_n`, `weight_N` and `policy` are read through
the sample, its cell and its round (EC-9); `blind` became `kind`.

## 5. The view `decision_label_results`

One row per sampled burst, and the only definition of agreement (FR-1121):

1. `latest`: the newest `label` row of each person for the burst.
2. `answers`: how many different pairs (`needs_team`, `harm_if_missed`) those rows hold.
3. `state`: `settled` if a settlement exists; else `disagreed` if `answers > 1`; else `agreed` if there are at least
   `labels_needed` labels; else `waiting`.
4. `needs_team`, `harm_if_missed`: the newest settlement, or the common answer. NULL while `waiting` or `disagreed`.

Columns: `tenant_id, sample_id, round_id, stratum_id, subject_type, subject_id, labels_needed, labels, answers, state,
needs_team, harm_if_missed`. **"17 of 20 agree"** counts, among bursts with `labels ≥ 2`, those with `answers = 1`. A settlement
does not change it.

## 6. Privileges

| | `label_rounds` | `label_strata`, `label_samples` | `decision_labels` |
|---|---|---|---|
| `ai_app` | SELECT, UPDATE | SELECT, INSERT | SELECT |
| `ai_control` | SELECT, INSERT, UPDATE | SELECT | SELECT, INSERT |

The migrator's default ACL gives everything, so `0018` REVOKEs the rest, TRUNCATE included. The view cannot be written through.

## 7. Feature and permissions

| Table | Row |
|---|---|
| `features` | `labelling`, "Labelling", registered by `DE-M1a`, sort 20 |
| `tenant_features` | (1, `labelling`, true) |
| `capabilities` | `labels.create`, "Label messages", group `Labelling`, feature `labelling`, sort 230 |
| | `label_rounds.manage`, "Manage label rounds", the same, sort 240 |
| `capability_roles` | both for `admin`, by default |
| `tenant_role_capabilities` | both, for each organisation's role with `template = 'admin'` |

Neither is a governance permission. The catalogue then has 24.

## 8. Audit vocabulary (amends 017 §15, as 018 §4 did)

| Action | Tenant | Actor | Subject | Metadata |
|---|---|---|---|---|
| `label_round.started` | the organisation | user | `label_round` | `{"number"}` |
| `label_round.closed` | the organisation | user | `label_round` | `{"number"}` |

`number` is a new kind of value: a positive whole number. A label writes no audit event: its row already says who and when.

## 9. Conformance (016 G1)

- `decision_labels`, `label_strata` and `label_samples` join `APPEND_ONLY_TABLES`.
- `KEPT_COLUMNS` gains the nine text columns: `policy`, `status`, `failure`, `stratum`, `subject_type`, `kind`, `needs_team`,
  `function` and `addressee`, each "Closed vocabulary (CHECK …)".
- `tests/support/schema.py::drop_tenancy_objects` drops the view and the four tables first.

## 10. Downgrade to `0017`

1. Raise `labels_exist` if `decision_labels` holds a row (EC-13).
2. Drop the view and the tables, from `decision_labels` up.
3. Delete the permissions from `tenant_role_capabilities`, `capability_roles` and `capabilities`, then the feature from
   `tenant_features` and `features`. Audit events stay.
