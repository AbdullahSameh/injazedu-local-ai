# Feature Specification: PF-M6b — Automated retention (the retention engine)

**Feature Branch**: `pf-m6b/retention-engine` (created by the operator, 2026-12-13)
**Created**: 2026-12-13
**Status**: Draft
**Input**: "Start PF-M6b" (operator, 2026-12-13). The sources are:
- `docs/plan/platform/multi-tenant-architecture.md`:
  - §10, with §10.1 (scope), §10.2 (option C), §10.3 (payload preconditions) and §10.4 (the engine);
  - MTD-04, MTD-16, MTD-17 and MTD-20 (§4), and rules 3, 5 and 8 (§5);
  - §14 PF-M6b: tasks PF-M6-E1, E2, E5 and E6, acceptance A1, A2, A5, A6, A10 and A12;
  - §15.
- `docs/plan/platform/intelligence-platform-master-plan.md`:
  - R-7 and R-11 (§5.5);
  - the retention rows of §6.2 and §6.3;
  - §11's amendments: the first REVOKE and GRANTs in a migration, and D-TG-11's dated note;
  - §4.4 and §4.5;
  - ISS-27, ISS-43, ISS-51, ISS-53 and ISS-57.
- Two items left open by PF-M1a's review (`specs/014-pf-m1a-runtime-reliability/tasks.md` T647).

## Overview

No retention rule has ever been enforced. D-TG-11 decided in 2026-09 that Telegram text, payloads and non-moderator
names would be nulled after 90 days, but no purge was built, so everything since go-live (2026-10-17) is still
held (ISS-43). On 2026-12-10 the operator replaced that rule with option C for the text and names: they are
archived, with no automatic deletion. Raw payloads may be purged, but only once their information has been
processed and preserved.

PF-M6b builds the engine that every later data class registers with (R-11):
- a registry of retention classes;
- one daily job on `ai-scheduler`;
- a single audited path that can remove a value;
- a dry run.

It registers the Telegram classes:
- **Text and member names (row 4):** archive classes, from which nothing is ever removed.
- **Update payloads (row 6):** a purge class. It is built and tested, and stays off until PF-M6-E10 exists and
  the operator approves its exact scope.

PF-M6b therefore removes nothing in production. It makes later purges possible, safe and auditable. It must be in
place before 2027-01-15. Under option C that date is no longer a purge date, but PF-M6a, which the pilot needs,
builds on this engine.

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - revision `0014`, with the registry, the purge record, the definer function and the dry-run definition;
  - the NOLOGIN role `ai_retention`;
  - the daily retention job (the scheduler's first production entry);
  - the operator's retention commands.
- **Amended, each with a dated "Amended by PF-M6b" note beside the superseded clause:**
  - **D-TG-11** (`docs/plan/telegram/telegram-moderation-intelligence.md` §19.2): option C replaces the 90-day
    purge of text and names. Payloads follow §10.3. The purge is still "a hard delete of columns, not a soft flag".
    `MODERATION_TEXT_RETENTION_DAYS` keeps only TG-M6 U4's meaning, the alert excerpt's 90 days.
  - **The convention "no GRANT in a migration"** (`CLAUDE.md`; multi-tenant §5 rule 3): `0014` is the first
    revision that contains REVOKEs and GRANTs. Only the kinds rule 3 names are allowed.
  - **`telegram_updates.payload`**: its NOT NULL is relaxed (expand-only), so a purge can null it.
  - **PF-M1a's scheduler contract C3 and SC-601**
    (`specs/014-pf-m1a-runtime-reliability/contracts/scheduler.md`, `spec.md`): claims are aligned to interval
    boundaries (FR-728).
  - **PF-M1a's FR-623** (the log whitelist): `retention_class`, `verdict` and `row_count` are added (FR-708).
  - **Multi-tenant §10.4**: legacy tables keep their privileges until PF-M7, except `telegram_updates`' two
    payload columns (FR-716).
- **Kept exactly:**
  - Every moderation behaviour, figure, route and panel screen (§15: PF-M6b changes no moderation behaviour or
    figure).
  - TG-M6 U4: the alert excerpt is still edited out 90 days after capture.
  - The moderation tick in the poller (PF-M1b moves it).
  - `drain_pending_updates`'s behaviour (D-TG-64; PF-M1b amends it).
  - The privileges of every existing table, except `telegram_updates`' two payload columns (FR-716).

## Clarifications

### Recorded before this specification (approved 2026-12-08 and 2026-12-10)

- **Scope:** PF-M6-E1, E2, E5 and E6, with acceptance A1, A2, A5, A6, A10 and A12. A1, A2 and A12 are shared with
  PF-M6a, and PF-M6b proves them for its own classes.
- **Option C** (§4.5, G20): Telegram text and non-moderator names are kept and archived. There is no automatic
  permanent deletion and no name removal. The policy is reviewed by 2027-12-10, or at the legal review if that
  comes first.
- **Row 6 is built and stays off.** It needs PF-M6-E10, delivered with PF-M1b after the pilot, then the operator's
  approval of its exact scope and confirmation of its first dry-run count (PF-M6-O4, MTD-20).
- **MTD-20:** a purge class runs only while its current scope is approved. Any change to the scope clears the
  approval, and the first run needs the operator's recorded confirmation of a dry-run count.
- **MTD-16 and MTD-17:** values are removed only by `purge_content()`, a `SECURITY DEFINER` function owned by the
  NOLOGIN role `ai_retention`. That role holds column-level UPDATE on the registered purgeable columns and nothing
  more. Each call writes `purge_events`, which holds no values.
- **MTD-04:** `retention_classes` and `purge_events` are platform-level, with no `tenant_id`. PF-M6a adds the
  nullable attribution and tenant overrides.

### Engineering calls under PD-29 (recorded here; details in `research.md`)

- **Row 4 becomes two archive classes:**
  - `telegram_message_text`: `telegram_messages.original_text` and `normalized_text`, clock `created_at`;
  - `telegram_member_names`: non-moderators' `telegram_users.username` and `display_name`, clock `last_seen_at`.

  Both have a 90-day period and no purge. An archive class may name a marker column. Row 4's classes name none,
  because §10.2 asks for no migration and no moderation change, and archived text leaves the default lists only
  in PF-M7. For these classes "archived" is derived from the clock and the period, and the daily job only counts.
  PF-M6a adds archive classes that do set a marker column (`archived_at`).
- **Only the operator approves.** Approving a scope, confirming a first run, and enabling or pausing a class are
  operator commands that run with the migrator's credentials. Both runtime roles can read the registry but not
  change it. An application defect therefore cannot approve its own purge.
- **An approval is bound to the scope hash it was given for.** "Any change clears the approval" holds because a
  changed scope has a different hash. No trigger or update is needed.
- **One definition of "eligible".** The dry run and `purge_content()` read the same SQL definition of each class's
  candidates and kept reasons. `purge_content()` selects its own rows and checks approval, confirmation and
  enablement itself, so no caller can widen it.
- **The only proof of derivation for a Telegram update is a derived row that cites it** (§10.3):
  `telegram_messages.source_update_id` or `moderation_actions.source_update_id`. An update that no row cites, such
  as a member's reaction or a `my_chat_member` update, is kept with the reason "not cited". PF-M6b defines no
  other proof.
- **Claims align to interval boundaries** (T647, first open item). A job runs once in each aligned window of its
  interval, counted from the Unix epoch. The daily job therefore runs just after 00:00 UTC (03:00 in Riyadh),
  outside teaching hours, instead of drifting from whenever the scheduler first started. SC-601's "exactly once
  per interval" becomes literally true per window.
- **Job bodies are safe to run twice** (T647, second open item). A second run, or two runs at once, purges nothing
  already purged and records no count twice (FR-713).
- **Every `purge_content()` call writes exactly one `purge_events` row, a zero count included** (§6.3: "each call
  writes one row"). A quiet day leaves one row per enabled purge class.
- **`ai_retention` is created by the operator once per database cluster.** Creating a role needs the database
  superuser. `infra/postgres/initdb/` creates it on a fresh volume, and an existing volume needs one documented
  command, in development and in production, before `make migrate` (quickstart). Revision `0014` refuses to run,
  with a message naming the step, while the role is missing.

### Session 2026-12-13

- Q: A5 says the runtime roles cannot UPDATE a purgeable column directly, but §10.4 keeps legacy tables'
  privileges until PF-M7, and `telegram_updates.payload` is a legacy column. Which holds? → A: **Narrow that
  column.** `0014` removes UPDATE on `telegram_updates.payload` and `payload_purged_at` from `ai_app` and
  `ai_control`, and keeps their UPDATE on every other column of that table (FR-716). Nothing changes in behaviour,
  because no code writes either column. §10.4 gets a dated note. Any column added to `telegram_updates` later (for
  example PF-M1b's attempt cap) must be granted explicitly in its own revision.

## User Scenarios & Testing *(mandatory)*

### User Story 1: the Telegram data follows the decided policy, and the engine says so every day (P1)

The operator reads the daily retention counts. The Telegram text and member names are registered as archived after
90 days, with nothing removed. The payload class reports what it would purge and what it keeps, by reason, but
purges nothing.

**Why this priority**: It records option C in the system, before 2027-01-15, and proves that nothing is deleted by
mistake (A6, ISS-43).

**Independent Test**: Migrate a test database holding old and new Telegram messages, members and updates. Run the
daily job, then compare every text, name and payload with its value before the run.

**Acceptance Scenarios**:

1. **Given** messages captured more than 90 days ago, **When** the daily job runs, **Then** their text is
   unchanged, and the job reports them in `telegram_message_text`'s archived count.
2. **Given** non-moderators last seen more than 90 days ago, **When** the daily job runs, **Then** their names are
   unchanged, and the job reports them in `telegram_member_names`'s archived count.
3. **Given** the payload class has no approval, **When** the daily job runs, **Then** no payload is changed. The job
   reports how many would be due and how many are kept, by reason.
4. **Given** a sent alert, **When** its excerpt is 90 days past capture, **Then** it is edited out as today (TG-M6
   U4), whatever the archive classes say.

---

### User Story 2: no purge runs without the operator's approval of its exact scope (P1)

The operator reviews a purge class's registered scope: its table, columns, clock, period and precondition. They
approve that scope, review a dry-run count, and confirm the first run. Until all three are done the class purges
nothing. If any part of the scope changes later, the class stops until it is approved again.

**Why this priority**: A purge is irreversible in the database. MTD-20 is the operator's explicit instruction (A10).

**Independent Test**: In a test database, try to run a purge class with no approval, with an approval for an older
scope, and with an approval but no confirmed first run. Each purges nothing. Then approve, dry-run, confirm, and run.

**Acceptance Scenarios**:

1. **Given** a purge class without an approval, **When** the daily job runs, **Then** it makes no purge call and
   reports why. **When** `purge_content()` is called directly, **Then** it refuses with a reason, purges nothing,
   and records the refusal.
2. **Given** an approved class, **When** its columns, clock, period, precondition or action change, **Then** its
   approval no longer applies, and it purges nothing until the operator approves the new scope.
3. **Given** an approved class whose first run has not been confirmed, **When** the daily job runs, **Then**
   nothing is purged.
4. **Given** the operator runs the dry run, **When** it finishes, **Then** it shows the count due and the count
   kept for each reason, and it changes nothing.
5. **Given** an approved and confirmed class, **When** the operator pauses it, **Then** the next run purges
   nothing. Enabling it again needs no new approval or confirmation while the scope is unchanged.
6. **Given** an application role (`ai_app` or `ai_control`), **When** it tries to approve, confirm or enable a
   class, **Then** the database refuses.

---

### User Story 3: a purge removes only what it may, through one audited path (P1)

When a purge class does run, it nulls only its registered columns. It touches only rows that pass its
precondition, and every call leaves an audit row that holds no values. Nothing else in the system can null those
columns.

**Why this priority**: These are the guarantees that make a later approval safe to give (A1, A5, A12; ISS-51,
ISS-53).

**Independent Test**: In a test database, approve and confirm the payload class with fixtures for every
precondition outcome. Run it, then check which payloads were nulled, which were kept, what `purge_events` holds, and
that a runtime role cannot null a payload directly.

**Acceptance Scenarios**:

1. **Given** payloads past their period that are processed, error-free, cited by a derived row, and not the only
   copy of anything, **When** the class runs, **Then** each is nulled, and `payload_purged_at` is set in the same
   statement.
2. **Given** a payload that is unprocessed, failed, cited by no derived row, or the only copy of information,
   **When** the class runs, **Then** it is kept, and the dry run and the daily counts list it under that reason.
   The only-copy payloads are `message` and `edited_message` (until PF-M6-E10), and `chat_member` and
   `my_chat_member`, whose administrator status the panel reads.
3. **Given** any `purge_content()` call, **When** it returns, **Then** exactly one `purge_events` row exists for
   it, holding the class, table, column, count, id range and time, and no value.
4. **Given** `ai_app` or `ai_control`, **When** either tries to UPDATE a registered purgeable column, or to insert,
   change or delete a `purge_events` row, **Then** the database refuses.
5. **Given** the catalogue, **When** the definer functions are listed, **Then** each is owned by a NOLOGIN role,
   sets its `search_path`, and is executable only by the roles granted EXECUTE.
6. **Given** a class is due, **When** the daily job runs, **Then** no registered row past its period still holds a
   purgeable value, except the rows its precondition keeps (A1).

---

### User Story 4: moderation, figures and alerts are unchanged (P2)

**Why this priority**: §15 promises that PF-M6b changes no moderation behaviour or figure (A2, C-1, C-2).

**Independent Test**: Take the figure snapshot. Run the daily job with the payload class approved in a test
database. Take the snapshot again and run the full suites.

**Acceptance Scenarios**:

1. **Given** the figure snapshot before a run that purges payloads, **When** it is taken again after the run,
   **Then** it is identical.
2. **Given** a message whose payload was purged, **When** the classifier, the alert renderer or `rederive_chat`
   reads it, **Then** each behaves as its contract already says for a purged payload. That means "text removed"
   for the classifier (TG-M5 E1) and a skip with a count for `rederive_chat`. None of them fails on the null.
3. **Given** a re-derivation of a chat, **When** it runs, **Then** no `telegram_messages.created_at` moves, and
   `telegram_users.last_seen_at` never moves backwards. These are the two archive clocks (§10.1).

---

### User Story 5: the daily job runs at a predictable time, once (P2)

**Why this priority**: The job is the scheduler's first production entry. T647 left two items for it: drift
against "exactly once", and bodies that must be safe to run twice.

**Independent Test**: With a short test interval, start two schedulers and confirm that each aligned window gets
exactly one dispatch. Run the job body twice, and twice concurrently, and compare the results with one run.

**Acceptance Scenarios**:

1. **Given** a daily job, **When** the scheduler runs across several days, **Then** each dispatch falls in the
   first cycle after 00:00 UTC, and each UTC day gets exactly one.
2. **Given** the scheduler was stopped across 00:00 UTC, **When** it starts later the same day, **Then** that
   day's run is dispatched on its first cycle, and the next run comes after the next 00:00 UTC.
3. **Given** the job body runs twice, or twice at once, **When** both finish, **Then** the database is the same as
   after one run, and no purge is counted twice.

---

### Edge Cases

- **No class is approved (production at the end of PF-M6b).** The job runs every day, reports counts, purges
  nothing, and writes no `purge_events` row, because it makes no `purge_content()` call.
- **A run is interrupted mid-way** (a deploy, a crash, a lost database connection). Each batch is its own
  transaction. The rows already purged stay purged with their `purge_events` rows, and the next run continues
  with what is still due.
- **More rows are due than one run's budget allows.** The run stops at its batch cap. The rest is due the next
  day, and the counts show the backlog.
- **The precondition changes between the dry run and the run.** A row that stops being eligible is kept, because
  `purge_content()` re-evaluates every row when it selects it.
- **A payload is re-received after its purge** (Telegram re-sends an update id). The unique `(bot_id, update_id)`
  key makes it a no-op, as today. The purged row is not refilled.
- **An update is processed after its 90 days** (a backlog). It becomes eligible only once it is processed and
  cited, and is then purged on the next run.
- **`ai_retention` is missing when `0014` runs.** The revision stops with a message naming the one-time command.
- **The downgrade of `0014` after a purge.** NOT NULL cannot return to `payload` while any row is purged. The
  downgrade refuses with a count instead of failing part-way.
- **The registry names a column that does not exist** (a later migration renames it). The class's dry run and
  run fail with the class's name, and the other classes still run.
- **A member becomes a moderator, or stops being one.** `telegram_member_names` counts non-moderators by the
  moderators' current list at count time. Nothing is removed either way, so a change in standing loses nothing.

## Requirements *(mandatory)*

### Functional Requirements

**The registry (PF-M6-E1)**
- **FR-701** A platform-level registry, `retention_classes`, holds one row per class:
  - key, category (§10.1), action (`archive` or `purge`), table, columns, clock column, period, optional marker
    column, and precondition key with its version;
  - the SHA-256 of those scope fields (`scope_sha256`);
  - the approval (`scope_approved_sha256`, `scope_approved_by`, `scope_approved_at`);
  - the first-run confirmation (`first_run_confirmed_sha256`, `first_run_confirmed_by`, `first_run_confirmed_at`,
    and the dry-run count that was confirmed);
  - `enabled_at`.

  It has no `tenant_id` (MTD-04).
- **FR-702** `scope_sha256` is computed by the database from the scope fields in a fixed canonical form, so Python
  and SQL cannot disagree. A test pins the canonical form.
- **FR-703** Revision `0014` registers exactly three classes:
  - `telegram_message_text` (archive);
  - `telegram_member_names` (archive);
  - `telegram_update_payloads` (purge, with precondition `telegram_update_preserved` v1).

  None is approved. The two archive classes are enabled, and the purge class is not.
- **FR-704** Classes change only through revisions (R-11). Approval, confirmation, enabling and pausing are operator
  commands. `ai_app` and `ai_control` hold SELECT on `retention_classes` and nothing else. No revision sets a
  class's approval or confirmation: every class arrives unapproved and unconfirmed, and only the operator's
  commands record either (contract R6).

**The daily job (PF-M6-E2)**
- **FR-705** The scheduler's registry gains its first production job, `retention_daily`. It runs every 86,400 s on
  the `default` queue. Each run reports the counts of every registered class, in key order, and acts only on
  enabled classes.
- **FR-706** For an archive class without a marker column, the job writes nothing. It reports the number of rows
  past the class's period and the number within it.
- **FR-707** For a purge class, the job calls `purge_content()` in bounded batches only while the class is
  runnable (FR-711). It stops at a batch size and a per-run batch cap set by validated settings. Otherwise it
  reports the dry-run counts and the reason the class did not run. Each batch is its own transaction: a run
  interrupted between or inside batches (a crash, a lost connection, a deploy) keeps every committed batch with its
  event, rolls back the batch in flight whole, with no event, and the next run continues. The job is never retried
  (`max_retries=0`); a redelivered or duplicated job is a second run, which FR-713 makes harmless.
- **FR-708** The job logs counts and class keys only, never a value or message text, under whitelisted keys
  that this milestone adds. A failure in one class is logged with its key and does not stop
  the other classes.

**`purge_content()`, the role and the record (PF-M6-E5)**
- **FR-709** `purge_content(class_key, batch_limit)` is `SECURITY DEFINER`, owned by `ai_retention`, and sets its
  own `search_path`. EXECUTE is revoked from `PUBLIC` and granted to `ai_app` alone.
- **FR-710** Within one transaction, it:
  - takes a per-class transaction lock, so concurrent calls for one class run one after another (D-PF-26);
  - selects at most `batch_limit` rows that its class's candidate definition marks due and whose `*_purged_at` is
    still NULL, in ascending id order;
  - nulls exactly the registered columns and sets the class's `*_purged_at` in the same statement;
  - writes one `purge_events` row.
- **FR-711** It refuses, with a named reason and a `purge_events` row with count 0 and that reason, unless every
  check below passes. They run in this order, and the first failure gives the reason:
  1. the class is a purge class (`not_purge_class`);
  2. it is enabled (`not_enabled`);
  3. `scope_approved_sha256 = scope_sha256` (`scope_not_approved`);
  4. `first_run_confirmed_sha256 = scope_sha256` (`first_run_not_confirmed`);
  5. its precondition is one the function knows (`unknown_precondition`);
  6. the class's table and clock are the ones its precondition is written for (`precondition_mismatch`).

  An unknown class key or a batch limit outside 1–10,000 is a caller's defect: the call raises and records
  nothing (contract P2).
- **FR-712** `ai_retention` is NOLOGIN. Its privileges are:
  - column-level UPDATE on exactly the registered purgeable columns and their `*_purged_at` columns;
  - SELECT on `retention_classes` and on the tables its precondition reads;
  - INSERT on `purge_events`.

  It has nothing else, and its only member is `ai_migrator`. Neither runtime role holds CREATE on schema `public`,
  so neither can plant an object the definer function would resolve. A test lists every definer function with its
  owner from `pg_proc`, and every privilege `ai_retention` holds. The privileges are also tested by acting, as the
  real roles: `ai_app` and `ai_control` through their own logins, and `ai_retention` through `SET ROLE` from the
  migrator, because it cannot log in. In `make check` these tests run; none may skip.
- **FR-713** A second call, or a concurrent one, purges nothing already purged. Its `purge_events` row carries its
  own count, so the sum of counts equals the rows purged.
- **FR-714** `purge_events` is append-only by privilege (R-7). `ai_app` and `ai_control` hold SELECT only, with no
  INSERT, UPDATE, DELETE or TRUNCATE. Only `purge_content()` writes it, through `ai_retention`.
- **FR-715** `telegram_updates.payload` becomes nullable. A check requires `payload` to be non-null unless
  `payload_purged_at` is set, so only a purge can leave it empty.
- **FR-716** On `telegram_updates`, `ai_app` and `ai_control` lose UPDATE on `payload` and `payload_purged_at`,
  and keep UPDATE on every other column. Their SELECT, INSERT and DELETE are unchanged. Every other legacy table
  keeps its privileges until PF-M7. A test proves that each role can still update `processed_at` and
  `process_error`, and cannot update either payload column (clarified 2026-12-13).

**Dry run and confirmation (PF-M6-E6)**
- **FR-717** The dry run of any class is read-only. For a purge class it reports the number of rows due and the
  number kept for each reason. For an archive class it reports the number past the period. It reads the same
  candidate definition as `purge_content()` (FR-710).
- **FR-718** The kept reasons for `telegram_update_payloads` (§10.3), in order of precedence:
  - `within_period`;
  - `unprocessed`: `processed_at` is NULL;
  - `failed`: `process_error` is set;
  - `only_copy`, in either of two cases:
    - a `message` or `edited_message` update, until PF-M6-E10;
    - a `chat_member` or `my_chat_member` update, because the panel's moderator form reads administrator status
      from these payloads (`ModeratorForm.php:151-166`) and nothing else stores it;
  - `not_cited`: no `telegram_messages` or `moderation_actions` row cites it.

  Each row is counted once, under its first reason. The `only_copy` types are excluded whatever their age,
  processing or citation, for as long as the class's precondition is `telegram_update_preserved` v1. Lifting the
  exclusion means a new precondition version, therefore a new scope hash and a new approval and confirmation
  (MTD-20). A test pins the verdict definition, so changing it without a new version fails (contract R7).
- **FR-719** The operator's commands:
  - `status`: every class, its scope hash, approval, confirmation and enablement, read-only;
  - `dry-run CLASS`;
  - `approve CLASS --by NAME`: records approval of the current scope hash;
  - `confirm CLASS --by NAME --expect N`: re-runs the dry run, and records the confirmation only if the due count
    still equals `N`;
  - `enable CLASS` and `pause CLASS`: set or clear `enabled_at`.

  Each command names the class and the scope hash it acted on.
- **FR-720** Approval, confirmation, enable and pause run with the migrator's credentials, through the operator
  tool image, and are logged with the class key and hash. A runtime role attempting any of them is refused by the
  database (FR-704).

**The Telegram classes and their clocks (A6)**
- **FR-721** Nothing in PF-M6b nulls, rewrites or deletes any Telegram text or name. The archive classes count
  only.
- **FR-722** TG-M6 U4 is unchanged: the excerpt is still edited out `MODERATION_TEXT_RETENTION_DAYS` (90) after
  capture. Its documentation says this setting means only that.
- **FR-723** Tests pin the archive clocks:
  - a re-derivation never changes `telegram_messages.created_at`;
  - `telegram_users.last_seen_at` takes the later of the stored and the observed time.

**Compatibility**
- **FR-724** Every reader of `telegram_updates.payload` treats a purged payload (`payload_purged_at` set,
  `payload` NULL) as its contract already says: the classifier (E1), the alert renderer, `rederive_chat` and the
  panel's moderator form. A test per reader proves it.
- **FR-725** The existing Python and PHP suites pass unchanged, and the figure snapshot is identical before and
  after a run that purges (C-1, C-2, A2).
- **FR-726** Revision `0014` is expand-only, with a downgrade. The downgrade refuses while any payload is purged.
  Otherwise it removes every object `0014` created, and leaves `telegram_updates`' privileges and NOT NULL exactly
  as revision `0013` had them. Upgrading again succeeds (test).
- **FR-727** The amendments in "Provenance" are applied as dated notes: D-TG-11, the GRANT convention, PF-M1a's C3
  and SC-601, PF-M1a's FR-623 (the log whitelist gains `retention_class`, `verdict` and `row_count`), and
  multi-tenant §10.4's "legacy tables keep their privileges" (FR-716).

**The scheduler (T647 carry-over)**
- **FR-728** A job's claim is keyed to its aligned window, `floor(now / interval_s)`, and expires at the window's
  end:
  - each window is dispatched at most once, whatever the number of instances and lease handovers (PF-M1a G1
    holds);
  - while a healthy holder runs, each window is dispatched within one cycle of its start, or on the first cycle
    after a restart inside it;
  - PF-M1a's lateness rule (FR-611a) is unchanged.

### Key Entities

- **Retention class**: a registered rule for one kind of data. It has an action, a table, columns, a clock, a
  period and a precondition, a hash of all of these, and the operator's approval and confirmation tied to that
  hash.
- **Purge event**: one call of the purge function. It records the class, table, column, count, id range, time and
  outcome, and never a value.
- **Candidate definition**: the single database definition of which rows of a class are due, and why each other
  row is kept. The dry run and the purge both read it.
- **`ai_retention`**: the NOLOGIN role that owns the definer function. It may change only the registered columns.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-701** (A6) After the daily job runs against production data, 0 Telegram texts and 0 names have changed,
  0 payloads are purged and `purge_events` holds 0 rows (query before and after). The Telegram classes are deployed
  before 2027-01-15.
- **SC-702** (A10) A purge class purges 0 rows in each case: no approval, an approval for a superseded scope hash,
  no first-run confirmation, or paused. Changing any one scope field clears the approval (test per case and per
  field).
- **SC-703** (A5) Neither runtime role can null a registered purgeable column directly or write `purge_events`.
  Every definer function is owned by a NOLOGIN role and sets `search_path`. Every `purge_content()` call writes
  exactly one `purge_events` row, with no value (tests).
- **SC-704** (A12) No payload is purged in any of five cases: unprocessed, failed, not cited, only copy, or within
  the period (test per case). No `chat_member` or `my_chat_member` payload is purged, whatever its age, processing
  or citation. The dry run's count for each reason matches the fixtures.
- **SC-705** (A1) With the payload class approved and confirmed in a test database, 0 due payloads remain after one
  run with a sufficient budget, and the backlog clears over successive runs when the budget is smaller.
- **SC-706** (A2) The figure snapshot is identical before and after a run that purges.
- **SC-707** Running the job twice, or twice concurrently, or after a run that failed part-way, gives the same
  database state as one complete run, and the sum of `purge_events` counts equals the rows purged.
- **SC-708** (T647) Over 30 consecutive aligned windows with two scheduler instances, every job is dispatched
  exactly once per window (test; replaces SC-601's wording).
- **SC-709** 100% of the existing tests pass, and every reader of a purged payload behaves as its contract says
  (FR-724).
- **SC-710** No sent alert shows an excerpt older than 90 days, or text that has been purged (query in production;
  ISS-57).
- **SC-711** Upgrading to `0014`, downgrading to `0013` and upgrading again all succeed on the test database. After
  the downgrade no `0014` object remains, and the privileges and NOT NULL of `telegram_updates` equal `0013`'s
  (test).

## Assumptions

- Option C stands until the review by 2027-12-10 or the legal review. A period or a name removal is a later
  change, made through a new scope and a new approval (MTD-20).
- PF-M6-E10 is delivered with PF-M1b. Until then the `only_copy` reason keeps every message payload, so even an
  early approval of row 6 could purge only cited reaction and callback payloads. Membership payloads stay
  `only_copy` until a milestone stores the administrator status they carry. E10's scope as approved covers only
  message updates, and the gap is recorded in `research.md` for that spec.
- The database cluster is shared between development and `injaz_ai_test`
  (`infra/postgres/initdb/02-test-database.sql`), so one creation of `ai_retention` serves both.
- One daily run is enough. The backlog when row 6 is first switched on will be months of updates, which the batch
  cap spreads over several nights.
- The panel gains no screen in PF-M6b. The figures and audit stay in the database and the logs. A panel view of
  retention comes with PF-M6a or later.

## Dependencies

- **For building:** PF-M1a (the scheduler), merged.
- **For deployment:** the operator's one-time creation of `ai_retention` in production before `0014` runs. The
  deploy itself is the operator's, with `scripts/prod/deploy.sh`.
- **For switching on row 6:** PF-M6-E10 (with PF-M1b), then the operator's approval and confirmation (PF-M6-O4).

## Out of Scope

- PF-M6a:
  - erasure (`erase_contact()`), the ledger and `reapply_erasures()`;
  - the suppression record and the export script;
  - `archive_conversation`, soft delete and the archive classes on communication tables;
  - the 30-day `inbound_events.body` class (row 5);
  - tenant overrides, the PII inventory and the intake runbook.
- PF-M6-E10 (payload preservation) and switching on row 6.
- Any purge, name removal or period for Telegram text (option C).
- Row 9's working-copy classes (KB-M1, DE-M7) and row 7a (G21).
- Reviewing the privileges of legacy tables beyond FR-716 (PF-M7).
- A panel screen for retention.
- Alerting on a failed retention run (PF-M0's monitor reads the scheduler's lateness).
