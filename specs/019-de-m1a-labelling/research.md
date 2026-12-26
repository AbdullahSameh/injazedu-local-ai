# Research: DE-M1a — Labelling page and sampler

**Date**: 2026-12-25 · **Spec**: [spec.md](spec.md) · **Decisions**: D-DE-01…D-DE-15 · **Findings**: F51…F59, continuing
018's F42–F50.

Read in our code on 2026-12-25. F51 is a read-only probe of the development database. F56 was tried on `injaz_ai_test` in a
transaction that was rolled back. Production was not queried: volumes stay uncollected (master §8.5).

## 1. Findings

### F51 — Rebuilding the bursts in one pass gives exactly what the live rules did

`assemble_burst` loads one sender's history for one instant, which is too slow for a whole month. One ordered pass over all
messages (group, sender, thread, then time), split where the gap exceeds 90 s, was compared with the stored items of
development: 90 messages, 76 bursts.

| Bursts | Rules, recomputed | Stored item |
|---|---|---|
| 29 | open | 29 opened by the rules |
| 26 | decline | 1 by the model, 2 by hand, 23 none |
| 21 | a moderator's own | not compared |

No rule item is missing and none is extra. It is a small sample, so SC-1103 keeps it as a test.

### F52 — One abnormal day would fill a plain random sample

Master §14.3: on 2026-12-15 the monitored group sent 6,359 messages, against 44–123 a day the week before. That day is inside
the last 28 days until 2027-01-12.

### F53 — Production monitors one group

Master §14.3 speaks of "the monitored group". With one group per round, a cell is stratum × week: at most 16 in one half and 12
in the other. With several groups in a round, 100 bursts would not reach every cell, and a cell with N > 0 and n = 0 breaks
the weights.

### F54 — The plan disagrees with itself in four places

- **Labelled twice:** 20 per round (§7.2) or 20 of each half (DE-M0-O4). → EC-4
- **Acknowledgements** to a moderator are outside the engine's eligibility (§6.2) and sampled (§9). → EC-11
- **`asking`:** in Policy D′ it means "asks the team". In Appendix A, G1 is "asking · outside institution". → EC-12
- **The label's key** (master §6.3) allows one label per person and burst, which leaves no way to correct one. → EC-7

### F55 — A "text mention" is not stored as a person

`entity_flags` keeps four booleans. A mention without a username is therefore only "someone was mentioned". MO-1's stratum can
hold @username mentions only, as rule set v1 does.

### F56 — The draft revision works as each real role

Tried with the DDL of `data-model.md`:
- the privilege table of §6 holds; changing a label, deleting a sampled burst and a label written by `ai_app` were refused;
- a second open round was refused, and a harm answer without a Yes was refused;
- the result view gave the expected state for eight cases: agreed, disagreed on harm, disagreed on need, waiting for a second
  person, corrected label, settled, single label, Not clear.

### F57 — The sharing rule needs its remainder

A prototype of FR-1109 was run on 200,000 random populations. With each share rounded down, about 72% of the cases drew too few
bursts. Giving "The rest" the size minus the other shares left 0 violations: the total is always min(size, population), and
every cell with a burst gets at least one. The smallest share, 10% of 50, is 5, above the 4 weeks. The limits of FR-1101
depend on this.

### F58 — Where the code may live

- Moderation may import neither `app.application.platform` (`tenant_transaction`) nor new packages (check 1).
- Nothing outside moderation may import moderation, except composition roots: `app/workers/` is one (check 2).
- A new actor takes `tenant_id` first (check 5), and the scheduler opens no database connection (014 S3).

### F59 — The guard for InjazEdu's data names one feature

`OrganisationAccess::availableTo()` refuses other organisations for `telegram_moderation` only. A second feature that shows
Telegram text would be open to every organisation whose switch is on.

## 2. Decisions

| ID | Decision | Rejected | Why |
|---|---|---|---|
| D-DE-01 | **The panel inserts a round, a scheduled job draws it.** `JobSpec("label_rounds", 60, …)` sends `draw_label_rounds(1)`; the actor looks for a requested round | A `make` command; an HTTP call from the panel to the API; drawing in PHP | R-12; no new path between panel and API; rules are never recomputed in PHP |
| D-DE-02 | The scheduler sends **tenant 1**, as a constant beside the legacy bridge. PF-M7 replaces it | An actor without a tenant; the scheduler reading tenants | F58. Labelling is InjazEdu's alone until PF-M7 anyway |
| D-DE-03 | **Three places:** facts and strata in moderation (`label_frame`), sharing and drawing in a new `labelling` package that knows nothing of moderation, and the task that joins them | Everything in moderation; everything outside | F58; the first use of the port DED-01 describes, which DE-M1b continues |
| D-DE-04 | **One ordered pass** over the period, one day wider on both sides, builds the bursts | Calling `assemble_burst` per message | F51 |
| D-DE-05 | **Rules are recomputed; items are not read** | Reading `attention_items` | Every burst gets exactly one stratum, and the sampler cannot leak an outcome |
| D-DE-06 | A cell is **stratum × week**, and one group per round | Stratum × group × week | F53 |
| D-DE-07 | **Equal weeks, fixed shares**, remainder to "The rest" | Proportional; shares as settings | F52, F57; comparable rounds |
| D-DE-08 | **Random order by SHA-256** of seed and subject | `random()` in SQL; Python's `random` | Same result on any version of anything |
| D-DE-09 | **Ids of what is shown are frozen** with the draw | Building the context on each page load | Both people see the same messages, and the page needs no rule |
| D-DE-10 | **Four tables**, N and n once per cell, a view for the result | N, n and stratum copied into each label (§8) | One source for a weight; the panel cannot write a wrong one |
| D-DE-11 | **No lock on a burst being labelled.** Each person has their own order | Reserving a burst for minutes | No state to expire. The cost is a rare extra label, which is only more evidence |
| D-DE-12 | **Blindness is tested by the queries** of the page, not only by its HTML | Looking for words in the HTML | Data in Livewire's snapshot is as visible as text |
| D-DE-13 | **The guide's text and version are pinned together** by a hash test | A free text | A changed guide makes labels incomparable, as with `classify_vN` |
| D-DE-14 | **`0018` refuses its own downgrade** while a label exists | Dropping them | EC-13; `0015` does the same for organisations |
| D-DE-15 | Labels and samples are **kept**, without a retention class | A purge class | Ids and closed words only (R-11, conformance rule 8) |

## 3. Risks

| Risk | What limits it |
|---|---|
| The rules open a different set now than on the day (edited text, a moderator added later) | The strata describe the present rules, which is what DE-M1b compares. Stated in the contract, L1 |
| A labeller remembers the case | Stated in the guide. With one or two people nothing better exists |
| The sampler slows the worker | It reads one group's month. The rules judged 30,000 texts in 1.0 s on the Mac. The draw runs at most once per round |
| The label screen becomes a way around the Attention permission | It shows sampled bursts only, to people given "Label messages", whose label on the Roles screen says so |
| 200 bursts take too long and the round is abandoned | Partial rounds still count per stratum. Closing says what is missing |
| The milestone outgrows its five days and holds up the pilot | US3 and US4 are separate steps after US2. The order in `plan.md` lets the operator stop after any step |

## 4. Implementation record

### 4.1 Baseline (T1101, 2026-12-25, revision `0017`, before any change)

- `make check`: green. Python 2355 passed, 9 skipped, 2 deselected. PHP 775 tests, 13,463 assertions.
- Queries of one page load, as a super admin (for T1136): alert-rules 13, alerts 15, classification-accuracy 31, incidents 23,
  live-attention-queue 17, model-profiles 10, moderators 13, possible-violations 13, telegram-chats 13, users 12, audit-history 15,
  system-audit-history 14, system-health 11, features 24, roles 14, members 14.

### 4.2 The gate (T1139, 2026-12-25, revision `0018`)

- `make check`: green. Python 2494 passed, 9 skipped, 2 deselected. PHP 853 tests, 15,358 assertions.
- **PHP memory.** The first run stopped at PHP's default limit of 128 MB. The suite had reached 127 MB before DE-M1a, and needs 135 MB
  with 78 more tests. `phpunit.xml` now sets 256 MB for tests only.
- Existing tests that changed did so under FR-1132, each with a dated note. `OldAddressesTest` (menu order) and `PermissionMatrixTest`
  (list of actions) were found by this run, not by the plan.
- **Queries of one page load, as a super admin:** Label messages 18, Label rounds 15, one round 18, and the same with more rounds,
  bursts and labels. Every page of §4.1 is unchanged except Features, 24 → 32. That page of PF-M3.1 makes a few queries per feature
  and organisation, and there is a second feature now. It is for super admins only and was left as it is.

### 4.3 Development (T1140, 2026-12-25)

Done by the agent:
- `0017 → 0018` with `make migrate`, then `make up`. `/health` is `ok`, the scheduler has 2 jobs, and 90 messages and 33 items are there
  as before.
- `label_rounds` is sent every minute and leaves no failed task. The Admin role of both organisations in development has the two
  permissions. Outside InjazEdu they open nothing until PF-M7 (FR-1127).
- **SC-1103:** all 29 items that rule set v1 opened are in a burst that the sampler opens, one each, and it opens no other burst.
- **SC-1114:** the draw itself took 29 ms (4 bursts, in a transaction that was rolled back). The wait is therefore the job's interval, at
  most one minute. The operator's first round will show it end to end:
  `SELECT number, drawn_at - requested_at FROM label_rounds`.
- **A mistake, repaired:** the agent first ran `docker compose up` without `--env-file .env`. The services stopped for about a minute and
  Postgres restarted. No data was lost.

### 4.4 The operator's smoke, and the checks beside it (T1140, 2026-12-25)

**The operator reports steps 1–13 of quickstart §1 done and good, in the browser, and sent the output of step 14.** That output has
numbers and fixed words only. The agent then read development's rows, read-only:

| Step | What the rows show |
|---|---|
| 1 | Round 1: last day 2026-10-21, 4 weeks, 50 and 50, 5 of each twice. All 42 bursts drawn (26 opened by the rules, 16 declined), 4 acknowledgements left out. **Ready 47 s after Start (SC-1114: two minutes)** |
| 2, 3, 6 | 19 bursts labelled, 4 by the first account and 15 by the second. Harm is stored with every Yes and with nothing else. Both accounts got their bursts in exactly the order of V2, with none skipped |
| 4 | One correction: a second row of the same person, and the first is still there |
| 5 | The Telegram moderator role got **both** permissions in one save, so "and not Label rounds" was not seen with this role |
| 6, 7 | **Not reached: no burst has labels of two people, so there was no disagreement and there is no settlement row.** 23 bursts had no label when the round was closed |
| 9, 10 | Closed, with `label_round.started` and `label_round.closed` in the audit history |
| 11 | Labelling switched off and on again, both in the audit history |

Steps 8, 12 and 13, and the refusals of steps 1, 5, 9 and 11, leave no row. They stand on the operator's report.

**Why step 7 was not reached.** Only 10 of the 42 bursts needed two labels, nothing on the page says which (B), and the first account's
four were not among them. It is not a fault. `LabelSettlementTest` (9 tests) covers settling, and the role with one permission is covered
by the access walk. To see step 7 in the panel, start a round with last day **2026-10-27, 1 week, 50 and 50, labelled twice 50**: it has
3 bursts, and all of them need two labels. Both accounts label all three, with one different answer to the first question.

**The operator's decision (2026-12-25): T1140 is closed as it is, with step 7 accepted as tested.** Nobody has settled a disagreement in
the panel yet. The first real round (T1143) will be the first time.

**The checks:**
- **SC-1103**, run again: 29 of 29 items that the rules opened are in a burst that the sampler opens. No other burst is opened.
- **`make check`: green.** Python 2494 passed, 9 skipped, 2 deselected. PHP 853 tests, 15,358 assertions, 137 MB.
- **Secret scan.** The script reads tracked files only, and DE-M1a's new files are not tracked yet. The same rules were run once over
  the untracked files too: nothing found.
- **Queue and incidents: no regression found.** 33 items (17 answered, 10 dismissed, 6 expired) and 18 incidents (4 open,
  2 acknowledged, 10 resolved, 2 false positives). The newest item, incident, act, prediction and alert are all of 2026-11-18, and the
  last closing is of 2026-11-19: nothing was written there since `0018`. No existing moderation file is changed; the two
  `label_frame.py` files are new. The figure snapshot at `0018` passes. The agent did not open the two screens in a browser.
- **The operator's round was not changed.** Checksums of the four labelling tables and of the items, incidents, acts, predictions,
  messages and alerts are the same before and after the checks.
- **Logs.** No service logged an error during the smoke. From 18:40 UTC, the start of `make check`, the worker and the classifier
  failed on ids that exist only in the test database: 3 more dead letters in `default` and 167 in `moderation_classify` per run, as
  recorded in 018 `research.md` §4.3. `/health` is `ok`; its optional part `queues` is `degraded` because of them.

### 4.5 Production checks (T1141, 2026-12-25)

Deployed alone by the operator as `75e8d1b` (PR #32), `0017 → 0018`, at about 19:18 UTC, after the dump `…T191820Z-before-681ab83ba9f0`.
The agent then read production, read-only, from 19:19 to 19:26 UTC:

| Check | Result |
|---|---|
| Revision | `0018` |
| Who has the two permissions | `injazedu`, Admin, both. No other role |
| Labelling switch | on, and no round, burst or label exists yet |
| Privileges | as in `data-model.md`: `ai_control` reads the drawn tables and only adds labels; `ai_app` cannot write a label. The view `decision_label_results` shows write privileges from the default ACL, like the older moderation views, and PostgreSQL cannot write to it |
| `/health` | `ok`, every component `ok`, no dead letter in any queue |
| System health | all 8 parts `working`. The scheduler's row has the job `label_rounds`, last sent 28 s before |
| Logs | no error in any of the six services since the deploy |
| Live traffic | the first message after the deploy (19:25:01) was stored and had its prediction 0.9 s later |

**Moderation is unchanged.** The live tables were compared row by row with the dump, by a script that printed counts only. Every row of the
dump is there unchanged: 7,160 items, 539 incidents, 646 acts, 18,976 predictions, 21,173 messages, 146 alerts, 1 alert rule, 2 moderators,
8 memberships and 4 roles. New since the dump: that one message, its prediction, and the Admin role's two permissions.

Not checked: the agent did not open the panel in production, and no question or incident has opened since the deploy.

### 4.6 Closing (T1143, 2026-12-25)

The operator approved the guide, version 1, and G16, and closed T1143 **without a round**: nobody labels in production for now, and the
WhatsApp work comes first. The operator will read the guide again when labelling starts (`quickstart.md` §3). Until then production has
no round and no label. The first round stays open in the decision plan (DE-M0-O2, DE-M0-O4), and DE-M1b waits for it.
