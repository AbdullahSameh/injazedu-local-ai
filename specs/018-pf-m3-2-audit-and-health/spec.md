# Feature Specification: PF-M3.2 (a) — Audit history and system health in the panel

**Feature Branch**: `pf-m3.2/audit-and-health` (created by the operator, 2026-12-24)
**Created**: 2026-12-24
**Status**: D1–D7 and EC-1…EC-8 approved (operator, 2026-12-24), EC-2 as changed by the operator. Live in
production since 2026-12-25 (`681ab83`, PR #30); T1001–T1037 are done.
**Input**: "Start PF-M3.2" (operator, 2026-12-23) and "My Decisions: approved for all" (operator, 2026-12-24). The sources are:
- the plan of record, `docs/plan/platform/side/pf-m3-2-audit-and-health.md`: decisions D1–D7, engineering E1–E6,
  operator steps O1–O3, acceptance A1–A14;
- `specs/017-pf-m3-1-one-panel-roles/`: permissions, the access contract and the audit vocabulary;
- `specs/014-pf-m1a-runtime-reliability/contracts/health.md`: what `/health` reports and how it judges;
- `docs/plan/platform/multi-tenant-architecture.md` §7.2 and the master plan's §5.5 (R-12), PD-06 and PD-13.

## Overview

The platform already records who signed in, who changed a role and who switched a feature. No screen shows it. "Is the
system working?" is answered only by a command on the server, and that answer has two blind spots: it calls a bot that
has stopped itself "ok", and it calls the workers "ok" while any one of them still runs.

PF-M3.2 (a) adds three screens:
- **Platform › Audit history**: every recorded change, for the super admin.
- **Organisation › Audit history**: the organisation's own changes, for its owner and admins.
- **Platform › System health**: each part of the system, whether it works, and since when.

It also records two changes that leave no trace today: an account created, and an account's name or email changed.

Part (b), panel controls for older features, comes after CM-M1 with its own plan.

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - revision `0017`: one table that holds the present state of each part, and one permission, `audit.view`;
  - the three screens;
  - a health recorder inside the API, and its setting `HEALTH_RECORD_INTERVAL_S`;
  - two audit events, `user.created` and `user.updated`.
- **Extended:** a worker's heartbeat also names the queues it serves.
- **Amended, each with a dated "Amended by PF-M3.2" note beside the clause:** master plan PD-13; MTD-04; 017's FR-920,
  FR-949, `data-model.md` §15 and contract clauses X2, R5 and L2; 014's `contracts/health.md` §4; PF-M3.1's plan §7.
- **Kept exactly:**
  - what `/health` and `/health/live` answer, and when;
  - every moderation behaviour and figure, the bot, the alerts and the sign-in rules;
  - the audit log's rule that nobody edits or deletes a row.

## Clarifications

### Decided by the operator (2026-12-24)

- **D1** Two history screens: everything for super admins, and an organisation's own events for whoever holds
  `audit.view`. Owner and Admin hold it by default. An organisation's history has no sign-ins, because a sign-in belongs
  to no organisation.
- **D2** The API records its own health report in the database every 30 seconds, and the panel reads it.
- **D3** The screen is stricter than `/health`: a stopped bot is shown as stopped, and each worker has its own line.
  `/health` keeps its answers.
- **D4** An account created, and a name or email changed, are audited. The event says which field changed, never the
  value.
- **D5** In an organisation's history, a super admin who is not a member appears as "Platform", without a name.
- **D6** Health shows the present only, and since when. No graph, no stored history, no alert.
- **D7** The R-12 rows left out, with the reasons in the Controls table below.

### Engineering calls made while writing this spec

Each fills a gap the plan left open. **The operator approved all eight on 2026-12-24, with one change, to EC-2.**

- **EC-1: a part turns worse only when two checks in a row say so.** One slow answer from Telegram or the model would
  otherwise reset "since when" on a healthy part. A part turns better at once.
- **EC-2: a part that cannot be checked is Unknown, not Stopped.** *(Changed by the operator, 2026-12-24. The draft said
  Stopped.)* The two workers, the scheduler and the queues are checked through Redis. While Redis does not answer, Redis is
  Stopped and these four are Unknown, with "Cannot be checked while Redis is not answering". The same word is used when
  Redis answers and a part's own check gives no result.
- **EC-3: `audit.view` is a management permission,** like the three others in that group. Only the owner or a super admin
  can put it in a role. The history shows what colleagues did, so an admin cannot hand it out alone.
- **EC-4: an account created anywhere is audited,** not only on the Users screen: also through Members › Add member, and
  by the server command `app:seed-admin`. The event belongs to no organisation, because an account does not.
- **EC-5: what a server command did** is shown as "Server command" on the Platform screen, and as "Platform" in an
  organisation's history.
- **EC-6: the Person filter finds what a person did and what was done to them.** In an organisation's history it offers
  only people who are or were members, and it refuses any other person. Otherwise the filter would reveal who
  "Platform" is.
- **EC-7: a missing bot token counts as Stopped.** `/health` calls it "ok". Without a token there is no moderation.
- **EC-8: the limits.** The bot is Stopped after 2 minutes without asking Telegram, the limit 014 already gives the outside
  monitor. Telegram updates or queued tasks that waited longer than `/health`'s own limit (15 minutes) mean "Needs
  attention". Three missed reports mean "No report since …".

## User Scenarios & Testing *(mandatory)*

### User Story 1: the super admin sees who changed what (P1)

Something in the system is not as it was: a member lost a role, email codes are off. The super admin opens Platform ›
Audit history and reads who did it and when, in plain sentences.

**Why this priority**: Every control added by PF-M3.1 is recorded and invisible. R-12 asks for a history in the panel, and
every later milestone adds events to the same screen.

**Independent Test**: In a test database, make one change of each kind, open the screen as a super admin, and read one
sentence for each.

**Acceptance Scenarios**:

1. **Given** a super admin changed a member's role, **When** they open Platform › Audit history, **Then** the newest row
   gives the time, their name, the organisation, and a sentence with the member, the old role and the new role.
2. **Given** any kind of event the system can write, **When** it is shown, **Then** it is a sentence, in the language of
   the page, and not a code.
3. **Given** a role that gained and lost permissions, **When** its event is shown, **Then** the permissions are named as
   the Roles screen names them.
4. **Given** a failed sign-in, **When** it is shown, **Then** it names the account if one exists, and otherwise says
   "unknown account". The address that was typed is not there, because it was never recorded.
5. **Given** filters for organisation, person, kind and dates, **When** they are combined, **Then** only matching events
   are listed.
6. **Given** a person who is not a super admin, **When** they open the address or send an update to it, **Then** they are
   refused, and the menu does not list it.

---

### User Story 2: the super admin sees whether every part is working (P1)

The team says the bot is quiet. The super admin opens Platform › System health, sees "AI classifier: Stopped, since
19:04", and knows what to restart, without a server command.

**Why this priority**: On 2026-12-15 the model fell hours behind and nothing in the panel showed it. A stopped classifier
is invisible today until a message has waited 15 minutes.

**Independent Test**: In development, stop one service at a time and watch its line change; start it again and watch it
return. In tests, give the rules each possible report and compare the words.

**Acceptance Scenarios**:

1. **Given** everything runs, **When** the screen is opened, **Then** each part says Working and since when, and the top
   line says Working and how long ago the check was made.
2. **Given** the classifier stops and the other worker runs, **When** two minutes have passed, **Then** AI classifier says
   Stopped, Worker still says Working, and the top line says Stopped.
3. **Given** the bot stopped itself because a second copy used its token, **When** the screen is opened, **Then** Telegram
   bot says Stopped and why, while `/health` answers as it did before.
4. **Given** the API stops, **When** two minutes have passed, **Then** the screen says "No report since …" and no part is
   shown as Working.
5. **Given** a part that works again, **When** the next check passes, **Then** it says Working, since that check.
6. **Given** the screen stays open, **When** something changes, **Then** it shows the change by itself.
7. **Given** an owner or admin who is not a super admin, **When** they open the address or send an update to it, **Then**
   they are refused, and the menu does not list it.
8. **Given** Redis stops, **When** two minutes have passed, **Then** Redis says Stopped, and Worker, AI classifier, Scheduler
   and Queues say Unknown, with the reason. None of the four says Stopped.

---

### User Story 3: an owner sees their organisation's history (P2)

The owner of an organisation wants to know who gave a colleague the Admin role. They open Organisation › Audit history.
They see their own organisation's changes, and nothing about any other.

**Why this priority**: Multi-tenant §7.2 promises it to owners and admins. Today one real organisation exists, and its
owner is the super admin, so the need is small, but separation must be right before a second organisation arrives.

**Independent Test**: In a test database with two organisations, one event of each kind in both, open the screen as the
owner of the first and compare the list with the first organisation's events.

**Acceptance Scenarios**:

1. **Given** the owner or an admin, **When** they open the screen, **Then** it lists their organisation's events only, with
   no sign-in and no event of another organisation.
2. **Given** a member whose role lacks `audit.view`, **When** they open the address, or send an update to it, **Then** they
   are refused, and the menu does not list it.
3. **Given** a super admin who is not a member changed something there, **When** the owner reads it, **Then** it says
   "Platform", and nothing on the page or in its filters gives the name.
4. **Given** a member who has left, **When** their old events are shown, **Then** their name is still there.
5. **Given** a forged filter that names someone who was never a member, **When** it is sent, **Then** no event is listed.
6. **Given** an admin, **When** they try to put `audit.view` in a role, **Then** it is locked, and a forged change is
   refused.

---

### User Story 4: account changes leave a trace (P2)

Someone changes the email address of an account. Once email codes are on, whoever holds that address receives the codes,
so the super admin must be able to see that it changed, when, and by whom.

**Why this priority**: It closes a gap that becomes a risk with T970, when email codes are switched on in production.

**Independent Test**: Create an account by each route, and change its name, its email, both, and neither. Compare the
events.

**Acceptance Scenarios**:

1. **Given** the Users screen, **When** an account is created, **Then** one event says who created it and whose it is.
2. **Given** an account, **When** its email is changed, **Then** one event says that the email changed, without the old or
   the new address.
3. **Given** an account saved without a change to its name or email, **When** it is saved, **Then** no such event is
   written.
4. **Given** Members › Add member with a new address, **When** the member is added, **Then** the account and the membership
   are two events, and the organisation's history shows the second one.
5. **Given** a save that is refused, **When** it fails, **Then** neither the change nor the event exists.

---

### User Story 5: nothing else changes, and the release can be undone (P2)

**Why this priority**: The system is live. A screen that reports on it must not disturb it.

**Independent Test**: Run the existing tests unchanged, apply and undo the revision, and stop the database under the
recorder.

**Acceptance Scenarios**:

1. **Given** the recorder cannot write, **When** a round fails, **Then** the API still answers as before, and the next
   round tries again.
2. **Given** the setting is 0, **When** the API runs, **Then** no report is written, and the screen says so.
3. **Given** revision `0017`, **When** it is undone, **Then** the database is as `0016` left it, and it can be applied
   again.

### Edge Cases

- **The database is down:** the panel is down too, so the screen cannot say it. The outside monitor of PF-M0 covers this.
- **No report was ever written** (just after the deploy, or the setting is 0): the screen says "No report yet".
- **Deploys and restarts:** a restarted worker may show Stopped for a moment. "Since" then tells when it came back.
- **The API was away and the state did not change:** "since" keeps the earlier time. Nobody was checking in between.
- **Redis is down:** Redis says Stopped. Both workers, the scheduler and the queues say Unknown, because nobody can tell
  whether they run. Database, AI model and Telegram bot are still checked, because they do not go through Redis.
- **Telegram does not answer:** Telegram bot says Needs attention, not Stopped. The bot may be fine.
- **Dead tasks:** the queue keeps a task that failed for good for seven days, so Queues says "Needs attention" for that
  long, as `/health` does.
- **A role renamed after the event:** the history shows today's name. An archived role is still named.
- **An old event whose kind is no longer written** (`role_permission.changed`): shown with its key, not hidden.
- **A name in Arabic inside an English sentence, or the reverse:** the sentence stays readable.
- **An event written by the database login directly**, with a key the screen does not know: shown with the key alone,
  never with its raw content.
- **Two people with the same name:** they look the same in the list. The filter tells them apart by their number.

## Requirements *(mandatory)*

### Functional Requirements

**Audit history (D1, D5; E5)**
- **FR-1001** Platform › Audit history lists every audit event of every organisation, and those of none, newest first. Only
  a super admin can open it.
- **FR-1002** Organisation › Audit history lists the events of the open organisation and no others, newest first. It needs
  `audit.view`.
- **FR-1003** Each row shows the time (Riyadh, as elsewhere in the panel), who did it, and one plain sentence. The Platform
  screen also shows the organisation, or "—".
- **FR-1004** Every kind of event the code can write has a sentence in English and in Arabic. A kind without one fails the
  build. A kind the code no longer writes is shown with its key.
- **FR-1005** Names of people, roles, organisations and permissions are looked up when the page is read. A row never shows
  the stored content as raw text.
- **FR-1006** Who did it is shown as follows:

  | Who | Platform | Organisation |
  |---|---|---|
  | A person who is or was a member of that organisation | their name | their name |
  | Any other person | their name | "Platform" |
  | A server command | "Server command" | "Platform" |
  | Nobody known (a failed sign-in) | "—" | does not occur |

- **FR-1007** Filters: organisation (Platform only, with "No organisation"), person, kind, and from and until as Riyadh days.
- **FR-1008** The Person filter matches what the person did and what was done to them (EC-6). In an organisation's history,
  a person who was never a member matches nothing, whatever the request says.
- **FR-1009** Both screens only read. They have no edit, delete, export or bulk action.

**System health (D2, D3, D6; E2, E3, E5)**
- **FR-1010** Platform › System health lists these parts, in this order: Database, Redis, Worker, AI classifier, Scheduler,
  Queues, AI model, Telegram bot. Only a super admin can open it.
- **FR-1011** Each part has one of four words, Working, Unknown, Needs attention or Stopped, the time since it has had that word,
  and a short sentence with the reason and the numbers that matter.
- **FR-1012** One rule per part decides the word, in one place, in Python. The panel shows it and computes nothing. The rules
  are in `contracts/system-health.md`, and D3, EC-2, EC-7 and EC-8 bind them.
- **FR-1013** The top line gives the worst word of all parts, and how long ago the check was made. From best to worst:
  Working, Unknown, Needs attention, Stopped. So it never says Working while a part is Unknown.
- **FR-1014** The API makes the check every `HEALTH_RECORD_INTERVAL_S` seconds (30 by default; 0 turns it off), and records
  the result. It depends on neither the workers nor the scheduler.
- **FR-1015** A part turns worse after two checks in a row, and better after one (EC-1). It also turns Unknown only after
  two checks in a row, whatever it was before.
- **FR-1016** When no report arrived for three intervals, the screen says "No report since" with the time, and shows no part
  as Working. Before the first report it says "No report yet".
- **FR-1017** The screen refreshes itself every 15 seconds while it is open.
- **FR-1018** What is recorded and shown holds counts, ages, and the fixed names of parts, queues and jobs. It never holds a
  group's title, a person, an error's own text, an address or a credential. The number of groups where the bot is not an
  administrator is shown, with a link to Groups for whoever may open it.
- **FR-1019** A failure of the recorder is logged by its kind only, never stops the API, and does not change what `/health`
  answers or how fast.
- **FR-1020** A worker's heartbeat also names the queues it serves. A worker part is working only when every queue it is
  responsible for is served by a live process.

**Account events (D4; E4)**
- **FR-1021** `user.created` is written when an account is created, whatever the route (EC-4). `user.updated` is written when
  an account's name or email really changed, and says which of the two. `app:seed-admin` also records the password it sets
  on an existing account, as the panel already does.
- **FR-1022** Both belong to no organisation, name the person who did it, and are saved together with the change or not at
  all. Neither holds a name or an address.

**Permission, data and compatibility (E1, E6)**
- **FR-1023** The catalogue gains `audit.view`, "See the audit history", in the Management group. Each existing
  organisation's Admin role receives it, new organisations' Admin roles start with it, and the Owner holds it as it holds
  everything. Agent and Telegram moderator do not start with it.
- **FR-1024** `audit.view` follows the rules of a management permission (EC-3), and depends on no feature switch.
- **FR-1025** Revision `0017` only adds. The panel's database login can read the health table and not write it. The API's
  login can insert and update it. Neither can delete from it.
- **FR-1026** Undoing `0017` removes exactly what it added. Applying it again succeeds.
- **FR-1027** Every new text is in English and Arabic.
- **FR-1028** Each new screen is in the access list, and opening it makes no query per row. No other page gains a query.
- **FR-1029** Moderation, figures, the bot, alerts and sign-in do not change. An existing test changes only where it counts
  or lists permissions, screens, platform tables or audit events. Each such change carries a dated note.
- **FR-1030** The amendments in "Provenance" are written as dated notes beside each clause.

### Controls (R-12)

| | Audit history | System health |
|---|---|---|
| **Switch** | Left out (D7): history that can be switched off proves nothing | Left out (D7): `.env` only, `HEALTH_RECORD_INTERVAL_S`, 0 is off |
| **Settings** | Left out (D7): there is nothing to set | Left out (D7): the limits stay in `.env` until part (b) |
| **Status** | The newest event is at the top | The screen itself, with "checked … ago" |
| **Test** | Change something, and see it appear | Left out (D7): it checks itself every 30 seconds |
| **Access** | Super admin; `audit.view` for the organisation | Super admin |
| **History** | It is the history, and nobody can edit or delete it | "Since when" per part |

### Key Entities

- **Audit event** (existing): what happened, who did it, to whom or what, when, and in which organisation, if any.
- **Part's health**: one row per part of the system: its present word, since when, the reasons as codes with numbers, when it
  was checked, and until when the report counts as fresh.
- **Permission** `audit.view`: allows reading the history of the organisation where it is held.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-1001** (A1, A4) A change made in the panel is readable in the history on the next page load, as one sentence. For an
  account it says which field changed, without either value.
- **SC-1002** 100% of the kinds of event the code can write have a sentence in both languages. A planted kind without one
  fails the build.
- **SC-1003** (A2, A10) In a second organisation, 0 events of the first are shown, by any address, update, filter or
  forged id.
- **SC-1004** (A3, A7) Each of the three screens is refused, by address and by update, to everyone FR-1001, FR-1002 and
  FR-1010 do not name, and is missing from their menu.
- **SC-1005** (D5) No page, filter or option of an organisation's history contains the name of a person who was never a
  member there.
- **SC-1006** (A5) A stopped service is shown as Stopped within 2 minutes, and as Working within 1 minute after it runs again.
- **SC-1007** (A6) When the API stops, the screen says so within 2 minutes, and shows no part as Working.
- **SC-1008** (A11) A bot that has stood down is Stopped on the screen, and `/health` gives the same answer as before this
  milestone for the same state.
- **SC-1009** Each rule of FR-1012 is tested for each word it can give, and for the edge of each limit.
- **SC-1010** (A12) Planted group titles, addresses, error texts and tokens appear in 0 health rows, 0 log lines and 0
  screens.
- **SC-1011** (A13) Every write that FR-1025 forbids is refused by the database, as each real login. Audit rows can still be
  neither changed nor deleted by either.
- **SC-1012** (A14) Up, down and up again succeed, and the state after "down" equals `0016`.
- **SC-1013** (A9) 100% of the existing tests pass under FR-1029, and the moderation figures are identical across `0017`.
- **SC-1014** (A8) Both screens read naturally in Arabic, right to left, with no English sentence left in them.
- **SC-1015** The operator completes A1–A8 with no server command, except stopping and starting the services in A5 and A6.

## Assumptions

- The audit log stays small enough to read directly: tens of events a day today. It has no retention rule yet (PF-M6a).
- One API process runs, as today. A second one would write the same rows and do no harm.
- One check asks Telegram who the bot is, as `/health` does. That is about 2,900 small requests a day.

## Dependencies

- PF-M3.1 (revision `0016`), live since 2026-12-23. No open part of it blocks this: T970 (email codes in production) can come
  before or after.
- No new library, container, superuser step or `GRANT`.

## Out of Scope

- **Alerts to the operator** when something stops: PF-M0's outside monitor. This screen is down when the server, the database
  or the panel is.
- Graphs, uptime figures and stored health history; server disk, memory and backups.
- Part (b), after CM-M1: panel controls for features set in `.env`, the Telegram set-up check, audit events for model
  profiles, alert rules, groups and moderators, and the health limits as settings.
- Export of the history, and a retention rule for it (PF-M6a).
- Reading across organisations under row-level security (PF-M5, 017 contract L2).
