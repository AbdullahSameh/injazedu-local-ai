# Tasks: PF-M4a — The public webhook address and the media store

**Input**: `specs/021-pf-m4a-public-ingress/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-1301…SC-1315). Tests come before implementation within each story.
**IDs**: T1301… Each task cites the plan of record (E#, A#, O#), FR and SC numbers, decisions (D-PF-#) and contract clauses. "Ingress W, V, D,
S, X, Q, H, T, G, B, N" is `contracts/ingress.md`; "Media K, P, R, N" is `contracts/media-store.md`.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T#### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends on no unfinished
task.

**Paths and rules**
- Python paths are under `apps/ai-api/`, and PHP paths under `apps/ai-control/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never `RefreshDatabase`.
- Tests of the service use its own login, `ai_ingress`, and secrets in a temporary folder. No test calls a provider.
- **Amending a test** is allowed only as FR-1329 says, with "Amended by PF-M4a (date)" and the clause that changed.
- **Approved for development on 2026-12-27. Nothing is deployed before T1340,** which needs an approval of its own.
- T1345–T1348 were added with that approval and stand in the phase they belong to.

---

## Phase 1: Setup

- [X] T1301 Record the baseline in `research.md` §4 before any change: `make check` with the Python and PHP test counts, and the
  memory of the development services.
- [X] T1302 Write `infra/postgres/ingress-role.sql`, `scripts/ingress_role.sh`, `scripts/prod/ingress-role.sh` and the target
  `ingress-role` in `Makefile`; add the three names to `scripts/prod/init-env.sh`, `.env.example` and `.env.production.example`,
  and the password to the variables of `scripts/check.sh` (E3, FR-1332, data-model §1, §3, D-PF-106, D-PF-113). Nothing goes into
  the `postgres` service or initdb. Run it twice in development: the second run changes nothing, and Postgres keeps its start
  time.

---

## Phase 2: Foundational (the login and revision `0020`; blocks US1 and US2)

- [X] T1303 [P] Write `tests/platform/test_migration_0020.py` (FR-1328, SC-1312, data-model §2): up, down and up, with a delivery
  stored; the schema and all privileges after "down" equal `0019`'s; a role with a wrong attribute, or a member of another, is
  refused with a clear message. The bad role is made inside a transaction that is rolled back.
- [X] T1304 [P] Write `tests/platform/test_privileges_0020.py` through the login itself (FR-1310, SC-1306, A4, Ingress D1): for
  every table and view of `public`, SELECT, INSERT, UPDATE, DELETE and TRUNCATE are refused, columns included, except the four; a
  real statement for each kind; `state` and `received_at` cannot be set; every function of ours that it may call does nothing for
  it; it owns nothing and may create nothing.
- [X] T1305 [P] Extend `tests/communication/test_record_inbound.py` (FR-1305, Ingress D2): the same cases as `ai_ingress` and as
  `ai_app`; two sessions with the same delivery at once give one `True`.
- [X] T1306 Write `alembic/versions/0020_ingress_role.py`, and change the statement in `app/application/communication/inbox.py`.
  Make T1303–T1305 green.

**Checkpoint**: `make check` is green; a login exists that can only add.

---

## Phase 3: User Stories 1 and 2 — the service (P1)

**Goal**: a signed delivery is stored before the answer, and nothing else gets in or out.
**Independent test**: signed and unsigned calls against the service, with the rows counted.

### Tests

- [X] T1307 [P] [US2] Write `tests/communication/test_meta_webhook.py`, pure (FR-1302, FR-1303, Ingress V): Meta's own published
  example if there is one, otherwise one computed by another tool; one changed byte; the wrong key; a missing, doubled, short,
  upper-case and SHA-1 header; letters as `\u0645`; an empty secret or token; each wrong handshake.
- [X] T1308 [P] [US1] Write `tests/communication/test_ingress.py` (FR-1301…FR-1307, SC-1303, A2, Ingress W1–W4, S2, S3): each row
  of W1 and W2 with the rows counted; exactly 4 MB, and one byte more, with a declared length, a false one and none; the header is
  checked before the body is read; a repeat gives 200 and one row; a secret that appears, changes, empties and disappears between
  two calls; each answer has an empty body.
- [X] T1309 [P] [US1] Write `tests/communication/test_ingress_failure.py` (FR-1305, FR-1306, FR-1309, SC-1304, SC-1305, A3,
  Ingress D3, N1): the database refuses the connection; a server that accepts and never answers; a table that is locked; a commit
  that fails: each 503 within 5 seconds, and the repeat afterwards stored once. No row is visible after a 503 that came before the
  commit, and 200 comes only when another session sees the row. With Redis unreachable 100 deliveries are stored, and then
  processed through the dispatcher and the fake channel.
- [X] T1310 [P] [US2] Write `tests/communication/test_ingress_logs.py`, which runs the service in a process of its own (FR-1314, SC-1307, A5, Ingress D4, D5, W7, W8, Q4–Q6,
  N2): a planted text, token, secret, password and signature in every kind of call, the failing ones included, are in no log line
  and no answer; an error's text and traceback are never written, also by the server's own loggers, by a task that nobody waits
  for, and at the start; the login logs tersely and cannot change that.
- [X] T1311 [P] [US2] Extend `tests/communication/test_check6.py` with planted trees for B7 and B8, and write
  `tests/communication/test_ingress_imports.py`: a fresh process that loads the service has no Redis, Dramatiq, httpx, gateway,
  model, moderation or `Settings` (FR-1312, A4).

### Implementation

- [X] T1312 [US2] Write `app/providers/channels/meta_webhook.py`.
- [X] T1313 [US1] Write `app/ingress_main.py`; name `starlette` in `pyproject.toml` and `uv.lock`, at the installed version
  (D-PF-99).
- [X] T1314 [US2] Add B7 and B8 to `scripts/check_communication.sh`.

**Checkpoint**: the service is right, without a container.

---

## Phase 4: User Story 2 — the public side (P1)

- [X] T1315 [P] [US2] Write `tests/unit/test_ingress_deployment.py` (FR-1308, FR-1311, FR-1313, FR-1315, Ingress W5, S1, X2–X5,
  N4), reading the files: the service's compose entry has the user, the limit of 20 at once (FR-1308), the read-only file system,
  no capabilities, 192 MB, `127.0.0.1` in both files, one database address, the one folder, and no other variable; the nginx file
  forwards one path, limits the body and the rate, its log format names no query, and it has no error log.
  `scripts/prod/set-secret.sh` in a temporary folder: mode 600, the value neither printed nor among its arguments, a wrong name
  refused.
- [X] T1316 [US2] Add `ai-ingress` to `infra/docker-compose.yml` and `infra/docker-compose.prod.yml` (W5, W8), and `.secrets/` to `.gitignore`.
- [X] T1317 [P] [US2] Write `infra/nginx/hooks.injazedu.co.conf` and `infra/nginx/injazedu-ai-hooks.conf`; add the third hostname
  and the file to `scripts/prod/sudo/02-nginx-certbot.sh`, for this hostname with `--no-redirect` (FR-1315, X4–X6, D-PF-104,
  D-PF-105, D-PF-112).
- [X] T1318 [P] [US2] Write `scripts/prod/set-secret.sh` (FR-1313, Ingress S4).
- [X] T1345 [US2] Write `scripts/check_ingress_logs.sh` and the target `check-ingress-logs`: every failure of contract Q with the
  real image and real files, throwaway containers only, and a search of every log (FR-1314, SC-1307, EC-8). Show that the search
  can fail: with nginx's error log back at `crit` it must find the token.

**Checkpoint**: quickstart §1 steps 2 and 4 pass.

---

## Phase 5: User Story 3 — the files (P2; independent of phases 3 and 4)

### Tests

- [X] T1319 [P] [US3] Write `tests/platform/test_media_store.py` in a temporary folder (FR-1317…FR-1319, Media K, P): the same
  content twice, and in two organisations; the exact limit and one byte more; a stream that breaks; a full disk (simulated); two
  writers of the same content at once; an empty file; keys of another organisation, with `..`, absolute, upper-case or too short;
  nothing under a key before the rename; the modes 755 and 644.
- [X] T1320 [P] [US3] Write `tests/Feature/AttachmentDownloadTest.php` (FR-1320, FR-1321, SC-1309, Media R): each row of R2, with
  the policy of R3 for success; a super admin and an owner without it; another organisation's attachment by its number, and by a
  key in our own row that points to it; each `download_state`; HTML and SVG as `bin`; every header; today's policy refuses
  everybody. Add the route's case to `tests/Feature/LeakageApplicationTest.php` (016 G3).

### Implementation

- [X] T1321 [US3] Write `app/domain/platform/media.py` and `app/infrastructure/media_store.py`.
- [X] T1322 [US3] Write `app/Models/MessageAttachment.php`, `app/Policies/MessageAttachmentPolicy.php` and
  `app/Http/Controllers/DownloadAttachment.php`; add the disk `media` to `config/filesystems.php` and the route to
  `app/Providers/Filament/AdminPanelProvider.php` (`authenticatedTenantRoutes`).
- [X] T1323 [US3] Add the volume `media-data` to compose: writable in `ai-worker`, read-only in `ai-control` (FR-1322, Media K2).
  In development, a file written in the worker is readable in the panel's container, and the panel cannot write.

**Checkpoint**: the files are done; nobody can reach one.

---

## Phase 6: User Story 4 — System health (P2)

- [X] T1324 [P] [US4] Write `tests/communication/test_ingress_probe.py`, and amend with the note the tests that list the parts and the
  report's fields (`test_health_parts.py`, `test_component_report_fields.py`, `test_health_endpoint.py`,
  `test_health_recorder.py`) (FR-1323…FR-1325, SC-1311, Ingress H1, H2): each row of H1; an answer that is not JSON, or too late;
  the overall answer unchanged in every case.
- [X] T1325 [P] [US4] Amend `HealthSentenceTest`, `SystemHealthPageTest` and `Concerns/SeedsSystemHealth.php` for the part and its
  notes, in both languages (FR-1330, Ingress H).
- [X] T1326 [US4] Write `app/application/probes/ingress.py`; add the part and notes to `health_parts.py`, `health_probes.py` and
  `health_service.py`, and the probe to the httpx exceptions of `scripts/check.sh` with its reason (D-PF-107).
- [X] T1327 [US4] Add the words to `app/Support/HealthSentence.php` and `lang/ar.json`.
- [X] T1328 [US4] Make `scripts/prod/deploy.sh` wait for the service (Ingress H3), also when `.env` has no `INGRESS_HOST_PORT`.

**Checkpoint**: a stopped service shows within two minutes.

---

## Phase 7: User Story 5, the drill and the documents (P2)

- [X] T1329 [P] [US5] Write `tests/platform/test_figure_snapshot_0020.py`: the moderation figures are the same across `0020`
  (SC-1312), as `test_figure_snapshot_0019.py` does.
- [X] T1330 [P] Write `tests/unit/test_ingress_drill.py` for the sender's own parts: its signature against a known value, the
  percentiles, the growing pauses, the steps of the load, the verdict of each criterion; and
  `tests/unit/test_ingress_drill_ending.py` for the script's ending.
- [X] T1346 [P] Write `tests/unit/test_drill_guard.py` (FR-1331, SC-1315, Ingress G): each limit just under and just over, from
  planted `/proc` and container files; one bad reading where two are needed; a mean over 30 seconds; the model's container left
  out; a signal that cannot be read; a start refused on a busy server.
- [X] T1331 Write `app/scripts/ingress_drill.py` and `scripts/prod/ingress-drill.sh` (FR-1326, FR-1331, Ingress T, G). In
  development: it refuses with a row in `inbound_events`, with an account and with a secret; stopped with Ctrl-C, by a closed
  terminal and by the guard in each part, it leaves the service with its normal settings, no database and no folder.
- [X] T1332 [P] Apply the five amendments of the spec (E8, O4, FR-1327), each with its dated note.
- [X] T1333 [P] Add the dated notes to: master plan §14.4 (E3, E6), multi-tenant plan §5 rule 3, 014 `contracts/health.md`, 018
  `contracts/system-health.md` (H1, H3, H4), 020 `contracts/messaging-core.md` (I1, B).
- [X] T1347 [P] Record the follow-up of EC-7 and EC-9 as CM-M2-E9 and CM-M2-A8 in
  `docs/plan/communication/omnichannel-communication-plan.md`: a warning when wrong signatures rise while valid deliveries are
  missing on a connected channel.
- [X] T1334 [P] Update `docs/runbooks/production-deployment.md` (§1 the service, §2 the secrets and settings, §3 the scripts, §4
  DNS and the site, §7, §9 the login on a new server, §12 the drill's database, §14 the address) and
  `docs/runbooks/intelligence-platform-runbook.md`.
- [X] T1335 Run `make check`; record the counts in `research.md` §4.
- [X] T1336 Put six deliberate faults into the code, one at a time (the answer before the commit; the signature after decoding;
  `==` on a prefix; no limit without a declared length; a key not checked; a policy that says yes), and see a test fail for each.
  Record it.
- [X] T1337 Development smoke, quickstart §1; record it. The operator does steps 6 and 7.

---

## Phase 8: The operator's steps

- [X] T1338 **(operator, O1)** Create the DNS record.
- [X] T1339 **(operator)** Commit and merge.
- [X] T1340 **(operator)** After T1246 has passed: the login's script, then deploy alone (quickstart §2, steps 3 and 4). The agent
  runs the read-only checks, and sees that the service cannot be reached from outside (FR-1316).
- [X] T1348 The agent compares the start time of Postgres before and after the deploy (FR-1332, SC-1314).
- [X] T1341 **(operator, O2)** Open the address (step 5). The agent checks the certificate, the redirect and the 404s from outside
  (SC-1310).
- [ ] T1342 **(operator)** Run the drill (step 6; A1, A2, A7, SC-1301, SC-1302, SC-1308). The agent records it.
- [ ] T1343 The next day, the agent reads production again (SC-1313).
- [ ] T1344 Update the status in `CLAUDE.md`, the runbook §2, master plan §14.4 and `spec.md`. **O3, the real secrets, stays open
  for CM-M2.**

---

## Dependencies

- T1302 blocks Phase 2. T1306 needs T1303–T1305.
- Phase 3 needs Phase 2. T1313 needs T1312. T1314 needs T1311.
- Phase 4 needs T1313. Phase 5 needs nothing before it. Phase 6 needs T1316.
- T1331 needs Phases 4 and 6. T1335–T1337 come after everything before them.
- T1338–T1344 in order; T1338 may come at any time before T1341.

## Coverage

| Plan | Requirements | Tasks |
|---|---|---|
| E1 the service | FR-1301…FR-1309, FR-1311, FR-1312, FR-1314 | T1307–T1316 |
| E3 the login | FR-1310, FR-1328 | T1302–T1306 |
| E6 the media store | FR-1317…FR-1322 | T1319–T1323 |
| E7 nginx | FR-1308, FR-1314…FR-1316 | T1315, T1317, T1337, T1341, T1345 |
| E8 amendments | FR-1327 | T1332–T1334 |
| O1, O2, O4 | the spec's approval table | T1338, T1341, the approval |
| O3 (a) | FR-1313 | T1315, T1318; the values with CM-M2 |
| A1 | SC-1301 | T1331, T1342 |
| A2 | SC-1303 | T1307, T1308, T1342 |
| A3 | SC-1304, SC-1305 | T1309, T1337 |
| A4 | SC-1306 | T1304, T1311 |
| A5 | SC-1307 | T1310, T1315, T1345, T1342 |
| A7 | SC-1308 | T1331, T1342 |
| ISS-29, ISS-30, ISS-50 | SC-1302, SC-1303, SC-1309, SC-1310 | T1308, T1320, T1341, T1342 |
| Rest | FR-1323…FR-1326, FR-1329, FR-1330, SC-1311…SC-1313 | T1324–T1331, T1335, T1343 |
| The operator's points of 2026-12-27 | FR-1314, FR-1324, FR-1331, FR-1332, SC-1314, SC-1315 | T1302, T1308, T1310, T1345–T1348 |
