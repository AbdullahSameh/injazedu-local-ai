# Tasks: CM-M2 — WhatsApp, for real

**Input**: `specs/023-cm-m2-whatsapp-channel/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-1501…SC-1516). Tests come before implementation within each story.
**IDs**: T1501… Each task cites FR and SC numbers, decisions (D-CM-#) and contract clauses. "Meta G, Q, A, B, C, R, T, M" is `contracts/asking-meta.md`; "Receive P, I, S, W, F, X" is
`contracts/receiving.md`; "Send O, U, M, E, R, D" is `contracts/sending.md`; "Panel P, A, C, D, R, H, S, W" is `contracts/channels-panel.md`.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T#### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends on no unfinished task.

**Paths and rules**
- Python paths are under `apps/ai-api/`, and PHP paths under `apps/ai-control/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never `RefreshDatabase`. Tests of the messaging code commit; a new table joins
  `tests/communication/conftest.py::TABLES`. What `ai_control` cannot write is played by a temporary copy, as in `SeedsSystemHealth`.
- **No automatic test calls Meta** (FR-1559). Meta is `tests/support/scripted_meta.py`. The test number is used by hand, in development, in the tasks marked "try".
- Secrets in tests are invented. No name, number, token or text of a real person goes into a fixture, the evidence or a log.
- **Amending a test** is allowed only where a contract says that a clause changed, with "Amended by CM-M2 (date)" and that clause.
- Every new text of the panel goes through `__()`, with its entry in `lang/ar.json` exactly as in the panel's contract.
- **Nothing is built before the operator approves the plan and these tasks. Nothing is deployed before T1605,** which needs an approval of its own.

---

## Phase 1: Setup

- [X] T1501 Record the baseline in `research.md` §10 before any change: `make check` with the Python and PHP test counts, the queries per page of `PanelQueryBudgetTest`, and the memory of `ai-worker`.
- [X] T1502 [P] Write the fixtures `tests/fixtures/meta/` (FR-1559, Receive P8): Meta's documented example for each message type, status, news and error, with invented numbers and IDs, and its page and date in a `README.md`.
- [X] T1503 [P] Write `tests/support/scripted_meta.py`: a transport for `httpx` that plays Meta's calls of Meta G5 and Send M1, U; it can answer, refuse, be slow, break off in the middle, redirect, and count and keep the calls. It fails
  a test that calls any other server.

---

## Phase 2: Foundational (revision `0022`, vocabulary, credentials; blocks every story)

### Tests

- [X] T1504 [P] Write `tests/platform/test_migration_0022.py` (FR-1560, data-model §9): up, down and up on an empty system and on one with `0021`'s apps and numbers; schema and rights after "down" equal `0021`'s; "down" is
  refused (`channel_in_use`) for an account confirmed by Meta, a message and a reply, one at a time.
- [X] T1505 [P] Write `tests/platform/test_privileges_0022.py` through the three logins (FR-1502, FR-1555, SC-1510, data-model §7): each cell of the table, column by column, allowed and refused; `ai_control` cannot read a sealed PIN, nor write an
  answer, a state, `confirmed_at` of a number or a block; `ai_app` cannot switch `receiving` or `sending_enabled`; `ai_ingress` has one column more and nothing else.
- [X] T1506 [P] Write `tests/platform/test_whatsapp_constraints.py` (FR-1503, FR-1506, FR-1513, SC-1509, data-model §1–§3): each trigger and unique rule, with one row that is allowed and one that is refused. An account confirmed without an
  answer, with an old one, one for the former token, for another ID, by `super_admin`, by the migrator; a number that is not listed, that another organisation has, that was disconnected there; receiving without a secret that can be
  opened; sending for an unconfirmed number; two sessions at once for the number and the account.
- [X] T1507 [P] Extend `tests/platform/test_vault_constraints.py` (FR-1555, SC-1510, D-CM-62): as `ai_app`, a token in the place of one that ended in the same step is allowed; refused are an app secret, a verify token, a token for a
  place that never had one, one whose former value was revoked, one of another organisation or app, and a sealed value for an older secret.
- [X] T1508 [P] Write `tests/platform/test_contact_consent_state.py` (FR-1530, SC-1513, Receive S2–S4): a table of cases over two numbers and two contacts: same WhatsApp ID, former ID, same live phone, a phone that was `taken`, another
  organisation; stop and start in both orders, and deliveries in the wrong order; marketing given on one number and stopped on another.
- [X] T1509 [P] Extend `tests/communication/test_resolve_delivery_part.py`: an account confirmed by a super admin gets no message (FR-1513). Extend the tests of `channel_readiness` and `open_webhook_addresses` (data-model §5): each new column, and a count that is too old.

### Implementation

- [X] T1510 Write `alembic/versions/0022_whatsapp_channel.py` (data-model §1–§9). Make T1504–T1509 green.
- [X] T1511 Update the shared test tools: `tests/support/conformance.py` with a reason for each entry (data-model §8), `schema.py`, `channel_rows.py` (an account confirmed by Meta's answer, a listed number), `php_seed.py`,
  `tests/communication/conftest.py`, `tests/platform/messaging_rows.py`. Extend `tests/platform/test_conformance.py`.
- [X] T1512 [P] Take the figure snapshot `tests/platform/test_figure_snapshot_0022.py` (FR-1561, SC-1516), as for `0021`.
- [X] T1513 [P] Extend `app/Support/Audit.php` with the 14 actions and the kinds `reason` and `message_kind`, and `AuditMetadataTest` (FR-1556, FR-1558, Panel H1, H3): a number, a name, an ID and a text are refused.
- [X] T1514 Extend `app/infrastructure/vault.py` with `seal()`, and `app/application/communication/credentials.py` with the app secret for a call, the PIN of a question and storing a renewed token (Meta G2, R2, T3; Send O4; D-CM-49). Extend
  `tests/unit/test_vault.py` and `tests/communication/test_credentials.py`: PHP and Python open each other's values; no error holds a value.
- [X] T1515 Change `app/providers/channels/base.py`: `Credentials`, `business_account`, the reference, `upload_media`, `AccountNews`, `IdentityChange`, the file's name and hash. Extend `app/domain/communication/events.py`, `tests/support/fake_channel.py` and
  `test_channel_contract.py`. The tests of 020 stay green with the fake channel.
- [X] T1516 Extend `scripts/check_communication.sh` and `tests/communication/test_check6.py` with planted files (FR-1552, Meta G1, N1): the new modules, Meta's address only in `whatsapp_cloud/`, the new private names (PIN, phone, name, address of a call, file name);
  `scripts/check_tenant_context.sh` with the two actors.

**Checkpoint**: `make check` is green; the tables and triggers exist, and nothing calls Meta yet.

---

## Phase 3: User Story 1 — connect a number, and know that it is right (P1)

**Goal**: from an empty page to a registered number, with Meta's own answer.
**Independent test**: quickstart §2, steps 1–4.

### Tests

- [X] T1517 [P] [US1] Write `tests/unit/test_graph_client.py` (FR-1552, Meta G1–G6, D-CM-57): version and server in one place; the proof with each token call; no redirect; the two times; pages; an answer that is no JSON, too large or of a wrong
  form. Planted secrets are in no log, exception, `repr` or traceback, also at `httpx`'s own levels.
- [X] T1518 [P] [US1] Write `tests/unit/test_meta_answers.py` (FR-1501, SC-1508, Meta A): each code of A from its documented answer, in the order of the table; `LIMITED`; one blocked number beside a good account; what changes nothing.
- [X] T1519 [P] [US1] Write `tests/communication/test_meta_questions.py` (FR-1501, FR-1502, FR-1509…FR-1511, Meta Q1–Q4, Q6, Q7, C, R): handed out once; an answer for a former token is dropped and asked again; a worker that dies before
  and after the call; a question that is too old; the PIN is gone before the call and after every end; ten tries, and the eleventh refused in the worker too; a suspended organisation.
- [X] T1520 [P] [US1] Write `tests/Feature/MetaQuestionServiceTest.php` and extend `ChannelServiceTest`, `SecretServiceTest` (FR-1501…FR-1513, FR-1557, FR-1558, Panel A1–A4, A8, D): each act with its refusals and its one event; two people at once; "Connect" without a
  good answer for every role, a super admin too; a number that is not listed, or that another organisation has, without saying where; no end date.
- [X] T1521 [P] [US1] Rewrite the parts of `tests/Feature/ChannelsPageTest.php` that changed, and write `ChannelNumberPageTest.php` and `WhatsappAccountPageTest.php` (FR-1504, FR-1505, FR-1507, FR-1512…FR-1514, SC-1508, Panel P, C, R1–R3, R5, W2, W5): each step missing
  and done; each code of W2; the list of numbers; another organisation's page answers 404; the page of story 1 from start to end.
- [X] T1522 [P] [US1] Extend `tests/Feature/SecretsNeverLeaveTest.php` with the PIN on every path (FR-1510, Panel N1). See it fail once with the emptying step taken out.
- [X] T1523 [P] [US1] Amend `tests/Feature/EmbeddedSignupShapeTest.php` (022 SC-1414): its rows still fit, with an answer of Meta in place of the invented confirmation.

### Implementation

- [X] T1524 [US1] Write `app/providers/channels/whatsapp_cloud/graph.py` and `account.py` (Meta G, A, R4). Make T1517 and T1518 green.
- [X] T1525 [US1] Write `app/application/communication/meta_questions.py` and `meta_state.py`; hand questions out in `dispatch.py`; add the actor `ask_meta` to `app/workers/tasks/channels.py`. Make T1519 green.
- [X] T1526 [US1] Register `whatsapp_cloud` in `registry.py`, with a reader and a sender that refuse until Phases 4 and 5.
- [X] T1527 [US1] Write `app/Services/MetaQuestionService.php` and the models `MetaQuestion` (no sealed PIN), `MetaConnectionState`, `MetaNumber`; change `ChannelService`, `ChannelRules`, `MetaAppService`, `SecretService`. Remove `confirm()` and the end date. Make T1520 green.
- [X] T1528 [US1] Write `app/Filament/Pages/ChannelNumberDetails.php` and `WhatsappAccountDetails.php`; change `Channels.php`, `ManagesMetaApps.php`, `MetaApps.php`, `MetaAppDetails.php`, `ChannelStatus.php`, `ChannelsOverview.php`, the views; write
  `app/Support/MetaWords.php`. Make T1521–T1523 green.
- [X] T1529 [US1] **(try, operator and agent)** Quickstart §1 and §2, steps 1–4. Settle F160 in `research.md` §10; correct Meta G5 and its test if the test number says something else.

**Checkpoint**: a real test number is connected in development, and nobody could have done it without Meta.

---

## Phase 4: User Story 2 — messages and files arrive (P1)

**Goal**: every kind of message is stored once, for the right person, and nobody stops the others.
**Independent test**: quickstart §2, steps 5–8.

### Tests

- [X] T1530 [P] [US2] Write `tests/unit/test_whatsapp_parse.py` (FR-1520, FR-1524, FR-1525, FR-1528, FR-1529, SC-1501, Receive P, W): each fixture; each field missing, of the wrong type, too long; groups; an unknown type; hashes in both
  forms; `played`; 1,000 changes in under half a second; random content never raises anything but `UnreadableBody`.
- [X] T1531 [P] [US2] Extend `tests/communication/test_contact_races.py` and write `test_whose_number.py` (FR-1526, FR-1527, SC-1504, SC-1512, Receive I): each row of the table; the announced change before and after the first message; a former holder's
  conversation gets nothing more; two deliveries at once; threads stay.
- [X] T1532 [P] [US2] Extend `tests/communication/test_stop_and_start.py` (FR-1530, SC-1513, Receive S): two numbers, two contacts, one person; one confirmation, where the stop came.
- [X] T1533 [P] [US2] Extend `test_processing.py` and `test_statuses.py` (FR-1528, FR-1529, Receive P4, P5, W): a status with our reference settles an unknown reply; news asks for the connections of that account and the signing app only, once a minute;
  another organisation's connection is not asked.
- [X] T1534 [P] [US2] Write `tests/communication/test_files_in.py` (FR-1531…FR-1534, Receive F1–F7, F10): stored; wrong hash; larger than announced; over 100 MB; gone; an unknown server; a redirect; slow; broken off; each pause; 7 days; two at a time for each organisation,
  and the next at once; a worker that dies in the middle; a new token wakes them; the disk is nearly full; the token only at the listed servers.
- [X] T1535 [P] [US2] Extend `tests/platform/test_media_store.py` and the retention tests (FR-1535, Receive F9, data-model §6): leftovers of a day are removed, younger ones and real files are not; the two classes count as expected and purge nothing.
- [X] T1536 [P] [US2] Extend `tests/communication/test_ingress.py` and `test_nobody_stops_the_others.py` (FR-1520…FR-1523, SC-1511, Receive X): the size is written; an app at its limit gets 503 before its body is read; an old count limits nobody; the third large place; the
  real reader with the largest bodies; another app's messages within 15 seconds.

### Implementation

- [X] T1537 [US2] Write `whatsapp_cloud/parse.py`. Make T1530 green.
- [X] T1538 [US2] Change `contacts.py`, `processing.py`, `accounts.py` (Receive I, S, W; D-CM-51, D-CM-52). Make T1531–T1533 green.
- [X] T1539 [US2] Write `whatsapp_cloud/media.py` (download), `app/application/communication/files.py` and the actors `fetch_file` and `tidy_files`; declare `channel_media` in `infrastructure/queue.py`; hand files out in `dispatch.py`; add `tidy()` to `infrastructure/media_store.py`. Make
  T1534 and T1535 green.
- [X] T1540 [US2] Add the service `ai-media` to both compose files, and take `/media` from `ai-worker` (data-model §10, D-CM-54). Extend `tests/unit/test_ingress_deployment.py`'s way of reading compose files with a test of its mounts, queue and memory.
- [X] T1541 [US2] Change `app/ingress_main.py`, `addresses.py`, `inbox.py`; add the count of apps to `upkeep.py` (Receive X; D-CM-60). Make T1536 green. Run `make check-ingress-logs`.
- [X] T1542 [US2] Show receiving on the pages: the switch with its question, the last 24 hours, the app's load (FR-1512, Panel A, C, R6, R7); extend the page tests.
- [X] T1543 [US2] **(try, operator and agent)** Quickstart §2, steps 5–8 (SC-1502, SC-1503, SC-1515). Fill the list of servers (D-CM-58).

**Checkpoint**: a message from a phone is in the right conversation, with its file.

---

## Phase 5: User Story 3 — reply within the rules (P1)

**Goal**: a text, a file or a template leaves at most once, or says why not.
**Independent test**: quickstart §2, steps 9–11.

### Tests

- [X] T1544 [P] [US3] Write `tests/unit/test_policy_v2.py` (FR-1544…FR-1546, SC-1505, Send R): the matrix of every rule, alone and together; the order; "no" before "wait"; unknown limits; the same facts, the same answer; `v1`'s hash unchanged, `v2`'s pinned.
  P1, P4, P5, P13 and P14 give what `v1` gives.
- [X] T1545 [P] [US3] Write `tests/unit/test_templates.py` and `test_file_kinds.py` (FR-1536, FR-1537, Send M5, U3): each form of a template, each value missing or too much; each kind by its first bytes, a wrong ending, a program named `.pdf`, a ZIP that is no document, text with a zero byte, one byte too large.
- [X] T1546 [P] [US3] Write `tests/unit/test_whatsapp_errors.py` (FR-1541, FR-1542, SC-1501, Send E): each code of Meta's page has its meaning or is on the list of E7; an unknown one; the same code in an answer and in a status.
- [X] T1547 [P] [US3] Write `tests/unit/test_whatsapp_send.py` (FR-1508, FR-1536, FR-1539, FR-1540, Send M1–M4, M6): the exact body of each kind; phone or ID, never both; the account's ID and our reference; a good answer without an ID.
- [X] T1548 [P] [US3] Extend `test_send_outcomes.py`, `test_send_races.py`, `test_recovery.py` and `test_policy_in_sending.py` (FR-1515, FR-1538, FR-1542, FR-1545, Send O, U4, U5, D, N): the worker dies at each step of upload and message; a refused reply causes no call, an upload
  neither; "wait" counts no try, keeps the order, and ends after 24 hours; the second question to the rules after the upload; switching off stops what was not handed over.
- [X] T1549 [P] [US3] Write `tests/communication/test_templates_sync.py` (FR-1547, FR-1548, Meta M): new, changed, gone, paused, renamed; a reading that stops in the middle changes nothing; a sent message keeps its version.
- [X] T1550 [P] [US3] Write `tests/Feature/TestMessageServiceTest.php` and extend `ChannelNumberPageTest` (FR-1543, FR-1557, Panel A5–A7, D, R9, W3, W4): who can be chosen, without a text or a number of a customer; another organisation's contact; pressing twice; a resolved conversation; each kind; a file
  that is too large or wrong; the temporary copy is gone; every sentence of W4.

### Implementation

- [X] T1551 [US3] Add `policy_v2` to `app/domain/communication/policy.py`, and write `templates.py` and `files.py` beside it. Make T1544 and T1545 green.
- [X] T1552 [US3] Write `whatsapp_cloud/errors.py`, `send.py`, and the upload in `media.py`. Make T1546 and T1547 green.
- [X] T1553 [US3] Change `sending.py`, `dispatch.py` and `files.py` (facts, waiting, uploads, what an error starts), and add the actor `upload_reply_file`. Make T1548 green.
- [X] T1554 [US3] Add the templates to `meta_questions.py` and `meta_state.py`. Make T1549 green.
- [X] T1555 [US3] Write `app/Services/TestMessageService.php`, `app/Support/TemplateValues.php` and the models that it reads; the form and the result on the number's page. Make T1550 green.
- [X] T1556 [US3] Allow files in the panel (F156, D-CM-53, D-CM-61): the volume `uploads-data` in both compose files, its folder owned by the panel's user in both images, `config/filesystems.php`, `config/livewire.php`, `php.ini`, and one location in `infra/nginx/ai-control.injazedu.co.conf`. Try 100 MB against the production
  image, with its memory limit.
- [X] T1557 [US3] **(try, operator and agent)** Quickstart §2, steps 9–11 (SC-1502, SC-1505). Settle F131 and F162 in `research.md` §10. *(§10.10, §10.15. Left for the first real number, CM-M4: a reply to a WhatsApp ID, F131, and a template with a document, F162.)*

**Checkpoint**: the three first stories work with the test number. This is the smallest useful whole.

---

## Phase 6: User Story 4 — stop by itself, start again by itself (P1)

**Goal**: a lost access is noticed, shown and ended without anybody watching.
**Independent test**: quickstart §2, steps 12 and 13.

### Tests

- [X] T1558 [P] [US4] Write `tests/communication/test_blocked_by_meta.py` (FR-1549, FR-1550, FR-1556, SC-1505, SC-1506, Meta A1–A6, B, Q5): each reason blocks and releases; paused and blocked in every order; a failed call, news, a new token and an hour each ask; no answer changes nothing; one event for each change; a
  connection that only receives; waiting files after a release.
- [X] T1559 [P] [US4] Write `tests/communication/test_token_renewal.py` (FR-1553…FR-1556, SC-1510, Meta T): from day 20; once a day; a new token that is bad, or reaches less, is not stored; a person replaces the token at the same moment; replies during the change; one that never ends, that is over, or leaked; two accounts with one token.
- [X] T1560 [P] [US4] Extend `test_vault_upkeep.py` and `test_channel_status.py` (FR-1551, SC-1507, Panel S4): ten wrong signatures without a valid delivery; strangers beside normal traffic; an address that never worked. *(Written in `test_messaging_health.py`, where they are counted.)*
- [X] T1561 [P] [US4] Write `tests/Feature/ChannelWarningsTest.php` (FR-1551, Panel R4): each warning appears and goes; the badge; only the own organisation's; one query for each page.
- [X] T1562 [P] [US4] Extend `tests/health/test_health_parts.py`, `test_messaging_health.py` and `HealthSentenceTest` (Panel S): the part `files`, the queue, the two jobs, each note.

### Implementation

- [X] T1563 [US4] Add blocking, releasing and their events to `meta_state.py`, the reasons to ask to `upkeep.py` and `sending.py`, the job `channel_upkeep` to `scheduler_main.py`. Make T1558 green.
- [X] T1564 [US4] Add the renewal to `meta_questions.py` and `credentials.py`. Make T1559 green.
- [X] T1565 [US4] Change `channel_status.py`, `health.py`, `health_parts.py`, `health_service.py`; add the job `channel_tidy` with the actor `tidy_files` to `scheduler_main.py`. Make T1560 and T1562 green.
- [X] T1566 [US4] Write `app/Support/ChannelWarnings.php`, the banner and the badge; extend `HealthSentence.php`. Make T1561 green.
- [X] T1567 [US4] **(try, operator and agent)** Quickstart §2, steps 12 and 13 (SC-1506, SC-1510).

**Checkpoint**: a revoked token is seen within a minute, and a new one starts everything again.

---

## Phase 7: User Story 5 — templates, quality and limits are visible (P2)

**Goal**: the page shows what the rules already use.
**Independent test**: compare the page with Meta's own.

- [X] T1568 [P] [US5] Extend `WhatsappAccountPageTest` and `ChannelNumberPageTest` (FR-1547, FR-1548, Panel P3, R2, R7, R8): templates with language, category, state and time; a paused and a deleted one; "Read the templates now" and its pause of 10 seconds; each quality;
  a limit with its use, no limit, not known.
- [X] T1569 [US5] Show them on the two pages, with the model `MessageTemplate`. Make T1568 green. **(try, operator)** Compare with WhatsApp Manager. *(Written; the comparison comes with T1557.)*

**Checkpoint**: all five stories work.

---

## Phase 8: History, access and words

**Goal**: every change has a name and a time, and nobody gets in without the permission.
**Independent test**: each act once, then the histories and System health.

- [X] T1570 [P] Extend `AuditSentenceTest`, `AuditHistoryTest`, `SystemAuditHistoryTest` (FR-1556, FR-1558, Panel H): every new action in both languages, by a person or the system; the old ones stay readable.
- [X] T1571 [P] Extend `AccessMap`, `AccessWalkTest`, `LeakageApplicationTest`, `RowButtonsTest`, `PanelArabicScreensTest`, `PanelQueryBudgetTest` with the two pages and every act; extend `test_leakage_application.py` with the new actors and paths (FR-1557, FR-1561, FR-1562, SC-1516, Panel P5, P7).
- [X] T1572 Add the sentences to `AuditSentence.php` and `AuditNames.php`, and what is missing in `lang/ar.json`. Make T1570 and T1571 green.

**Checkpoint**: the access walk covers every page and act, and every text is in both languages.

---

## Phase 9: The release

- [X] T1573 [P] Write `tests/unit/test_panel_uploads_script.py` (F156, D-CM-61): against a copy of the installed site file with certbot's lines: one location is added; twice changes nothing; a different file is refused untouched; a failing `nginx -t` puts it back; no other path is opened. The location is tried with
  nginx 1.24 in a container: 100 MB there, 2 MB everywhere else.
- [X] T1574 Write `scripts/prod/sudo/06-panel-uploads.sh`. Make T1573 green.
- [X] T1575 Change `scripts/prod/deploy.sh` for the new service and volume; check that a stopped `ai-media` neither stops the deploy unnoticed nor harms another service.
- [X] T1576 Extend `tests/communication/test_no_text_in_logs.py` and `scripts/check_ingress_logs.sh` (FR-1552, SC-1514): planted tokens, app secrets, PIN, names, numbers, texts, file names and addresses of calls, on every path of the worker, `ai-media`, the public service and the panel. See it fail once with a planted log call.

---

## Phase 10: Polish

- [X] T1590 [P] Add the dated notes of the plan's table "What changes in earlier contracts" to 017, 018, 020, 021, 022, the multi-tenant plan and the communication plan.
- [X] T1591 [P] Update `docs/runbooks/production-deployment.md` (the service, the volumes and what a backup needs, the nginx step), `docs/runbooks/intelligence-platform-runbook.md`, and a guide for owners, `docs/runbooks/whatsapp-connecting.md`: the token, the PIN, the fields, what each warning asks for.
- [X] T1592 [P] Tell CM-M3 what it finds here, in the communication plan: the sender, `contact_consent_state`, waiting replies, file states and names, the words of Panel W6, uploads.
- [X] T1593 [P] Bring the status of PF-M4b up to date in the runbook §2, the master plan §14.4 and 022's `spec.md` (022 T1479's part that is due).
- [X] T1594 Run `make check`; compare the queries per page, the figures and the memory with T1501 (SC-1516); record the counts.
- [X] T1595 Put ten deliberate faults into the code, one at a time, and see a test fail for each: an account is confirmed with an old answer; a phone number joins two IDs; a stop holds for one number; the rules are not asked before the upload; 131000 is tried again; "wait" counts as a try; the token goes to an address from a
  delivery; the PIN is erased after the call; a renewed token is stored unasked; a block by Meta ends a person's pause. Record it.
- [X] T1596 The rest of the smoke, quickstart §2, steps 14 and 15; record it.
- [X] T1601 An independent review of security, of the separation of organisations and of "at most once", by somebody who did not write the code. Every finding is fixed or answered in `research.md` §10; then `make check` again.

---

## Phase 11: The operator's steps

- [X] T1610 What a stop stops (operator, 2026-12-31; FR-1563…FR-1566, SC-1517): tests first in `test_keywords.py`, `test_stop_and_start.py`, `test_whatsapp_parse.py`, `test_migration_0022.py`; then
  `keywords.py` (`keywords_v2`), `stops.py`, `parse.py`, `processing.py` and the source `channel_setting` in `0022`. Evidence: `research.md` §10.14.
- [X] T1611 **(operator)** Subscribe `user_preferences` in the Meta app of development, and try the four ways with a phone (quickstart §2). *(§10.15. The words work. WhatsApp's own setting is not there for the test number: CM-M4-O8.)*
- [X] T1602 **(operator)** The production state of PF-M4b: deployed at `0021`, checked the next day (022 T1475–T1478).
- [ ] T1603 **(operator)** Approve the result.
- [ ] T1604 **(operator)** Commit, open the PR and merge.
- [ ] T1605 **(operator)** The deploy alone (quickstart §3). The agent runs the read-only checks of step 3.
- [ ] T1606 **(operator)** The nginx step (quickstart §3, step 4). The agent checks from outside that the other sites are as before.
- [ ] T1607 The next day, the agent reads production again.
- [ ] T1608 Update the status in `CLAUDE.md`, the runbook §2, the communication plan §15 and `spec.md`.
- [ ] T1609 **(operator, O1–O4 for production)** The real values, after the drill of PF-M4b has passed (quickstart §4).

---

## Dependencies

- T1502 and T1503 block the tests of Phases 3–6. T1510 needs T1504–T1509, and blocks everything after it. T1511 needs T1510. T1514–T1516 need T1510.
- **US1** needs Phase 2. **US2** and **US3** need T1524 and T1526, and not each other; only T1543 and T1557 need T1529. T1553 needs T1539, because both use `files.py` and `ai-media`.
- **US4** needs T1525, and T1553 for the failed call. **US5** needs T1554 and T1528. T1570–T1572 need all pages (T1528, T1542, T1555, T1566, T1569).
- T1573–T1576 need T1556. T1594–T1601 come after everything before them. T1602–T1609 in order; T1609 also needs 022 T1477.
- **What the operator has to have ready for T1529:** quickstart §1. Everything else of Phases 3–5 can be built without it, against the scripted Meta.

**In parallel:** all tests of Phase 2; the tests of each story; after T1526, the Python parts of US2 and US3; the documents of Phase 10.

## What each step gives

1. **Phases 1–3:** Meta says whether an account is right. The first thing a person can use.
2. **+ US2:** messages and files are stored for the right person.
3. **+ US3:** replies. The smallest useful whole, tried with a phone.
4. **+ US4, US5, history and the release:** what it needs to run without being watched. One deploy, after all of them.

## Coverage

| Plan | Requirements | Tasks |
|---|---|---|
| E1 reading | FR-1520, FR-1524…FR-1530 | T1502, T1508, T1530–T1533, T1537, T1538 |
| E2, E5 sending | FR-1508, FR-1536…FR-1543 | T1545–T1548, T1550, T1552, T1553, T1555, T1556 |
| E3 files | FR-1531…FR-1535 | T1534, T1535, T1539, T1540 |
| E4 templates, quality | FR-1547, FR-1548 | T1549, T1554, T1568, T1569 |
| E6 the rules | FR-1544…FR-1546 | T1544, T1548, T1551, T1553 |
| E9, E15 staying connected | FR-1549…FR-1551, FR-1556 | T1558, T1560–T1563, T1565, T1566 |
| E10, E13, E14 connecting | FR-1501…FR-1511 | T1506, T1517–T1529 |
| E11 | FR-1507 | T1519, T1525; the dedicated address: PF-M9 (D-CM-41) |
| E12 switching on | FR-1512…FR-1515 | T1505, T1506, T1509, T1521, T1528, T1542, T1548 |
| E16 renewal | FR-1553…FR-1555 | T1507, T1514, T1559, T1564 |
| Before receiving (022 L7) | FR-1520…FR-1523 | T1530, T1536, T1541 |
| Logs | FR-1552 | T1516, T1517, T1576 |
| Access, history, languages | FR-1557, FR-1558, FR-1562 | T1513, T1520, T1570–T1572 |
| The release | FR-1559…FR-1561 | T1502–T1504, T1512, T1573–T1575, T1594 |
| SC-1501 | A1 | T1530, T1546 |
| SC-1502, SC-1503, SC-1504 | A2, A3, A4 | T1543, T1557; T1543; T1531 |
| SC-1505, SC-1506 | A5, A7, A11; A6 | T1544, T1548, T1557, T1558; T1558, T1567 |
| SC-1507, SC-1508 | A8, A9 | T1560; T1518, T1521 |
| SC-1509, SC-1510 | A10, A12 | T1506; T1505, T1507, T1559, T1567 |
| SC-1511, SC-1512, SC-1513 | | T1536; T1531; T1508, T1532 |
| SC-1517 | FR-1563…FR-1566 | T1610, T1611 |
| SC-1514, SC-1515, SC-1516 | | T1576, T1596; T1543; T1512, T1571, T1594 |
| O1…O4 | | T1529, T1543, T1557, T1567; T1609 |
