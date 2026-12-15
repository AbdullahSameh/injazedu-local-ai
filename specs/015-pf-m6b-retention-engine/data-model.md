# Data model: PF-M6b — revision `0014` (`0014_retention_engine.py`)

Expand-only. `down_revision = "0013"`. Every object below is created by the migrator, apart from the role (§1).

## §1. The role `ai_retention` (before `0014`; D-PF-29)

The role is created once per cluster by the superuser. A fresh volume gets it from `initdb`; an existing one gets
it from `infra/postgres/retention-role.sql`, which is idempotent.

```sql
-- cluster-wide, once
CREATE ROLE ai_retention NOLOGIN;            -- inside a DO block that skips an existing role
GRANT ai_retention TO ai_migrator;           -- so the migrator can give it the function and drop it on downgrade
-- per database (injaz_ai; injaz_ai_test in development)
GRANT USAGE, CREATE ON SCHEMA public TO ai_retention;   -- Postgres 16 needs CREATE for OWNER TO
```

`0014`'s first statement checks that `ai_retention` exists, has `rolcanlogin = false`, and that
`pg_has_role('ai_migrator', 'ai_retention', 'MEMBER')` holds. `ai_migrator` is the role's only member: neither
runtime role is ever granted it (contract A5). If any check fails it raises a `RuntimeError`, and the
message names `make retention-role` (development) or the production quickstart step.

## §2. `retention_classes` (platform-level, MTD-04)

| Column | Type | Rule |
|---|---|---|
| `key` | `text` PK | `^[a-z0-9_]+$` |
| `plan_row` | `text NOT NULL` | The §10.1 row: `'4'`, `'6'` |
| `category` | `text NOT NULL` | One of `customer_data`, `conversation_history`, `raw_payloads`, `media`, `technical_logs`, `analytics`, `staff_accounts`, `evaluation_sets` |
| `action` | `text NOT NULL` | `archive` or `purge` |
| `table_name` | `text NOT NULL` | An existing table, checked by a test |
| `columns` | `text[] NOT NULL` | Non-empty: the values the class concerns |
| `purged_at_column` | `text NULL` | Required for `purge`, NULL for `archive` |
| `marker_column` | `text NULL` | `archive` only. NULL for both Telegram archive classes (D-PF-22) |
| `clock_column` | `text NOT NULL` | |
| `period_days` | `integer NOT NULL` | `> 0` |
| `precondition` | `text NULL` | A known key (§5) or NULL |
| `precondition_version` | `integer NULL` | Present exactly when `precondition` is |
| `scope_sha256` | `text` **generated, stored** | `retention_scope_sha256(action, table_name, columns, purged_at_column, marker_column, clock_column, period_days, precondition, precondition_version)` (D-PF-24) |
| `scope_approved_sha256`, `scope_approved_by`, `scope_approved_at` | `text`, `text`, `timestamptz` | All NULL or all set |
| `first_run_confirmed_sha256`, `first_run_confirmed_by`, `first_run_confirmed_at`, `first_run_confirmed_count` | `text`, `text`, `timestamptz`, `bigint` | All NULL or all set. Only a purge class may be confirmed |
| `enabled_at` | `timestamptz NULL` | NULL means paused |
| `created_at` | `timestamptz NOT NULL DEFAULT now()` | |

**Checks:**
- `ck_retention_action_shape`: a purge class has `purged_at_column` set and `marker_column` NULL; an archive class
  has `purged_at_column` NULL.
- the all-or-none groups above;
- `ck_retention_confirm_needs_purge`: the confirmation group is set only when `action = 'purge'`.

**Derived, never stored:** a class is *runnable* when all of these hold:
- `action = 'purge'`;
- `enabled_at IS NOT NULL`;
- `scope_approved_sha256 = scope_sha256`;
- `first_run_confirmed_sha256 = scope_sha256`.

**`retention_scope_sha256(...)`**: `LANGUAGE sql IMMUTABLE PARALLEL SAFE`. It returns
`encode(sha256(convert_to(<canonical>, 'UTF8')), 'hex')`, where `<canonical>` is

```
'v1|' || action || '|' || table_name || '|' || <columns sorted, comma-joined> || '|' ||
coalesce(purged_at_column,'') || '|' || coalesce(marker_column,'') || '|' || clock_column || '|' ||
period_days || '|' || coalesce(precondition,'') || '|' || coalesce(precondition_version::text,'')
```

**Seeded by `0014` (FR-703).** No class is approved. The two archive classes are enabled.

| key | plan_row | category | action | table | columns | purged_at | clock | days | precondition | enabled |
|---|---|---|---|---|---|---|---|---|---|---|
| `telegram_message_text` | 4 | conversation_history | archive | `telegram_messages` | `normalized_text`, `original_text` | — | `created_at` | 90 | — | yes |
| `telegram_member_names` | 4 | conversation_history | archive | `telegram_users` | `display_name`, `username` | — | `last_seen_at` | 90 | `telegram_non_moderator` v1 | yes |
| `telegram_update_payloads` | 6 | raw_payloads | purge | `telegram_updates` | `payload` | `payload_purged_at` | `received_at` | 90 | `telegram_update_preserved` v1 | no |

**Privileges:**
- `REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON retention_classes FROM ai_app, ai_control`. SELECT stays.
- `GRANT SELECT ON retention_classes TO ai_retention`.
- The migrator owns the table, and through it the operator commands write.
- No revision sets `scope_approved_*` or `first_run_confirmed_*` (contract R6).

## §3. `purge_events` (append-only, R-7)

| Column | Type | Rule |
|---|---|---|
| `id` | `bigint GENERATED ALWAYS AS IDENTITY` PK | |
| `class_key` | `text NOT NULL REFERENCES retention_classes (key)` | |
| `table_name` | `text NOT NULL` | |
| `columns` | `text[] NOT NULL` | |
| `scope_sha256` | `text NOT NULL` | The hash in force at the call |
| `outcome` | `text NOT NULL` | `purged` or `refused` |
| `reason` | `text NULL` | Set exactly when `refused`: `not_purge_class`, `not_enabled`, `scope_not_approved`, `first_run_not_confirmed`, `precondition_mismatch`, `unknown_precondition` |
| `batch_limit` | `integer NOT NULL` | 1–10,000 |
| `row_count` | `integer NOT NULL` | `>= 0`, and 0 when `refused` |
| `min_row_id`, `max_row_id` | `bigint NULL` | Both set exactly when `row_count > 0` |
| `occurred_at` | `timestamptz NOT NULL DEFAULT clock_timestamp()` | |

Index: `ix_purge_events_class_time (class_key, occurred_at DESC)`.

**Privileges:**
- `REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON purge_events FROM ai_app, ai_control`. SELECT stays.
- `GRANT INSERT ON purge_events TO ai_retention` (an identity column needs no sequence grant).
- Nobody else writes it.

## §4. `telegram_updates` (amended, FR-715, FR-716)

- `payload` becomes nullable.
- `ck_telegram_updates_payload_purged CHECK (payload IS NOT NULL OR payload_purged_at IS NOT NULL)`.
- **Privileges (D-PF-30):**
  - `REVOKE UPDATE ON telegram_updates FROM ai_app, ai_control`;
  - `GRANT UPDATE (id, bot_id, update_id, update_type, chat_id, received_at, processed_at, process_error) ON
    telegram_updates TO ai_app, ai_control`;
  - `GRANT UPDATE (payload, payload_purged_at), SELECT ON telegram_updates TO ai_retention`.
- `ai_retention` also gets SELECT on `telegram_messages` and `moderation_actions`, which the payload verdicts read,
  and SELECT on the verdict view itself (§5).
  The names count reads `moderators`, but it runs as the caller (`retention_dry_run` is invoker), so
  `ai_retention` needs no grant there.
- Index: `ix_telegram_messages_source_update ON telegram_messages (source_update_id)` (D-PF-36).

## §5. Candidate definitions (one per precondition; D-PF-25)

**`retention_telegram_update_verdicts`** (`security_invoker = true`) has the columns `id` and `verdict`:

```sql
SELECT u.id,
  CASE
    WHEN u.payload_purged_at IS NOT NULL                                   THEN 'purged'
    WHEN u.received_at >= now() - make_interval(days => c.period_days)    THEN 'within_period'
    WHEN u.processed_at IS NULL                                            THEN 'unprocessed'
    WHEN u.process_error IS NOT NULL                                       THEN 'failed'
    WHEN u.update_type IN ('message', 'edited_message',
                           'chat_member', 'my_chat_member')                THEN 'only_copy'
    WHEN NOT EXISTS (SELECT 1 FROM telegram_messages  m WHERE m.source_update_id = u.id)
     AND NOT EXISTS (SELECT 1 FROM moderation_actions a WHERE a.source_update_id = u.id) THEN 'not_cited'
    ELSE 'due'
  END AS verdict
FROM telegram_updates u
JOIN retention_classes c ON c.key = 'telegram_update_payloads';
```

The precondition `telegram_update_preserved` v1 declares the table `telegram_updates` and the clock `received_at`.
The view's definition is pinned by a test to that version (contract R7).

**Privileges on the view** (amended 2026-12-14, after the consistency analysis):
- `GRANT SELECT ON retention_telegram_update_verdicts TO ai_retention`. The view runs as its invoker, so when
  `purge_content()` reads it the invoker is `ai_retention`, which needs SELECT on the view as well as on its base
  tables. Without it every purge fails with a permission error.
- `REVOKE INSERT, UPDATE, DELETE ON retention_telegram_update_verdicts FROM ai_app, ai_control`. The migrator's
  default ACL (`infra/postgres/initdb/01-roles.sql:20-21`) grants them on every new table and view. The view is not
  updatable, so they could do nothing, but the ACL should say what is meant. SELECT stays: the dry run runs as its
  caller and reads the view.

**`telegram_non_moderator` v1**, used by `telegram_member_names`, counts a `telegram_users` row only when no
`moderators.telegram_user_id` points at it.

A precondition's table and clock are fixed in `purge_content()` and `retention_dry_run()`, in a small CASE on the
precondition key. A class that names a different table or clock is refused (`precondition_mismatch`).

## §6. Functions

| Function | Security | Owner | EXECUTE | Purpose |
|---|---|---|---|---|
| `retention_scope_sha256(...)` | invoker, IMMUTABLE | migrator | PUBLIC (pure) | The canonical hash (§2) |
| `retention_dry_run(p_class_key text) RETURNS TABLE (verdict text, row_count bigint)` | invoker, STABLE | migrator | `ai_app`, `ai_control`, migrator; revoked from PUBLIC | The counts (FR-717). An archive class gives `archived` and `within_period` (and `moderator` for names). A purge class gives one row per verdict |
| `purge_content(p_class_key text, p_batch_limit integer) RETURNS TABLE (outcome text, reason text, row_count integer)` | **DEFINER**, `SET search_path = pg_catalog, public` | **`ai_retention`** | `ai_app` only; revoked from PUBLIC | D-PF-26 |

Order in the revision: create the function as the migrator, `REVOKE ALL … FROM PUBLIC`, `GRANT EXECUTE … TO ai_app`,
then `ALTER FUNCTION … OWNER TO ai_retention`. The grants carry over to the new owner.

## §7. Downgrade

In order (amended 2026-12-14: `retention_scope_sha256` is dropped last, because the generated column of
`retention_classes` depends on it, and Postgres refuses to drop a function a column uses):
1. Refuse, with the count, if any `telegram_updates.payload IS NULL`.
2. Drop `purge_content`, `retention_dry_run`, the view and the index.
3. Restore `GRANT UPDATE ON telegram_updates TO ai_app, ai_control` and revoke the column grants. Revoke
   `ai_retention`'s grants on `telegram_updates`, `telegram_messages` and `moderation_actions`.
4. Drop the check and restore NOT NULL.
5. Drop `purge_events`, then `retention_classes`, then `retention_scope_sha256`.

After the downgrade, the table and column privileges of `telegram_updates`, compared through `aclexplode`, equal
`0013`'s, and `ai_retention` holds nothing on any table (tested; SC-711).

The role stays: it is cluster-wide, and the next upgrade needs it.

## §8. Settings (D-PF-33) and log keys (D-PF-34)

| Setting | Default | Bounds | Read by |
|---|---|---|---|
| `RETENTION_BATCH_SIZE` | 500 | 1–10,000 | `ai-worker` (the job), `migrate` (dry-run display) |
| `RETENTION_MAX_BATCHES_PER_RUN` | 200 | 1–10,000 | `ai-worker` |

The log whitelist gains `retention_class`, `verdict` and `row_count`.

## §9. Redis (amends 014 `data-model.md` §1; D-PF-31)

| Key | Was | Now |
|---|---|---|
| Job claim | `ai:scheduler:job:{name}:claim`, `PX interval` | `ai:scheduler:job:{name}:claim:{k}`, where `k = floor(now / interval_s)`. TTL is the time left in window k plus one interval |

The lease, the heartbeat and `last_dispatch` are unchanged.
