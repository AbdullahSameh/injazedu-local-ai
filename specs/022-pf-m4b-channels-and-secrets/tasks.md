# Tasks: PF-M4b — Channels, Meta apps and encrypted secrets

**Input**: `specs/022-pf-m4b-channels-and-secrets/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-1401…SC-1414). Tests come before implementation within each story.
**IDs**: T1401… Each task cites FR and SC numbers, decisions (D-PF-#) and contract clauses. "Vault K, S, O, C, E, R, B" is `contracts/vault.md`;
"Address A, W, V, D, T, H, X, Q, G, B" is `contracts/webhook-addresses.md`; "Delivery P, F, D, C, T, U" is `contracts/deliveries.md`; "Panel P, A,
C, S, R, H, T" is `contracts/channels-panel.md`.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T#### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends on no unfinished
task.

**Paths and rules**
- Python paths are under `apps/ai-api/`, and PHP paths under `apps/ai-control/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never `RefreshDatabase`. Tests of the
  messaging code commit; a new table joins `tests/communication/conftest.py::TABLES`.
- Tests use the real logins, and key pairs made from a fixed text, `pf-m4b test ingress` and `pf-m4b test worker`. No real secret, and no call to Meta.
- **Amending a test** is allowed only as FR-1444 says, with "Amended by PF-M4b (date)" and the clause that changed.
- Every new text of the panel goes through `__()`, with its entry in `lang/ar.json` exactly as Panel C, H and T.
- **Nothing is built before the operator approves the plan and these tasks. Nothing is deployed before T1475,** which needs an approval of its own.

---

## Phase 1: Setup

- [X] T1401 Record the baseline in `research.md` §8 before any change: `make check` with the Python and PHP test counts, the queries per page of
  `PanelQueryBudgetTest`, and the memory of `ai-ingress` in development.
- [X] T1402 Add PyNaCl 1.6.2 to `pyproject.toml` and `uv.lock`; build the image, and record its size before and after. Check that the wheel is used,
  not a build from source (F110).

---

## Phase 2: Foundational (revision `0021` and the vocabulary; blocks every story)

### Tests

- [X] T1403 [P] Write `tests/platform/test_migration_0021.py` (FR-1441, SC-1413, data-model §9): up, down and up on an empty system, and on one with
  a number and a delivery of `0020`'s shape; the schema and all rights after "down" equal `0020`'s; "down" is refused (`channels_in_use`) for an
  app, an account and a delivery, one at a time. The test needs `without_php_tenant`.
- [X] T1404 [P] Write `tests/platform/test_privileges_0021.py` through the three logins themselves (FR-1414, FR-1428, SC-1408, data-model §6): each
  cell of the table, column by column, allowed and refused; `ai_control` can neither read, return, change nor delete a sealed value, nor set
  `receiving` or `sending_enabled`; `ai_ingress` can read nothing but the view and add nothing but the six columns.
- [X] T1405 [P] Write `tests/platform/test_channel_constraints.py` (FR-1401, FR-1403, FR-1405…FR-1408, data-model §1, §2): each unique rule and each
  foreign key, with one row that is allowed and one that is refused: an app without access; a token of another organisation, and of another app; two
  connections that send; two main addresses; the same ID confirmed twice, and unconfirmed twice; numbers that follow a confirmation and its
  withdrawal (F114); a confirmed ID that is changed; two sessions that confirm the same ID at once.
- [X] T1406 [P] Write `tests/platform/test_vault_constraints.py` (FR-1412, FR-1418, SC-1408, data-model §3, Vault N4): the subject fits the kind;
  one current and one former; an ended secret stays ended; `valid_until` only earlier, and at most 7 days ahead; a sealed value for a retired key or
  the wrong reader is refused; two people who replace at once.
- [X] T1407 [P] Write `tests/communication/test_resolve_delivery_part.py` (FR-1430, FR-1432, SC-1403, Delivery F1–F8): a table of cases over app
  (own, shared, another, none), connection (open, ended, none), access (open, withdrawn), account (confirmed, not, unknown) and number (own, of the
  organisation's other account, another's, unknown, paused, disconnected, none).

### Implementation

- [X] T1408 Write `alembic/versions/0021_channels_and_secrets.py` (data-model §1–§7, §9). Make T1403–T1407 green.
- [X] T1409 Update the shared test tools: `tests/support/conformance.py` with a reason per entry, and the check that `open_webhook_addresses` is the
  only view with its owner's rights (D-PF-140); `tests/support/schema.py`; `tests/communication/conftest.py`; `tests/platform/messaging_rows.py`; a
  new `tests/support/channel_rows.py` (an app, access, account, connection, token, address, sealed secrets); `tests/support/php_seed.py` with the
  public halves of the test keys.
- [X] T1410 [P] Take the figure snapshot `tests/platform/test_figure_snapshot_0021.py` (FR-1444, SC-1412), as for `0020`.
- [X] T1411 [P] Add the permission and the audit vocabulary: `app/Support/Permission.php` (`channels.manage`, management), `app/Support/Audit.php`
  (the 28 actions, and the kinds of Panel H1). Extend `PermissionCatalogueTest`, `AuditMetadataTest` and `RoleServiceTest` (FR-1437, Panel A1, H1):
  a Meta ID, a name and an address are refused as metadata.

**Checkpoint**: `make check` is green; the tables exist, and nobody can do anything with them yet.

---

## Phase 3: User Story 3 — a secret goes in and never comes out (P1)

**Goal**: the panel seals; only the right service opens.
**Independent test**: planted values, opened with each key, and searched for in everything the panel's login can read.

### Tests

- [X] T1412 [P] [US3] Write `tests/unit/test_vault.py` (FR-1413, Vault K2, O1–O3): opens what PHP sealed, from a fixed example in the test; a wrong
  key, a changed byte, a missing file, a file of another pair, one that others may read; a new key file is found without a restart; `CannotOpen`
  holds no value, key or library text, `repr` and traceback included.
- [X] T1413 [P] [US3] Write `tests/platform/test_vault_keys_cli.py` (FR-1422, Vault K3–K6): `create` twice; modes 700 and 600; `status`; the audit
  event; the output holds no private half; a database below `0021`; a folder that others can read.
- [X] T1414 [P] [US3] Write `tests/Feature/VaultTest.php` (FR-1413…FR-1416, SC-1404, Vault S1–S6): the value is sealed for exactly the readers of
  its kind; opened in the test with the test keys; spaces around are removed, inside refused; no key: refused, and no row anywhere; a key retired in
  between: sealed again; the fingerprint; the same value again changes nothing (US4.5).
- [X] T1415 [P] [US3] Extend `tests/communication/test_check6.py` with planted files (Vault B9, B10, O4), and `scripts/check.sh`'s probe for `sodium_`.

### Implementation

- [X] T1416 [US3] Write `app/infrastructure/vault.py`. Make T1412 green.
- [X] T1417 [US3] Write `app/scripts/vault_keys.py` (`create`, `status`), `scripts/vault_keys.sh`, `scripts/prod/vault-keys.sh` with `prepare`, and
  the target `vault-keys` in the `Makefile`. Mount each folder in its one service in both compose files; add `.secrets/vault/` to development
  (data-model §10, D-PF-148, D-PF-149). Make T1413 green.
- [X] T1418 [US3] Write `app/Support/Vault.php`, `VaultHasNoKey.php`, and `app/Services/SecretService.php` with `set()` and the refusals of Panel T;
  the models `VaultKey`, `VaultSecret`, `VaultCheck`, and no model for the sealed values. Make T1414 green.
- [X] T1419 [US3] Add B9 and B10 to `scripts/check_communication.sh`, and the rule for `sodium_` to `scripts/check.sh`. Make T1415 green.
  *(Built: the rule is in `check_communication.sh` with the other two.)*

**Checkpoint**: a value sealed in PHP is opened in Python, by one key only.

---

## Phase 4: User Story 4 — replace or revoke without losing messages (P1)

**Goal**: the public service works by address, with secrets from the database that can change under traffic.
**Independent test**: signed deliveries all the time while secrets change; count.

### Tests

- [X] T1420 [P] [US4] Rewrite the address and secret parts of `tests/communication/test_ingress.py` (FR-1423…FR-1426, SC-1406, Address W1–W5, V1,
  V4, V6): each row of W1 and W2 with the rows counted; the old address without a key; an address that is off, whose app is off, whose access has
  ended, without a secret, that does not receive; a handshake while it does not receive; the current and the former secret; a dedicated address.
- [X] T1421 [P] [US4] Extend `tests/communication/test_ingress_failure.py` (FR-1417, Address V2, V3, V5, N7): the list when the database refuses,
  hangs and comes back; at 10, 29 and 31 seconds; a thousand invented addresses cause one query in 10 seconds; twenty calls at once read the list
  once.
- [X] T1422 [P] [US4] Extend `tests/communication/test_record_inbound.py` (FR-1429, Address D1, D2, F111): the same body through the same app,
  another app and no app; two sessions at once.
- [X] T1423 [P] [US4] Write `tests/Feature/SecretServiceTest.php` (FR-1417…FR-1420, Vault E1–E4, Panel A8, A9): a normal change, a leak, a
  revocation, "end it now", a second normal change within 7 days, two at once; each kind; the verify token is made here and has 48 characters; one
  audit event each.
- [X] T1424 [P] [US4] Write `tests/communication/test_vault_upkeep.py` (FR-1419, FR-1435, Vault C1, E5, E6): what is over loses its sealed values,
  what is not keeps them; the 7 days end by the database's clock; a value that cannot be opened is recorded; no log line names a value.
- [X] T1425 [P] [US4] Write `tests/communication/test_credentials.py` (FR-1407, FR-1417, Vault O5, D-PF-150): the token of the sending connection;
  none for an unconfirmed account, an ended connection, a withdrawn or switched-off app, a revoked or missing token. A reply through the fake
  channel is then rejected with `no_secret`, once, and nothing is sent.

### Implementation

- [X] T1426 [US4] Write `app/application/communication/addresses.py`, change `inbox.py`, and change `app/ingress_main.py` from files to the list:
  paths, answers, two signers. Make T1420–T1422 green; amend `test_ingress_imports.py` (Address B7).
- [X] T1427 [US4] Add `replace()`, `revoke()`, `endFormer()` and `makeVerifyToken()` to `SecretService`. Make T1423 green.
- [X] T1428 [US4] Write `app/application/communication/upkeep.py`, the actor `vault_upkeep` in `app/workers/tasks/channels.py`, its job in
  `app/scheduler_main.py` (30 seconds, queue `default`), and the named exception in `scripts/check_tenant_context.sh` (D-PF-146). Amend
  `tests/scheduling/test_scheduler_main.py` and `tests/platform/test_check5.py`. Make T1424 green.
- [X] T1429 [US4] Write `app/application/communication/credentials.py` and use it for `_secret_for` in `app/workers/tasks/channels.py`. Make T1425 green.
- [X] T1430 [US4] Remove PF-M4a's secret files: `scripts/prod/set-secret.sh`, both mounts, `INGRESS_SECRETS_DIR`, the lines in both `.env` examples;
  `VAULT_DIR` for the drill (data-model §10). Amend `tests/unit/test_ingress_deployment.py`.

**Checkpoint**: an address answers by its key; an app secret changes under traffic and nothing is lost.

---

## Phase 5: User Story 2 — one app, several organisations (P1)

**Goal**: each organisation gets exactly its own part.
**Independent test**: two organisations on one app and a third with its own; every kind of delivery.

### Tests

- [X] T1431 [P] [US2] Extend the contract tests of channels, `tests/communication/test_channel_contract.py`, and `tests/support/fake_channel.py`
  (FR-1432, Delivery P1–P4): places, business accounts, an event without a number.
- [X] T1432 [P] [US2] Rewrite the routing part of `tests/communication/test_dispatch_inbound.py` (FR-1431, FR-1433, SC-1402, Delivery D1–D8, T, U):
  200 deliveries, 100 of them for two organisations; a stop after each step; the state table, row by row; reasons of unowned parts; an account
  confirmed after an hour, and after 8 days; a suspended organisation; one organisation's database error beside another's work.
- [X] T1433 [P] [US2] Extend `tests/communication/test_processing.py` and `test_recovery.py` (FR-1431, SC-1403, Delivery C1–C7): only the own
  events; a part whose account was moved to another app meanwhile; 5 tries, counted per part; the same message through two apps is stored once; a
  delivery signed by a foreign app changes nothing; `parse_complete` for each case.
- [X] T1434 [P] [US2] Extend `tests/platform/test_leakage_application.py` (FR-1431, SC-1409, Delivery N1): the new actor with another organisation's
  part; no log line or row of one organisation names the other.
- [X] T1435 [P] [US2] Write `tests/Feature/MetaAppServiceTest.php` (FR-1401…FR-1404, FR-1439, Panel A2, A6, C): add, rename, switch, give, withdraw,
  give again; an App ID that exists; what stops, by name; an organisation that tries a platform act or another's app; one event each, with the right
  owner.

### Implementation

- [X] T1436 [US2] Change `app/domain/communication/events.py`, `app/providers/channels/base.py` and `accounts.py` to places and
  `resolve_delivery_part`. Make T1431 green.
- [X] T1437 [US2] Change `app/application/communication/dispatch.py` and `processing.py`, and rename the actor to `process_inbound_part` in
  `app/workers/tasks/channels.py`. Make T1432–T1434 green.
- [X] T1438 [US2] Write `app/Services/MetaAppService.php` and `ChannelRefused.php`, and the models `MetaApp`, `MetaAppAccess`, `WebhookAddress`.
  Make T1435 green.

### Clarified with the approval (2026-12-28)

- [X] T1480 [US2] Write `tests/communication/test_unowned_deliveries.py` (FR-1445, FR-1446, SC-1415, Delivery C3, D4, U5–U7, N4, D-PF-153…D-PF-155): kept
  after 7 days, 30 days and a retention count; looked at again by hand only; new deliveries before old ones; a place that was received is given to
  nobody else, in every order of the acts; a second number added later gets its message; a confirmation taken back while a message is being stored.
- [X] T1481 [US2] Add `requestRecheck()` to `MetaAppService`, with its audit event, and extend `MetaAppServiceTest`: a super admin only.
- [X] T1482 Verify Meta's App Review rules for an own app, and write down the checks before Labbik's activation (`research.md` F119, quickstart §7).

**Checkpoint**: SC-1402, SC-1403 and SC-1415 hold.

---

## Phase 6: User Story 1 — connect an organisation from the panel (P1)

**Goal**: from an empty page to a number whose steps are all done that this release can do.
**Independent test**: a synthetic organisation, without a server command.

### Tests

- [X] T1439 [P] [US1] Write `tests/Feature/ChannelServiceTest.php` (FR-1405…FR-1411, FR-1439, Panel A3–A7, A9): each act on accounts, connections,
  tokens and numbers, with its refusals; a super admin's account is confirmed at once; an ID or number of another organisation; two confirmations at
  once; the choice of who sends when a connection ends; one event each.
- [X] T1440 [P] [US1] Write `tests/Feature/ChannelsPageTest.php` (FR-1409…FR-1411, FR-1427, FR-1437, FR-1438, SC-1401, Panel P1, P4, R1–R7): the way
  of User Story 1 from start to end; two accounts, three numbers and one token; the steps in their order; the locked switches; the feature off; a
  platform app shows no date and no fingerprint (US2.6); no other organisation's name anywhere.
- [X] T1441 [P] [US1] Write `tests/Feature/MetaAppsPagesTest.php` (FR-1402, FR-1404, Panel P2–P4): the list, the waiting accounts, one app, an
  organisation's app answers 404; a member is refused.
- [X] T1442 [P] [US1] Write `tests/Feature/SecretsNeverLeaveTest.php` (FR-1414, FR-1415, FR-1420, SC-1404, Panel S1–S6): every form on every path
  with planted values, then the search of S6. It is seen to fail once with the emptying step taken out.
- [X] T1443 [P] [US1] Write `tests/Feature/EmbeddedSignupShapeTest.php` (SC-1414): each row of the spec's table is stored through the services,
  confirmed by `meta` and without a person.

### Implementation

- [X] T1444 [US1] Write `app/Services/ChannelService.php` and the models `WhatsappAccount`, `WhatsappConnection`, `ChannelToken`, `ChannelNumber`.
  Make T1439 and T1443 green.
- [X] T1445 [US1] Write `app/Filament/Pages/Concerns/HandlesSecrets.php` (Panel S2, S5, F116) and the view of the box with the verify token in
  `resources/views/filament/pages/channels/`.
- [X] T1446 [US1] Write `app/Filament/Pages/Channels.php` with `Concerns/ManagesMetaApps.php`, the view of the steps, and `config/channels.php` with
  `WEBHOOK_BASE_URL` in both compose files. Make T1440 green.
- [X] T1447 [US1] Write `app/Filament/Pages/MetaApps.php` and `MetaAppDetails.php`. Make T1441 and T1442 green.

**Checkpoint**: Channels works for a synthetic organisation, and no typed value comes back.

---

## Phase 7: User Story 6 — every change has a name and a time (P2)

**Goal**: one sentence per act, and nobody gets in without the permission.
**Independent test**: each act once, then both histories.

- [X] T1448 [P] [US6] Extend `tests/Feature/AuditSentenceTest.php`, `AuditHistoryTest.php` and `SystemAuditHistoryTest.php` (FR-1439, SC-1409, Panel
  H1–H5): every action and each of its forms in both languages; a row that lacks a key; the filter "Channels"; what an organisation sees of a
  platform app.
- [X] T1449 [P] [US6] Extend `tests/Support/AccessMap.php`, `AccessWalkTest`, `LeakageApplicationTest`, `PanelModerationGuardsTest`,
  `PanelArabicScreensTest` and `PanelQueryBudgetTest` with the three pages, and every action and public method (FR-1437, FR-1440, SC-1409, SC-1412).
  No page may ask the database once per row.
- [X] T1450 [US6] Add the group and the 28 sentences to `app/Support/AuditSentence.php`, the names of apps, accounts and numbers to
  `AuditNames.php`, and the words to `lang/ar.json`. Make T1448 and T1449 green.
- [X] T1451 [P] [US6] Add the sentence about channels to the confirmation in `app/Filament/Pages/Features.php`; extend `FeaturesPageTest` (FR-1438):
  "Channels" is on for InjazEdu and off for another organisation, and switching it off stops no delivery.

**Checkpoint**: the access walk covers every new page, action and method.

---

## Phase 8: User Story 5 — see whether receiving works (P2)

**Goal**: each address and secret says how it is, at most two minutes old.
**Independent test**: cause each state and read the page.

### Tests

- [X] T1452 [P] [US5] Extend `tests/communication/test_ingress.py` and `test_ingress_probe.py` (FR-1434, Address T1, H1, N8): the shape of
  `/status`, only ids and numbers; a handshake, a wrong signature and an unreadable body each count for their own address; `/health` keeps its four
  fields.
- [X] T1453 [P] [US5] Write `tests/communication/test_channel_status.py` (FR-1433…FR-1435, SC-1411, Address T2–T4, Delivery U1): the numbers
  written; `verified_at` never goes back; the three counts of 7 days; the service does not answer; this step fails and System health is still
  written.
- [X] T1454 [P] [US5] Extend `tests/health/test_health_parts.py`, `tests/communication/test_messaging_health.py` and
  `tests/Feature/HealthSentenceTest.php` (FR-1421, FR-1436, Address H2–H4): the two notes, their counts and their word; unowned deliveries of the
  last 7 days only (Delivery U4); the new job's name.
- [X] T1455 [P] [US5] Extend `tests/Feature/ChannelsPageTest.php` (FR-1421, FR-1434, FR-1435, Panel R3, R5, Vault C3): each state of a secret and of
  an address; an old report; a token with 15, 14 and 0 days; the counts for nobody only for a super admin. A temporary copy of the tables that
  `ai_control` cannot write, as `SeedsSystemHealth`.

### Implementation

- [X] T1456 [US5] Add `/status` and the counts per address to `app/ingress_main.py`; read it in `app/application/probes/ingress.py`. Make T1452 green.
- [X] T1457 [US5] Write `app/application/communication/channel_status.py`, and call it after a round of `app/application/health_recorder.py`, wired
  in `app/main.py`; the two counts in `communication/health.py` and the two notes in `health_parts.py`. Make T1453 and T1454 green.
- [X] T1458 [US5] Write `app/Support/ChannelStatus.php` and show the states on the three pages; add the notes and the job to `HealthSentence.php`.
  Make T1455 green.

**Checkpoint**: each state of User Story 5 can be read on the page.

---

## Phase 9: User Story 7 — rotate the keys, and undo the release (P2)

**Goal**: the operator's part is three scripts, each of which can be run twice and undone.
**Independent test**: a rotation in development with traffic; `0021` down and up.

### Tests

- [X] T1459 [P] [US7] Extend `tests/platform/test_vault_keys_cli.py` (FR-1422, SC-1407, A6, Vault R1–R5, K4 `new`): every current and still valid
  former secret is sealed for the new key; a secret saved while it runs waits, is refused and is sealed again (F113); an error in the middle leaves
  everything as it was; the service does not answer; `new` without the old key.
- [X] T1460 [P] [US7] Extend `tests/unit/test_ingress_drill.py`, `test_drill_guard.py` and `test_ingress_deployment.py` (Address G8–G10, X2, X4):
  the refusals; the short form; its own keys and database; the pattern and the log map in both nginx files, tried with nginx 1.24 in a container.
- [X] T1461 [P] [US7] Write `tests/unit/test_hooks_address_script.py` (FR-1442, Address X8): against a copy of the installed site file with
  certbot's lines: one line changes; twice changes nothing; a file that is different is refused untouched; a failing `nginx -t` puts both files
  back; no other path is opened.

### Implementation

- [X] T1462 [US7] Add `rotate` and `new` to `app/scripts/vault_keys.py`. Make T1459 green.
- [X] T1463 [US7] Change `infra/nginx/hooks.injazedu.co.conf` and `infra/nginx/injazedu-ai-hooks.conf`; write
  `scripts/prod/sudo/05-hooks-address.sh`. Make T1461 green.
- [X] T1464 [US7] Change `scripts/prod/ingress-drill.sh` and `app/scripts/ingress_drill.py`. Make T1460 green.
- [X] T1465 [US7] Extend `scripts/check_ingress_logs.sh` (FR-1443, SC-1404, Address Q): the new address, the planted sealed values, key and former
  secret, Q7 and Q8. Run it; see it fail once with a planted log call.
- [X] T1466 [US7] Change `scripts/prod/deploy.sh` and `init-env.sh` where the new folders and the setting need it; the deploy does not need the keys
  (FR-1416).

**Checkpoint**: `make check` and `make check-ingress-logs` are green; the drill runs in development.

---

## Phase 10: Polish

- [X] T1467 [P] Add the dated notes of the plan's table "What changes in earlier contracts" to 017, 018, 020 and 021, to
  `docs/plan/platform/multi-tenant-architecture.md` §5 and §9, and to master plan §14.4.
- [X] T1468 [P] Update `docs/runbooks/production-deployment.md` (the key folders and what a backup may not hold; the scripts; the address; a new
  server; what to do when a secret leaked or a key is lost) and `docs/runbooks/intelligence-platform-runbook.md`.
- [X] T1469 [P] Tell CM-M2 what it finds here, in `docs/plan/communication/omnichannel-communication-plan.md`: unlock receiving and sending with a
  GRANT, confirm accounts by Meta's answer, the button and test of a dedicated address (F104), the phone number's display, "Test connection".
- [X] T1470 Run `make check`; compare the queries per page and the figures with T1401 (SC-1412); record the counts in `research.md` §8.
- [X] T1471 Put eight deliberate faults into the code, one at a time, and see a test fail for each: the app is not asked when sorting; the former
  secret is never compared; the list is used without an end; a secret field is not emptied; the access token is also sealed for `ingress`; a service
  that does not check the organisation; the ended value is not erased; the confirmation is not asked. Record it.
- [X] T1472 Development smoke, quickstart §1; record it. The operator does steps 7 to 10.
- [X] T1483 An independent review of security and of the separation of organisations, by somebody who did not write the code (operator, 2026-12-28).
  Every finding is fixed or answered in `research.md` §8; then `make check` again.

### A confirmed account belongs to its organisation for ever (2026-12-28, approved by the operator; D-PF-161, D-PF-162)

- [X] T1484 Tests first: `test_channel_constraints.py` (a confirmation is for ever, for the migrator too; suspended; an own app and whose an app is),
  `test_unowned_deliveries.py` (suspended and resumed, somebody else types the ID, the recovery), `test_resolve_delivery_part.py`, `test_credentials.py`; in PHP
  `ChannelServiceTest`, `ChannelsPageTest`, `MetaAppsPagesTest`, `RowButtonsTest`, the access map and the history.
- [X] T1485 Change `0021`: the triggers, `suspended_at`, `in_use`, `account_in_use`. Remove the rule about an earlier owner from `accounts.py`, `dispatch.py`, `health.py`
  and `0021`, with its index and tests.
- [X] T1486 The panel: Suspend and Resume in place of "Take the confirmation back", the question before a confirmation, both languages.
- [X] T1487 The documents: this spec, the recovery (quickstart §8), the condition for CM-M2, the master plan and the multi-tenant plan.
- [X] T1488 A short isolation review of these parts and its fixes (`research.md` §10), then `make check` and development at the final `0021`.

---

## Phase 11: The operator's steps

- [X] T1473 **(operator)** Close PF-M4a: T1342 (the search for the token), then the agent does T1343 and T1344.
- [X] T1474 **(operator)** Commit, open the PR and merge. *(2026-12-29, `093f527`, PR #38.)*
- [X] T1475 **(operator, O5)** The key folders, the deploy alone, the keys (quickstart §2, step 2). The agent runs the read-only checks of step 3.
- [X] T1476 **(operator, O6)** The nginx step. The agent checks from outside: the new address and the old one give 404, the other sites are as before.
- [X] T1477 **(operator, O7)** The short drill (SC-1410), and the search for its token. The agent records it.
- [X] T1478 The next day, the agent reads production again (SC-1413).
- [X] T1479 Update the status in `CLAUDE.md`, the runbook §2, master plan §14.4 and `spec.md`. **O3 (b), the real values, is entered when CM-M0 has
  them** (quickstart §3).

---

## Dependencies

- T1402 blocks T1412 and T1416. T1408 needs T1403–T1407, and blocks everything after it. T1409 needs T1408.
- **US3** needs Phase 2. **US4** needs US3 (T1416, T1418). **US2** needs Phase 2; only T1438 needs T1418. So US2's Python part and US4 do not wait
  for each other.
- **US1** needs US4 (T1427) and T1438. **US6** needs US1. **US5** needs US1 and T1426. **US7** needs US3 and T1426; it does not wait for US1.
- T1458 needs T1457. T1465 needs T1426 and T1456. T1470–T1472 come after everything before them.
- T1473–T1479 in order.

**In parallel:** all tests of Phase 2 (T1403–T1407); the tests of each story; after Phase 3, US4 and the Python part of US2; after Phase 4, US7 beside US1.

## What each step gives

1. **Phases 1–4:** the public service works by address, with secrets from the database. The base for everything.
2. **+ US2:** sorting is safe for several organisations.
3. **+ US1:** the first thing a person can use, and the smallest useful whole.
4. **+ US6, US5, US7:** what it needs to go live. One deploy, after all of them.

## Coverage

| Plan | Requirements | Tasks |
|---|---|---|
| E5 the vault | FR-1412…FR-1419, FR-1422 | T1402, T1406, T1412–T1419, T1423, T1424, T1427, T1428, T1459, T1462 |
| E9 secrets in the panel | FR-1412…FR-1421 | T1414, T1418, T1423, T1427, T1442, T1445–T1447, T1455 |
| E10 Meta apps | FR-1401…FR-1404 | T1405, T1435, T1438, T1441, T1447 |
| E11 addresses | FR-1423…FR-1428 | T1404, T1420–T1422, T1426, T1430, T1440 |
| E12 accounts, connections, numbers | FR-1405…FR-1411 | T1405, T1425, T1429, T1439, T1440, T1444, T1446 |
| E13 sorting | FR-1429…FR-1433 | T1407, T1422, T1431–T1434, T1436, T1437 |
| E14 access, history, languages | FR-1437…FR-1440 | T1411, T1439, T1448–T1451 |
| E15 status | FR-1434…FR-1436 | T1424, T1452–T1458 |
| E16 the release | FR-1441…FR-1444 | T1403, T1408…T1410, T1460, T1461, T1463–T1469, T1475–T1478 |
| O3 (b), O5, O6, O7, O8 | FR-1422, FR-1442, SC-1410 | T1479, T1475, T1476, T1477, the approval of 2026-12-28 |
| A6 | SC-1404, SC-1407 | T1404, T1414, T1459, T1472 |
| A8 | SC-1402 | T1432 |
| A9 | SC-1403 | T1407, T1433 |
| A10 | SC-1401 | T1440, T1472 |
| A11 | SC-1405 | T1420, T1423, T1472 |
| A12 | SC-1406 | T1420, T1421, T1425 |
| A13 | SC-1408 | T1404, T1406 |
| A14 | SC-1404 | T1412, T1415, T1442, T1465 |
| A15 | SC-1409, SC-1414 | T1435, T1439, T1443, T1448, T1449 |
| Clarified 2026-12-28 | FR-1445, FR-1446, SC-1415, F119 | T1480, T1481, T1482, T1483 |
| One owner for ever | FR-1406, FR-1446, SC-1415 | T1484–T1488 |
| Rest | SC-1410…SC-1413 | T1401, T1403, T1410, T1453, T1455, T1470, T1477, T1478 |
