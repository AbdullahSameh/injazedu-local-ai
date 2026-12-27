# Tasks: CM-M1 — The messaging core, with a fake channel

**Input**: `specs/020-cm-m1-messaging-core/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-1201…SC-1214). Tests come before implementation within each story.
**IDs**: T1201… Each task cites the plan of record (E#, A#, O#), FR and SC numbers, decisions (D-CM-#) and contract clauses. "Core
A, I, D, P, C, O, S, B, H, N" is `contracts/messaging-core.md`; "Policy F, R, V, K, N" is `contracts/messaging-policy.md`.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T#### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends on no
unfinished task.

**Paths and rules**
- Python paths are under `apps/ai-api/`, and PHP paths under `apps/ai-control/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never `RefreshDatabase`.
- **No test calls a provider.** All use `tests/support/fake_channel.py`.
- Tests with two sessions commit their rows, so they create their own accounts and remove what they made.
- **Amending a test** is allowed only as FR-1237 says, with "Amended by CM-M1 (date)" and the clause that changed. No moderation
  test changes what it asserts.
- **Nothing is implemented before the operator's approval, and nothing is deployed before T1246.**

---

## Phase 1: Setup

- [X] T1201 Record the baseline in `research.md` §4 before any change: `make check` with the Python and PHP test counts, and the
  queries of each existing page (`PanelQueryBudgetTest`).

---

## Phase 2: Foundational (revision `0019`; blocks every story)

### Tests (write first; they fail until `0019` lands)

- [X] T1202 [P] Write `tests/platform/test_migration_0019.py` (FR-1236, SC-1212, data-model §10): up from `0018` with a second
  synthetic organisation; down, and schema, privileges, `retention_dry_run` and the registry equal `0018`'s; up again. With one
  row in each of `messages`, `contact_consents`, `inbound_events` and `purge_events` (a refused try) in turn, the downgrade raises
  and changes nothing.
- [X] T1203 [P] Write `tests/platform/test_privileges_0019.py` (FR-1221, FR-1232, data-model §7): the table as `ai_app` and
  `ai_control`, through their own logins, with a real statement for each refusal, TRUNCATE included; `ai_control` cannot read
  `inbound_events`; neither can change a reply's content or author.
- [X] T1204 [P] Write `tests/platform/test_messaging_constraints.py` (FR-1201, FR-1208, FR-1231, data-model §1–§4): every CHECK
  refuses its bad value; a second unresolved conversation; one provider account in two organisations; `signature_ok = false`; for
  each foreign key a row that points to another organisation; a sent message that carries text.
- [X] T1205 [P] Write `tests/communication/test_functions.py` as `ai_app` (FR-1209…FR-1213, FR-1219, FR-1220, data-model §5): each
  function's result, event and refusals; every function with another organisation's context and rows; reopening at 71 h 59 min and
  at 72 h 1 min, with 0 hours, and with an assignee who left; a repeated request number, and one reused in another conversation;
  resolving with a seen, an unseen and no message.
- [X] T1206 [P] Write `tests/communication/test_views.py` (FR-1212, FR-1224, FR-1228, data-model §5): the 24 hours at their edge,
  and a thread without a message; Telegram; the latest consent by the customer's time, with ties; the first response, with an
  automatic message before it, and none.
- [X] T1207 [P] Write `tests/retention/test_messaging_classes.py` (FR-1233, SC-1209, A9, data-model §6): each verdict of each of
  the six classes at its edge; the three Telegram classes count as before; `purge_content` refuses `inbound_event_bodies`; the
  daily job counts nine classes without an error. Amend with the note the tests that list three classes (`test_migration_0014.py`
  runs at its own revision and stays).

### Implementation

- [X] T1208 Write `alembic/versions/0019_messaging_core.py` as data-model §1–§7 and §10, starting from the draft that was tried
  (F69). In the same task: `tests/support/conformance.py` (`PLATFORM_TABLES`,
  `APPEND_ONLY_TABLES`, `GLOBAL_KEYS`, `KEPT_COLUMNS`, each with its reason) and `tests/support/schema.py::drop_tenancy_objects`.
  Make T1202–T1207 and the conformance test green.
- [X] T1209 Extend `load_tenant_subject` with `inbound_events` (no tenant column, so by its accounts, Core P3) and
  `outbound_messages`, and its tests.

**Checkpoint**: `make check` is green; the conformance test covers 18 new tables.

---

## Phase 3: The pure core and the channel contract (E2, E3; blocks US1–US4)

- [X] T1210 [P] [US3] Write `tests/communication/test_policy.py` (FR-1222, FR-1225, SC-1205, A5, Policy F, R, V): for each of the
  five rules a table of cases that pass and fail; every combination of `stopped`, `wrote_since_stop`, origin and kind; the order
  of the codes; every purpose with the window open and closed, with and without `customer_wrote` (EC-3); all codes recorded;
  `template_required` only on WhatsApp and only for `WINDOW`; the pinned table of answers of `policy_v1`.
- [X] T1211 [P] [US4] Write `tests/communication/test_keywords.py` (FR-1226, SC-1208, O2, Policy K1–K3): every word of the spec's
  table with capitals, punctuation, emoji, vowel marks and each form of alef; 40 sentences that contain one; every word left out
  on purpose, and "أبدًا" (F73).
- [X] T1212 [P] [US2] Write `tests/communication/test_send_outcomes.py`, pure (FR-1215, FR-1216, Core O4): what follows each
  outcome at each attempt, and the pauses.
- [X] T1213 [P] Write `tests/support/fake_channel.py` (FR-1229, FR-1230, Core A) with scripted outcomes, a counter of calls and
  builders of deliveries, and `tests/communication/test_channel_contract.py`: the whole contract, which CM-M2's channel will run
  too; a `Secret` never shows its value; the application's list is empty, and nothing under `app/` names the fake one (EC-15).
- [X] T1214 [P] Write `app/domain/communication/{events,policy,keywords,sending}.py`.
- [X] T1215 [P] Write `app/providers/channels/{base,registry}.py`.

**Checkpoint**: the rules and the words are done, without a database.

---

## Phase 4: User Story 1 — a customer's message is kept once (P1)

**Goal**: any delivery ends as one message in the right conversation.
**Independent test**: deliveries of the fake channel, repeated and out of order.

### Tests

- [X] T1216 [P] [US1] Write `tests/communication/test_record_inbound.py` (FR-1201, Core I): a repeated delivery; the same content
  from two providers; `\u0000`; bytes that are not JSON; the hash is of the bytes received.
- [X] T1217 [P] [US1] Write `tests/communication/test_dispatch_inbound.py` (FR-1202, FR-1204, FR-1206, Core D1, D2, D5): each row
  of D2's table; not handed out twice in 60 s, and again afterwards; two dispatchers at once; a provider without a channel stays
  `pending`; waiting costs no try; one dispatch a minute while none is taken.
- [X] T1218 [P] [US1] Write `tests/communication/test_processing.py` (FR-1203…FR-1209, SC-1201, A1, Core P, C): every kind of
  delivery three times and in every order; the spec's scenarios 1–7 and its edge cases for receiving; a late message; a time in
  the future; an error in the second of three messages leaves nothing; the same message again after its conversation was resolved;
  the fifth try; a delivery handed to the wrong organisation; a partly unknown one, before and after the account exists; a
  reaction; an unsupported kind; files as `pending`.
- [X] T1219 [P] [US1] Write `tests/communication/test_contact_races.py` with real sessions (Core C1, C2, D-CM-16): two first
  messages of one person, with the same and with different addresses, 50 rounds; a customer's message against an agent's
  "resolve", in both orders; two deliveries that name two accounts in opposite order.

### Implementation

- [X] T1220 [US1] Write `app/application/communication/inbox.py`.
- [X] T1221 [US1] Write `app/application/communication/contacts.py` and `processing.py`.
- [X] T1222 [US1] Write `app/application/communication/dispatch.py` (deliveries) and, in `app/workers/tasks/channels.py`,
  `dispatch_channel_work()` and `process_inbound_event(tenant_id, event_id)`; import them in `app/workers/main.py`.
- [X] T1223 [US1] Add the queues to `app/infrastructure/queue.py` and to `ai-worker` in `infra/docker-compose.yml`, the job to
  `app/scheduler_main.py`, and the one exception, by file and name, to `scripts/check_tenant_context.sh`. Amend with the note
  `test_check5.py`, `test_declared_queues.py` and `test_scheduler_main.py`.

**Checkpoint**: a fake delivery becomes a message in a conversation.

---

## Phase 5: User Stories 2 and 3 — a reply leaves at most once, and only if allowed (P1)

### Tests

- [X] T1224 [P] [US2] Write `tests/communication/test_sending.py` (FR-1213…FR-1218, FR-1221, SC-1203, A3, Core O): each outcome; a
  timeout, then the dispatcher for a simulated hour without a second call; five attempts; two replies in order, and the second
  after the first is unknown, without waiting for the dispatcher (O8); a resolved conversation; a provider without a channel; an
  unforeseen error of the channel.
- [X] T1225 [P] [US2] Write `tests/communication/test_send_races.py` with real sessions (SC-1202, A2): 50 rounds of two workers on
  one reply, exactly 50 calls; a status that arrives before step 3; step 3 refused once by a deadlock ends as accepted (D-CM-21).
- [X] T1226 [P] [US2] Write `tests/communication/test_statuses.py` (FR-1219, FR-1220, SC-1204, A4, Core S): all 24 orders of the
  four statuses, with repetitions; reconciled by reference; unmatched, then matched; another account's reference.
- [X] T1227 [P] [US3] Write `tests/communication/test_policy_in_sending.py` (FR-1214, FR-1222…FR-1225, A5, Core N1): each rule
  through the real tables; 23 h 59 min and 24 h; sending switched off while a reply waits; the decision is stored in the step that
  takes the reply; a retry gets a new decision; no text in `facts`; the source has one caller of `send`.
- [X] T1228 [P] [US2] Write `tests/communication/test_dispatch_outbound.py` (FR-1217, Core D3, D4): due and not due; the first of
  each conversation; a suspended organisation; two minutes of `sending`.

### Implementation

- [X] T1229 [US2] Write `app/application/communication/sending.py`, and `send_outbound(tenant_id, outbound_id)` in the tasks.
- [X] T1230 [US2] Add replies and the two-minute rule to `dispatch.py`; apply statuses in `processing.py`.

**Checkpoint**: a fake conversation runs in both directions.

---

## Phase 6: User Story 4 — stop means stop (P1)

- [X] T1231 [P] [US4] Write `tests/communication/test_stop_and_start.py` (FR-1226…FR-1228, A8, Policy R2, K4–K6): the spec's
  scenarios 1–5; the stop, the message and the event in one step, and none of them after an error; the same delivery three times
  gives three consents, not nine; a stop as the first message; a start without a stop; a caption that says "stop"; one
  confirmation, not two.
- [X] T1232 [US4] Join the words to `processing.py`, with the normaliser passed in by the task (D-CM-12).

**Checkpoint**: A1–A5 and A8 pass.

---

## Phase 7: User Story 5 — nothing is lost, and the super admin sees it (P2)

### Tests

- [X] T1233 [P] [US5] Write `tests/communication/test_recovery.py` (SC-1207, SC-1210, A7, D-CM-01, D-CM-05): 100 deliveries and
  100 replies with Redis emptied in the middle (the test's own Redis keys only); a worker that dies before, during and after each
  step of both tasks; the times of SC-1210 with real workers.
- [X] T1234 [P] [US5] Write `tests/communication/test_messaging_health.py` (FR-1235, Core H2, H3): each condition at its edge, the
  notes, two organisations, an error while counting. Amend with the note `test_health_parts.py` and the `/health` tests: the new
  part never changes the overall answer.
- [X] T1235 [P] [US5] (FR-1238) Amend with the note `tests/Feature/HealthSentenceTest.php` and the System health page test: the
  new part, notes, queues and job, in both languages.

### Implementation

- [X] T1236 [US5] Write `app/application/communication/health.py`; add the part, the queues, the job and `_WORKER_QUEUES` to
  `app/application/health_parts.py`, and the probe to `health_probes.py` and `app/main.py`.
- [X] T1237 [US5] Add contract H's words to `app/Support/HealthSentence.php` and `lang/ar.json`.

---

## Phase 8: User Story 6 — nothing else changes; polish and release (P2)

- [X] T1238 [P] [US6] Write `tests/platform/test_figure_snapshot_0019.py` on the pattern of `0018`'s (FR-1237, SC-1213).
- [X] T1239 [P] Extend `tests/platform/test_leakage_application.py` with the three tasks and every new table and view (SC-1206,
  SC-1211, 016 G3).
- [X] T1240 [P] Write `tests/communication/test_panel_functions.py` (FR-1210, FR-1211): as `ai_control`, each function that CM-M3
  will call, with its refusals, so that the panel can rely on them. *(Planned in PHP; written in Python with the panel's login,
  because `ai_control` cannot plant a customer's message. CM-M3 tests its own PHP.)*
- [X] T1241 Write `scripts/check_communication.sh` (E7, FR-1234, Core B), run by `scripts/check.sh` as check 6: the communication boundary in both directions, the provider names, and what a log call may name; `app/infrastructure/logging.py` gains the four keys. Prove each rule once with a
  planted violation, and write `tests/communication/test_no_text_in_logs.py`: planted texts, names, addresses and provider's
  numbers in no log line of any flow, errors and Dramatiq's own lines included (A6, Core B6).
- [X] T1242 [P] Write the dated "Amended by CM-M1" notes: omnichannel §3 (OCD-18; OCD-19, the greeting's one line of notice for
  EC-3), §5, §6, §7 (P4 as EC-3), §15; master §5.4, §6.3, §14.4; multi-tenant §5, §6.3, §10.1, and PF-M5's note on
  `resolve_channel_account` and the retention counts; 014 S2 and `health.md`; 015's registry; 016 C4; 018 H1, H3, H4. Update
  `docs/runbooks/production-deployment.md` §1's queues of `ai-worker`.
- [X] T1243 Run `make check`; record the counts and the page queries in `research.md` §4.
- [X] T1244 Development smoke, quickstart §0–§1; record it in `research.md` §4. The operator does steps 2 and 5.
  **2026-12-26:** the agent's part (steps 1, 3 and 4) is done (`research.md` §4.3). The operator saw Messaging as
  Working in both languages (step 2), and then merged.
- [X] T1245 **(operator)** Commit and merge.
- [X] T1246 **(operator)** Deploy alone, with nothing switched on (quickstart §2). The agent then runs §2.3's read-only checks,
  and again the next day (SC-1214), and records them.
  **2026-12-26:** deployed as `4140e59` (PR #34); the first checks are good (`research.md` §4.4). **2026-12-27:** the next day's check is
  good too.
- [X] T1247 Update the status in `CLAUDE.md`, the runbook §2, the omnichannel plan and `spec.md`.

---

## Dependencies

- Phase 2 blocks everything. T1208 needs T1202–T1207.
- Phase 3 needs nothing from Phase 2 and can run beside it. T1214 needs T1210–T1212; T1215 needs T1213.
- US1: T1221 needs T1220; T1222 needs T1221; T1223 needs T1222.
- US2 and US3 need US1's processing for the statuses. US4 needs both. US5 needs US1 and US2.
- T1243–T1247 in order, after everything else.

## Coverage

| Plan | Requirements | Tasks |
|---|---|---|
| E1 revision | FR-1208…FR-1212, FR-1231…FR-1233, FR-1236 | T1202–T1209 |
| E2 pure core | FR-1222, FR-1225, FR-1226 | T1210–T1212, T1214 |
| E3 contract and fake channel | FR-1229, FR-1230 | T1213, T1215 |
| E4 receiving · PF-M4-E2, PF-M4-E4 | FR-1201…FR-1207, FR-1209 | T1216–T1223 |
| E5 sending | FR-1213…FR-1221, FR-1223, FR-1224 | T1224–T1230 |
| E6 stop and start | FR-1226…FR-1228 | T1211, T1231, T1232 |
| E7 checks | FR-1234 | T1241 |
| O1, O2 | the spec's three parts | the operator's approval |
| A1 | SC-1201 | T1218 |
| A2 | SC-1202 | T1225 |
| A3 | SC-1203 | T1224, T1226 |
| A4 | SC-1204 | T1226 |
| A5 | SC-1205 | T1210, T1227 |
| A6 | SC-1206 | T1208, T1239, T1241 |
| A7 | SC-1207 | T1233 |
| A8 | SC-1208 | T1211, T1231 |
| A9 | SC-1209 | T1207, T1208 |
| Rest | FR-1235, FR-1237, FR-1238, SC-1210…SC-1214 | T1233–T1240, T1246 |
