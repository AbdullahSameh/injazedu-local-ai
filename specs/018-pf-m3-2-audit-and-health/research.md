# Research: PF-M3.2 (a) — Audit history and system health in the panel

**Date**: 2026-12-24 · **Spec**: [spec.md](spec.md) · **Decisions**: D-PF-83…D-PF-95, continuing 017's
D-PF-61…D-PF-82. **Findings**: F42–F50, continuing 017's F28–F41. F50 was found during the implementation.

Read in our code and in the installed packages (Dramatiq 2.2.1, Filament 5.10.3) on 2026-12-23 and 2026-12-24. F46 was tried
on `injaz_ai_test` in a transaction that was rolled back.

## 1. Findings

### F42 — `/health` calls a bot that stopped itself "ok"

- `ingestion_probe.check()` returns `ok` whenever Telegram accepts the token. `stood_down` and `seconds_since_last_poll` are
  fields inside, and nothing judges them (`ingestion_probe.py:235-247`). 014's contract §4 leaves that to the outside monitor.
- A missing token is `ok` too, on purpose (G6): `/health` must not fail for a system without a bot.

### F43 — A worker does not say what it serves, and Dramatiq tells it only after the heartbeat has started

- The heartbeat payload is `{"pid", "host", "ts"}`. The probe is satisfied by any one key.
- Dramatiq calls `after_process_boot(broker)` first, which starts our heartbeat thread. It creates the worker later, and
  then calls `after_worker_boot(broker, worker)` (`cli.py:444-460`, `worker.py:116`). `worker.consumer_whitelist` is the
  set given by `--queues`, or `None` for all queues.
- So the first beat cannot name the queues and the next one, at most 5 seconds later, can. This settles the plan's ⚠ on E3:
  no name in compose is needed.

### F44 — One of our models is silently limited to the open organisation

- Filament adds a global scope to the model of each resource that belongs to an organisation: here `TenantMembership` and
  `TenantRole` (`BelongsToTenant.php:128-157`). It applies to every query of that model while an organisation is open.
- On a Platform screen, role names of other organisations would therefore be missing without any error. The lookup must remove
  the scope.
- `AuditEvent` has no resource, so it has **no** scope. An organisation's history must filter by itself, and forgetting it
  would show everything.

### F45 — A filter can reveal who "Platform" is

D5 hides the name of a super admin who is not a member. If the Person filter accepted any id, sending ids one by one would
show which one has events. The filter must refuse a person who has no membership there.

### F46 — The draft revision works as each real role

Tried as `ai_migrator`, which owns the tables and whose default ACL applies:
- the privilege table of `data-model.md` §3 holds; `ai_app` was refused DELETE, and `ai_control` UPDATE;
- the upsert, sent again 30 seconds later, kept `since` for an unchanged part and moved it for a changed one;
- an organisation created afterwards had `audit.view` in its Admin role, through `0016`'s trigger.

A table created by the `postgres` superuser gets no default privileges at all. Tests must migrate as they already do, as
`ai_migrator`.

### F47 — The existing tests never start a FastAPI lifespan

The tests call the app through httpx's `ASGITransport`, which does not run lifespan events. A recorder started there runs
only in the real server, so no existing test begins to write.

### F48 — The probes have a 1-second cap, and the model probe has its own

- `run_health_check` caps each probe at 1 s. `model_runtime` also gives its HTTP call 1 s.
- `/health` runs on demand, so one slow answer there does no lasting harm. A recorder that runs 2,880 times a day would
  turn each slow answer into a false "Stopped" and a false "since".

### F49 — Accounts are created in three places

`CreateUser` (Users), `MembershipService::addMember` (Members) and `SeedAdmin` (the server command). Name and email change
in two: `EditUser` and `SeedAdmin`. The last one also sets a password with no event. Python creates no account.

### F50 — After a Redis restart, a running worker looked stopped until it was restarted

- `HeartbeatMiddleware._beat` had no guard. The first refused Redis connection ended the heartbeat thread, while Dramatiq
  itself reconnected and went on working. Tried in development: after Redis came back, no heartbeat returned.
- So `/health` answered 503, and System health would have said "Stopped", for a worker that works. The bug is as old as the
  heartbeat; this milestone would have shown it to people.
- **Fixed in T1013:** the thread notes the error's type name in the log and tries again 5 seconds later
  (`test_the_beat_goes_on_after_redis_was_away`).

## 2. Decisions

### D-PF-83 — The API writes, the panel reads one table (D2)

- **Chosen:** a loop in `ai-api`, started by the app's lifespan, writes `system_health`. This amends PD-13, which gives
  periodic *work* to the scheduler. A recorder must not depend on what it watches.
- **Rejected:** a scheduled job (it stops with the worker, the scheduler or Redis), the panel calling the API (PD-06), and
  the panel reading Redis (two copies of the limits). The plan's §4 compares them.

### D-PF-84 — `/health` and the recorder share one list of probes

- The list moves from `app/api/v1/health.py` to `app/application/health_probes.py::build_probes(state)`. Both callers use
  it, so a later probe reaches both.
- `/health` keeps its 1 s cap, its order, its status rule and its payload. `_optional_probes` stays importable from where
  it is.
- `ComponentReport` gains no field: a new one would appear in `/health`'s answer. The queues served by live workers are
  read by a separate function, `probes/worker.py::processes_by_queue`, for the recorder only.

### D-PF-85 — The rules are one pure function

`app/application/health_parts.py::judge(report, processes_by_queue, limits)` returns a verdict per part: a state and
notes. It reads no clock, no database and no Redis, so every row of the contract's table is a unit test. The panel
receives the word, never the inputs.

### D-PF-86 — Worse after two checks, better after one (EC-1)

- `settle(shown, previous, now)` is a second pure function. A worse state is shown when the check before it was worse too,
  and then as the milder of the two.
- `unknown` ranks between working and attention: it is no proof of a problem, and it must keep the top line from saying
  Working (EC-2, the operator's change of 2026-12-24). Turning unknown always takes two rounds, from stopped as well.
  Otherwise a stopped classifier would say Unknown because of Redis, one round before Redis itself says Stopped.
- The recorder keeps the previous states in memory only. After a restart the first check is shown as it is.
- The first check runs one interval after start. During a deploy everything restarts together, and an immediate check
  would record workers that are still starting as Stopped.
- The recorder's cap is 5 s per probe, and it passes the same to the model probe (F48).
- **Timing at 30 s:** heartbeat life 15 s + two checks 60 s + screen refresh 15 s = 90 s at most, inside the 2 minutes of
  SC-1006.

### D-PF-87 — The report carries its own expiry

The panel does not know the API's interval, so each row says until when it counts (`fresh_until`), three intervals ahead. The
scheduler's heartbeat uses the same idea (014 D-PF-05). The comparison uses the database's clock.

### D-PF-88 — Notes are codes with numbers

- A note is `{"code": …}` plus whole numbers, and at most a `queue` or a `job` name. A name must match `^[a-z_]{1,40}$`.
  The writer refuses anything else, so a title, an address or an error text cannot be stored by accident.
- `bot_not_admin_in` is reduced to its length.
- The panel turns each code into a sentence. A PHP test reads the codes from the Python file, as `OldAddressesTest`
  already reads `alert_render.py`, and fails when one has no sentence.
- The model's name is not stored. The panel reads the active profile itself.

### D-PF-89 — The heartbeat names the queues from the second beat (F43)

- `HeartbeatMiddleware.after_worker_boot` keeps the list, and every later beat carries it. A `None` whitelist means every
  declared queue.
- A heartbeat without the list counts for `/health` and not for a part. So a process that boots but never starts its
  worker is not shown as Working.

### D-PF-90 — One definition for each kind of event

- `App\Support\AuditSentence` holds, for each action, its group and its sentence. The table column, the Kind filter and
  the test read it.
- `AuditSentence` never prints metadata. It takes the keys it knows, and looks each id up.
- **The test (SC-1002)** compares `Audit::actions()` with the definitions in both directions, renders each with every
  metadata variant, and has a planted action.
- **Rejected:** a label column in the database, and one list of keys shown to the user.

### D-PF-91 — Names are read once per page

- `App\Support\AuditNames` takes the page's events, collects the ids, and makes at most one query each for people, roles and
  organisations. Permission labels come from the `Permission` enum and the language file.
- Role names are read without Filament's scope (F44): on the Platform screen for every organisation, and in an
  organisation's history for that organisation only.
- For an organisation, `AuditNames` also reads which of these people have a membership row there, active or ended. Anyone
  else is "Platform" (FR-1006). It asks nothing about the super admin mark, so a mark removed later changes nothing.
- Names are wrapped in Unicode isolates (U+2068, U+2069), so an Arabic name inside an English sentence, and the reverse,
  keep the sentence's order. Filament escapes the text as usual.

### D-PF-92 — The organisation filter is written in the query, and in one place

- `AuditEvent::scopeForOrganisation($tenant)` is the only way the organisation's screen reads events, and its test covers two
  organisations and forged updates (F44).
- The Person filter first checks that the id has a membership row there. If not, the query matches nothing (F45).
- **Rejected:** a Filament resource for `AuditEvent`. It would bring create, edit and delete routes to forbid, and its
  scope would hide other organisations on the Platform screen.

### D-PF-93 — Screens

| Class (`app/Filament/Pages`) | Address after the organisation | Group, sort | Who |
|---|---|---|---|
| `AuditHistory` | `/audit-history` | Organisation, 93 | `audit.view` |
| `SystemHealth` | `/system-health` | Platform, 108 | super admin |
| `SystemAuditHistory` | `/system-audit-history` | Platform, 109 | super admin |

- They are pages with a table, like Alerts. The two histories share `App\Filament\Support\AuditTable::configure()`.
- `SystemHealth` reads through a read-only model, `SystemHealthPart`, that refuses every write, like `Alert`. The table's
  15-second polling refreshes the whole page, top line included.
- 25 events per page. The order is newest first: by `id` on the Platform screen, and by `occurred_at`, `id` in an
  organisation, which `ix_audit_tenant_time` serves.
- These pages have no figure before this milestone, so `PanelQueryBudgetTest` gets a fixed number for each, measured once
  built, and the check that it does not grow with the rows.

### D-PF-94 — Account events come from one place

`App\Services\AccountAudit` has `created($user, $actor)` and `updated($user, $actor, $before)`. The four writers of F49
call it inside their transaction. A model observer was rejected: it does not know who acts from the command, and test
factories would write events.

### D-PF-95 — Tests and allowed amendments

- An existing test changes only for one of these (FR-1029), with "Amended by PF-M3.2 (2026-12-24)": the count or list of
  permissions (21 → 22), screens, platform tables or audit actions, and the events an existing route now also writes.
- `test_figure_snapshot_0017.py` compares the moderation figures across `0017`, as each revision's test did.
- A test that needs the recorder calls one round directly. No test waits for a loop.

## 3. Risks

| Risk | Answer |
|---|---|
| An organisation sees another's events | One scope (D-PF-92); a test with two organisations; the leakage suite |
| The screen says Working when it is not | Rules tested per row; `fresh_until`; A5 and A6 by hand |
| The recorder slows or breaks the API | One round every 30 s, each probe capped, every error caught and logged by kind; the test makes the database refuse it |
| A false Stopped at night | Two checks in a row; the 5 s cap |
| Personal data reaches the health table | Notes accept codes and numbers only, with planted cases |
| A later event has no sentence | The build fails, and names it |

## 4. Implementation record

### 4.1 Baseline (T1001, 2026-12-24, before any change)

- `make check` on `pf-m3.2/audit-and-health` at `51365f4` plus this milestone's documents: all checks passed.
  - Python: 2243 passed, 9 skipped, 2 deselected.
  - PHP: 703 tests, 11,630 assertions.
- `/health` in development answers 200 with `status: ok`, and these keys:
  - top level: `status`, `checked_at`, `duration_ms`, `components`;
  - components, in order: `database`, `broker`, `worker`, `scheduler`, `model_runtime`, `queues`, `gateway_state`,
    `telegram_ingestion`;
  - every component: `status`, `required`, `latency_ms`, `detail`, `gateway`, `ingestion`, `scheduler`, `queues`,
    `gateway_state`.
- `queues` is `degraded` in development, because old failed tasks are kept there (3 on `default`, 167 on
  `moderation_classify`). System health will therefore show "Needs attention" for the queues.

### 4.2 The gate (T1034, 2026-12-24)

`make check`: all checks passed.

| | Baseline (T1001) | Now |
|---|---|---|
| Python | 2243 passed, 9 skipped, 2 deselected | 2355 passed, 9 skipped, 2 deselected |
| PHP | 703 tests, 11,630 assertions | 775 tests, 13,463 assertions |

- **Queries per page** (T1031), measured on the same day with the code before and after this milestone: the ten existing
  screens are identical (10 to 31). The new ones cost 11 (System health), 16 (Platform › Audit history) and 17 (an
  organisation's Audit history), the same with more events, people and roles.
- **Beyond the task list:** F50's fix, and `HEALTH_RECORD_INTERVAL_S` in `.env.production.example`, where the other health
  settings are.

### 4.3 Development smoke (T1035, 2026-12-25)

Development is at `0017` on the images built after the green gate. No code has changed since that gate. The operator did
quickstart §0, worked through §1 and approved it. The agent ran steps 6, 7, 10 and 11, and stopped the two services with the
operator's agreement. Times are UTC.

| Step | Check | Result | By |
|---|---|---|---|
| 1 | A1: a role change is in the Platform history | approved; events 86 and 87 | operator |
| 2, 3 | A2, A3: the owner sees one organisation only; a moderator is refused | approved | operator |
| 4 | A4: an email change is recorded without an address | approved; events 92 and 93 hold only `{"name": false, "email": true}` | operator |
| 5 | A super admin's act reads "Platform" to the organisation | approved; events 100, 101 and 104 are such acts | operator |
| 6 | A5: `ai-classifier` stopped at 00:12:07 | "Stopped" after 64 s (limit 2 min), Worker still "Working"; "Working" again 26 s after the start (limit 1 min) | agent |
| 7 | A6: `ai-api` stopped at 00:13:53 | after 77 s "No report since 2026-12-25 03:13" (Riyadh time) and no part listed; all eight parts back 32 s after the start | agent |
| 8, 9 | A7, A8: an owner is refused; both screens in Arabic | approved | operator |
| 10 | `/health` answers as before | 200 and `ok`, with the same keys and component statuses as before the smoke; still 200 while the classifier was stopped | agent |
| 11 | What `system_health` stores | eight rows of codes, numbers, and queue and job names; no title, person's name, address or error text | agent |
| 12 | `make check` | green, §4.2 | agent |

- For steps 6 and 7 the agent read the real page as text in the `ai-control` container, in English and Arabic. This wrote no
  audit event.
- **`since` survives a restart of `ai-api`:** all eight parts kept the time they had before the stop.
- **Restored:** both services run again, and nothing was changed in `.env`.
- **Found, not from this milestone: the Python suite puts tasks in development's Redis.** `scripts/check.sh` uses database 0
  of the development Redis, so the development workers take the tests' tasks and fail on rows that exist only in
  `injaz_ai_test`. The failed tasks on `moderation_classify` rose from 167 to 668: three full runs on 2026-12-24, 167 each,
  all `NoResultFound`. This is why Queues says "Needs attention". They leave after seven days. Not fixed here.

### 4.4 Deploy (T1036, 2026-12-25)

The operator committed (`63f4808`), merged PR #30 as `681ab83` and deployed it alone. The agent then checked production,
read-only. Times are UTC.

| Check | Result |
|---|---|
| Deployed version | `681ab83`; before it, `93f0f5f` |
| Dump before the migration | `injaz_ai-20261225T121240Z-before-93f0f5f6f153.dump`, 6,965,620 bytes |
| Revision | `0017` |
| Services | restarted at 12:16; all up, and no error line in the Python services' logs since |
| `/health` | `ok`, and `ok` for every component |
| `system_health` | first report at 12:17:25; 8 rows, one check time, all fresh, all `working` |
| Roles with `audit.view` | `injazedu`, Admin only (the Owner holds every permission without a row) |

- **Moderation figures:** not compared in production. `0017` changes none of their views, and `test_figure_snapshot_0017.py`
  guards them.
- **Super admin, after the deploy, at the operator's request:** the operator's own account is now the only super admin and has
  no role in an organisation. The other account lost the mark through `app:super-admin … --remove` (audit event 9, recorded as
  the system because a command did it). It was already the only Owner of `injazedu`, and still is.

### 4.5 Production checks (T1037, 2026-12-25)

The operator reports all six checks good. The agent then read production's audit events and account rows, read-only. Opening
or being refused a page leaves no event, so for those checks the operator's word is the evidence.

| Check | Operator | What production shows |
|---|---|---|
| A1: a role change is in the Platform history | good | events 12 and 13: one member's role changed and changed back, by the super admin |
| A2: the owner sees `injazedu` only | good | the owner signed in after the deploy (event 14) |
| A3: a moderator is refused | good | no moderator sign-in is recorded since the deploy, so not confirmed from the data |
| A4: an email change is recorded without an address | good | events 17 and 18: one account's email changed and changed back, by the super admin. They hold only `{"name": false, "email": true}` |
| A7: an owner who is not a super admin is refused System health | good | the owner has had no super admin mark since event 9 |
| A8: both screens in Arabic | good | the super admin signed in after the deploy (event 10) |

At the time of the check `/health` was `ok`, all eight parts were `working`, and every member had the role they had before.
