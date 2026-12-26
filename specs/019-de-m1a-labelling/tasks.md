# Tasks: DE-M1a — Labelling page and sampler

**Input**: `specs/019-de-m1a-labelling/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-1101…SC-1115). Tests come before implementation within each story.
**IDs**: T1101… Each task cites the plan of record (E#, A#, O#), FR and SC numbers, decisions (D-DE-#) and contract clauses.
"Sampling R, F, S, A, C, J, N" is `contracts/sampling.md`; "Labelling X, B, Q, V, D, E, N, L" is `contracts/labelling.md`.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T#### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends on no
unfinished task.

**Paths and rules**
- Python paths are under `apps/ai-api/`, and PHP paths under `apps/ai-control/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never `RefreshDatabase`.
  A PHP test goes in `tests/Feature`, because `make check` runs nothing else.
- **Amending a test** is allowed only as FR-1132 says, with "Amended by DE-M1a (2026-12-25)" and the clause that changed. No
  moderation test changes what it asserts.
- Every new English string goes through `__()` and gets its `lang/ar.json` entry in the same task, with the Arabic of Labelling L.
- **Nothing is implemented before the operator's approval, and nothing is deployed before T1141.**

---

## Phase 1: Setup

- [X] T1101 Record the baseline in `research.md` §4 before any change: `make check` with the Python and PHP test counts, and the
  queries of each existing page (`PanelQueryBudgetTest`).

---

## Phase 2: Foundational (revision `0018`, the permissions and the feature; blocks every story)

### Tests (write first; they fail until `0018` lands)

- [X] T1102 [P] Write `tests/platform/test_migration_0018.py` (FR-1126, FR-1127, FR-1129, SC-1113, data-model §7, §10). At `0017`,
  prepare a second synthetic organisation, a custom role and an Admin role from which a permission was taken. Upgrade: both
  permissions are in every Admin role and in no other; the taken permission is still taken; the feature is on for organisation 1
  only; an organisation created afterwards has both in its Admin role. With a round and no label, downgrade: schema, privileges
  and catalogue equal `0017`'s; upgrade again. With one label, downgrade raises `labels_exist` and changes nothing.
- [X] T1103 [P] Write `tests/platform/test_privileges_0018.py` (FR-1117, FR-1130, SC-1105, data-model §6): the table as `ai_app` and
  `ai_control`, through their own logins, with a real statement for each refusal, TRUNCATE included. Every CHECK refuses its bad
  value: 8 days, 49 bursts, a second open round, `ready` without its facts, `closed` without a person, n = 0 with N > 0, n > N,
  six earlier messages, harm without Yes, Yes without harm. No text column is without a closed CHECK.
- [X] T1104 [P] Write `tests/platform/test_label_results_view.py` (FR-1121, SC-1107, data-model §5): every pair of answers of two
  people, a correction that ends or starts a disagreement, one of two labels, one of one, a third label, a settlement, two
  settlements, and a correction after a settlement. Two organisations do not mix.
- [X] T1105 Amend with the dated note: `tests/platform/test_catalogue.py` (24 permissions, two features) and
  `tests/platform/test_tenant_triggers.py` (Admin 24).

### Implementation

- [X] T1106 Write `alembic/versions/0018_labelling.py` exactly as data-model §1–§7 and §10, and
  `app/infrastructure/models_labelling.py`. In the same task: `tests/support/conformance.py` (three append-only tables, nine kept
  columns) and `tests/support/schema.py::drop_tenancy_objects`. Make T1102–T1105 and the conformance test green.
- [X] T1107 Add both permissions to `app/Support/Permission.php` and `lang/ar.json` (FR-1126, X). Amend with the note
  `PermissionCatalogueTest`, `PermissionsScreenTest` and the counts in `RoleServiceTest`: an admin may give both to a role.
- [X] T1108 Extend the guard (FR-1127, X2, F59): `OrganisationAccess::availableTo()` takes a list of features that show InjazEdu's
  Telegram data. Extend `OrganisationAccessTest` and `FeaturesPageTest`: `labelling` is refused in a second organisation with
  every switch on, for its owner and a super admin, and is shown as not available yet.

**Checkpoint**: `make check` is green; the panel shows 24 permissions and two features.

---

## Phase 3: User Story 1 — the manager starts a round (P1)

**Goal**: a round started in the panel is drawn by the system and shows its strata.
**Independent test**: planted bursts of every kind, compared with the strata and the counts.

### Tests

- [X] T1109 [P] [US1] Write `tests/labelling/test_strata.py` for `stratum_of()` (FR-1107, SC-1101, S1–S8): one case per stratum;
  each pair of conditions that both fit, to fix the order; a moderator who left the team; an acknowledgement that mentions a
  moderator.
- [X] T1110 [P] [US1] Write `tests/labelling/test_frame.py` on `injaz_ai_test` as `ai_app` (FR-1105, FR-1106, FR-1108, F1–F5,
  C1–C4):
  for every message of a planted group, the burst equals `assemble_burst`'s; the gap at 90 and 91 s; threads; the edges of the
  period and of a week in Riyadh time; each kind left out, and the two counts; a reply after 24 hours and 1 s; a caption; the
  context's five messages, ten minutes, thread and order; no message after the burst. Each rule-opened burst has the item
  `open_item` would open.
- [X] T1111 [P] [US1] Write `tests/labelling/test_draw.py`, pure (FR-1109, FR-1110, SC-1102, A1–A7): 20,000 random populations
  with a
  fixed seed, checking A4; the rounding of F57; the overflow order; the same seed twice, and another seed; the weights summed as
  fractions; `twice_each` in each half.
- [X] T1112 [P] [US1] Write `tests/labelling/test_rounds.py` (FR-1103, FR-1104, FR-1111, FR-1112, FR-1131, SC-1109, J1–J5, N1–N3):
  a full draw; nothing to label; an
  error between strata and samples leaves nothing and says `error`; two actors at once draw once; a closed round is not drawn; all
  moderation tables are the same before and after; planted texts, names and titles are in no new row and no log line (SC-1112);
  the statements sent name none of N2's tables.
- [X] T1113 [P] [US1] Amend with the note `tests/scheduling/test_scheduler_main.py` and `tests/health/test_health_parts.py` (two
  jobs), and
  `HealthSentenceTest`.
- [X] T1114 [P] [US1] Write `tests/Feature/LabelRoundStartTest.php` (FR-1101, FR-1102, FR-1128, D1, R2–R4): the defaults; each
  limit, from
  the form and forged; a group that is not monitored; a second open round; the number after a closed and a failed round; the audit
  event, and none when refused.
- [X] T1115 [P] [US1] Write `tests/Feature/LabelRoundsPageTest.php` (US1, X1): the four states and two reasons in words; access by
  address
  and by update; the menu; the empty state.

### Implementation

- [X] T1116 [P] [US1] Write `app/domain/moderation/label_frame.py`: `BurstFacts`, `stratum_of()`, the strata's codes.
- [X] T1117 [US1] Write `app/application/moderation/label_frame.py`: `read_frame()` and `read_context()` in SQLAlchemy Core.
  Resolve mentions
  and replies as `open_item` does; where a query can be shared with `attention.py` without changing it, share it.
- [X] T1118 [P] [US1] Write `app/domain/labelling.py`: shares, `spread()`, `allocate()`, `draw()`.
- [X] T1119 [US1] Write `app/application/labelling/rounds.py` (`draw_requested_round()`, with the reader as a parameter) and
  `app/workers/tasks/labelling.py` (`draw_label_rounds(tenant_id)`); import it in `app/workers/main.py`.
- [X] T1120 [US1] Add the job to `app/scheduler_main.py`, `JOBS` in `app/application/health_parts.py`, and its name to
  `HealthSentence::JOBS`.
- [X] T1121 [US1] Write `app/Models/{LabelRound,LabelStratum,LabelSample,DecisionLabel}.php`, the last three read-only or
  insert-only in
  code as well, and `app/Services/{LabelRoundService,LabelRefused}.php` with `start()`.
- [X] T1122 [US1] Add `label_round.started` and `label_round.closed` to `app/Support/Audit.php` (with the kind `number`) and their
  sentences
  and group to `AuditSentence.php`. Amend with the note `AuditMetadataTest` and `AuditSentenceTest`.
- [X] T1123 [US1] Write `app/Filament/Pages/LabelRounds.php`: the list, the Start form, the states. It refreshes every 10 seconds
  while a
  round waits. Add it to `AccessMap.php` and `LeakageApplicationTest`.

**Checkpoint**: a round can be started and drawn in development (quickstart step 1).

---

## Phase 4: User Story 2 — a labeller labels bursts, without hints (P1)

**Goal**: the blind page and the guide.
**Independent test**: hints planted around a burst reach neither the page, its data nor its queries.

### Tests

- [X] T1124 [P] [US2] Write `tests/Feature/LabellingBlindTest.php` (FR-1115, SC-1104, B1–B6). Around one burst plant an item of
  each source and
  outcome, an answer, an incident, a classification, a judgement, an alert, another person's label and a later message, all with
  recognisable values. Assert that none is in the HTML or in Livewire's snapshot, that the query log names none of B6's tables,
  and the same after a save, a validation error and "Correct my last label".
- [X] T1125 [P] [US2] Write `tests/Feature/LabellingPageTest.php` (FR-1113…FR-1120, SC-1106, Q, V): the order of messages, roles
  and minutes;
  removed text; each kind of medium; escaping, line breaks and `dir="auto"`; harm shown and required only after Yes, and emptied;
  the next burst; two people and a burst that needs two; the correction, and its refusal once settled; a round closed meanwhile;
  a forged id of another round or organisation; the two empty states.
- [X] T1126 [P] [US2] Write `tests/Feature/LabellingAccessTest.php` (SC-1111, X1–X3): each role, the feature off for the system
  and for the
  organisation, a second organisation; by address, by update, in the menu.
- [X] T1127 [P] [US2] Write `tests/Feature/LabellingGuideTest.php` (FR-1119, FR-1135, Q4): the pinned hash and version, both
  languages, and
  the same sections and examples as `docs/runbooks/labelling-guide.md`.

### Implementation

- [X] T1128 [US2] Write `app/Support/LabelBurst.php`, the one reader of text (B1), and `app/Support/LabellingGuide.php`.
- [X] T1129 [US2] Write `app/Services/LabelService.php`: `next()`, `save()`, `correctable()`, each in a transaction that locks the
  round
  for sharing.
- [X] T1130 [US2] Write `app/Filament/Pages/Labelling.php` and its view. Add it to `AccessMap.php` and `LeakageApplicationTest`.

**Checkpoint**: quickstart steps 2–6 pass. **The first round could start here.**

---

## Phase 5: User Stories 3 and 4 — disagreements, counts, closing, export (P2)

### Tests

- [X] T1131 [P] [US3] Write `tests/Feature/LabelSettlementTest.php` (FR-1121, FR-1122, D3): listed for a different need or harm,
  not for a
  different function or addressee; no name, and B6's tables except `label_strata` unread; the settlement; refused for a burst that
  agrees, waits or is settled; refused without `label_rounds.manage`.
- [X] T1132 [P] [US4] Write `tests/Feature/LabelRoundDetailsTest.php` (FR-1123…FR-1125, SC-1108, SC-1110, D2, D4, D5, E): a small
  round
  labelled completely and compared with a hand count, on the page and in the file; the file's header; no text, title or name; no
  "%", average or score; "x of y agree" before and after a settlement; closing with its two numbers; a closed round takes no label
  and no settlement.

### Implementation

- [X] T1133 [US3] Add `settle()` to `LabelService`, and the disagreements to `app/Filament/Pages/LabelRoundDetails.php`.
- [X] T1134 [US4] Write `app/Support/LabelCounts.php` (one grouped query), the counts and the export on `LabelRoundDetails.php`, and
  `close()` in `LabelRoundService`. Add the page to `AccessMap.php` and `LeakageApplicationTest`.

---

## Phase 6: User Story 5 — nothing else changes; polish and release (P2)

- [X] T1135 [P] [US5] Write `tests/platform/test_figure_snapshot_0018.py` on the pattern of `0017`'s (A4, FR-1132, SC-1109).
- [X] T1136 [P] [US5] Add the three screens to `PanelQueryBudgetTest` with their measured numbers, and prove that rounds, bursts
  and labels do
  not raise them (FR-1134). Existing pages: unchanged from T1101.
- [X] T1137 [P] Add the screens to `PanelArabicScreensTest`; run `PanelTranslationCoverageTest` (A5, FR-1133, SC-1110).
- [X] T1138 [P] Write the dated "Amended by DE-M1a" notes: decision plan §7.2 (EC-4, EC-8), §8 (EC-9), §9 (EC-2, EC-3, EC-11), §13
  (EC-6);
  master plan §6.3 (EC-7) and MTD-04's list if it names tables; 017's FR-909, FR-920, FR-932 and `data-model.md` §15; 018's
  contracts S and H4; 014's registry note.
- [X] T1139 Run `make check`; record the counts and the page queries in `research.md` §4.
- [X] T1140 Development smoke, quickstart §0–§1, with SC-1103 beside it (read-only, counts only) and the time of step 1 (SC-1114).
  The operator does the panel steps
  (SC-1115). Record it
  in `research.md` §4.
  **2026-12-25:** the agent's part is done (§4.3, §4.4). The operator reports steps 1–13 good. The rows show that step 7 (settle a
  disagreement) was not reached; §4.4 has a 3-burst round for it. **Closed by the operator
  (2026-12-25): step 7 is accepted as tested** (`LabelSettlementTest`), not seen in the panel.
- [X] T1141 **(operator)** Approve the page (DE-M1a-O1), commit, merge and deploy alone (quickstart §2). The agent then runs §2.3's
  read-only checks and records them. **Done 2026-12-25:** `75e8d1b` (PR #32), checks in `research.md` §4.5.
- [X] T1142 Update the status in `CLAUDE.md`, the runbook §2, the decision plan and `spec.md`.
- [X] T1143 **(operator)** The first round: G16 and the guide, the labellers, 100 + 100 (quickstart §3; DE-M0-O2…O4). It does not
  hold up
  CM-M1.
  **Closed by the operator (2026-12-25) without a round:** the guide and G16 are approved, and labelling is postponed so that the
  WhatsApp work starts now. The round and the labellers' names stay open as DE-M0-O4 and DE-M0-O2; DE-M1b needs the round.

---

## Dependencies

- Phase 2 blocks everything. T1106 needs T1102–T1105; T1107 and T1108 need T1106.
- US1: T1117 needs T1116; T1119 needs T1117 and T1118; T1123 needs T1121 and T1122.
- US2 needs T1121 and planted rounds, not the sampler. US3 and US4 need US2's `LabelService`.
- T1139–T1143 in order, after everything else.

## Coverage

| Plan | Requirements | Tasks |
|---|---|---|
| E1 labels | FR-1117, FR-1121, FR-1129, FR-1130 | T1102–T1106 |
| E2 sampler | FR-1101…FR-1112, FR-1131 | T1109–T1123 |
| E3 page | FR-1113…FR-1120, FR-1126, FR-1127, FR-1133 | T1107, T1108, T1124–T1130, T1137 |
| E4 double labels | FR-1121, FR-1122 | T1104, T1111, T1131, T1133 |
| E5 export | FR-1123…FR-1125, FR-1128 | T1122, T1132, T1134 |
| DE-M0-E1 guide | FR-1119, FR-1135 | T1127, T1128; the draft exists |
| A1 blind | SC-1104 | T1124, T1131 |
| A2 no text, append-only | SC-1105, SC-1112 | T1103, T1112 |
| A3 strata and weights | SC-1101, SC-1102, SC-1103 | T1109–T1111, T1140 |
| A4 moderation unchanged | SC-1109, FR-1132, FR-1134 | T1112, T1135, T1136 |
| A5 languages, no average | SC-1110 | T1132, T1137 |
| Rest | SC-1106…SC-1108, SC-1111, SC-1113…SC-1115 | T1125, T1104, T1132, T1126, T1102, T1140 |
