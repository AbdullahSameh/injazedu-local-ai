# Test suite: size, speed and upkeep

**Status:** saved 2026-12-18, not started. The operator will pick it up later. This is side work, not a milestone.
P6 was added on 2026-12-26.

## Context

After PF-M3, `make check` runs 2,205 Python tests and 386 PHP tests. The operator asked whether all of them
matter, and how to fix the size.

**Answer in one line:** the number is not the problem. Most tests cost almost nothing, and each one checks a
contract clause. The real costs are a few slow groups and a clean-up block copied into every old migration
test.

## Measurements (2026-12-18, branch `pf-m3/tenancy-identity`, revision `0015`)

`make check` takes about 4 minutes in all.

**Python** (`apps/ai-api`): 2:22 wall time, 139 s summed over the tests.
- **2,205 entries, but only 1,411 test functions.** About 800 entries are the same test re-run with
  different inputs (parametrised cases).
- **Most tests are nearly free.**
  - 1,469 tests take under 0.05 s each, 9 s in total.
  - 2,064 tests take under 0.2 s each, 64 s in total.
  - The slowest 10% take 92 s, two-thirds of the time.
- **By area:**

| Area | Tests | Time |
|---|---|---|
| integration | 34 | 26.3 s |
| moderation/alerts | 360 | 17.8 s |
| moderation/actors | 94 | 15.4 s |
| moderation/incidents | 206 | 15.0 s |
| moderation/classification | 445 | 12.2 s |
| retention | 101 | 11.7 s |
| moderation/attention_judgement | 157 | 10.5 s |
| moderation/attention | 185 | 8.1 s |
| platform | 108 | 6.1 s |
| everything else | 515 | 16 s |

- **Slowest files:**
  - `integration/test_db_privileges.py`: 7.5 s
  - `moderation/alerts/test_evaluate_triggers.py`: 4.8 s
  - `integration/test_diagnostics_task.py`: 4.3 s
  - `integration/test_diagnostics_pending.py`: 4.1 s
  - `moderation/classification/test_ai_attention.py`: 4.0 s
  - `moderation/actors/test_drain.py`: 3.8 s (a backlog of 100 updates)
- **Migration tests:** 17 files, 27 s, 20% of the Python time.

**PHP** (`apps/ai-control`, Feature suite): 0:57 for 386 tests in 57 classes.
- **Slowest classes:**
  - `SignInThrottleTest`: 7 tests, 12.7 s
  - `IncidentResourceTest`: 14 tests, 4.2 s
  - `MultiFactorRequirementTest`: 14 tests, 2.9 s
  - `SignInAuditTest`: 1 test, 2.7 s
  - `TeamAssignmentPanelTest`: 11 tests, 2.1 s
- **Most tests are quick.** 321 tests take under 0.2 s each, 22 s in total. The slowest 10% take 29 s.

**How to repeat the measurement:**
```sh
# Python. Load the test database settings first, as scripts/check.sh does.
cd apps/ai-api && uv run pytest -q -p no:randomly --durations=0 --durations-min=0 > durations.log

# PHP. Re-seed first (see P4): a pytest run on its own removes the PHP seeds.
cd apps/ai-control && vendor/bin/phpunit --testsuite=Feature --log-junit php-junit.xml
```
Add up the per-test times by file or class: `durations.log` lists each test's setup, call and teardown, and
`php-junit.xml` gives a `time` for each test case.

---

## Problems and fixes

### P1. PHP: each sign-in attempt waits 0.2 s on purpose. Fix: off in tests only.

- **Cause.**
  - Laravel 12's `SessionGuard` wraps every credential check in a `Timebox`. Each check takes at least
    `auth.timebox_duration` microseconds, by default 200,000 (0.2 s), so an attacker can't learn anything from
    how long a reply takes.
  - Our `config/auth.php` doesn't set the value, so the default applies.
  - `BCRYPT_ROUNDS=4` is already set in `phpunit.xml`, so password hashing is not the cost.
- **Where it shows.**
  - `SignInThrottleTest` makes about 60 attempts (5 or 6 per case, often on both panels). `SignInAuditTest`
    makes about 13.
  - The other sign-in tests are `MultiFactorRequirementTest`, `PanelAccessTest`, `UserResourceTest` and
    `MfaResetCommandTest`. They share the `SubmitsPanelLogin` trait.
- **Fix.**
  1. In `apps/ai-control/config/auth.php`, add
     `'timebox_duration' => (int) env('AUTH_TIMEBOX_DURATION', 200000),`.
  2. In `apps/ai-control/phpunit.xml`, add `<env name="AUTH_TIMEBOX_DURATION" value="0"/>`.
  - `Timebox::call` sleeps only when the time remaining is above 0, so a value of 0 means no wait.
- **Production stays the same.** Neither `.env` nor the production environment sets `AUTH_TIMEBOX_DURATION`, so
  0.2 s still applies there. Check with `php artisan config:show auth` in the container after the deploy.
- **Expected gain:** about 15 s of the 57 s PHP run, roughly 25%.
- **Risk:** none known. No test asserts timing; the throttle tests assert outcomes and audit rows.

### P2. Every new revision edits a dozen old migration tests. Fix: one shared drop-to-empty helper.

- **Cause.** These 12 files each have their own private "drop everything" helper (`_drop_all` or similar), each
  with its own hand-kept list of tables and views:
  - `integration/test_migration_0002.py` and `integration/test_migrations.py`;
  - `moderation/ingest/test_migration_0003.py`;
  - `moderation/actors/test_migration_0004.py`, `_0009` and `_0011`;
  - `moderation/attention/test_migration_0005.py`;
  - `moderation/incidents/test_migration_0006.py`, `_0010` and `_0012`;
  - `moderation/classification/test_migration_0007.py`;
  - `moderation/attention_judgement/test_migration_0008.py`.
- **What it costs.**
  - A revision whose objects no CASCADE reaches has to be added to all twelve.
  - PF-M6b added `drop_retention_objects(conn)` to every copy, and PF-M3 added `drop_tenancy_objects(conn)` to
    every copy.
  - If one copy is forgotten, the next `alembic upgrade head` from empty fails with `DuplicateTable` or
    `DuplicateFunction`, and the failure appears in some other test.
- **Fix.**
  1. Add one helper, `drop_to_empty(conn)`, in `apps/ai-api/tests/support/schema.py`. It reads the catalogue and
     drops what it finds, so no list needs updating:
     - every view in `public` (`pg_class.relkind IN ('v','m')`) with `DROP VIEW … CASCADE`;
     - every table in `public` (`relkind IN ('r','p')`) with `DROP TABLE … CASCADE`, `alembic_version`
       included;
     - every function in `public` (`pg_proc` joined to `pg_namespace`), using
       `pg_get_function_identity_arguments` for the signature, with `DROP FUNCTION … CASCADE`.
  2. Keep the `public` schema itself. `DROP SCHEMA public` would lose its grants and the migrator's default
     privileges, which `0014`/`0015` and the privilege tests rely on.
  3. The migrator can drop `purge_content`, which `ai_retention` owns, because the migrator is that role's
     only member. `schema.py`'s docstring already notes this.
  4. Replace each file's `_drop_all` body with a call to `drop_to_empty(conn)`. Keep
     `drop_retention_objects` and `drop_tenancy_objects` only if something else still uses them, then update
     the CLAUDE.md line "Every drop-to-empty test helper calls …".
- **Expected gain:** none in speed. Upkeep drops from twelve edits per revision to none.
- **Check:** `make check` green. Then run each migration test file on its own, twice in a row, which proves
  each one leaves the database rebuildable.

### P3. Tests for already-deployed revisions take 20% of the Python time. Recommendation: leave them.

- **Cause.** Each per-revision test (`0002`–`0012`) empties the test database and rebuilds it. All of those
  revisions are live in production, and the files never change.
- **Options:**
  - **(a) Leave them. Recommended for now.** They cost 27 s, and they guard against anyone editing an old
    revision file, which must never happen.
  - **(b) Mark them** `@pytest.mark.migration_history`. `make check` would skip them unless
    `apps/ai-api/alembic/versions/` changed, or `make check-full` would run everything. That saves about 20 s,
    but the gate becomes conditional: a test that runs only sometimes protects less. The operator would have
    to approve this, because it changes what `make check` proves.
  - Either way, keep `integration/test_migrations.py` (head → empty → head) and the newest revision's own test
    in every run.

### P4. No quick command for one area while working. Fix: two `make` targets.

- **Cause.**
  - The only documented command is `make check`, about 4 minutes.
  - Running pytest by hand needs the test-database settings loaded first.
  - Running PHPUnit alone after pytest fails until the PHP seeds are restored. The `without_php_tenant` fixture
    removes them.
- **Fix:** add two targets to the `Makefile`.
  - **`make test PATHS=tests/platform`** runs pytest on the given paths with the same test-database settings as
    `scripts/check.sh`, plus its refusal of any database whose name lacks `_test`. Example: `tests/platform` takes
    about 6 s.
  - **`make test-php FILTER=Members`** runs `alembic upgrade head`, re-seeds `leakage-two`,
    `leakage-suspended` and `tests.support.php_seed` exactly as `scripts/check.sh` lines 138–153 do, then runs
    `phpunit --testsuite=Feature --filter "$FILTER"`.
  - Move that seed block out of `scripts/check.sh` into a small script both can call, so there is one copy.
- **Working rule:** while working, run the area you are changing; run `make check` once before commit. Add this
  rule to `CLAUDE.md` next to the targets.

### P5. Parallel runs. Not now.

- **What it would give:** `pytest-xdist` could roughly halve the Python wall time.
- **Why not yet:**
  - every test shares one database, `injaz_ai_test`;
  - the migration tests empty it;
  - several tests seed rows that others count.
- **What it would take:** one test database per worker (`injaz_ai_test_gw0`, `_gw1`, …), each migrated to head
  and seeded. The guard must still require `_test` in every name.
- **When:** only once the suite passes about 5 minutes after P1–P4.

### P6. The tests put failed tasks into development's Redis. Fix: a Redis database of their own.

*Added 2026-12-26, seen by the operator in System health. First recorded in 018 `research.md` §4.3. Not fixed yet, by the operator's
decision.*

- **What you see.** Platform › System health › Queues says "Needs attention" in development. On 2026-12-26 it showed 46 failed tasks in
  the main queue and 2,338 in Classification.
- **Cause.**
  - `scripts/check.sh` gives the tests their own database, `injaz_ai_test`, but the same Redis as development
    (`REDIS_URL` is `redis://localhost:6379/0`, and `.env` names database 0 too).
  - Development's workers take the tests' tasks, look for the rows in `injaz_ai`, and fail with `NoResultFound`.
- **What was checked (2026-12-26, read-only).**
  - Classification: all 2,338 are `classify_message` with `NoResultFound`. Each full run leaves 167, so this is 14 runs since
    2026-12-23.
  - Main queue: 28 `match_response` with `NoResultFound`, and 15 `ping`, 2 `evaluate_alert_rules` and 1 `draw_label_rounds` without an
    error text. They were sent at the same hours as the runs.
  - The other three queues have none, CM-M1's two included. Nothing waits in any queue.
- **What it costs.**
  - "Needs attention" is always there, so a real failure in development can go unnoticed.
  - If a test's row number also exists in development, the worker would work on that real row. No sign of this so far: development's
    last prediction is of 2026-11-18.
- **Not affected:** production. `check.sh` refuses to run there.
- **Fix.**
  1. In `scripts/check.sh`, let the default be `redis://localhost:6379/1`. Development keeps database 0. Redis has 16.
  2. About 40 places in `apps/ai-api/tests` name `localhost:6379/0`. Most only test the reading of settings, or use it when `REDIS_URL`
     is not set. Read each one, and change those that start a worker, a broker or a client, such as `integration/conftest.py`.
  3. Refuse to run when the tests' Redis database is development's, as the `_test` rule does for Postgres.
- **The old failed tasks** leave by themselves seven days after they failed. To remove them sooner, delete them in development only, and
  only after step 1. Otherwise the next run brings them back.
- **Check:** note the failed tasks per queue, run `make check`, and see the same numbers afterwards.

### Keep as they are

- **The three diagnostics tests** (`integration/test_diagnostics_{task,pending,failure}.py`, about 12 s). They
  start a real worker process and prove that queued work actually runs.
- **`integration/test_db_privileges.py`** (7.5 s). It proves each database role's rights, which is the
  foundation of MTD-17, of the retention role and of the tenant rules.
- **`moderation/actors/test_drain.py`** (3.8 s). It proves a backlog of 100 is handled in order without
  duplicates.

## What not to do

- **Don't delete tests to reduce the count.** The cheap tests include the "never" rules (no text in logs, no
  ban/delete method, no GRANT outside the allowed list), the tenant leakage cases (G3), the figure snapshot
  (C-2), `AdminPanelUnchangedTest` (C-10) and the SQL parity between Python and PHP. Removing all 1,469 tests
  under 0.05 s would save 9 s.
- **Don't merge parametrised cases into one test.** It saves no time and hides which input failed.
- **Don't switch PHP to `RefreshDatabase` or `migrate:fresh` for speed.** Alembic owns the schema, and Feature
  tests use `DatabaseTransactions` against `injaz_ai_test` (constitution).

## Suggested order

1. **P1,** small and safe. Check: `make check` green, and PHP time noted before and after.
2. **P6,** small. Check: `make check` green, and no new failed task in development.
3. **P4,** for a faster inner loop. Check: both targets run, and both refuse a database without `_test`.
4. **P2,** less upkeep. Check: `make check` green, and each migration file passes on its own twice.
5. **P3,** an operator decision, (a) by default.
6. **P5,** only if the suite becomes slow again. On 2026-12-26 (`0019`) Python took 4:50 for 3,046 tests and PHP 2:20 for 853, so its
   limit of about 5 minutes is near.

Record the before and after timings at the end of this file once the work is done.
