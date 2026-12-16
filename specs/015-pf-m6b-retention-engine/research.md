# Research: PF-M6b — Automated retention (the retention engine)

**Date**: 2026-12-13 · **Spec**: [spec.md](spec.md) · **Decisions**: D-PF-22…D-PF-40. They continue 014's
platform series, and a grep found no collision.

## §0. Facts read from the code (2026-12-13)

| # | Fact | Evidence |
|---|---|---|
| F1 | `telegram_updates.payload` is `NOT NULL`. `payload_purged_at` already exists, and nothing sets it | `alembic/versions/0003_moderation_ingest.py:28-37` |
| F2 | `telegram_messages.text_purged_at` and `telegram_users.identity_purged_at` exist and are never set. Option C keeps it that way | `0004_moderation_actors.py:30, 101` |
| F3 | `telegram_messages.source_update_id` (NOT NULL) and `moderation_actions.source_update_id` (nullable, unique) are foreign keys to `telegram_updates.id`, the row id | `0004…:110-113`, `0006…:128-144` |
| F4 | `process_update` derives `message`, `edited_message`, `message_reaction`, `chat_member` and `callback_query`. `my_chat_member` and `unknown` derive nothing. A member's reaction, or a membership change unrelated to an incident, leaves no citing row | `app/workers/tasks/moderation/process_update.py:1-87` |
| F5 | Only two code paths UPDATE `telegram_updates`, and both write only `processed_at` and `process_error` | `process_update.py:77`, `drain_pending_updates.py:50` |
| F6 | **The panel reads payloads.** `ModeratorForm::observedAdministratorTgUserIds` reads administrator status from `chat_member` and `my_chat_member` payloads. No table stores that status | `apps/ai-control/app/Filament/Resources/Moderators/Schemas/ModeratorForm.php:151-166` |
| F7 | The other payload readers already treat `payload_purged_at` as "removed": the classifier (E1, P1), the alert renderer, and `rederive_chat`, which skips and counts | `application/moderation/classification.py:180-198`, `alerting.py:218-230`, `scripts/rederive_chat.py:150-165, 368-377` |
| F8 | A re-derivation never resets `telegram_messages.created_at` (`ON CONFLICT … DO NOTHING`). `last_seen_at` is `GREATEST(stored, incoming)` | `messages.py:232, 320`; `identities.py:35-54` |
| F9 | The roles: `ai_migrator`, `ai_app` and `ai_control` log in. None has CREATEROLE. The default ACL gives the runtime roles SELECT, INSERT, UPDATE and DELETE on every table the migrator creates. `POSTGRES_USER` is the cluster superuser (`make psql`) | `infra/postgres/initdb/01-roles.sql`, `02-test-database.sql`, `Makefile:93-96` |
| F10 | Production mounts only `00-extensions.sql` and `01-roles.sql` into `initdb`. Production has no test database | `infra/docker-compose.prod.yml:34-35` |
| F11 | Postgres 16 (`pgvector/pgvector:pg16`) | `infra/docker-compose.yml:5` |
| F12 | The privilege tests connect as `ai_app` and `ai_control` to `injaz_ai_test` (`AI_APP_PASSWORD`, `AI_CONTROL_PASSWORD`, exported by `check.sh`), and upgrade and downgrade the whole chain | `tests/integration/test_db_privileges.py:1-60`, `scripts/check.sh:33` |
| F13 | The scheduler's claim key is `ai:scheduler:job:{name}:claim` with `PX interval`. The clock is injected (`run_forever(clock=…)`) | `application/scheduling/lease.py:68-78`, `cycle.py:130-162` |
| F14 | The log whitelist is `_EXTRA_KEYS`; any key outside it never reaches the output | `app/infrastructure/logging.py:10-19` |
| F15 | No figure-snapshot test exists yet. C-2's control ("same SQL, same values on a fixture database, before and after") is stated in the master plan, but no test implements it. The figures are the functions in `application/moderation/metrics.py` | master §9 C-2; `metrics.py` |
| F16 | The worker consumes only `default` and imports its actors in `app/workers/main.py`. `ai-worker` runs `--queues default` | `app/workers/main.py`, `infra/docker-compose.yml:84` |
| F17 | `MODERATION_TEXT_RETENTION_DAYS` (default 90, positive) is read only by `deliver_alert` for the U4 edit | `workers/tasks/moderation/deliver_alert.py:33`, `config.py:89, 357-362` |

## §1. Decisions

### D-PF-22 — Row 4 becomes two archive classes, with archive state derived and no marker column
- **Decision**: `telegram_message_text` (clock `telegram_messages.created_at`) and `telegram_member_names` (clock
  `telegram_users.last_seen_at`, non-moderators only). Both have a 90-day period and the action `archive`, with no
  marker column. The daily job counts them and writes nothing.
- **Rationale**:
  - §10.2 asks for no migration and no moderation change, and archived text leaves default lists only in PF-M7.
  - A marker column would be stored state that nothing reads. Derived state is this project's rule (TG-M4: state
    derived from the views).
  - Names and text have different clocks. A member's name is in use while they post (F8), so `last_seen_at` is the
    clock §10.1 verifies.
- **Alternatives**:
  - One class covering two tables: the registry describes one table per class.
  - An `archived_at` column on `telegram_messages`: a moderation schema change with no reader.

### D-PF-23 — Only the operator approves, with the migrator's credentials
- **Decision**: `ai_app` and `ai_control` keep SELECT on `retention_classes` and lose INSERT, UPDATE and DELETE.
  Approval, confirmation, enable and pause run in `app/scripts/retention.py` through the `migrate` tool container,
  which connects with `MIGRATOR_DATABASE_URL`.
- **Rationale**:
  - MTD-20 is an approval by the operator. If a runtime role could write it, an application defect or a compromised
    worker could approve its own purge.
  - The migrator's credentials are already the operator's (`make migrate`).
- **Alternatives**:
  - A panel button: the panel role would need the write, which is the risk above, and PF-M6b has no screen.
  - A definer function for approvals: it would have to be executable by someone, which brings back the same
    question.

### D-PF-24 — An approval is bound to a scope hash that the database computes
- **Decision**:
  - `scope_sha256` is a stored generated column: `retention_scope_sha256(…)`, an IMMUTABLE SQL function over the
    canonical text `v1|action|table|columns sorted, comma-joined|purged_at_column|marker_column|clock_column|
    period_days|precondition|precondition_version`, where NULL is written as the empty string.
  - Approval stores `scope_approved_sha256`, and confirmation stores `first_run_confirmed_sha256`.
  - The class can run only while both equal `scope_sha256`.
- **Rationale**:
  - "Any change to its scope clears the approval" (MTD-20) becomes a comparison. It needs no trigger, and a
    migration that edits the scope cannot forget to clear it.
  - The database computes the hash, so Python and SQL cannot disagree (FR-702).
  - A test pins the canonical form and the hash of each seeded class.
- **Alternatives**:
  - A trigger that nulls the approval columns on change: more code, and it can be bypassed by a later
    `ALTER … DISABLE TRIGGER`.
  - Hashing in Python: two definitions.

### D-PF-25 — One candidate definition per precondition: a `security_invoker` view that `purge_content()` and the dry run both read
- **Decision**:
  - `retention_telegram_update_verdicts` (`WITH (security_invoker = true)`) gives each `telegram_updates` row one
    verdict, the first that applies:
    1. `purged`;
    2. `within_period`;
    3. `unprocessed`;
    4. `failed`;
    5. `only_copy`;
    6. `not_cited`;
    7. `due`.
  - The period is joined from `retention_classes`.
  - A precondition declares the table and clock it is written for. `purge_content()` refuses a class whose
    registered table or clock differs from its precondition's (`precondition_mismatch`).
- **Rationale**:
  - The dry run, the daily counts and the purge cannot disagree about which rows are due.
  - `security_invoker` follows multi-tenant §5 rule 4. `ai_retention` reads the base tables through its own
    SELECT grants, so the view grants no extra right. It still needs SELECT on the view itself, because inside
    `purge_content()` it is the invoker (amended 2026-12-14; `data-model.md` §5).
- **Alternatives**:
  - SQL text in Python, with a copy in the function: two definitions.
  - A per-row function: the same logic, harder to count in one pass.

### D-PF-26 — `purge_content()`: dynamic SQL from the registry, bounded by the role's grants
- **Decision**: `purge_content(p_class_key text, p_batch_limit integer) RETURNS TABLE (outcome text, reason text,
  row_count integer)` is plpgsql, `SECURITY DEFINER`, `SET search_path = pg_catalog, public`, and owned by
  `ai_retention`. In order, it:
  1. checks that `p_batch_limit` is between 1 and 10,000;
  2. reads the class;
  3. checks, in order:
     - that it is a purge class;
     - that it is enabled;
     - that the approval hash is current;
     - that the confirmation hash is current;
     - that the precondition is known and matches the class.

     On the first failure it writes a `refused` event with that reason, and returns;
  4. takes `pg_advisory_xact_lock(hashtext('retention:' || key))`;
  5. runs, through `format('%I')` identifiers taken from the registry:

     ```sql
     UPDATE <table> t
        SET <col> = NULL, …, <purged_at> = now()
      WHERE t.id IN (SELECT id FROM <view> WHERE verdict = 'due' ORDER BY id LIMIT n)
        AND t.<purged_at> IS NULL
     RETURNING t.id
     ```
  6. writes one `purged` event with the count and the id range, and returns.
- **Rationale**:
  - "Nulls only the registered columns" is literally what runs.
  - `ai_retention`'s column grants are the outer bound: a registry entry naming an ungranted column fails with a
    privilege error instead of widening the purge.
  - The advisory lock serialises concurrent calls per class. The `IS NULL` guard makes a repeat a no-op (FR-713).
  - Returning the refusal, instead of raising, keeps its event row committed.
- **Alternatives**:
  - A hard-coded UPDATE per class: the registry would then be decoration, and a changed `columns` field would clear
    the approval without changing the behaviour.
  - `FOR UPDATE SKIP LOCKED` through the view: Postgres refuses row locks on a view with sublinks. The class lock
    gives the same exclusivity.

### D-PF-27 — One `purge_events` row per call: zero counts and refusals included
- **Decision**: Each call writes exactly one row, with:
  - its outcome, `purged` or `refused`;
  - its reason, for a refusal;
  - `row_count`, which may be 0;
  - `min_row_id` and `max_row_id`, NULL when the count is 0;
  - `batch_limit`, the `scope_sha256` in force, and the time.

  It never records a value.
- **Rationale**: §6.3 says each call writes one row, and A5 says every call writes `purge_events`. The sum of counts
  equals the rows purged (SC-707). The daily job never calls the function for a class that is not runnable, so a
  quiet production database gains no rows.
- **Alternatives**: Writing only when the count is above 0, which would make a refused or empty call invisible.

### D-PF-28 — Proof of derivation is a citation; only-copy types are kept; no new proofs
- **Decision**: An update is `due` only when all of these hold:
  - it is past 90 days from `received_at`;
  - it is processed and error-free;
  - it is not an only-copy type;
  - a `telegram_messages` or `moderation_actions` row cites it.

  The only-copy types are:
  - `message` and `edited_message`, whose first-posted text and forward flag exist only in the payload (§10.3; until
    PF-M6-E10);
  - `chat_member` and `my_chat_member`, whose administrator status the panel reads from the payload (F6).
- **Rationale**:
  - §10.3 asks for a proof per type. A citing row is the only proof the code supports today (F3, F4).
  - F6 is a new case of "nothing exists only in the payload", found while planning.
  - Leaving it out would let a future approval of row 6 shrink the panel's "observed administrators" list.
- **Consequence for later specs**: PF-M6-E10, as approved, preserves the message types only. The membership types
  stay `only_copy` until a milestone stores administrator status. That gap is recorded here for E10's spec.
- **Alternatives**: A per-type proof function (for example, "the membership is reflected in
  `moderation_actions`"). It does not cover F6, which reads uncited updates too.

### D-PF-29 — `ai_retention` is created by a superuser step, once per cluster
- **Decision**:
  - For fresh volumes:
    - `01-roles.sql` gains `CREATE ROLE ai_retention NOLOGIN`, `GRANT ai_retention TO ai_migrator` and
      `GRANT USAGE, CREATE ON SCHEMA public TO ai_retention`;
    - `02-test-database.sql` repeats the schema grant in `injaz_ai_test`.
  - For existing volumes: the idempotent `infra/postgres/retention-role.sql`, run as `POSTGRES_USER`:
    - in development by `make retention-role`, which covers both databases;
    - in production by the quickstart's one command, which covers `injaz_ai`.
  - `0014` begins by checking that `ai_retention` exists, is NOLOGIN and is a role `ai_migrator` belongs to.
    Otherwise it raises, naming the step.
- **Rationale**:
  - Without CREATEROLE the migrator cannot create a role (F9).
  - Postgres 16 lets a role give an object to another role only if it can `SET ROLE` to it, and only if the new
    owner has CREATE on the schema (`ALTER FUNCTION … OWNER TO`).
  - Membership with inherit is harmless, because the migrator already owns every object `ai_retention` touches.
  - CREATE on `public` for a NOLOGIN role that only the migrator can assume adds no capability to any login.
  - The function's dynamic SQL uses only `%I` identifiers from a registry that only the migrator writes.
- **Alternatives**:
  - CREATEROLE for the migrator: still a superuser step, and a broader one.
  - A migrator-owned definer: refused by MTD-17 and ISS-53.

### D-PF-30 — FR-716: narrowing `telegram_updates` needs a table-level revoke and per-column grants
- **Decision**: `0014` runs `REVOKE UPDATE ON telegram_updates FROM ai_app, ai_control`. It then grants
  `UPDATE (id, bot_id, update_id, update_type, chat_id, received_at, processed_at, process_error)` to both roles.
  `ai_retention` gets `UPDATE (payload, payload_purged_at)`. The downgrade restores the table-level grant.
- **Rationale**:
  - In Postgres a column-level REVOKE has no effect while a table-level UPDATE grant exists. The table grant has
    to go, and every other column has to be granted back.
  - The list is pinned in the revision. A test asserts that it equals "every column except the two", so a later
    column is a visible, deliberate grant (for example PF-M1b's attempt cap).
- **Alternatives**: Computing the list from the catalogue at migration time, which hides the decision.

### D-PF-31 — Scheduler claims are keyed to aligned windows (T647, first open item)
- **Decision**:
  - The claim key becomes `ai:scheduler:job:{name}:claim:{k}`, where `k = floor(now / interval_s)`.
  - Its TTL is the time left in the window plus one interval.
  - Release after a failed send deletes that window's key.
  - The heartbeat, the last-dispatch times and lateness (FR-611a) are unchanged.
- **Rationale**:
  - Each window is dispatched at most once, even with clock skew between Redis and the process, because window
    k's key outlives window k.
  - SC-601's "exactly once" now holds per window.
  - The daily job lands just after 00:00 UTC, which is 03:00 in Riyadh, outside teaching hours.
- **Alternatives**:
  - Rewording SC-601 only: this leaves a daily job's start time at an arbitrary first boot, drifting by up to one
    cycle a day.
  - One key with `PXAT` at the window's end: it depends on the Redis and process clocks agreeing.
- **Amends**: PF-M1a's contract C3 and SC-601, and the claim assertions in `tests/scheduling/test_cycle.py` and
  `test_lease.py`, each with a dated note.

### D-PF-32 — The daily job
- **Decision**:
  - Registration: `retention_daily` in `build_registry()`, every 86,400 s, sending the `run_retention` actor
    (`app/workers/tasks/retention.py`, queue `default`, `max_retries=0`), imported in `app/workers/main.py`.
  - The body, `app/application/retention/run.py`, runs as `ai_app` through the worker session:
    1. For every class, in key order, it calls `retention_dry_run(key)` and logs one line per verdict.
    2. For each enabled and runnable purge class, it calls `purge_content(key, RETENTION_BATCH_SIZE)`, each call in
       its own transaction.
    3. It stops when a call returns fewer rows than the batch size, or after `RETENTION_MAX_BATCHES_PER_RUN` calls,
       and logs the total.
  - A class that fails is logged with its key, and the others continue.
- **Rationale**:
  - The job is idempotent, so a failed run is redone the next day. `max_retries=0` keeps one run per day, so the
    counts read cleanly.
  - Per-batch transactions bound the lock time and make an interruption safe.
- **Alternatives**: A dedicated queue or worker, which is not justified for one call a day.

### D-PF-33 — Settings
- **Decision**:

  | Setting | Default | Bounds |
  |---|---|---|
  | `RETENTION_BATCH_SIZE` | 500 | 1–10,000 |
  | `RETENTION_MAX_BATCHES_PER_RUN` | 200 | 1–10,000 |

  They are passed to `ai-worker` and `migrate`. The settings-read audit (FR-622) covers them.
- **Rationale**: 100,000 rows a night is enough for any backlog row 6 will face, in transactions of about 500
  updates.

### D-PF-34 — Log keys
- **Decision**: `_EXTRA_KEYS` gains `retention_class`, `verdict` and `row_count`. They hold a class key, a fixed
  reason word and an integer, never a value.
- **Amends**: PF-M1a's FR-623, which said "tenant_id and nothing else". The dated note is beside it.

### D-PF-35 — The first figure-snapshot test (C-2)
- **Decision**:
  - `tests/support/figure_snapshot.py` calls every figure function in `application/moderation/metrics.py` over a
    fixture database and returns a comparable structure.
  - A2's test seeds incidents, items, classifications and updates. It snapshots the figures, approves and confirms
    the payload class in the test database, runs the job, and snapshots again.
- **Rationale**: F15. The helper is reusable by later schema milestones, as C-2 asks.

### D-PF-36 — `payload` nullable, guarded by a check; the downgrade refuses after a purge
- **Decision**:
  - `ALTER COLUMN payload DROP NOT NULL`;
  - add `ck_telegram_updates_payload_purged CHECK (payload IS NOT NULL OR payload_purged_at IS NOT NULL)`;
  - add `ix_telegram_messages_source_update` on `telegram_messages (source_update_id)`. The foreign key has no
    index (grep of `alembic/versions`), and the verdict view's `NOT EXISTS` reads it for every update. It is
    additive and changes no behaviour;
  - the downgrade counts rows with a NULL `payload` and raises with that count when there are any.
- **Rationale**:
  - The change is expand-only (§10.1 row 6).
  - The check makes a NULL payload provably the result of a purge.
  - A downgrade cannot restore purged values, so it says so instead of failing half-way.

### D-PF-37 — Where the engine lives
- **Decision**:
  - `app/application/retention/` is a platform package: the registry reader, the run, and the operator commands'
    logic.
  - It imports no moderation module. It reaches Telegram tables only through `retention_dry_run()` and
    `purge_content()`.
  - `scripts/check.sh` gains a boundary rule: `app/application/retention` imports neither
    `app.{domain,application}.moderation` nor `app.workers.tasks.moderation`.
- **Rationale**: It is the same boundary as scheduling (014 N3). Moderation's own checks need no change.
- **Amended 2026-12-14 (consistency analysis):** `scripts/check.sh`'s existing reverse rule (check 2, lines 87–100)
  already refuses any `app/application/` module outside `moderation/` that imports `app.*moderation*`. It covers
  `app/application/retention`, so no new rule is added; T716 proves it with a probe test.

### D-PF-38 — No panel screen
- **Decision**: Retention is visible through `make retention-status`, the daily log lines and `purge_events`. A panel
  page comes with PF-M6a or later.
- **Rationale**: Nothing switches on in PF-M6b. A screen would be a feature with no data behind it.

### D-PF-39 — The amendments
- **D-TG-11** (`docs/plan/telegram/telegram-moderation-intelligence.md` §19.2) gets a dated note. It says:
  - the text and names follow option C (archived, no purge, review by 2027-12-10);
  - payloads follow §10.3 through the engine;
  - "a hard delete of columns" still holds;
  - `MODERATION_TEXT_RETENTION_DAYS` now means only TG-M6 U4's 90 days.
- **`CLAUDE.md`** "No `GRANT` in a migration" becomes: no GRANT except the kinds in multi-tenant §5 rule 3 (`0014`
  first).
- **Multi-tenant §10.4**: "legacy tables keep their privileges until PF-M7, except `telegram_updates.payload` and
  `payload_purged_at` (PF-M6b, FR-716)".
- **PF-M1a**: C3, SC-601 and FR-623 (D-PF-31, D-PF-34).
- **`.env.example` and `.env.production.example`**: the `MODERATION_TEXT_RETENTION_DAYS` comment.

### D-PF-40 — Testing approach
- **Decision**:
  - Every database test runs against `injaz_ai_test` through the existing guard, as the migrator, `ai_app` or
    `ai_control` (F12).
  - A test that purges deletes the rows it seeded, so the chain's downgrade, which refuses after a purge, stays
    usable.
  - The concurrency test uses two connections, each calling `purge_content()` at the same time.
  - The scheduler tests use small intervals and the injected clock, as in 014.
- **High-risk behaviour tested**:
  - eligibility, per verdict;
  - refusals, per reason and per scope field;
  - privileges, per role and per object, including the full ACL of `ai_retention`;
  - definer ownership, from `pg_proc`;
  - idempotence and concurrency;
  - the figure snapshot;
  - each payload reader;
  - the two archive clocks;
  - window alignment;
  - the migration's role check and its downgrade refusal.

## §1a. Amendments after the consistency analysis (2026-12-14, operator-approved)

None of these changes a decision above. Each makes the documents agree with one, or adds a test for it.

| # | What | Where |
|---|---|---|
| 1 | `ai_retention` gets SELECT on the verdict view, which `purge_content()` reads as its invoker (D-PF-25) | `data-model.md` §5, contract A1 |
| 2 | The downgrade drops `retention_scope_sha256` last, after the table whose generated column uses it (D-PF-36) | `data-model.md` §7 |
| 3 | The spec's operator commands are `enable` and `pause`, as in contract O | spec FR-704, FR-719, FR-720, US2 |
| 4 | FR-711 lists all six refusal reasons, in contract P3's order | spec FR-711 |
| 5 | The runtime roles keep only SELECT on the verdict view; the default ACL's write grants are revoked | `data-model.md` §5, contract A3 |
| 6 | FR-706 and FR-623 are cited; T716 relies on check 2 (D-PF-37) | tasks T705, T709, T710, T716; spec FR-727 |
| 7 | FR-710 drops "skipping locked rows": D-PF-26 rejected `SKIP LOCKED` and serialises on the class lock | spec FR-710 |
| 8 | Bypass guards made explicit and tested: no revision sets an approval (R6); the verdict view and `purge_content()` are pinned (R7); `ai_retention`'s only member is the migrator, and neither runtime role can create in `public` (A5) | contract R6, R7, A5; T707, T724, T742 |
| 9 | Privileges tested by acting as the real roles, `ai_retention` through `SET ROLE` (A6); none may skip | contract A6; T724, T736 |
| 10 | A run interrupted part-way is specified and tested (J7); the actor's `max_retries=0` is asserted | spec FR-707, SC-707; T710, T711 |
| 11 | Forward migration and rollback restore `0013`'s privileges exactly (SC-711) | spec FR-726; `data-model.md` §7; T707 |
| 12 | Membership payloads are tested end to end as never purged, and lifting that needs a new precondition version | spec FR-718, SC-704; T723 |

## §2. Risks

| Risk | Control |
|---|---|
| A purge removes something still needed | Nothing is approved in PF-M6b. Verdicts keep the only-copy types (D-PF-28), and approval is the operator's (D-PF-23) |
| The registry and the function disagree | One view per precondition, and the precondition-mismatch refusal (D-PF-25) |
| A later column on `telegram_updates` is not updatable by the app | The pinned list, and the test that compares it with the catalogue (D-PF-30) |
| `0014` reaches production before the role exists | The revision checks and stops with the command to run. `deploy.sh` dumps first, so nothing half-applies |
| A change to the verdict view keeps an old approval valid | The view's definition is pinned to its precondition version (R7, T742); a change needs a new version, so a new hash and approval |
| The daily dry run of row 6 is slow on a large table | One pass at 03:00 Riyadh. `moderation_actions.source_update_id` is indexed by its unique constraint, and `0014` adds `ix_telegram_messages_source_update` (D-PF-36). The time is measured in the development smoke (quickstart §1) |

## §3. Development smoke and production evidence

**T703 — 2026-12-14, done.** `make retention-role` was run twice against development. Both runs succeeded in
`injaz_ai` and `injaz_ai_test`. The second run only printed Postgres's "already been granted" notice for the
membership, and changed nothing. In both databases `rolcanlogin` is false,
`pg_has_role('ai_migrator', 'ai_retention', 'MEMBER')` holds, `ai_retention` has CREATE on `public`, and its only
member is `ai_migrator`. (A first attempt from a sandboxed session could not reach the Docker socket.)

**T708 — 2026-12-14.** `tests/retention/test_migration_0014.py` passes against `injaz_ai_test`: 12 passed, none
skipped, the forward-and-rollback cycle included. A rolled-back smoke as `ai_app` passed:
- `retention_dry_run` ran for all three classes;
- `purge_content` refused with `not_enabled` and `not_purge_class`;
- once made runnable, `purge_content` purged 0 rows (the test database has no updates);
- a direct UPDATE of `payload` was refused.

The purge path against seeded data is Phase 5's (T722–T724).
Deviation, kept: `purge_content` also returns `precondition_mismatch` for a class key other than
`telegram_update_payloads`. The verdict view takes its period from that class's row, so another class with the same
precondition would be judged with that row's period instead of its own. The dry run raises for the same case.

**T742 / T725 — 2026-12-14.** The definition pins were taken from `injaz_ai_test` at revision `0014`, on Postgres 16:
- `retention_telegram_update_verdicts` (`pg_get_viewdef(…, true)`), pinned to `telegram_update_preserved` v1:
  `fc64a24e6244932bae4722582cedd08a31cf1f4a9342cc12a8de8a813d1cdf3c`;
- `purge_content(text, integer)` (`prosrc`): `3b23b12c4a3c01f98904e996921bb0f4ef526ea9448655ba83d1e5a7092d6a6e`.

Phase 5's tests (`test_verdicts.py`, `test_purge_content.py`, `test_privileges.py` and `test_definition_pins.py`)
pass against `injaz_ai_test`, with none skipped. No test disagreed with `data-model.md`, so `0014` is unchanged.
`pg_get_viewdef`'s output can change between Postgres major versions, so a major upgrade may need the view pin
re-taken in review.

### T738 — Acceptance evidence

The reviewer reported **299 passed, none skipped** for Phases 1–7 against `injaz_ai_test` and Redis.
The scheduling tests passed three consecutive runs. T736 still requires the full `make check` and
confirmation from pytest's `-rs` summary that no retention or integration privilege test was skipped.

The A numbers below are the PF-M6 acceptance criteria in multi-tenant §14, scoped to Telegram for PF-M6b.
A6 covers **both** SC-701 and SC-710. Test paths are relative to `apps/ai-api/` unless marked otherwise.
Step numbers refer to [quickstart.md](quickstart.md). Pending checks have no recorded result yet.

| Criterion | PF-M6 | Evidence and expected result | Remaining verification |
|---|---|---|---|
| SC-701 | A6 | `tests/retention/test_migration_0014.py::test_three_classes_arrive_without_approval_or_confirmation` verifies the initial policy. `tests/retention/test_run.py::test_default_run_only_reports_counts` checks unchanged text, names and payloads, no new events and a skipped purge. | T737 done (2026-12-14, below). T741 done (2026-12-16, below): the job ran at 00:00 UTC, 0 purges, 0 markers and 0 purge events; the text checksum unchanged, and the names checksum explained by ingestion. |
| SC-702 | A10 | `tests/retention/test_refusals.py::test_first_failed_check_records_one_refusal` checks zero changes without approval, confirmation or enablement. `tests/retention/test_refusals.py::test_changed_scope_invalidates_approval` varies each scope field. `tests/retention/test_operator.py::test_cli_writes_report_committed_state_without_logging_names` checks that pausing disables a runnable class. | Covered by the phase tests. |
| SC-703 | A5 | `tests/retention/test_privileges.py::test_runtime_update_columns` and `tests/retention/test_privileges.py::test_runtime_retention_reads_only` check both logins. `tests/retention/test_privileges.py::test_only_app_can_call_the_only_definer` checks the owner, search path and EXECUTE. `tests/retention/test_purge_content.py::test_only_due_in_id_order_then_zero` checks the changed columns and one value-free event per batch, including zero. `tests/retention/test_refusals.py::test_first_failed_check_records_one_refusal` covers refused calls. | Done: T736, no skip under `tests/retention/` or `test_db_privileges.py`. |
| SC-704 | A12 | `tests/retention/test_verdicts.py::test_verdict_and_dry_run` checks all five keep reasons, precedence and count changes. `tests/retention/test_purge_content.py::test_only_due_in_id_order_then_zero` verifies kept rows, including both cited membership types at 200 days. | Done: T737, 119 of 119 rows. |
| SC-705 | A1 | The sequential case of `tests/retention/test_run.py::test_duplicate_runs_count_each_row_once` checks that the first run clears the eligible rows. `tests/retention/test_run.py::test_batch_cap_leaves_work_for_the_next_run` checks the smaller budget leaves 3, 1 and then 0 due. | Covered in the test database. The deployed payload class stays off. |
| SC-706 | A2 | `tests/retention/test_figure_snapshot.py::test_figures_survive_a_committed_purge` verifies the two cited reaction payloads were removed and all 19 public moderation figures compare equal before and after. | Covered by the phase tests. |
| SC-707 | — | `tests/retention/test_run.py::test_duplicate_runs_count_each_row_once` covers sequential and concurrent runs. `tests/retention/test_run.py::test_interrupted_batch_rolls_back_its_rows_and_event` verifies rollback and recovery. Event counts sum to the rows purged. | Covered by the phase tests. |
| SC-708 | — | `tests/scheduling/test_cycle.py::test_two_instances_dispatch_each_job_once_in_each_of_30_windows` checks each job in every window. `tests/scheduling/test_scheduler_main.py::test_registry_enqueues_daily_retention` verifies the daily interval and worker queue. | T737: the restart dispatched on its first cycle in window 20801, as A2 requires. The first 00:00 UTC dispatch is read the next morning (§1.4). Production: dispatched at 00:00:01 UTC on 2026-12-16 (T741). |
| SC-709 | — | `tests/retention/test_purged_payload_readers.py::test_classifier_excludes_removed_input`, `tests/retention/test_purged_payload_readers.py::test_alert_reports_removal_before_the_age_limit` and `tests/retention/test_purged_payload_readers.py::test_rederive_skips_and_counts_removed_captures` cover the Python readers. The panel check is `apps/ai-control/tests/Feature/ModeratorObservedAdministratorsPurgedPayloadTest.php::test_a_removed_membership_payload_contributes_no_administrator`. | Done: T736, `make check` green. |
| SC-710 | A6 | `tests/moderation/alerts/test_refresh.py::test_crossing_the_retention_age_edits_the_excerpt_out` covers the age edit. `tests/retention/test_purged_payload_readers.py::test_alert_reports_removal_before_the_age_limit` covers removal before expiry. §3.4 must return zero stale excerpts. | T735 done: 0 in development. T741 done: 0 in production (2026-12-16). |
| SC-711 | — | `tests/retention/test_migration_0014.py::test_forward_and_rollback` checks upgrade, downgrade, removal of revision objects, restoration of the 0013 privileges and NOT NULL, and re-upgrade. `tests/retention/test_migration_0014.py::test_downgrade_refusal_is_atomic` covers the guard after a purge. | Covered by the phase tests. |

**T736 — 2026-12-14, `make check` green.** Python: 2,097 passed and 9 skipped. PHP Feature: 304 tests passed.
ruff, mypy, the boundary checks and the secret scan all passed. None of the 9 skips is under `tests/retention/` or in
`tests/integration/test_db_privileges.py` (contract A6); all 9 predate PF-M6b. The first two runs failed, and the
final review fixed both causes:
- **Found by review: the migration tests' drop-to-empty helpers left `0014`'s objects behind.** The 12
  `_drop_all` helpers (`tests/integration/test_migrations.py`, `test_migration_0002.py` and ten under
  `tests/moderation/*/test_migration_00*.py`) drop tables by name. No CASCADE reaches `retention_classes`,
  `purge_events` or the three functions. The next upgrade from empty then failed at `0014` with
  DuplicateFunction, and left `injaz_ai_test` without a schema, which caused 828 errors. Fix:
  `tests/support/schema.py::drop_retention_objects`, called first in every helper. A later revision that creates
  an object no CASCADE reaches must be added there.
- `tests/moderation/alerts/test_alert_views.py::test_the_downgrade_refuses_while_an_alert_act_exists` hard-coded
  `0013` as head. It now compares with the current head, with a dated note.

**T737 — 2026-12-14, development smoke (quickstart §1).** The Python images were rebuilt, and `injaz_ai` was
migrated from `0013` to `0014` before the services were recreated.
1. `make retention-status` lists the three classes. The archive classes are enabled. `telegram_update_payloads` is
   not approved, not confirmed, not enabled and not runnable (`not_enabled`).
2. `make retention-dry-run CLASS=telegram_update_payloads` reports `within_period` 119 and every other verdict 0.
   That is 119 rows, `telegram_updates`' count. The SQL takes 2.4 ms. Text: `archived` 0, `within_period` 90.
   Names: `archived` 0, `within_period` 1, `moderator` 2.
3. The recreated `ai-scheduler` won the lease at 10:45:02.62 UTC and dispatched `retention_daily` on its first
   cycle. `ai-worker` logged 13 lines at 10:45:02.96: one per class and verdict, in key order, then
   `retention skipped (not_enabled)` with `verdict = not_runnable`. The logs hold no values. The manual send logged
   the same 13 lines. Corrected command: quickstart's form imported the actor without the worker's broker and
   failed with a refused connection to `localhost:6379`, so §1.3 now imports through `app.workers.main`.
   Checksums of text (90 rows), names (3) and payloads (119) are identical before and after both runs. There are
   0 NULL payloads and 0 `purge_events` rows.
4. `make health` reports `ok`, and `scheduler` reports `retention_daily` with interval 86,400 s, last dispatched
   32 s earlier. Redis holds `ai:scheduler:job:retention_daily:claim:20801`, today's window,
   `floor(epoch / 86400)`. The first dispatch at 00:00 UTC is to be read on 2026-12-15.

**T735 — 2026-12-14.** Quickstart §3.4's SC-710 query, run read-only (`default_transaction_read_only=on`) against
`injaz_ai`, returns **0**. Development has 5 alerts, 4 of them sent and rendered with an excerpt, all recent, so
the joins run over real rows.

**T739–T740 — 2026-12-15, production.** PF-M1a (`d6667b4`) was deployed first, and `/health` gave `ok` with the
scheduler alive. T739: `infra/postgres/retention-role.sql` was sent over SSH, because the script was not yet on the
server. It printed `ai_retention ready`, and the check gave `rolcanlogin=f`, MEMBER and SET for `ai_migrator`,
CREATE on `public`, with `ai_migrator` the only member. T740: `ab9df3bf56de` was deployed. The dump
`injaz_ai-20261215T160915Z-before-d6667b40e3eb.dump` (5.6 MB) was taken, and `0013 → 0014` was applied.
- `retention status`: the two archive classes `not_purge_class`; the payload class `not_enabled`; nothing
  approved or confirmed.
- The scheduler dispatched on its first cycle. At 16:09:53 UTC the worker logged 13 count lines with no values:
  - names: archived 0, moderator 2, within_period 4,675;
  - text: archived 0, within_period 18,561;
  - payloads: within_period 28,642, every other verdict 0, then `retention skipped (not_enabled)`.

**T741, the "before" half — 2026-12-15 16:20:47 UTC.** These are the bounds for the morning comparison, because
production keeps receiving rows: messages ≤ 18,750, users ≤ 19,417, updates ≤ 28,835.
- text md5 `e4336a453556025e353ed3fa341620f0`;
- names md5 `0724046c79ac4e34396ae1c52a1853ce`;
- NULL payloads, the three purge markers, and `purge_events` are all 0.

**T741, the "after" half — 2026-12-16, production. A6, SC-701 and SC-710 hold.**
- The scheduler dispatched `retention_daily` at 00:00 UTC. The worker logged the same 13 count lines from 00:00:01
  to 00:00:02 UTC, and the payload class ended `retention skipped (not_enabled)`.
- **Text:** the md5 over messages ≤ 18,750 is unchanged, `e4336a45…`.
- **Names:** the md5 over users ≤ 19,417 changed (`0724046c…` → `de25f7c1…`). The cause is ingestion, not
  retention: 307 of those users were active after the snapshot, and ingestion refreshes `username` and
  `display_name` from each update.
  - The names class is an archive class that `purge_content()` refuses.
  - `identity_purged_at` is set on 0 rows, and `purge_events` holds 0 rows.
- **Purges:** 0 NULL payloads, 0 purge markers, 0 purge events.
- **SC-710 (quickstart §3.4):** 0 stale alert excerpts.
- **Quickstart §3.3, amended 2026-12-16:** its whole-table checksums assumed no new rows. It now compares row by
  row, over the rows present at the first check, and explains each change. Its three lines:
  - a member's edit (`edited_at` after the first check) is legitimate;
  - an identity refresh (`last_seen_at` after the first check) is legitimate;
  - a removal through `purge_content()` is authorized only for a confirmed purge class.

  Anything else stops the check. The pipeline was tried read-only against production on 2026-12-16.
- **Not caused by the deploys:** the 2026-12-15 model-queue backlog, which delayed detection by 4–5 hours. It was a
  6,359-message day, recorded as PF-M2 evidence in master §14.3.
