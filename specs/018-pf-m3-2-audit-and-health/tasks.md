# Tasks: PF-M3.2 (a) — Audit history and system health in the panel

**Input**: `specs/018-pf-m3-2-audit-and-health/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-1001…SC-1015). Tests come before implementation within each story.
**IDs**: T1001… Each task cites the plan of record (E#, A#, O#), FR and SC numbers, decisions (D-PF-#) and contract
clauses. Clauses G, W, S, F, E are in `contracts/audit-history.md`; H, R, V are in `contracts/system-health.md`. "Health
W" is the heartbeat.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T#### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends
on no unfinished task.

**Paths and rules**
- Python paths are under `apps/ai-api/`, and PHP paths under `apps/ai-control/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never
  `RefreshDatabase`.
- **Amending a test** is allowed only as FR-1029 and D-PF-95 say, with "Amended by PF-M3.2 (2026-12-24)" and the clause
  that changed. No moderation test changes what it asserts.
- Every new English string goes through `__()` and gets its `lang/ar.json` entry in the same task, with the Arabic of the
  contracts.
- **Nothing is deployed before T1036.**

---

## Phase 1: Setup

- [X] T1001 Record the baseline in `specs/018-pf-m3-2-audit-and-health/research.md` §4, before any change: run
  `make check` and note the Python and PHP test counts; note one full `/health` answer of development with its keys. T1014
  compares the keys.

---

## Phase 2: Foundational (revision `0017` and the permission; blocks every story)

### Tests (write first; they fail until `0017` lands)

- [X] T1002 [P] Write `tests/platform/test_migration_0017.py` (FR-1023, FR-1026, SC-1012, data-model §2, §6). At `0016`,
  prepare a second synthetic organisation, a custom role, and an Admin role from which a permission was taken. Upgrade and
  assert: `audit.view` is in every organisation's Admin role and in no other role; the permission that was taken is still
  taken; the owner and a super admin hold `audit.view` through the view, and an agent does not; an organisation created
  afterwards has it in its Admin role. Give it to the custom role, write one `system_health` row and one `user.created`
  event, and downgrade: the schema, privileges and catalogue equal `0016`'s, and the event is still there. Upgrading again
  succeeds.
- [X] T1003 [P] Write `tests/platform/test_privileges_0017.py` (FR-1025, SC-1011): the table of data-model §3 as `ai_app`
  and as `ai_control`, through their own logins, with a real statement for each refusal. Both still cannot update or
  delete an `audit_events` row. The CHECKs refuse a state outside the four, a `notes` object, and `since` after `checked_at`.
- [X] T1004 Amend, each with the dated note: `tests/platform/test_catalogue.py` (22 permissions; `audit.view` last,
  registered by PF-M3.2, a management permission, Admin only) and `tests/platform/test_tenant_triggers.py` (Admin 22, twice).

### Implementation

- [X] T1005 Write `alembic/versions/0017_audit_view_and_system_health.py` exactly as data-model §1–§3 and §6, and
  `app/infrastructure/models_health.py` with the table. In the same task: `tests/support/conformance.py` (`system_health`
  in `PLATFORM_TABLES`) and `tests/support/schema.py::drop_tenancy_objects` (the drop). Make T1002–T1004 and the
  conformance test green.
- [X] T1006 Add `audit.view` to the panel (FR-1023, FR-1024, EC-3, G4): `app/Support/Permission.php` (`AuditView`, last,
  in `isManagement()`), and its label in `lang/ar.json`. Amend with the note `PermissionCatalogueTest` and
  `PermissionsScreenTest` (22), and the message in `RoleServiceTest`. Add to `RoleServiceTest`: an admin cannot put
  `audit.view` in a role or take it out, from the form and forged; the owner can.

**Checkpoint**: `make check` is green, and the panel shows 22 permissions.

---

## Phase 3: User Story 2 — the super admin sees whether every part is working (P1)

**Goal**: the API records each part's state every 30 seconds, and Platform › System health shows it.
**Independent test**: stop one service in development and watch its line; in tests, every rule of H3.

### Tests

- [X] T1007 [P] [US2] Write `tests/health/test_health_parts.py` for `judge()` (FR-1011, FR-1012, SC-1009): one case for
  each row of H3, the first-match order (a bot that stood down and is not an administrator is Stopped), the limits at
  their edge (120 and 121 s; the queue limit and 1 s more), Redis down (Redis is Stopped; the four parts read through it
  are Unknown with `redis_unreachable`, and never Stopped; the other three are still judged), each check that gives no
  result (Unknown), a heartbeat without queues, and a classifier whose second queue has no process. Include the note guard
  (H4): a title, a path, an address or a float is refused.
- [X] T1008 [P] [US2] Write the cases of `settle()` in the same file (FR-1015, R3): better at once; worse held once; worse
  then worse; worse then milder; attention then stopped shows attention; Unknown held once, from Working and from Stopped;
  Unknown to Working at once; Unknown to Stopped held once; the first round is shown as it is.
- [X] T1009 [P] [US2] Write `tests/health/test_health_recorder.py` on `injaz_ai_test` as `ai_app` (FR-1014, FR-1019,
  R1–R6): one round writes eight rows with one `checked_at`; `since` stays while the state stays, and moves when it
  changes; `fresh_until` is three intervals ahead; a refused write, a probe that raises and a probe that hangs each end
  the round, log only the kind of error, and leave the loop alive; interval 0 starts nothing; stopping the app ends the
  loop at once.
- [X] T1010 [P] [US2] In the same file, the planted-data test (FR-1018, SC-1010): a group title, an email address, a bot
  token and an exception text in the probes' reports reach no row and no captured log line.
- [X] T1011 [P] [US2] Write `tests/health/test_worker_heartbeat.py` (FR-1020, Health W1, W2): the middleware's payload
  without and with a whitelist; `processes_by_queue()` over keys with, without and with unreadable payloads. Extend the
  real-worker test in `tests/integration/` so that a worker started with `--queues default` names that queue.
- [X] T1012 [P] [US2] Write `tests/unit/test_config_health_record.py`: default 30; 0, 10 and 300 accepted; −1, 5 and 301
  refused at start-up.

### Implementation (Python)

- [X] T1013 [US2] Add the queues to the heartbeat (E3, D-PF-89):
  `app/infrastructure/queue.py::HeartbeatMiddleware.after_worker_boot`, and
  `app/application/probes/worker.py::processes_by_queue`. `check()` there does not change.
- [X] T1014 [US2] Move the probe list to `app/application/health_probes.py::build_probes` (D-PF-84), with a timeout
  argument in `probes/model_runtime.py::check` that defaults to today's. `app/api/v1/health.py` uses it, and keeps
  `_optional_probes` importable. `tests/integration/test_health_endpoint.py` passes unchanged, and a new case pins the
  payload's keys to T1001's (FR-1019, SC-1008).
- [X] T1015 [US2] Write `app/application/health_parts.py` (D-PF-85, 86, 88): the parts, words and note codes as constants,
  `judge()` and `settle()`. Make T1007 and T1008 green.
- [X] T1016 [US2] Write `app/application/health_recorder.py`: `record_once()` and the loop (R1–R6), and start and stop it
  in `app/main.py`'s lifespan. Add `HEALTH_RECORD_INTERVAL_S` to `app/infrastructure/config.py`,
  `infra/docker-compose.yml` (`ai-api`, default 30) and `.env.example`. Make T1009–T1012 green.

### Implementation (panel)

- [X] T1017 [P] [US2] Write `tests/Feature/SystemHealthPageTest.php` (FR-1010, FR-1011, FR-1013, FR-1016–FR-1018, SC-1004,
  SC-1007; V1–V8): the order of the eight parts and the four words; the worst word on top, and never Working while a part
  is Unknown; rows of an older check are not listed; an expired report says "No report since" and lists nothing; an empty
  table says "No report yet"; the Groups link only for someone who may open it; an unknown note code is shown as its code; the page polls; the model refuses every write.
- [X] T1018 [P] [US2] Write `tests/Feature/HealthSentenceTest.php` (not `tests/Unit/`, which `make check` never runs): read the parts, codes, queues and jobs from
  `../ai-api/app/application/health_parts.py`, as `OldAddressesTest` reads `alert_render.py`, and assert that each has an
  English and an Arabic text. A planted code fails (D-PF-88).
- [X] T1019 [US2] Write `app/Models/SystemHealthPart.php` (read-only), `app/Support/HealthSentence.php` and
  `app/Filament/Pages/SystemHealth.php` with its view (V1–V8, D-PF-93), every string of the contract in `lang/ar.json`,
  and its entries in `tests/Support/AccessMap.php` (page, address, methods). Make T1017 and T1018 green, with
  `AccessWalkTest` and `PermissionMatrixTest`.

**Checkpoint**: quickstart §1 steps 6–8 work in development.

---

## Phase 4: User Story 1 — the super admin sees who changed what (P1)

**Goal**: Platform › Audit history, with a sentence for every kind of event.
**Independent test**: one event of each kind, one sentence for each.

### Tests

- [X] T1020 [P] [US1] Write `tests/Feature/AuditSentenceTest.php` (FR-1004, SC-1002, S1–S5): the definitions equal
  `Audit::actions()` in both directions; each action and each variant of the contract's table gives its exact English and
  Arabic; missing keys and unknown ids still give a sentence; an unknown action gives its key and no metadata; a planted
  action without a definition is named. Names carry the isolates.
- [X] T1021 [P] [US1] Write `tests/Feature/SystemAuditHistoryTest.php` (FR-1001, FR-1003, FR-1005–FR-1009, SC-1001,
  SC-1004; G1, G3, G5, W1, F1, F2, F4–F6): newest first; events of two organisations and of none; a role name of an
  organisation that is not open (F44); the who column for a person, a command and nobody; each filter alone and all
  together; a Riyadh day's edges; the person filter by actor, subject and metadata; no email address on the page; refused
  to an owner by address and by update; no action on the page.

### Implementation

- [X] T1022 [US1] Write `app/Support/AuditSentence.php` (groups and sentences) and `app/Support/AuditNames.php` (D-PF-90,
  D-PF-91), with the contract's strings in `lang/ar.json`. Make T1020 green.
- [X] T1023 [US1] Write `app/Filament/Support/AuditTable.php` and `app/Filament/Pages/SystemAuditHistory.php` with its
  view (D-PF-93), and its entries in `AccessMap`. Make T1021 green.

**Checkpoint**: quickstart §1 step 1 works.

---

## Phase 5: User Story 3 — an owner sees their organisation's history (P2)

**Goal**: Organisation › Audit history, with nothing of anyone else's.
**Independent test**: two organisations with one event of each kind in both.

- [X] T1024 [P] [US3] Write `tests/Feature/AuditHistoryTest.php` (FR-1002, FR-1006, FR-1008, SC-1003–SC-1005; G2, G3, W2,
  W3, F3, N2, N3): as owner, admin, a custom role with only `audit.view`, and a member without it; the list equals the
  organisation's events exactly; no sign-in; a super admin who is not a member, and a server command, are "Platform" in
  rows, filters, options and the page's source; a member who left keeps the name; a super admin who is also a member is
  shown by name; a forged person id, organisation filter and page number show nothing more; it works with the Telegram
  feature off, and in a synthetic organisation.
- [X] T1025 [US3] Add `AuditEvent::scopeForOrganisation()` and `app/Filament/Pages/AuditHistory.php` with its view
  (D-PF-92, D-PF-93), and its entries in `AccessMap`. Make T1024 green.
- [X] T1026 [US3] Extend `tests/Feature/LeakageApplicationTest.php` (FR-954's rule G3): `audit history` in `PAGES`, and a
  forged update that names the other organisation's event and person.

**Checkpoint**: quickstart §1 steps 2, 3 and 5 work.

---

## Phase 6: User Story 4 — account changes leave a trace (P2)

**Goal**: `user.created` and `user.updated`, by every route.
**Independent test**: create and change an account by each route, and compare the events.

- [X] T1027 [P] [US4] Write `tests/Feature/AccountAuditTest.php` (FR-1021, FR-1022, E1–E4): Users create and edit (name,
  email, both, neither, the same value typed again); Members › Add member with a new and with an existing address;
  `app:seed-admin` for a new and an existing account; a refused super admin mark leaves neither change nor event; no
  address or name in the row or the log.
- [X] T1028 [US4] Add the two actions to `app/Support/Audit.php`, write `app/Services/AccountAudit.php` (D-PF-94), and
  call it in `CreateUser`, `EditUser`, `MembershipService::addMember` and `SeedAdmin`, inside their transactions.
  `SeedAdmin` gains one, and writes `password.changed` for an existing account. Make T1027 and T1020 green.
- [X] T1029 [US4] Amend, with the note, the tests that list actions or count events of these routes: `AuditMetadataTest`, and
  `SignInAuditTest`, `UserResourceTest`, `MembersResourceTest` and `MembershipServiceTest` where they do.

**Checkpoint**: quickstart §1 step 4 works.

---

## Phase 7: User Story 5 — nothing else changes, and the release can be undone (P2)

- [X] T1030 [P] [US5] Write `tests/platform/test_figure_snapshot_0017.py` (SC-1013, FR-1029), as
  `test_figure_snapshot_0016.py`, from `0016` to `0017`.
- [X] T1031 [P] [US5] Extend `tests/Feature/PanelQueryBudgetTest.php` (FR-1028): the measured number of each new page, the
  same number with more events, people and roles, and the existing screens unchanged.
- [X] T1032 [P] [US5] Extend `tests/Feature/PanelArabicScreensTest.php` with the three screens (FR-1027, SC-1014).

---

## Phase 8: Finish and deploy

- [X] T1033 Update the documents: status in the plan of record, the master plan §13.1 and the runbook §2;
  `docs/runbooks/production-deployment.md` where it tells the operator how to see health; `CLAUDE.md`. Check that every
  note of FR-1030 is in place.
- [X] T1034 Run `make check`, and compare the counts with T1001. Record it in `research.md` §4.
- [X] T1035 Do the development smoke, quickstart §1 (SC-1006, SC-1007, SC-1015), with the operator's agreement for
  stopping `ai-classifier` and `ai-api`. Record it in `research.md` §4.
- [X] T1036 **Operator:** commit, PR, merge, and deploy alone (quickstart §2).
- [X] T1037 **Operator:** A1–A4, A7 and A8 in production. Record the deploy in `research.md` §4 and in the status lines.

---

## Dependencies and order

- Phase 2 blocks everything. US2 (Phase 3) and US1 (Phase 4) are independent of each other. US3 needs US1's sentences and
  table. US4 needs T1022, because a new action needs its sentence. US5's tests come last.
- T1013–T1016 run in order. T1017 and T1018 may be written beside them.
- `lang/ar.json` and `AccessMap.php` are shared by T1006, T1019, T1022, T1023 and T1025, so those never run together.

**First useful result:** Phases 1–3, System health. **Second:** Phase 4. They ship in one deploy.

## Coverage

| Plan of record | Tasks |
|---|---|
| E1 | T1002–T1006 |
| E2 | T1007–T1010, T1012, T1014–T1016 |
| E3 | T1011, T1013 |
| E4 | T1027–T1029 |
| E5 | T1017–T1026, T1032 |
| E6 | T1026, T1030, T1031, T1033 |
| O1 · O2 · O3 | approved 2026-12-24 · T1036 · T1035, T1037 |
| A1–A8 | T1035, T1037, and their tests: A1 T1021 · A2, A3 T1024 · A4 T1027 · A5, A6 T1008, T1009, T1017 · A7 T1019 · A8 T1032 |
| A9 · A10 · A11 · A12 | T1030, T1034 · T1024, T1026 · T1007, T1014 · T1010, T1021 |
| A13 · A14 | T1003 · T1002 |
