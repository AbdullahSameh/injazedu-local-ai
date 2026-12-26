# Feature Specification: DE-M1a — Labelling page and sampler

**Feature Branch**: `de-m1a/labelling` (suggested; the operator creates it)
**Created**: 2026-12-25
**Status**: Approved by the operator with EC-1…EC-13, and live in production since 2026-12-25 (`75e8d1b`). The labelling guide and G16 were
approved the same day. The first round is postponed by the operator.
**Input**: "Start DE-M1a" (operator, 2026-12-25). The sources are:
- the plan of record, `docs/plan/intelligence/ai-decision-engine-plan.md` §13 (DE-M1a, and DE-M0-E1), with §6.1, §6.2,
  §7.2, §8 and §9;
- Policy D′, `docs/plan/telegram/tg-m5-3-attention-v2-addendum.md` §3;
- the master plan's §4.2 (operator decisions 3 and 4), §5.5 (R-12) and G16;
- `specs/017-pf-m3-1-one-panel-roles/` and `specs/018-pf-m3-2-audit-and-health/`: permissions, features and history.

## Overview

The AI decision engine is meant to decide which group messages need the team. Nobody can say today how good the rules
are, or how good a model would be, because there is no independent answer to compare them with. A moderator's reply is
not that answer: it says what happened, not what was needed.

DE-M1a produces that answer. It draws a fair sample of real bursts, shows them to people one at a time without any hint
of what the system did, and keeps their labels:
- **Labelling**: one burst at a time, with what came before it, four short questions and the guide beside them.
- **Label rounds**: the manager starts a round, follows it, settles disagreements, closes it and exports the counts.

A **burst** is what TG-M3 already calls one: one member's consecutive messages, at most 90 seconds apart.

It measures nothing about a model. That is DE-M1b, which reads these labels.

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - revision `0018`: four tables, one view, one feature and two permissions;
  - the two screens;
  - a sampler that only reads the moderation tables, and one scheduled job, `label_rounds`;
  - two audit events, `label_round.started` and `label_round.closed`;
  - the labelling guide, `docs/runbooks/labelling-guide.md` (DE-M0-E1).
- **Amended, each with a dated "Amended by DE-M1a" note beside the clause:** decision plan §7.2, §8, §9 and §13; master
  plan §6.3 (the label's key); 017's FR-909, FR-920, FR-932 and `data-model.md` §15; 018's contract S and H4.
- **Kept exactly:**
  - every moderation behaviour, screen and figure, the bot and the alerts;
  - what `/health` answers;
  - the rules themselves. The sampler uses rule set v1 and changes nothing in it.

## Clarifications

### Decided by the operator earlier

- The first round is 100 bursts the rules open and 100 they decline, labelled with the moderation team (2026-12-07).
- DE-M1a comes before CM-M1, limited to about 5 working days, and yields to the WhatsApp pilot (2026-12-07).
- The Telegram text is kept (option C, 2026-12-10), so a round does not race a purge.
- Every feature ships with its controls in the panel (R-12, 2026-12-20).

### Engineering calls made while writing this spec

Each fills a gap in the plan, or settles two places that disagree. **All wait for the operator's approval.**

- **EC-1: a round is started from the panel, not by a command** (R-12). The panel records the request, and the system draws
  the sample within about two minutes.
- **EC-2: one round covers one group,** and one round is open at a time. The gates are judged per group (§7.3), and
  production monitors one group. Several groups mean several rounds.
- **EC-3: each week of the period counts equally.** On 2026-12-15 the group sent 6,359 messages, against 44–123 a day the week
  before. A plain random sample would come almost entirely from that day. Every stratum is therefore split by week. The
  weights keep every later figure correct.
- **EC-4: 20 of each half are labelled twice, 40 in all.** The plan says "20 bursts of each round" in §7.2 and "20 of each" in
  DE-M0-O4. This takes the second. The number is a setting of the round.
- **EC-5: blind means more than the plan lists.** The page also hides which stratum a burst came from, whether the rules would
  open it, and that a burst is labelled twice. People are shown as "Writer", "Member", "Moderator" and "Bot", never by name.
  Nothing written after the burst is shown.
- **EC-6: access is by permission, not by "linked accounts".** PF-M3.1 replaced that rule. There are two permissions: "Label
  messages" and "Manage label rounds". Admin starts with both. **The Telegram moderator role does not start with them,** so
  the operator can try everything first, and then name the labellers on the Roles screen (DE-M0-O2).
- **EC-7: a labeller can correct their last label.** The correction is a new row, and the latest one counts. Nothing is
  overwritten. The master plan's key of one label per person and burst becomes "the latest label per person and burst".
- **EC-8: people disagree when `needs the team` or `harm if missed` differs.** The two diagnostic questions do not count. A
  manager settles it, seeing both labels without names.
- **EC-9: weights are stored once, per stratum and week,** and not copied into each label as §8 lists. A label points to its
  burst, and the burst to its stratum. The plan's `blind` flag becomes the kind of the row: a label is always blind, and a
  settled disagreement never is.
- **EC-10: "a moderator replied" is a direct reply within 24 hours of the burst's first message.** So the period must end
  at least one full day before the round starts, and the same period always gives the same strata.
- **EC-11: bare acknowledgements to a moderator ("ok, thanks") are sampled, though the engine will never assess them** (§6.2
  excludes them, §9 samples them). They are a stratum of their own, so DE-M1b can leave them out. Without them nobody would
  see what the stoplist hides.
- **EC-12: `the writer is asking` means asking anybody.** Policy D′ uses the word for "asks the team", and the decision plan's
  examples use it for any question. The label has its own question for who should answer, so the plan's use is taken.
- **EC-13: undoing `0018` is refused while labels exist.** They are people's work. The way back is the feature switch.

### Waiting for the operator (none blocks the build)

- **G16, the meaning of "harm if missed".** The proposal is in the guide, §4. It blocks the first round, not the milestone.
  *Approved 2026-12-25.*
- **The guide** (DE-M0-O3; *approved 2026-12-25*), and **who labels and how many a week** (DE-M0-O2; open until the first round).

## User Scenarios & Testing *(mandatory)*

### User Story 1: the manager starts a round (P1)

The operator opens Label rounds, chooses the group and the last four weeks, keeps 100 and 100, and presses Start. A minute
later the round says "Ready", with how many bursts each stratum holds and how many were drawn.

**Why this priority**: Without a fair sample, labels prove nothing.

**Independent Test**: In a test database with planted bursts of every kind, start a round and compare the strata, the
counts and the drawn bursts with those planted.

**Acceptance Scenarios**:

1. **Given** a monitored group and a finished period, **When** a round is started, **Then** it is Ready within two minutes and
   shows, for each stratum, how many bursts the period holds and how many were drawn.
2. **Given** the same messages, period, sizes and seed, **When** the draw is repeated, **Then** it gives the same bursts.
3. **Given** one week with fifty times the messages of the others, **When** a round is drawn, **Then** each week gets the same
   share, as far as it has enough bursts.
4. **Given** a stratum with fewer bursts than its share, **When** a round is drawn, **Then** all of them are drawn, and the rest
   of its share goes to the other strata of the same half.
5. **Given** a period with nothing to label, **When** a round is started, **Then** it says Failed, and why, and a new one can
   be started.
6. **Given** an open round, **When** someone starts another, **Then** they are refused, with the reason.

---

### User Story 2: a labeller labels bursts, without hints (P1)

A moderator opens Labelling. They see a member's three messages, the message they replied to, and what was said just before.
They answer four questions and press "Save and next". Nothing on the page tells them what the system or the team did.

**Why this priority**: This is the milestone. A label given with a hint measures the hint.

**Independent Test**: Plant an item, an answer, a model reading and a later reply around a burst, open the page, and look
for any of them in the page, its data and the queries it makes.

**Acceptance Scenarios**:

1. **Given** a ready round, **When** a labeller opens the page, **Then** they see one burst, the message it replied to, up to
   five messages from the ten minutes before it, and the questions.
2. **Given** a burst with an item, an answer, a model reading and later replies, **When** it is shown, **Then** none of them is
   on the page, in the data the page carries, or read by it.
3. **Given** the answer Yes to "does this need the team?", **When** the label is saved, **Then** "would missing it cause harm?"
   must be answered. For No and Not clear it is not asked.
4. **Given** a saved label, **When** the next burst opens, **Then** it is one this person has not labelled and that still needs a
   label.
5. **Given** two labellers at the same time, **When** both work, **Then** their orders differ, and no burst that needs two labels
   gets both from one person.
6. **Given** a wrong click, **When** the labeller goes back, **Then** they can correct their last label, and both rows are kept.
7. **Given** no burst left for this person, **When** they open the page, **Then** it says so.
8. **Given** a person without the permission, or the feature switched off, **When** they open the address or send an update,
   **Then** they are refused, and the menu does not list it.

---

### User Story 3: the manager settles disagreements (P2)

Two people read the same burst differently. The manager sees the burst as they saw it, with both labels and no names, and
decides.

**Why this priority**: Without it, bursts labelled twice have no final answer. Most of a round does not depend on it.

**Independent Test**: Give one burst two different labels, and settle it.

**Acceptance Scenarios**:

1. **Given** two labels that differ on "needs the team" or on "harm", **When** the round is opened, **Then** the burst is listed
   as a disagreement.
2. **Given** two labels that differ only on what the writer is doing or who should answer, **When** the round is opened, **Then**
   the burst is not listed.
3. **Given** a disagreement, **When** the manager decides, **Then** their answer is the burst's final one, both labels stay, and
   the count of agreements does not change.

---

### User Story 4: the manager follows, closes and exports a round (P2)

**Why this priority**: DE-M0-A2 asks for the counts per stratum and the agreement count.

**Independent Test**: Label a small round completely, and compare the screen and the file with a hand count.

**Acceptance Scenarios**:

1. **Given** a round, **When** it is opened, **Then** it shows, per stratum: bursts in the period, drawn, labelled, and the final
   answers Yes, No, Not clear and harm, as counts.
2. **Given** bursts labelled twice, **When** the round is opened, **Then** it says "17 of 20 agree", and no percentage.
3. **Given** the export, **When** it is downloaded, **Then** it holds the same counts per stratum and week, and no message text,
   group title or person.
4. **Given** a round, **When** it is closed, **Then** no label can be added, its counts stay, and a new round can start.
5. **Given** a round started or closed, **When** the audit history is opened, **Then** one sentence says who did it.

---

### User Story 5: nothing else changes, and the release can be undone (P2)

**Why this priority**: Moderation is live, and the sampler reads its tables.

**Independent Test**: Run the existing tests unchanged, compare the moderation figures across `0018`, and apply, undo and
apply the revision again.

**Acceptance Scenarios**:

1. **Given** a draw, **When** it runs, **Then** it writes to no moderation table.
2. **Given** revision `0018` without labels, **When** it is undone, **Then** the database is as `0017` left it.
3. **Given** revision `0018` with labels, **When** someone tries to undo it, **Then** it is refused with a clear message.
4. **Given** the feature switched off, **When** anyone opens either screen, **Then** it is refused, and the labels stay.

### Edge Cases

- **A message was edited after the draw:** the page shows its present text. The draw keeps message numbers and no text.
- **A message's text was removed** after the draw: the page says "Text removed". The labeller answers Not clear.
- **A photo, voice note or sticker without words:** such a burst is not drawn, and the round says how many were left out. A
  medium with a caption is drawn, and the page says "Photo (not shown)".
- **A burst that crosses the edge of the period:** it belongs to the day of its first message.
- **A labeller remembers a burst they answered.** It cannot be prevented with a small team. Stated in the guide.
- **Only one person labels:** the bursts that need two wait. The manager can close the round, and the counts say so.
- **Two people save the same burst at once,** though it needs one label: both are kept, and they can disagree.
- **A double click on Save:** a second row by the same person. The latest counts, so nothing changes.
- **The round is closed while someone labels:** their save is refused with the reason, and nothing is written.
- **The worker or the scheduler is down:** the round stays "Waiting to be drawn". Platform › System health shows why.
- **The draw fails half way:** nothing of it is kept.
- **The group stops being monitored after the round started:** the round goes on. The messages are still there.
- **A small group with fewer bursts than asked for:** the round is smaller, and says so.
- **A moderator left the team in the period:** they count as a moderator for the days they were in it.
- **A mention of someone without a username** (Telegram's "text mention") is not stored as a person, so it cannot be put in the
  stratum of mentions. It falls into one of the others.

## Requirements *(mandatory)*

### Functional Requirements

**Rounds (E2; EC-1, EC-2, EC-4, EC-10)**
- **FR-1101** Whoever holds `label_rounds.manage` can start a round, with these settings:

  | Setting | Default | Limits |
  |---|---|---|
  | Group | the only monitored one, if there is one | a monitored group |
  | Last day (Riyadh) | the day before yesterday | not later than that |
  | Weeks before it | 4 (28 days) | 1–4 |
  | Bursts the rules open | 100 | 50–200 |
  | Bursts the rules decline | 100 | 50–200 |
  | Labelled twice, of each | 20 | 0–50 |

- **FR-1102** At most one round per organisation is waiting or ready. The database refuses a second.
- **FR-1103** A round is Waiting to be drawn, Ready, Failed or Closed. Failed has one of two reasons: nothing to label, or an
  error. The draw starts within two minutes while the scheduler and the worker run.
- **FR-1104** The settings, the seed, the rule set's version, the burst gap, the policy and the guide's version are kept with
  the round and never change after the draw.

**The sample (E2; EC-3, EC-10, EC-11)**
- **FR-1105** Bursts are built exactly as TG-M3 builds them: one sender, one group, one thread, a new burst after a gap longer
  than `MODERATION_BURST_GAP_S`.
- **FR-1106** Left out: bursts of a moderator, of a bot, of the group itself or its linked channel, and with a service message.
  Also left out, and counted on the round: bursts without any text, and bare acknowledgements that reply to no moderator.
- **FR-1107** Every other burst of the period is in exactly one stratum, by the first line that fits:

  | Half | Stratum | Fits when | Share |
  |---|---|---|---|
  | The rules open | Mentions a moderator (MO-1) | it mentions by username a moderator who was on the group's team then | 20% |
  | | Answers a moderator (MO-4) | it replies to a team moderator's message that had itself replied to this member | 20% |
  | | Other reply to a moderator | it replies to any other message of a moderator | 20% |
  | | The rest | — | 40% |
  | The rules decline | Acknowledgement to a moderator | only acknowledgement words, replying to a moderator | 10% |
  | | A moderator replied | a moderator replied directly within 24 hours (EC-10) | 50% |
  | | The rest | — | 40% |

- **FR-1108** "The rules open" means that rule set v1 opens it on the present text. Stored items, answers and model readings are
  not read.
- **FR-1109** Each stratum's share is spread equally over the weeks of the period. What a week lacks goes to the other weeks,
  then to "The rest" of the same half, then to the other strata of that half. It never goes to the other half.
- **FR-1110** Within a stratum and week the draw is random, by the round's seed. The number of bursts (N) and of drawn bursts
  (n) is stored for each stratum and week. Where N is not 0, n is not 0.
- **FR-1111** For each drawn burst the system stores the numbers of its messages, of the messages it replied to, and of up to
  five messages from the ten minutes before it. It stores no text.
- **FR-1112** The sampler writes only to its own tables, in one step: everything or nothing.

**Labelling (E1, E3; EC-5, EC-7, EC-12)**
- **FR-1113** The Labelling page needs `labels.create`. It shows one burst at a time from the ready round, one this person has not
  labelled and that still needs a label. Each person gets their own random order.
- **FR-1114** The page shows, in the order they were written, the earlier messages, the replied-to message and the burst, each
  with the writer's role, the minutes before the burst, and its text. Links are not clickable.
- **FR-1115** The page neither shows, carries nor reads: whether an item existed or what became of it, who answered, any model
  output, any incident, the stratum, the rules' result, the labels of others, that the burst is labelled twice, a person's
  name, or any message after the burst.
- **FR-1116** The label has four answers:
  1. Does this need the team? Yes, No, Not clear.
  2. Would missing it cause harm? Yes, No. Asked, and required, only after Yes.
  3. What is the writer doing? Asking, Discussing, Informing, Social, Offering, Something else.
  4. Who should answer? The team, Another member, An outside institution, Not clear.
- **FR-1117** A label is one new row with the burst, the four answers, who and when. Neither login of the application can change
  or delete it. It holds no text.
- **FR-1118** A labeller can correct their last label while the round is ready and the burst is not settled. The latest row counts.
- **FR-1119** The guide opens on the page, in the page's language, with the definition of harm beside its question.
- **FR-1120** The page shows how many bursts this person has labelled in the round and how many still need a label.

**Disagreements and counts (E4, E5; EC-8)**
- **FR-1121** A burst has a final answer when it has as many labels as it needs and they agree, or when a manager has settled it.
  Agreement means the same "needs the team" and the same "harm". One definition, in the database, serves the panel and
  DE-M1b.
- **FR-1122** Whoever holds `label_rounds.manage` can settle a disagreement. They see the burst as in FR-1114 and FR-1115, and the
  labels without names. Their answer is a new row of its own kind.
- **FR-1123** A round's page shows per stratum N, n, labelled, Yes, No, Not clear and harm, and for the bursts labelled twice how
  many agree. Counts only: no percentage, average, score or figure per labeller.
- **FR-1124** The same counts can be exported per stratum and week as a CSV file, with the group's number, and without text,
  title or person.
- **FR-1125** Whoever holds `label_rounds.manage` can close a round, after a confirmation that says how many bursts still need a
  label and how many disagreements are open. A closed round takes no label and does not reopen.

**Access, data and compatibility**
- **FR-1126** The catalogue gains `labels.create` ("Label messages") and `label_rounds.manage` ("Manage label rounds") in a new
  group, Labelling. Admin starts with both, the Owner holds them as everything else, and no other role starts with them.
- **FR-1127** Both belong to the feature "Labelling", on for the system and for InjazEdu at the start. Until PF-M7 it is offered to
  InjazEdu alone, whatever the switches say, because the messages belong to InjazEdu (017 FR-909).
- **FR-1128** Starting and closing a round are audited, with the round's number. Each has a sentence in both languages.
- **FR-1129** Revision `0018` only adds. Undoing it is refused while a label exists, and otherwise removes exactly what it added.
- **FR-1130** Every table carries the organisation. The numbers of Telegram messages and groups are stored without a foreign key,
  because those tables have no organisation yet (decision plan §8).
- **FR-1131** No message text, title or person's name appears in a log line or in the new tables.
- **FR-1132** Moderation, figures, the bot, alerts and `/health` do not change. An existing test changes only where it lists or
  counts permissions, features, screens, tables, jobs or audit events. Each such change carries a dated note.
- **FR-1133** Every new text is in English and Arabic. Message text is shown with its own direction.
- **FR-1134** Each new screen is in the access list and in the leakage suite, and makes no query per row.
- **FR-1135** The guide exists in English and Arabic, with worked examples and the proposed definition of harm. The page's text
  and the guide's version change together.

### Controls (R-12)

| | Labelling |
|---|---|
| **Switch** | Platform › Features › Labelling, for the system and for InjazEdu |
| **Settings** | The Start form: group, period, sizes, how many are labelled twice. The strata's shares and the 24 hours are fixed: changing them between rounds would make rounds incomparable |
| **Status** | Label rounds: waiting, ready, failed with the reason, closed; counts per stratum. Platform › System health shows the job |
| **Test** | Start a round of 50 + 50, label a few, close it |
| **Access** | Organisation › Roles: "Label messages" and "Manage label rounds" |
| **History** | Audit history: rounds started and closed. Each label keeps who and when |

### Key Entities

- **Round**: one sample of one group and period, with its settings, seed, state and who started and closed it.
- **Stratum cell**: one stratum in one week of a round, with N and n.
- **Sampled burst**: the numbers of its messages and of those before it, its cell, and whether it needs one label or two.
- **Label**: one person's four answers for one sampled burst, or a manager's settlement of a disagreement.
- **Result**: for each sampled burst, whether it waits, agrees, disagrees or is settled, and its final answer. Always derived.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-1101** (A3) Every planted burst is in the stratum FR-1107 gives it, and the sum of N over the cells plus the bursts left out
  equals the bursts planted.
- **SC-1102** (A3) The same data and seed give the same sample. For every cell with N > 0, 0 < n ≤ N. The weights N/n summed over
  the drawn bursts give back N, exactly.
- **SC-1103** On the development database, the rebuilt bursts reproduce every item that rule set v1 opened, and no other.
- **SC-1104** (A1) Planted items, answers, model readings, incidents, names, strata, others' labels and later messages appear in 0
  pages and 0 page data, and the Labelling page reads 0 of the tables that hold items, incidents, classifications or
  judgements.
- **SC-1105** (A2) The label table has no column that can hold free text. Change, deletion and truncation of labels, strata and
  sampled bursts are refused by the database, as each real login.
- **SC-1106** No burst that needs two labels ever has both from one person, and nobody is given a burst they have labelled.
- **SC-1107** Every combination of two labels gives the result FR-1121 describes.
- **SC-1108** The screen's and the file's counts equal a hand count of a fully labelled test round.
- **SC-1109** (A4) 100% of the existing tests pass under FR-1132, the moderation figures are identical across `0018`, and a draw
  leaves every moderation table as it was.
- **SC-1110** (A5) Both screens read naturally in Arabic, right to left, with no English sentence left in them, and no screen shows
  an average, a percentage or a score.
- **SC-1111** Both screens are refused, by address and by update, to everyone without the permission, in every other
  organisation, and to everyone while the feature is off.
- **SC-1112** Planted message texts, names and titles appear in 0 log lines and 0 rows of the new tables.
- **SC-1113** Up, down and up again succeed without labels. With one label, "down" is refused and changes nothing.
- **SC-1114** A round is ready within two minutes of Start in development, and the worker's other tasks go on meanwhile.
- **SC-1115** The operator completes the smoke of `quickstart.md` §1 in the panel, with no server command.

## Assumptions

- The labellers read Arabic and know the course. They have panel accounts.
- The first round uses the most recent four weeks. They contain the day of 2026-12-15, which EC-3 limits to one week's share.
- 200 bursts are few enough for one round of a few weeks, beside daily work.
- The rounds stay small enough that counting on each page load is cheap.

## Dependencies

- PF-M3.1 and PF-M3.2, live. PF-M1a's scheduler and the default worker.
- No new library, container, superuser step or `GRANT`.
- The first round needs this deployed, G16 and the guide approved, and the labellers named.

## Out of Scope

- **Any model, any decision run, and every figure of precision or recall:** DE-M1b.
- The stratum "a model says it needs the team" (§9): it starts once DE-M1b's models have run.
- The redacted evaluation set outside the repository (G19): DE-M1b.
- Labels for direct messages, a labelling assistant, and any use of labels to change an item.
- Figures per labeller.
- Changing the rules, the stoplist or the queue.
