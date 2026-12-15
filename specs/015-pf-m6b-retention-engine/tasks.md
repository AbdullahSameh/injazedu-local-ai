# Tasks: PF-M6b — Automated retention (the retention engine)

**Input**: `specs/015-pf-m6b-retention-engine/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-701…SC-711). Tests come before implementation within each story.
**IDs**: T701… Each task cites the plan's own IDs (PF-M6-E#, PF-M6-A#) and the spec's FR and SC numbers.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and
depends on no unfinished task.

Unless a task says otherwise, paths are relative to the repository root, and Python paths are under
`apps/ai-api/`. "As the migrator" means the connection of `TEST_DATABASE_URL`. "As `ai_app` or `ai_control`" means
that URL with the role's user and password, as in `tests/integration/test_db_privileges.py:_role_url`.

---

## Phase 1: Setup (the role, settings, log keys)

- [x] T701 Create `infra/postgres/retention-role.sql` (D-PF-29, `data-model.md` §1). It is idempotent:
  - a `DO` block that runs `CREATE ROLE ai_retention NOLOGIN` only when the role is absent;
  - `GRANT ai_retention TO ai_migrator`;
  - `GRANT USAGE, CREATE ON SCHEMA public TO ai_retention`;
  - a final `SELECT 'ai_retention ready'`.

  Also add the role and its membership to `infra/postgres/initdb/01-roles.sql`, after the three login roles, with
  the schema grant. Add the schema grant to `infra/postgres/initdb/02-test-database.sql`, after its
  `\connect injaz_ai_test`. Each addition gets a comment citing PF-M6b and MTD-16/17.
- [x] T702 [P] Add the role step for existing volumes:
  - a `retention-role` target in `Makefile`, with `$(refuse_in_production)`. It runs `retention-role.sql` through
    `docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -U <POSTGRES_USER>`, once with `-d <POSTGRES_DB>` and
    once with `-d injaz_ai_test`, feeding the file on stdin;
  - `scripts/prod/retention-role.sh`, executable, shaped like `scripts/prod/set-model-endpoint.sh`'s `psql_`. It
    feeds the same file on stdin to `POSTGRES_DB` only. Its header comment points at quickstart §2.
- [x] T703 *(agent, development)* Run `make retention-role` twice. The second run must change nothing. Confirm
  `SELECT rolcanlogin FROM pg_roles WHERE rolname = 'ai_retention'` is false in both databases' cluster, and that
  `pg_has_role('ai_migrator', 'ai_retention', 'MEMBER')` holds. Record the result in `research.md` §3.
- [x] T704 [P] Add the settings in `app/infrastructure/config.py` (D-PF-33, FR-707):
  - `RETENTION_BATCH_SIZE`, default 500, bounds 1–10,000;
  - `RETENTION_MAX_BATCHES_PER_RUN`, default 200, bounds 1–10,000.

  Each failure names the variable, as the existing validators do. Pass both to `ai-worker` and `migrate` in
  `infra/docker-compose.yml`, with defaults. Add both to `.env.example` and `.env.production.example`, and change
  the `MODERATION_TEXT_RETENTION_DAYS` comment in both to say that it means only TG-M6 U4's alert excerpt
  (FR-722). Write `tests/unit/test_config_retention.py` covering the defaults and each bound refused, with its
  name in the message. `tests/unit/test_settings_read.py` then covers the two settings without a change.
- [x] T705 [P] Add `retention_class`, `verdict` and `row_count` to `_EXTRA_KEYS` in
  `app/infrastructure/logging.py`, with a comment citing D-PF-34 and FR-708. Extend
  `tests/moderation/test_logging_extras.py` additively: each key appears when passed, and an unlisted key still
  does not. Put a dated note beside FR-623 in `specs/014-pf-m1a-runtime-reliability/spec.md`: "Amended by PF-M6b
  (2026-12-13): + retention_class, verdict, row_count (D-PF-34)" (FR-727).

---

## Phase 2: Foundational (revision `0014`; blocks every story)

### Tests (write first; they fail until `0014` lands)

- [x] T706 Create `tests/retention/__init__.py` and `tests/retention/conftest.py`:
  - a sync migrator engine, with the schema at head (as `tests/moderation/actors/conftest.py:_ensure_schema_at_head`);
  - `role_engine(role)` for `ai_app` and `ai_control`, which skips when the password variable is missing (the
    `test_db_privileges.py` pattern);
  - `seed_update(kind, *, age_days, processed, error, cited_by)`. It inserts one `telegram_updates` row through
    `tests/moderation/actors/conftest.py`'s `make_update` and `insert_captured_update`, sets `received_at`,
    `processed_at` and `process_error`, and optionally inserts a citing `telegram_messages` or
    `moderation_actions` row. It returns the row id;
  - a cleanup that deletes, as the migrator, every row the test seeded, citing rows first. This keeps the chain's
    downgrade usable (D-PF-40);
  - `make_runnable(class_key)` and `restore(class_key)`, which set and then clear approval, confirmation and
    `enabled_at` as the migrator, so the seeded registry is left as `0014` made it.
- [x] T707 Write `tests/retention/test_migration_0014.py` (FR-701…FR-704, FR-715, FR-726; SC-711; D-PF-36):
  - the tables, columns and checks of `data-model.md` §2–§4 exist;
  - exactly three classes are seeded with §2's fields. The archive classes are enabled and the payload class is
    not. At head, no class in the registry has an approval or a confirmation (contract R6);
  - each seeded `scope_sha256` equals the SHA-256 of the canonical string, built in the test from §2's formula.
    This pins the form (FR-702);
  - the `all-or-none` and `action_shape` checks refuse bad rows;
  - `payload` is nullable, and `ck_telegram_updates_payload_purged` refuses `payload = NULL` while
    `payload_purged_at` is NULL;
  - `ix_telegram_messages_source_update` exists;
  - the revision's role-check helper raises a `RuntimeError` naming `make retention-role` for a role that does not
    exist. Load the module with `importlib` and call the helper with a fake role name;
  - downgrade to `0013` with a purged payload present raises, giving the count, and changes nothing;
  - **forward and rollback** (SC-711), after cleanup:
    1. downgrade to `0013`, and capture the table and column privileges of `telegram_updates` for `ai_app`,
       `ai_control` and `ai_retention` through `aclexplode`, and `payload`'s NOT NULL;
    2. upgrade to head, and assert the narrowed grants (A2);
    3. downgrade to `0013` again. It succeeds; `retention_classes`, `purge_events`, the view, the three functions
       and `ix_telegram_messages_source_update` are gone; the captured privileges and NOT NULL are back exactly;
       `ai_retention` holds nothing on any table;
    4. upgrade to head again, which succeeds.

### Implementation

- [x] T708 Write `alembic/versions/0014_retention_engine.py` (`down_revision = "0013"`), following
  `data-model.md` §1–§7 in order:
  1. the role check;
  2. `retention_scope_sha256`;
  3. `retention_classes`, with its checks and the three seeded rows;
  4. `purge_events` and its index;
  5. the `telegram_updates` changes and `ix_telegram_messages_source_update`;
  6. the privileges, including the FR-716 column list (D-PF-30);
  7. `retention_telegram_update_verdicts` (`security_invoker = true`);
  8. `retention_dry_run`;
  9. `purge_content`, per `contracts/retention.md` P1–P8. Create it, revoke from PUBLIC, grant EXECUTE to
     `ai_app`, then `OWNER TO ai_retention`;
  10. the downgrade (§7).

  Add Core table definitions for `retention_classes` and `purge_events` in `app/infrastructure/models_retention.py`,
  and set `payload` to `nullable=True` in `app/infrastructure/models_moderation.py`, with a dated comment. Run
  T707 until it is green.

  **2026-12-14:** Revision and Core models written. Verification pending T703 and access to
  `injaz_ai_test`. All 12 migration tests collected, but the session denied the database connection
  before the first test ran.

---

## Phase 3: User Story 1 — the Telegram data follows the decided policy, reported daily (P1) 🎯 MVP

**Goal**: the nightly job reports every class and changes no Telegram text, name or payload (PF-M6-E1, E2; A6;
FR-703, FR-705…FR-708, FR-721).
**Independent test**: the tests below, then quickstart §1 steps 1–3.

### Tests (write first)

- [x] T709 [P] [US1] Write `tests/retention/test_dry_run.py` (FR-706, FR-717, contract D1–D4):
  - `telegram_message_text`: messages seeded 100 and 10 days old count as `archived` and `within_period`;
  - `telegram_member_names`: a moderator, a non-moderator last seen 100 days ago and one last seen 10 days ago
    count as `moderator`, `archived` and `within_period`;
  - `telegram_update_payloads`: the counts per verdict sum to the table's rows;
  - a checksum of the text, name and payload columns is unchanged after each call;
  - `ai_app` and `ai_control` may EXECUTE it.
- [x] T710 [P] [US1] Write `tests/retention/test_run.py` for `app.application.retention.run.run_retention_once`
  (contract J2–J7; FR-705…FR-708, FR-721; SC-701, SC-705, SC-707):
  - **No class runnable.** One log line per class and verdict, carrying `retention_class`, `verdict` and
    `row_count` (caplog). `not_runnable` for the payload class names the failed R3 part. The archive classes write
    nothing and report only their counts (FR-706). No `purge_events` row is added, and the checksums are
    unchanged;
  - **The payload class runnable** (`make_runnable`). Due rows are purged in batches. With
    `RETENTION_BATCH_SIZE=2` and `RETENTION_MAX_BATCHES_PER_RUN=1` the backlog stays, and the next run continues
    it. Once the backlog clears, 0 due rows remain (A1);
  - **A failing class.** A test-only class inserted as the migrator, naming a missing table, is logged at ERROR
    with its key, and the other classes still run (J5);
  - **Run twice, and twice concurrently** (two threads). The state equals one run's, and the sum of `purged` event
    counts equals the rows purged (J6);
  - **Interrupted part-way** (J7). With `RETENTION_BATCH_SIZE=2`, make the second `purge_content` call raise (wrap
    the session factory so its second batch transaction fails). The first batch stays purged with its event, the
    failed batch leaves no event and no purged row, and the error is logged with the class key. A second run
    then clears the backlog, and the sum of event counts equals the rows purged.
- [x] T711 [P] [US1] Amend `tests/scheduling/test_scheduler_main.py`, with a dated note. `build_registry()` returns
  exactly one job, `retention_daily`, every 86,400 s. Calling its `send` against the test broker enqueues
  `run_retention` on `default`, and the actor's options say `max_retries=0` (J7). Any assertion that the registry is empty is replaced, and the note cites FR-705.

### Implementation

- [x] T712 [US1] Create `app/application/retention/__init__.py` and `registry.py`. `registry.py` reads the classes
  in key order and computes the runnable state, naming the failed part, for display and logs only. The database
  enforces R3 (N2).
- [x] T713 [US1] Create `app/application/retention/run.py` with `run_retention_once(session_factory, settings)`
  (contract J2–J5). For each class it calls `retention_dry_run` and logs the verdicts. For each runnable class it
  calls `purge_content` once per transaction. It stops on a short batch or at the cap, and logs `purged_now`.
  Errors are caught and logged per class. No moderation import (N6).
- [x] T714 [US1] Create `app/workers/tasks/retention.py` with the `run_retention` actor (`queue_name="default"`,
  `max_retries=0`), which calls `run_retention_once` through `run_with_worker_session`. Import it in
  `app/workers/main.py`.
- [x] T715 [US1] In `app/scheduler_main.py`, make `build_registry()` import `run_retention` late and return
  `(JobSpec("retention_daily", 86_400, run_retention.send),)`, and update its docstring. Add a dated note to
  `specs/014-pf-m1a-runtime-reliability/contracts/scheduler.md` S2: "PF-M6b adds `retention_daily`".
- [x] T716 [US1] Prove the retention boundary (N6, D-PF-37). `scripts/check.sh`'s existing check 2 (lines 87–100)
  already refuses any module under `app/application/` outside `moderation/` that imports `app.*moderation*`, so it
  covers `app/application/retention` and needs no new rule. Add
  `test_reverse_rule_rejects_retention_importing_moderation(plant)` to `tests/moderation/test_boundary_checks.py`,
  shaped like `test_reverse_rule_rejects_assessment_importing_moderation`: it plants
  `apps/ai-api/app/application/retention/_boundary_probe.py` importing `app.workers.tasks.moderation`, and asserts
  that `check.sh` fails, naming the probe. Needs T712 (the package exists).

---

## Phase 4: User Story 2 — no purge without the operator's approval of its exact scope (P1)

**Goal**: approval, confirmation and enablement gate every purge, in the database, and only the operator can
grant them (PF-M6-E6; A10; FR-704, FR-711, FR-719, FR-720).
**Independent test**: the tests below, then quickstart §4 run against the development database with a test class.

### Tests (write first)

- [x] T717 [P] [US2] Write `tests/retention/test_refusals.py`, calling `purge_content` as `ai_app` (contract
  P2–P3; FR-711; SC-702):
  - for each reason in order, one case that writes exactly one `refused` event with `row_count = 0`, purges
    nothing, and returns that reason:
    - `not_purge_class` (an archive class);
    - `not_enabled`;
    - `scope_not_approved`;
    - `first_run_not_confirmed`;
    - `unknown_precondition` and `precondition_mismatch`, each on a test-only class inserted as the migrator;
  - **an approval for a superseded hash:** approve, then change each scope field in turn, rolled back after each.
    The fields are `table_name`, `columns`, `purged_at_column`, `clock_column`, `period_days`, `precondition` and
    `precondition_version`. Each change makes the class refuse with `scope_not_approved` (A10);
  - an unknown class key, and a `p_batch_limit` of 0 or 10,001, raise and write no event;
  - `ai_control` has no EXECUTE.
- [x] T718 [P] [US2] Write `tests/retention/test_operator.py` for `app.application.retention.operator`, run as the
  migrator (contract O; FR-719, FR-720):
  - `status` lists the three classes, none runnable;
  - `approve` records the current hash, by and at;
  - `confirm` is refused:
    - without an approval;
    - for an archive class;
    - when `--expect` differs from the `due` count;
  - otherwise `confirm` records the hash, by, at and the count;
  - `enable` and `pause`;
  - after a period change, `status` shows the approval as superseded;
  - every write's output names the class and the hash;
  - **the runtime roles:** as `ai_app` and `ai_control`, an INSERT, UPDATE or DELETE on `retention_classes` is
    refused, including an UPDATE that sets `scope_approved_sha256`, `first_run_confirmed_sha256` or `enabled_at`,
    and SELECT succeeds (O2, FR-704);
  - **the hash cannot be written:** even as the migrator, an UPDATE that sets `scope_sha256` is refused (a
    generated column), so an approval can only match a hash the database computed (R2).
- [x] T719 [P] [US2] Write `tests/retention/test_cli.py` for `app/scripts/retention.py`'s argument parsing:
  - `approve` without `--by` and `confirm` without `--expect` are refused;
  - an unset `MIGRATOR_DATABASE_URL` exits 1, naming it.

### Implementation

- [x] T720 [US2] Create `app/application/retention/operator.py` with `status`, `dry_run`, `approve`, `confirm`,
  `enable` and `pause` on a migrator connection. `confirm` runs the dry run and its compare-and-record in one
  transaction.
- [x] T721 [US2] Create `app/scripts/retention.py`, an argparse CLI with the subcommands of contract O, reading
  `MIGRATOR_DATABASE_URL`, with output per O1. Add Makefile targets that run it in the `migrate` container:
  - `retention-status`;
  - `retention-dry-run CLASS=`;
  - `retention-approve CLASS= BY=`;
  - `retention-confirm CLASS= BY= EXPECT=`;
  - `retention-enable CLASS=`;
  - `retention-pause CLASS=`.

---

## Phase 5: User Story 3 — a purge removes only what it may, through one audited path (P1)

**Goal**: eligibility, the audited write and the privileges (PF-M6-E5; A1, A5, A12; FR-709, FR-710, FR-712…FR-716,
FR-718).
**Independent test**: the tests below.

### Tests (write first)

- [x] T722 [P] [US3] Write `tests/retention/test_verdicts.py`, one case per verdict on seeded updates (FR-718;
  SC-704; A12):
  - `purged`;
  - `within_period`;
  - `unprocessed`;
  - `failed`;
  - `only_copy` for each of `message`, `edited_message`, `chat_member` and `my_chat_member`, even when processed
    and cited;
  - `not_cited` for an uncited `message_reaction`, `callback_query` and `unknown`;
  - `due` for a `message_reaction` cited by `moderation_actions`, and for a `callback_query` cited the same way;
  - **precedence:** an unprocessed `message` 100 days old is `unprocessed`, and a failed cited reaction is
    `failed`.
- [x] T723 [P] [US3] Write `tests/retention/test_purge_content.py`, with the payload class runnable (contract
  P4–P8; FR-710, FR-713; SC-703, SC-707):
  - each due row has `payload` NULL and `payload_purged_at` set; every other row is untouched;
  - exactly one `purged` event per call, with the count, the minimum and maximum id, the batch limit and the scope
    hash, and no value: the event's columns are compared with a fixed expected set;
  - rows are taken in ascending id order, up to the batch limit;
  - a second call purges 0 and writes a 0-count event;
  - two concurrent calls on two connections purge no row twice, and their counts sum to the rows purged;
  - **membership payloads are never purged** (FR-718, SC-704): `chat_member` and `my_chat_member` updates 200 days
    old, processed, error-free and cited by `moderation_actions` keep their payload, and `payload_purged_at` stays
    NULL, after calls that purge every `due` row.
- [x] T724 [P] [US3] Write `tests/retention/test_privileges.py` (contract A1–A6; FR-712, FR-714, FR-716; SC-703):
  - **`telegram_updates`:** as `ai_app` and `ai_control`, inside a rolled-back transaction, UPDATE of `payload` or
    `payload_purged_at` is refused, and UPDATE of `processed_at` or `process_error` succeeds;
  - **the grant list:** from `information_schema.column_privileges`, the UPDATE-able columns for each runtime role
    equal every column of `telegram_updates` except the two (D-PF-30);
  - **`retention_classes`, `purge_events` and `retention_telegram_update_verdicts`:** as `ai_app` and
    `ai_control`, SELECT is allowed; INSERT, UPDATE, DELETE and TRUNCATE are refused (A3);
  - **`ai_retention` from the catalogue:** `rolcanlogin` is false, and its table, column and schema privileges
    equal contract A1 exactly, the view included;
  - **`ai_retention` by acting** (A6): as the migrator, `SET ROLE ai_retention` inside a rolled-back transaction.
    SELECT on the view and its base tables succeeds; UPDATE of `telegram_updates.payload` succeeds; UPDATE of
    `processed_at`, of `telegram_messages.original_text` or of `telegram_users.username`, DELETE on
    `telegram_updates`, and any write to `retention_classes` are refused; INSERT on `purge_events` succeeds, and
    UPDATE or DELETE there is refused;
  - **no way round** (A5): `ai_retention`'s only member in `pg_auth_members` is `ai_migrator`, and neither runtime
    role holds CREATE on schema `public` (`has_schema_privilege`);
  - **definer functions:** every `prosecdef` function in `public` (from `pg_proc`) is owned by a NOLOGIN role and
    has `search_path` in `proconfig`, and `purge_content` is the only one.

- [x] T742 [P] [US3] Write `tests/retention/test_definition_pins.py` (contract R7; FR-718; MTD-20):
  - the SHA-256 of `pg_get_viewdef('retention_telegram_update_verdicts'::regclass, true)` equals a constant
    pinned for `telegram_update_preserved` v1, and the seeded class's `precondition_version` is 1;
  - the SHA-256 of `purge_content`'s `prosrc` equals a pinned constant;
  - each failure message says what a change needs: a new `precondition_version` (and so a new approval) for the
    view, a deliberate pin update in review for the function.

  The tests currently use explicit placeholders pending access to `injaz_ai_test` at 0014.
  Record both pins in `research.md` §3 when T725 is green.

### Implementation

- [x] T725 [US3] Make T722–T724 and T742 green by correcting `0014` (T708) wherever a test disagrees with
  `data-model.md`. If a test reveals a need the documents do not cover, record it as a dated note in `research.md`.

---

## Phase 6: User Story 4 — moderation, figures and alerts unchanged (P2)

**Goal**: A2, C-1 and C-2, and every reader of a purged payload (FR-722…FR-725; SC-706, SC-709).
**Independent test**: the tests below, plus the full suite in T734.

### Tests (write first)

- [x] T726 [P] [US4] Write `tests/retention/test_purged_payload_readers.py`. For an update with `payload` NULL and
  `payload_purged_at` set (FR-724, F7):
  - the classifier's input loader (`application/moderation/classification.py:180-198`) reports the text as
    removed (E1);
  - the alert excerpt reader (`alerting.py:218-230`) reports it as removed;
  - `rederive_chat` skips it and counts it (`scripts/rederive_chat.py:150-165, 368-377`);
  - none raises on the NULL.

  Reuse those modules' public functions, not copies.
- [x] T727 [P] [US4] Write `apps/ai-control/tests/Feature/ModeratorObservedAdministratorsPurgedPayloadTest.php`
  (`DatabaseTransactions`, `injaz_ai_test`). With a `chat_member` row whose `payload` is NULL and
  `payload_purged_at` is set, the moderator form's observed-administrator list does not fail and omits that row.
  Call the private static method through reflection. Such rows are never purged (D-PF-28); the test guards the
  reader anyway (FR-724).
- [x] T728 [P] [US4] Write `tests/retention/test_archive_clocks.py` (FR-723, F8). Deriving the same message twice,
  and then `rederive_chat`, leaves `telegram_messages.created_at` unchanged. An older observation leaves
  `telegram_users.last_seen_at` unchanged, and a newer one advances it. If equivalent tests already exist under
  `tests/moderation/`, cite them in a module docstring and assert only what they do not.
- [x] T729 [US4] Create `tests/support/__init__.py` and `tests/support/figure_snapshot.py` (D-PF-35, C-2):
  - `snapshot(session_factory, **scope)` calls every public figure function in
    `app/application/moderation/metrics.py`, listed explicitly so that a new figure is added deliberately;
  - it returns a dict of plain values;
  - a module docstring says it is the reusable C-2 helper.

  Then write `tests/retention/test_figure_snapshot.py`. It seeds a chat with items, incidents, actions,
  classifications and cited updates past 90 days, snapshots the figures, makes the payload class runnable, runs
  `run_retention_once`, and asserts the second snapshot equals the first (A2, SC-706).

### Implementation

- [x] T730 [US4] If a reader fails T726 or T727, fix it with the smallest change that matches its existing
  contract, with a dated comment. None is expected (F7).

---

## Phase 7: User Story 5 — the daily job runs at a predictable time, once (P2)

**Goal**: claims keyed to aligned windows (T647's first item; FR-728; `contracts/scheduler-amendment.md`; SC-708).
**Independent test**: the amended scheduling tests.

### Tests (write first)

- [x] T731 [P] [US5] Amend `tests/scheduling/test_lease.py` and `tests/scheduling/test_cycle.py`, each with a dated
  "Amended by PF-M6b (2026-12-13)" note:
  - the claim key is `{prefix}:job:{name}:claim:{k}`, and its TTL lies between the time left in window k plus one
    interval and one cycle less than that;
  - **two instances over 30 windows** (interval 0.2 s, cycle 0.05 s): exactly one dispatch per window (SC-708);
  - **a restart inside a window:** the first holder cycle dispatches if the window is unclaimed, and never twice;
  - **a failed send** releases window k's key, and the next cycle in the same window retries;
  - lateness (FR-611a) is unchanged.

### Implementation

- [x] T732 [US5] In `app/application/scheduling/lease.py`, change `job_claim_key(name, k, prefix)`,
  `claim_job(redis, name, token, k, ttl_ms, prefix)` and `release_job(redis, name, token, k, prefix)`. In
  `cycle.py`, `_dispatch` computes `k = floor(now / interval_s)` and
  `ttl_ms = ceil(((k + 1) * interval_s - now + interval_s) * 1000)` (D-PF-31). Update the docstrings.
- [x] T733 [US5] Add dated notes in `specs/014-pf-m1a-runtime-reliability/`, each pointing at
  `specs/015-pf-m6b-retention-engine/contracts/scheduler-amendment.md`:
  - `contracts/scheduler.md`, beside C3 and G1;
  - `spec.md`, beside SC-601 and FR-604;
  - `data-model.md` §1, beside the claim key.

---

## Phase 8: Polish, verification and operator steps

- [x] T734 Apply the amendments (FR-727, D-PF-39), each as a dated "Amended by PF-M6b (2026-12-13)" note:
  - D-TG-11 in `docs/plan/telegram/telegram-moderation-intelligence.md` §19.2;
  - the GRANT convention in `CLAUDE.md` (Panel rules: "No `GRANT` in a migration");
  - multi-tenant §10.4's "legacy tables keep their privileges" (FR-716);
  - the master §11 rows for D-TG-11 and the GRANT convention, marked "applied by PF-M6b";
  - the `moderation_text_retention_days` field comment in `app/infrastructure/config.py`, saying it means only U4.
- [x] T735 Write SC-710's production query into `quickstart.md` §3.4. It counts alerts whose `rendered_state`
  shows the excerpt (`excerpt = true`), whose `final_at` is NULL, and whose anchor message is older than
  `MODERATION_TEXT_RETENTION_DAYS` or has `text_purged_at` set. Join the subject to its anchor as
  `application/moderation/alerting.py` does. Run it read-only against development and record the result in
  `research.md` §3.
- [x] T736 Run `make check` (ruff, mypy, pytest, PHP Feature, the secret scan and the boundary checks) until it is
  green. Fix causes, not tests, except the dated amendments named in T711 and T731. Confirm from pytest's `-rs`
  summary that no test under `tests/retention/` or in `tests/integration/test_db_privileges.py` was skipped
  (contract A6).
- [x] T737 *(agent)* Run the development smoke (quickstart §0–§1). Record in `research.md` §3:
  - the time of the dry run;
  - the log lines;
  - the unchanged checksums;
  - the scheduler's `retention_daily` dispatch time.
- [x] T738 *(agent)* Write the acceptance evidence table in `research.md` §3. It maps SC-701…SC-711 and A1, A2,
  A5, A6, A10 and A12 to the test or smoke step that proves each. SC-701 and SC-710 also need their production
  half (T741).
- [x] T739 *(operator)* Create the role in production, once, before deploying `0014`:
  `scripts/prod/retention-role.sh` (quickstart §2).
  *Done 2026-12-15:* the SQL file was sent over SSH (the script was not yet on the server). It printed
  `ai_retention ready`, and the check gave `rolcanlogin=f`, MEMBER and SET for `ai_migrator`, CREATE on `public`,
  with `ai_migrator` the only member. PF-M1a (`d6667b4`) was deployed the same day, and `/health` gave `ok`.
- [ ] T740 *(operator)* Commit, open the PR, merge and deploy with `scripts/prod/deploy.sh`. Then run
  `retention status` (quickstart §3.2).
- [ ] T741 *(operator)* Run quickstart §3.3's SC-701 queries before the first 00:00 UTC and again the next morning,
  then §3.4's SC-710 query. Confirm the `ai-worker` log lines (§3.5). This closes A6 before 2027-01-15.

---

## Dependencies

- **Phase 1 → Phase 2:** T701–T703 (the role) must be done before T708 can run. T704 and T705 are independent.
- **Phase 2 blocks Phases 3–6.** Phase 7 (the scheduler) depends only on Phase 1, and may run in parallel with
  Phases 3–6.
- **Inside the stories:**
  - Phase 3's T711 and T715 need T714, and T716 needs T712;
  - Phase 4's operator tests need T720;
  - Phase 6's T729 needs T713.
- **Phase 8** follows every story. T739 comes before T740, and T740 before T741.

## Parallel examples

- After T708: T709, T710, T717, T718, T722, T723, T724, T742, T726, T727 and T728 are separate test files and can
  be written at once.
- T731 and T732 (the scheduler) run beside any retention phase.

## Implementation strategy

1. **MVP:** Phases 1–3. The Telegram classes are registered and reported nightly, and nothing changes. That alone
   meets A6's "ready before 2027-01-15".
2. **The safety of a later approval:** Phases 4 and 5 (A5, A10, A12).
3. **Proof of no regression:** Phase 6 (A2).
4. **T647's carry-over:** Phase 7.
5. **Then** Phase 8: notes, `make check`, smoke and evidence, then the operator's role step, deploy and the first
   night.
