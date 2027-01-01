# Test suite: size, speed and upkeep

**Status (2027-01-01, late evening).** In one line: **`make check` takes 3:42 in place of 14:30 to 18 minutes, with every test still there;** only D3 is open.

| | What | State | What is left |
|---|---|---|---|
| D1 | A test only for six reasons | **Done** | Nothing. Constitution I 1.1.0, `CLAUDE.md`, both Spec Kit templates. Group 7 was the first under it: 4 tests, 2 s |
| | CM-M3's open test tasks read against it | **Done** | Nothing. 18 new test files became 7; the table is in 024 `tasks.md` |
| D4 | While working only the area, `make check` once at a group's end | **Done,** as a rule | Nothing. The faster way for groups that change only the panel is not needed any more |
| P6 | The tests have a Redis database of their own | **Done** | Nothing. Development's failed tasks stayed at 98 and 5,177 over all runs |
| P1 | No sign-in wait in PHP's tests | **Done** | Nothing. The sign-in tests take 11.5 s in place of 29.8 s |
| D2 | PHP in four processes | **Done,** in `make check` | Nothing. About 1:05 in place of 3:55, databases included |
| D2 | Python in four processes | **Done,** in `make check` | Nothing. 2:28 in place of 10:28 |
| P4 | `make test` and `make test-php` for one area | **Done** | Nothing |
| D3 | The tests of old steps go, those of today's rules stay | **Waits for the operator's yes** | About 30 of the 96 tests protect today's rules: move them first |
| P3, P5 | | Replaced | By D3 and D2 |

**The last whole run:** 3:42, Python 5,133 passed and 9 skipped, PHP 1,250. No test was deleted.

**Why the time varied by minutes:** at least partly because the Mac slept. Its log of 2027-01-01 shows it asleep in the middle of a run. When nobody is at the Mac:
`caffeinate -i make check`.

## How the tests run since 2027-01-01

- **`make check`** runs everything. **`make test PATHS=tests/platform`** and **`make test-php FILTER=Inbox`** run one area, with the same settings and refusals.
- **The scripts:** `scripts/test.sh` runs the tests, `scripts/test_databases.sh` makes the databases, `scripts/test_env.sh` has the settings.
- **Every run gets fresh databases** (about 6 s), so a broken or partial run never disturbs the next one.
- **Python** has `injaz_ai_test_gw0` to `_gw3` and the Redis databases 2 to 5. Its four parts are fixed in `tests/support/worker.py`, and each keeps the order of a run with one process.
  A new file joins a part by itself. If one part becomes much longer than the others, move an area there.
- **The panel** has `injaz_ai_test_php1` to `_php4`, copies of `injaz_ai_test`. Its guard allows exactly these five names (operator, 2027-01-01).
- **Refused:** production, a database without `_test`, another computer, and Redis database 0.

## 2027-01-01: the suite has doubled

The operator asked two things: why `make check` went from about 6 to about 17 minutes, and why we write so many tests, when tests should be for
the important and critical things.

**Answer in short.**
1. **The operator is right about the number.** Constitution I asks for tests "only for behavior that is important, high-risk, or
   business-critical". Our plans stopped applying it: almost every clause of a contract gets a test.
2. **The number is not what makes it slow.** 3,295 of the 5,137 Python tests take 34 seconds together. The slowest 100 take 249.
3. So there are two separate jobs: **write fewer tests** (less work, less code to keep), and **run them in parallel** (less waiting).

### What was measured

On the operator's Mac, branch `cm-m3/unified-inbox` after group 6, revision `0023`. All green.

| Step | 2026-12-18 | 2027-01-01 |
|---|---|---|
| Python | 2:22, 2,205 tests | 10:28, 5,128 tests passed and 9 skipped |
| PHP | 0:57, 386 tests | 3:55, 1,241 tests |
| Everything else | | a few seconds |
| **Together** | about 4 min | **14:30** (19:40 was recorded on 2026-12-31, so it varies) |

**How the number grew** (Python and PHP, from each milestone's evidence):

| After | Python | PHP |
|---|---|---|
| PF-M3 | 2,205 | 386 |
| PF-M3.1 | 2,243 | 703 |
| CM-M1 | 3,046 | 853 |
| PF-M4b | 3,637 | 1,001 |
| CM-M2 | 4,914 | 1,168 |
| CM-M3, group 6 of 15 | 5,128 | 1,241 |

**Where Python's time goes** (617 s summed over the tests):

| Area | Tests | Time |
|---|---|---|
| `communication` | 1,347 | 281 s |
| `platform` | 777 | 96 s |
| `moderation`, all of it | 1,697 | 124 s |
| `integration` | 36 | 46 s |
| `unit` | 822 | 41 s |
| the rest | 458 | 30 s |

**The slowest single tests:**
- `RowButtonsTest`, every button of every row (PHP): 15 s
- `test_app_limits.py::test_another_app_waits_for_none_of_it`, two cases: 22 s
- `test_recovery.py::test_an_emptied_redis_loses_nothing_and_doubles_nothing`: 9.5 s
- `test_migration_0023.py::test_down_is_refused_once_it_is_used`, five cases: 9.5 s

### Why there are so many

- **The plans exempt almost nothing.** In the last five plans, "exempt" names documents, messages of scripts, colours and layout. Everything else
  is called high-risk.
- **The tasks ask for a test file per contract section,** and for "each row", "each cell", "each refusal".
- **Each revision brings its own tests, and they stay for ever:** up and down, rights, and the moderation figures. The figures test exists nine
  times. The last two copies differ only in the revision's number, one table's name and the comments.
- **After each group we plant faults** ("Do the tests notice?"), and each one that is not found brings another test, also for small things.
- **From CM-M1 to CM-M2 we wrote 1.5 to 2 lines of test for each line of code.** Groups 5 and 6 of CM-M3 had 0.5 to 0.7, so it is already
  better there.

### D1. A rule for new tests (approved 2027-01-01, with the operator's amendments)

**A test is written only for:**
1. security, privacy, permissions and the separation of organisations;
2. message integrity, duplication and delivery;
3. data integrity and the prevention of data loss;
4. external API contracts;
5. regression of a real bug;
6. critical business logic and core workflows.

**No test** for every requirement or contract clause, trivial behaviour of a page, behaviour of a framework, or low-risk details. No duplicate tests, and no
planted faults for low-risk behaviour.

**30 seconds more for a milestone** is a threshold for a review, no hard limit that keeps out a necessary test.

The rule holds for all future specs, plans and tasks. It is written in constitution I.

### D2. Run in parallel (done on 2027-01-01)

- **PHP:** the first try with one shared database was green, but a later one had two errors of 1,245: two tests waited for each other's locks. So each process has a database of its own.
  Green three times since.
- **Python:** its tests commit, so each process needs its own databases in Postgres and Redis. Three things were found:
  - With the files given out freely, the order changed from run to run, and other tests failed each time. Hence the four fixed parts.
  - `test_boundary_checks.py` planted wrong files into the real code while other tests read it. It uses a copy now.
  - The gateway's tests failed when a package before them had left an active model. They switch it off first now.
- **Green three times in a row** with the fixed parts. At most 33 of Postgres' 100 connections were in use (measured with the files given out freely).
- **Not done:** `synchronous_commit = off` for the test databases (about 12 % in a sample). Not needed now.

### D3. Take out the tests of old steps (side work; corrected on 2027-01-01; nothing is deleted yet)

**The correction.** The first text of D3 called all 96 tests "tests of old revisions". The 24 files hold two kinds:

| Kind | Where | Then |
|---|---|---|
| **The steps of an old revision:** up, down and up again, "the downgrade refuses", and the moderation figures across it | `0002` to `0020`; figures `0015` to `0020` | May go |
| **Rules that hold in today's database,** for example "one panel account belongs to at most one moderator" | about 30 tests in `0008` to `0012` and `0014` | **Must stay** |

The second kind runs on the newest schema (`upgrade … "head"`), so it notices when a new revision breaks an old rule. For most of these rules no other test names them.

**What is done, in this order, after the operator's yes:**
1. Move the tests of today's rules into normal test files, named after what they protect. Look at `0002`'s two tests of `model_profiles` as well: one of them is covered in
   two other files, the other (an embedding profile needs its size) is not.
2. Move what other tests borrow into `tests/support/`: `CLASSES` of `0014`, `_signature` and `_held` of `0016`, `_state` of `0019`.
3. Add one small test with a fingerprint of each live revision file. It fails if somebody edits one.
4. Only then delete the tests of the old steps and of the old figures.

- **Why the old steps may go:** these revisions are live and never change, and nobody takes production back behind them.
- **What stays as it is:** `integration/test_migrations.py` (empty, up through all revisions, down, up), the newest live revision (`0021`), those that are not live (`0022`,
  `0023`), and **all tests of rights,** because they check today's rights and cost 9 s.
- **A new migration never needs a test for an old revision.** It gets its own: from the revision just before it, with rows in the tables it touches, up, down and up again.
- **Gain:** a little less than the 54 s named at first, because the rules stay; not measured. It also ends P2, as far as the copied clean-up blocks go with the files.
- **When:** before the next milestone with a new revision, or earlier if the operator wants it.
- **From then on:** when a revision is live and the next one is deployed too, the tests of its steps and figures go. Its rules stay.

### D4. Run less while building (approved 2027-01-01)

- Groups 5 and 6 of CM-M3 changed the panel only, and the whole Python suite ran each time.
- While working: only the area that changes (P4). At the end of a group: `make check` once.
- **Faster, with a little more risk:** a group that changes only the panel ends with PHP, the static checks and `test_check6.py`; the whole suite runs
  before the pull request. Recommended only if D2 is not enough.

### What I do not recommend

- **Deleting thousands of small tests now.** It would save about half a minute, and reading each one to decide costs more than that. An old test
  goes when its code changes or when it gets in the way.
- **Deleting the tests of the attention judgement** (157 tests, 15 s). It is switched off, but the code is still there. They go together.
- **Leaving out the tests of the server and drill scripts** (91 tests, 37 s) without a look at each. The guard that protects production is
  tested there.

### Order of the side work

P6, P1, D2 and P4 are done. **D3** is left, after a yes of its own.

### The review of CM-M3's open test tasks

It belongs to that milestone, so it stands in `specs/024-cm-m3-unified-inbox/tasks.md`, "Review of the open test tasks" (moved on 2027-01-01). This file keeps what concerns
the whole suite.

---

# The analysis of 2026-12-18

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

*2027-01-01: done as written here. 133 sign-in tests: 29.8 s → 11.5 s.*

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

*2027-01-01: replaced by D3, which takes them out.*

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

*2027-01-01: done. Both make their databases fresh, which is more than this text asked for.*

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

*2027-01-01: the limit of 5 minutes is long passed. Replaced by D2.*

- **What it would give:** `pytest-xdist` could roughly halve the Python wall time.
- **Why not yet:**
  - every test shares one database, `injaz_ai_test`;
  - the migration tests empty it;
  - several tests seed rows that others count.
- **What it would take:** one test database per worker (`injaz_ai_test_gw0`, `_gw1`, …), each migrated to head
  and seeded. The guard must still require `_test` in every name.
- **When:** only once the suite passes about 5 minutes after P1–P4.

### P6. The tests put failed tasks into development's Redis. Fix: a Redis database of their own.

*Added 2026-12-26, seen by the operator in System health. First recorded in 018 `research.md` §4.3.*

*2027-01-01: done. About 48 test files take the address from `tests/support/redis_db.py`; database 0 is refused; `make check` fails if a test names it. There was a second cause:
without a broker of its own, Dramatiq makes one on `localhost:6379`, database 0, so the tests now set theirs before any task is loaded.*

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
- **Tried on 2027-01-01: step 1 alone is not enough.** A whole Python run with `REDIS_URL` on database 1 still left 170 failed tasks in
  development (167 in Classification, 3 in the main queue), from tests that name database 0 themselves. Step 2 is the real work. Development
  then showed 5,010 failed tasks in Classification and 95 in the main queue. Test runs also leave small `ai:gw:test-…` keys without an end.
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

*2027-01-01: the first point still holds for speed. It is no reason to write more of them (D1), and D3 is the exception.*

- **Don't delete tests to reduce the count.** The cheap tests include the "never" rules (no text in logs, no
  ban/delete method, no GRANT outside the allowed list), the tenant leakage cases (G3), the figure snapshot
  (C-2), `AdminPanelUnchangedTest` (C-10) and the SQL parity between Python and PHP. Removing all 1,469 tests
  under 0.05 s would save 9 s.
- **Don't merge parametrised cases into one test.** It saves no time and hides which input failed.
- **Don't switch PHP to `RefreshDatabase` or `migrate:fresh` for speed.** Alembic owns the schema, and Feature
  tests use `DatabaseTransactions` against `injaz_ai_test` (constitution).

## Suggested order of 2026-12-18 (replaced by the one above)

1. **P1,** small and safe. Check: `make check` green, and PHP time noted before and after.
2. **P6,** small. Check: `make check` green, and no new failed task in development.
3. **P4,** for a faster inner loop. Check: both targets run, and both refuse a database without `_test`.
4. **P2,** less upkeep. Check: `make check` green, and each migration file passes on its own twice.
5. **P3,** an operator decision, (a) by default.
6. **P5,** only if the suite becomes slow again. On 2026-12-26 (`0019`) Python took 4:50 for 3,046 tests and PHP 2:20 for 853, so its
   limit of about 5 minutes is near.

Record the before and after timings at the end of this file once the work is done.
