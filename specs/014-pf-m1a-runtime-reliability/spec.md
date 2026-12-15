# Feature Specification: PF-M1a — Runtime reliability, part a

**Feature Branch**: `pf-m1a/runtime-reliability` (created by the operator, 2026-12-12)
**Created**: 2026-12-12
**Status**: Draft
**Input**: "Start PF-M1a" (operator, 2026-12-12). The source is the master plan
(`docs/plan/platform/intelligence-platform-master-plan.md`):
- §14.2: tasks PF-M1-E1 and E4–E8, acceptance A5, A6, A7 and A9;
- §4.6 and G22: PF-M1-E9 (CI) and PF-M1-A8 are deferred;
- §6.5: scheduled jobs;
- issues ISS-11, ISS-12, ISS-24 and ISS-33…ISS-35.

## Overview

The stack's only periodic execution today lives inside the Telegram poller. Each poll cycle claims a short Redis lease
and, when it wins, enqueues the three moderation jobs (`app/telegram_main.py:85-88`). When the poller stops, those jobs
stop with it. That happens if the token is absent, the poller stands down after conflicts, or it crashes. Nothing
reports the stop.

Upcoming milestones add periodic work that must not depend on Telegram. The first is PF-M6b's retention engine.

PF-M1a gives the platform:
- a scheduler of its own;
- health signals that make silent failures visible;
- four pieces of hygiene that close known risks before new work builds on them.

It changes no schema and no running behaviour. The moderation jobs stay where they are until PF-M1b.

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - the `ai-scheduler` service and its composition root `app/scheduler_main.py`;
  - new `/health` components and fields;
  - a setting that turns the API documentation pages on;
  - a PHP test-database guard.
- **Amended, each with a dated "Amended by PF-M1a" note beside the superseded clause:**
  - M0's health contract (`specs/001-m0-foundation/contracts/openapi.yaml`): `/health` gains components. The
    existing four components and their rules are unchanged.
  - M0's make-target contract (`specs/001-m0-foundation/contracts/make-targets.md`): `make automation-up` and the
    `n8n` service are removed (ISS-33).
- **Kept exactly:**
  - The moderation tick in the poller (`tick_lease`, `ai:tg:tick:lease`, the three jobs it enqueues). PF-M1b
    (PF-M1-E10) moves it.
  - `drain_pending_updates`'s behaviour (D-TG-64). PF-M1b amends it.
  - Every route, every figure, every panel screen and every existing test.
  - The public surface: nginx still exposes only `GET /health/live` (R-2).

## Clarifications

### Recorded before this specification (master plan, approved 2026-12-08 and 2026-12-11)

- **Scope:** PF-M1-E1, E4, E5, E6, E7 and E8, with acceptance A5, A6, A7 and A9 (§14.2).
- **CI and branch protection are deferred** (§4.6, G22, 2026-12-11). PF-M1-E9 and PF-M1-A8 are out of scope, and
  `make check`, run locally before every pull request, stays the gate.
- **A5 needs PF-M0's monitor.** The external monitoring service is open decision G5. PF-M1a delivers the signal; the
  alerting half of A5 is accepted when PF-M0-E2 exists.

### Engineering calls under PD-29 (recorded here; details in `research.md`)

- **The job registry ships empty in production.** PF-M6b's retention job is its first entry. The registry, lease and
  heartbeat are proved with a test-only job.
- **The scheduler is a required `/health` component.** A dead scheduler turns the overall verdict to `down`, and a
  late job turns it to `degraded`. Both answer HTTP 503.
  - The external monitor then sees one signal, and a deploy whose scheduler fails to start fails its `/health` wait
    (`scripts/prod/deploy.sh:74`).
  - **A job is late** once it has gone one full interval plus a 10-minute grace (`SCHEDULER_LATE_GRACE_S`) without
    a successful dispatch. A deploy stops the scheduler for seconds, and the new holder dispatches any due job on
    its first cycle, so a deploy cannot make a job late (FR-611).
- **The new queue and gateway signals are optional components.** They report numbers and a status, but never change
  the overall verdict. There is no baseline yet for queue age or dead letters (WL figures are deferred), so a
  threshold that pages would be a guess.
- **The API documentation pages are off unless a setting turns them on.** Development enables it in `.env.example`;
  production leaves it unset.
- **The unread `GATEWAY_*` settings are wired, not removed.** They are documented, validated operator settings.
  Their defaults equal today's hard-coded values, so wiring changes nothing until someone changes a value. The
  runtime impact of each one, at its default and when changed, is in `research.md` D-PF-15.
- **`n8n` is removed, not pinned.** No plan uses it (PD-17: workflows are tenant data run in-house). Pinning would
  keep an unused, frequently patched image to maintain.

### Session 2026-12-12 (operator, after the first consistency check)

- **The PHP guard accepts only the exact name `injaz_ai_test`**, not any name containing `_test` (FR-625). It is
  stricter than the Python guard, which stays as it is.
- **Lateness before HTTP 503 is defined:** one full interval plus a 10-minute grace (`SCHEDULER_LATE_GRACE_S`, 600 s)
  without a successful dispatch (FR-611a). It is chosen so that a deploy cannot trip it.
- **The runtime impact of the three `GATEWAY_*` settings is documented** (research D-PF-15, quickstart §2).

## User Scenarios & Testing *(mandatory)*

### User Story 1: periodic work runs without the Telegram poller (P1)

The operator registers a periodic job, later PF-M6b's retention job. It runs on its interval whether or not the
Telegram poller is running, and it never runs twice in one interval, even if two schedulers are started by mistake.

**Why this priority**: PF-M6b depends on it, and it removes a silent single point of failure for every later periodic
job.

**Independent Test**: Register a test job with a short interval. Start the scheduler with `ai-telegram` stopped and
confirm one dispatch per interval. Start a second scheduler and confirm there is still one dispatch per interval. Stop
the first and confirm the second takes over.

**Acceptance Scenarios**:

1. **Given** a job registered every 60 s and `ai-telegram` stopped, **When** the scheduler runs for 10 minutes,
   **Then** the job is enqueued once in each of the 10 intervals.
2. **Given** two scheduler instances running, **When** 30 intervals pass, **Then** each job is enqueued exactly once
   per interval.
3. **Given** the instance holding the lease is killed, **When** the standby instance is running, **Then** it takes
   over within 30 seconds, and no interval is dispatched twice.
4. **Given** the scheduler receives SIGTERM, **When** it exits, **Then** it releases its lease, so a replacement
   started by a deploy takes over at once rather than after the lease expires.
5. **Given** enqueueing one job fails, **When** the next cycle runs, **Then** the other jobs and the heartbeat carry
   on, and the failure is logged with the job's name.

---

### User Story 2: the operator can see when something has stopped (P1)

The operator, or an external monitor, reads one internal endpoint and learns whether:
- the scheduler is alive;
- the poller is polling or has stood down;
- updates are piling up;
- a queue is backing up or dead-lettering;
- a model breaker is open;
- a lane is stuck.

**Why this priority**: Every failure today is silent until someone notices missing alerts or figures. A5's 5-minute
alert depends on this signal.

**Independent Test**: Stop the scheduler and read `/health`. Do the same with a stood-down poller, a queue holding an
old message, a dead-lettered message, an open breaker and a lane held past its limit. Each shows up in the named
component.

**Acceptance Scenarios**:

1. **Given** the scheduler is stopped, **When** 30 seconds pass, **Then** `/health` reports the `scheduler` component
   `down` and the overall status `down` (HTTP 503).
1a. **Given** a registered job whose dispatch keeps failing, **When** one interval plus the grace
    (`SCHEDULER_LATE_GRACE_S`, 10 minutes) has passed since its last successful dispatch, **Then** `scheduler`
    reports `degraded` and names the job. The overall status is `degraded` (HTTP 503).
1b. **Given** the scheduler is restarted, as a deploy does, **When** its replacement starts, **Then** `scheduler`
    reports `ok` within one cycle. No job becomes late, because the claims and last-dispatch times survive in Redis
    and a due job is dispatched on the first cycle.
2. **Given** the poller has stood down, **When** `/health` is read, **Then** `telegram_ingestion` reports it, as it
   does today, and also reports the age of the oldest pending update.
3. **Given** a message waits in a queue, or a message has been dead-lettered, **When** `/health` is read, **Then** the
   `queues` component reports that queue's depth, oldest age and dead-letter count. Its status is `degraded`, and the
   overall verdict is unchanged.
4. **Given** a profile's breaker is open, or a lane has been held longer than its limit, **When** `/health` is read,
   **Then** the `gateway_state` component names the profile or lane and reports `degraded`. The overall verdict is
   unchanged.
5. **Given** any new probe fails or times out, **When** `/health` is read, **Then** that component reports `down` with
   a reason, and the endpoint still answers within its existing time cap.

---

### User Story 3: production exposes nothing it does not need (P2)

**Why this priority**: The interactive API documentation is reachable inside the network in production (ISS-24). It
describes every route to anyone who reaches the service.

**Independent Test**: Start the API with the production configuration and request the three documentation paths.

**Acceptance Scenarios**:

1. **Given** the production configuration, **When** `/docs`, `/redoc` or `/openapi.json` is requested, **Then** the
   answer is 404.
2. **Given** the development configuration with documentation turned on, **When** `/docs` is requested, **Then** it is
   served as today.

---

### User Story 4: settings and logs mean what they say (P2)

**Why this priority**:
- Three gateway settings are accepted, validated and documented, but nothing reads them (ISS-11). An operator who
  changes them changes nothing.
- The log whitelist will need `tenant_id` from PF-M3 on (ISS-12).

**Independent Test**:
- Change each gateway setting in a test and observe the gateway use it.
- Add a Settings field that nothing reads and watch the test fail.
- Log a record with an unlisted extra key and confirm it is absent from the output.

**Acceptance Scenarios**:

1. **Given** `GATEWAY_MAX_RETRIES`, `GATEWAY_RETRY_BASE_S` or `GATEWAY_PROFILE_CACHE_TTL_S` set to a non-default value,
   **When** a gateway is built by a composition root, **Then** it uses that value. The deliberate `max_retries=0` of
   the classifier, the attention judge and the catch-up classifier (`classify_chat`) stays.
2. **Given** a Settings field that no code and no recorded outside consumer reads, **When** the test suite runs,
   **Then** a test fails and names the field.
3. **Given** a log call with `tenant_id`, **When** it is written, **Then** `tenant_id` appears in the JSON line.
4. **Given** a log call with any key outside the whitelist, **When** it is written, **Then** that key is absent.

---

### User Story 5: tests and tooling cannot touch the wrong database (P2)

**Why this priority**:
- The panel's tests are kept off the live database only by configuration (ISS-35). The Python suite has a hard guard
  (`app/infrastructure/test_safety.py`).
- Two composer scripts run `artisan migrate`, which would try DDL from the panel, against Alembic's ownership
  (ISS-34).

**Independent Test**:
- Point the panel's test configuration at any database other than `injaz_ai_test` and run the suite.
- Read the composer scripts.

**Acceptance Scenarios**:

1. **Given** the panel's test database is not exactly `injaz_ai_test`, its host is not local, or it equals the
   runtime database,
   **When** the test suite starts, **Then** it aborts before any test runs, with a message naming the reason.
2. **Given** the correct `injaz_ai_test` configuration, **When** the suite runs, **Then** every test runs as before.
3. **Given** the composer scripts, **When** they are read, **Then** none runs `artisan migrate`.

---

### Edge Cases

- **The scheduler starts before Redis is reachable.** It retries with backoff, writes no heartbeat until it holds
  the lease, and `/health` reports it `down` meanwhile.
- **The lease holder hangs without dying.** Its renewals stop, the lease expires and a standby claims it. A stale
  holder that wakes cannot dispatch, because each dispatch also needs that interval's per-job claim. It cannot
  release or renew the new holder's lease either (compare-and-set, as `hold_poll_lease` does).
- **Clock differences between processes.** Intervals are enforced by Redis key expiry, not by comparing process
  clocks.
- **The registry is empty (production in PF-M1a).** The scheduler still holds the lease and beats. `/health` reports
  zero jobs, not a fault.
- **A job's interval is shorter than the scheduler's cycle.** Startup refuses such a registry entry with a message
  naming the job.
- **Redis is flushed.** The lease and the per-job claims vanish. The scheduler reclaims them on its next cycle, and a
  job may run once early, never twice in one interval. The heartbeat reappears within one heartbeat period.
- **`ai-telegram` has no token.** The poller exits as today, and the scheduler is unaffected.
- **Dead letters already exist in production.** `queues` reports `degraded` from the first read. That is expected and
  does not change the overall verdict.
- **A queue key exists for an unknown queue.** Only the queues the stack declares are reported.

## Requirements *(mandatory)*

### Functional Requirements

**The scheduler (PF-M1-E1)**
- **FR-601** A new long-running service, `ai-scheduler`, runs the composition root `app/scheduler_main.py`.
  - It is defined in `infra/docker-compose.yml` and gets production settings (restart policy, logging, memory limit)
    in `infra/docker-compose.prod.yml`.
  - `make up` and `scripts/prod/deploy.sh` start it with the stack, with no change to either script's steps.
- **FR-602** Only one instance dispatches. It holds a single-holder lease, renewed while it runs and released on
  every exit path, including SIGTERM.
  - Another instance waits and claims the lease when it lapses, within 30 seconds of the holder's death.
  - Release and renewal are compare-and-set on the holder's token.
- **FR-603** The job registry is code. Each entry has a unique name, an interval in seconds and the existing worker
  task it enqueues. It ships with no production entry; PF-M6b adds the first.
- **FR-604** Each registered job is enqueued at most once per interval, whatever the number of scheduler instances.
  It is enqueued at least once per interval while a healthy scheduler runs, within one scheduler cycle of the
  interval boundary.
  **Amended by PF-M6b (2026-12-13)**. [The scheduler amendment](../015-pf-m6b-retention-engine/contracts/scheduler-amendment.md)
  aligns windows to the Unix epoch. A restart sends on the first holder cycle if the window is unclaimed.
  FR-611a is unchanged.
- **FR-605** The scheduler only enqueues. It runs no job body, opens no database connection and writes no domain
  data. Its only store is Redis: the lease, the per-job claims, the heartbeat and the last-dispatch times.
- **FR-606** While it holds the lease, the scheduler writes a heartbeat with a timestamp every cycle. The cycle may
  not exceed 10 seconds (FR-609), so a heartbeat is written at least every 10 seconds.
  It also records each job's last dispatch time.
- **FR-607** A failure to enqueue one job is logged with the job's name and interval, never a payload. It does not
  stop the cycle, the other jobs or the heartbeat.
- **FR-608** The scheduler starts and runs without Telegram credentials and without a model runtime.
- **FR-609** The scheduler's timings are settings with defaults, validated at startup like every other setting:
  the cycle (1–10 s), the lease TTL, the heartbeat staleness and the lateness grace. An invalid value or a registry entry shorter than the cycle stops startup with a
  message naming it.
- **FR-610** The moderation tick is unchanged. The poller still claims `ai:tg:tick:lease` and enqueues the same three
  jobs on the same interval.

**Health signals (PF-M1-E4)**
- **FR-611** `/health` gains a `scheduler` component:
  - heartbeat age, whether a holder exists, the number of registered jobs, and each job's last dispatch age;
  - `down` when there is no heartbeat, it is older than 30 seconds, or its writer no longer holds the lease
    (amended 2026-12-13 after review: SIGTERM releases the lease but leaves the heartbeat, which kept `/health` `ok`
    for up to 30 s after a stop);
  - `degraded` when a job is late;
  - **required**, so it takes part in the overall verdict. Both `down` and `degraded` answer HTTP 503.
- **FR-611a** **A job is late** when either:
  - its last successful dispatch is older than `interval_s + SCHEDULER_LATE_GRACE_S`; or
  - it has never been dispatched and the current holder has held the lease for longer than
    `SCHEDULER_LATE_GRACE_S`.

  The grace defaults to 600 seconds. It must be at least 120 seconds and at least the lease TTL plus one cycle, so a
  lease takeover can never make a job late. The scheduler writes the thresholds it runs with into its heartbeat,
  and `/health` reads them from there, so the two processes cannot disagree.
- **FR-612** `/health` gains a `queues` component. For each declared queue (`default`, `moderation_attention`,
  `moderation_classify`) it reports depth, the age of the oldest waiting message and the dead-letter count.
  - It is optional.
  - It is `degraded` when any dead-letter count is above zero, or when an oldest age exceeds a setting (default 15
    minutes); otherwise `ok`.
- **FR-613** `telegram_ingestion` gains `oldest_pending_update_age_s`. Its existing fields, status rules and
  optional standing are unchanged.
- **FR-614** `/health` gains a `gateway_state` component: the names of profiles whose breaker is open, and each
  lane's current holder age.
  - It is optional.
  - It is `degraded` when a breaker is open, or a lane holder's age exceeds twice `GATEWAY_CALL_TIMEOUT_S`.
- **FR-615** Every new probe runs within the existing per-probe cap (1 s, `health_service.py`). A failure or timeout
  reports that component `down` with a reason and never fails the endpoint.
- **FR-616** New fields carry only counts, ages and the names of queues, jobs, profiles and lanes. They never carry
  message text, chat titles, user identifiers or credentials.
- **FR-617** `/health` stays internal. nginx and the public hostnames are unchanged.
- **FR-618** M0's health contract is amended additively, with a dated note. The existing components, the aggregation
  rule (`aggregate`) and `/health/live` are unchanged.

**API documentation (PF-M1-E5)**
- **FR-619** The documentation pages (`/docs`, `/redoc`, `/openapi.json`) are served only when a setting turns them
  on. The default is off.
  - `.env.example` turns them on for development.
  - `.env.production.example` leaves them off.
- **FR-620** With documentation off, the three paths return 404. Every other route behaves exactly as before.

**Settings (PF-M1-E6)**
- **FR-621** `GATEWAY_MAX_RETRIES`, `GATEWAY_RETRY_BASE_S` and `GATEWAY_PROFILE_CACHE_TTL_S` take effect in every
  gateway and profile registry that a composition root or worker task builds.
  - Their defaults equal today's hard-coded values (2, 0.5 s, 30 s).
  - A component that deliberately overrides a value keeps its override: `classify_message`, `judge_attention` and
    `classify_chat` keep `max_retries=0`.
  - Their runtime impact is documented in `research.md` D-PF-15:
    - at the defaults, nothing changes;
    - in production, only the profile cache applies, and the workers build a registry per call;
    - the retry pair affects only the operator's scripts, whose retries hold the machine-wide model lane.
- **FR-622** A test fails for any Settings field read nowhere: not in `app/` and not by a recorded outside consumer.
  - The outside-consumer list names each field and its reader. For example, `WORKER_PROCESSES` is read by the compose
    command, and `MODERATION_PERCENTILE_MIN_SAMPLES` by the panel.

**Logging (PF-M1-E7)**
- **FR-623** The log whitelist (`app/infrastructure/logging.py`) gains `tenant_id`, and nothing else.
  Amended by PF-M6b (2026-12-13): + retention_class, verdict, row_count (D-PF-34)
- **FR-624** A test proves that an extra key outside the whitelist never reaches the output.

**PHP and tooling (PF-M1-E8)**
- **FR-625** The panel's test run aborts before any test when:
  - its database name is not exactly `injaz_ai_test`;
  - its host is not local; or
  - it equals the runtime database.

  This is stricter than Python's `check_test_database_url`, which accepts any name containing `_test`. The panel
  has one test database, so it gets an exact name.
- **FR-626** The PHP guard's negative cases are tested without connecting to any database.
- **FR-627** The composer scripts `setup` and `post-create-project-cmd` no longer run `artisan migrate`.
- **FR-628** The `n8n` service and `make automation-up` are removed, with a dated note in M0's make-target contract
  and the M0 runbook.

**Compatibility**
- **FR-629** The existing Python and PHP suites pass unchanged, and the figure snapshots are identical (C-1, C-2).
  There is one dated amendment: `tests/integration/test_health_endpoint.py` stubs the three new probes and adds them
  to its expected component set, because it pins the exact component list.
- **FR-630** No schema change and no migration.
- **FR-631** Stopping `ai-scheduler` stops nothing that runs today. Only `/health` changes, reporting it `down`.

### Key Entities

- **Scheduled job**: a registry entry with a name, an interval and the worker task to enqueue. It is code, not data.
- **Scheduler lease**: the single-holder claim that decides which instance dispatches. It lives in Redis, has a TTL
  and is renewed by its holder.
- **Interval claim**: a per-job Redis key that expires after one interval. Holding it means "this interval's
  dispatch is done".
- **Heartbeat**: a Redis key with the holder's timestamp, plus each job's last dispatch time. It is read by `/health`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-601** (A9) Over 30 consecutive intervals with two scheduler instances running, every registered job is
  dispatched exactly once per interval (test).
  **Amended by PF-M6b (2026-12-13)**. [SC-708](../015-pf-m6b-retention-engine/contracts/scheduler-amendment.md)
  checks exactly one dispatch per job in each of 30 consecutive aligned windows with two instances.
- **SC-602** (A9) When the scheduler stops, `/health` reports it `down` within 30 seconds (test).
- **SC-602a** A restarted scheduler reports `ok` within one cycle and makes no job late. A job whose dispatch keeps
  failing reports `degraded` once `interval_s + SCHEDULER_LATE_GRACE_S` has passed (test).
- **SC-603** When the lease holder dies, a standby dispatches the next interval within 30 seconds, with no interval
  dispatched twice (test).
- **SC-604** (A5) A dead scheduler or a stood-down poller is visible in `/health` within 1 minute. With PF-M0's
  monitor in place, the operator is alerted within 5 minutes. That half is accepted with PF-M0-E2.
- **SC-605** (A6) In the production configuration, `/docs`, `/redoc` and `/openapi.json` return 404 (test).
- **SC-606** No Settings field is unread (test).
- **SC-607** A panel test run against any database other than `injaz_ai_test` executes 0 tests and exits non-zero.
- **SC-608** (A7) 100% of the existing Python and PHP tests pass, apart from FR-629's one dated amendment, and the
  figure snapshots are identical.
- **SC-609** `/health` still answers within its existing cap with every new component included.

## Assumptions

- Redis is the right home for the scheduler's state: it is ephemeral and rebuilt on the next cycle (R-1).
- A 30-second detection window is enough for A5's 5 minutes, and the heartbeat period and lease TTL fit inside it.
- The declared queues are those the worker services consume today. PF-M6b's job uses `default`.
- Today's production `.env` holds the example values for the three `GATEWAY_*` settings. The operator confirms the
  three named keys before deploying (quickstart §2). A different value would start taking effect, which is the
  point of FR-621, but it should be a known change. Its effect is described in `research.md` D-PF-15.
- The scheduler's memory need is small (about 128 MB, master §5.3) and fits the host's headroom.

## Dependencies

- **None for building.** PF-M1a is step 1 of the order.
- **For full acceptance:**
  - PF-M0-O2 and PF-M0-E2, the external monitor (G5), for SC-604's alert;
  - PF-M1-O2, the operator's deploy with `scripts/prod/deploy.sh`.

## Out of Scope

- Moving the moderation jobs off the poller, event recovery, the attempt cap and the soak: PF-M1b (E2, E3, E10).
- CI and branch protection (G22).
- Any job body, including the retention engine (PF-M6b).
- Alerting itself: dead-man pings and the monitoring service (PF-M0).
- Operator-editable schedules: the registry is code.
- Exposing any health detail publicly.
