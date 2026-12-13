# Research: PF-M1a — Runtime reliability, part a

**Date**: 2026-12-12 · **Spec**: [spec.md](spec.md) · **Decisions**: D-PF-01…D-PF-21 (a new series for the platform
track; grep-checked, no collision).

## §0. Facts read from the code (2026-12-12)

| # | Fact | Evidence |
|---|---|---|
| F1 | The only periodic execution is the poller's tick: `tick_lease` (`SET ai:tg:tick:lease 1 EX interval NX`) once per poll iteration, and the winner enqueues three jobs | `app/telegram_main.py:85-88`, `app/application/moderation/ingest.py:141-150` |
| F2 | The poller already holds a single-holder lease with compare-and-set renew and release, and handles SIGTERM because Python as PID 1 ignores it (lesson of 2026-10-21) | `ingest.py:63-138`, `telegram_main.py:208-227` |
| F3 | `/health` runs probes concurrently with a 1 s cap each; the verdict is `ok` only if every required component is `ok`; HTTP 200 only on `ok` | `app/application/health_service.py`, `app/api/v1/health.py` |
| F4 | `scripts/prod/deploy.sh` waits up to 180 s for `/health` to answer 200 | `scripts/prod/deploy.sh:74` |
| F5 | The worker heartbeat is a Redis key per process with a TTL; the probe only checks that one exists | `app/infrastructure/queue.py`, `app/application/probes/worker.py` |
| F6 | Dramatiq 2.2.1's Redis layout: waiting IDs in the list `dramatiq:{q}`, bodies in the hash `dramatiq:{q}.msgs`, delayed messages in the queue `{q}.DQ`, dead letters in the sorted set `dramatiq:{q}.XQ` (kept 7 days) | `.venv/…/dramatiq/brokers/redis/dispatch.lua:24-71, 134-209` |
| F7 | Breaker state: `ai:gw:breaker:{profile_id}:open_until` exists while open. Lane state: `ai:gw:lane:{name}:lease` holds the holder token with a TTL; nothing records when it was acquired | `app/application/gateway/breaker.py:49-70`, `lanes.py:75-125` |
| F8 | Unread settings: `GATEWAY_MAX_RETRIES`, `GATEWAY_RETRY_BASE_S`, `GATEWAY_PROFILE_CACHE_TTL_S`. Read outside Python only: `API_PORT` (compose, Makefile), `WORKER_PROCESSES` and `WORKER_THREADS` (the compose command), `MODERATION_PERCENTILE_MIN_SAMPLES` and `MODERATION_INCIDENT_MAX_AGE_S` (the panel) | grep of `app/`, `infra/`, `apps/ai-control/` |
| F9 | The only production gateways, `classify_message` and `judge_attention`, pass `max_retries=0` (TG-M5 Finding 6). Bare `Gateway(registry)` exists only in scripts. `ProfileRegistry` is built at nine sites with the default `ttl_s=30` | `grep -rn 'Gateway(\|ProfileRegistry(' app` |
| F10 | FastAPI is built with its defaults: `/docs`, `/redoc` and `/openapi.json` are on | `app/main.py:39` |
| F11 | PHPUnit boots with `vendor/autoload.php`; the test database comes from `.env.testing` only. `check.sh` runs `--testsuite=Feature` | `apps/ai-control/phpunit.xml`, `scripts/check.sh:145` |
| F12 | `composer.json` runs `artisan migrate` in `setup` and `post-create-project-cmd` | `apps/ai-control/composer.json:40, 66` |
| F13 | `n8n` (`n8nio/n8n:latest`) is behind the `automation` profile and started only by `make automation-up` | `infra/docker-compose.yml:234-238`, `Makefile:163-164` |
| F14 | `test_health_endpoint.py` pins the exact component set; the ingestion test checks that fields are present, not that the set is exact | `tests/integration/test_health_endpoint.py:21`, `tests/moderation/ingest/test_health_block.py:58-98` |
| F15 | `telegram_updates.received_at` exists and a partial pending index exists (`ix_telegram_updates_pending`) | `app/infrastructure/models_moderation.py:18-46` |

## §1. Decisions

### D-PF-01 — A separate, Redis-only, enqueue-only scheduler process
- **Decision**: `ai-scheduler` runs `app/scheduler_main.py`. It holds a lease, writes a heartbeat and enqueues
  registered jobs. It runs no job body and opens no database connection.
- **Rationale**:
  - It extends the pattern already proved by `tick_lease` (F1), with no new dependency.
  - It is independent of Telegram.
  - The worker stays the only place where work runs (master §5.3).
- **Alternatives**:
  - APScheduler, `periodiq` or `dramatiq-crontab`: a new dependency for what fits in one small module.
  - Host cron: outside the stack, invisible to `/health`, and different between development and production.
  - Keeping the work in the poller: that is the problem.

### D-PF-02 — Two levels of exclusion: a holder lease and per-job interval claims
- **Decision**:
  - **The holder lease** `ai:scheduler:lease`: `SET NX PX`, renewed each cycle by compare-and-`PEXPIRE`, released by
    compare-and-`DEL`. These are the same scripts as the poll lease (F2).
  - **The per-job claim** `ai:scheduler:job:{name}:claim`: `SET NX PX interval_ms`. Holding it means this
    interval's dispatch is taken.
- **Rationale**:
  - The lease makes one instance the dispatcher and the only heartbeat writer, with explicit standbys.
  - The claim guarantees at most one dispatch per interval, even when a hung holder wakes after its lease expired.
    A stale holder can neither win a claim that is still held nor touch the new holder's lease.
- **Alternatives**:
  - Claims only (the `tick_lease` model): correct for dispatch, but two instances would both write heartbeats and
    the health signal would blur.
  - The lease only: a holder that hangs past its TTL and wakes could dispatch an interval twice.

### D-PF-03 — Timings
- **Decision**:

  | Setting | Default | Meaning |
  |---|---|---|
  | `SCHEDULER_CYCLE_S` | 5 | Loop period: renew the lease, check claims, write the heartbeat |
  | `SCHEDULER_LEASE_TTL_S` | 20 | Holder lease TTL; a standby takes over within TTL + one cycle (≤ 25 s) |
  | `SCHEDULER_HEARTBEAT_STALE_S` | 30 | Heartbeat key TTL; `/health` reports `down` past it |
  | `SCHEDULER_LATE_GRACE_S` | 600 | A job is late after `interval_s` plus this grace (FR-611a) |

  Startup validation:
  - 1 ≤ cycle ≤ 10 (FR-606);
  - lease TTL ≥ 3 × cycle;
  - stale ≥ lease TTL;
  - grace ≥ max(120, lease TTL + cycle);
  - each job's interval ≥ cycle;
  - job names unique.

  A failure exits with a message naming the setting or job (FR-609).
- **Rationale**: These meet FR-602 (takeover within 30 s), FR-606 (a heartbeat at least every 10 s) and SC-602
  (`down` within 30 s).
- **Alternatives**: A separate renewal watchdog task, as in `hold_poll_lease`. The cycle already runs every 5 s, so a
  second task adds a race for no gain.

### D-PF-04 — Claim, then send; release the claim if the send fails
- **Decision**:
  - Each cycle, for each due job, the holder claims, then calls the job's `send()`.
  - If the send raises, it deletes its own claim (compare-and-`DEL` on its token), logs, and lets the next cycle
    retry.
  - A successful send records `last_dispatch_ts`.
- **Rationale**: At most one successful dispatch per interval, and a transient Redis or broker failure costs one cycle,
  not the whole interval. The gap between dispatches is between `interval_s` and `interval_s + cycle_s`.
- **Alternatives**: Keep the claim on failure. That loses the interval, which matters for a daily job.

### D-PF-05 — Heartbeat and last-dispatch layout
- **Decision**:
  - The heartbeat is `ai:scheduler:heartbeat`, a JSON value with `ts`, `holder`, `holder_since`, `host`, `pid`,
    `cycle_s`, `stale_s`, `late_grace_s` and `jobs: {name: interval_s}`. It is written with
    `EX SCHEDULER_HEARTBEAT_STALE_S` on every cycle while holding the lease.
  - The thresholds travel in the heartbeat, so `/health` uses exactly the values the scheduler runs with, and
    `ai-api` needs no `SCHEDULER_*` setting.
  - Last dispatches are in the hash `ai:scheduler:last_dispatch`: field = job name, value = epoch seconds. It has no
    TTL, so a new holder after a takeover keeps the history.
- **Rationale**: `ai-api` reads both without importing the registry, which lives in a composition root (D-PF-06).
- **Alternatives**: Storing last dispatches inside the heartbeat, which loses them on takeover.

### D-PF-06 — The registry is assembled in the composition root
- **Decision**:
  - `app/application/scheduling/` holds the generic types and logic: `JobSpec(name, interval_s, send)`, registry
    validation, the lease and claim helpers, and one cycle.
  - `app/scheduler_main.py` builds the registry. In PF-M1a it is an empty tuple.
- **Rationale**:
  - PF-M1b's entries will reference moderation actors. Only a composition root may import moderation from outside
    it (`check.sh`, the reverse boundary).
  - Tests pass a test job with a fake `send`.
- **Alternatives**: A registry module inside `app/application`. It would breach the boundary in PF-M1b.

### D-PF-07 — Shutdown, Redis outages and logs
- **Decision**:
  - **SIGTERM**: cancels the loop; `finally` releases the lease. The same handling as `telegram_main.py:208-227`,
    copied rather than extracted, because extracting it would be an unrelated refactor of a live module
    (constitution V).
  - **A Redis error in a cycle**: logged, then the scheduler sleeps one cycle, backing off up to 30 s. The process
    never exits on it. The production restart policy is `unless-stopped`.
  - **Log lines**: carry `actor` = the job name (already whitelisted), never a payload.

### D-PF-08 — Compose
- **Decision**:
  - `infra/docker-compose.yml` gains an `ai-scheduler` service:
    - `build: ../apps/ai-api`, `command: ["python", "-m", "app.scheduler_main"]`;
    - environment: `DATABASE_URL` (required by `Settings` validation but never connected), `REDIS_URL`,
      `LOG_LEVEL` and the three `SCHEDULER_*` settings;
    - `mem_limit: 128m`, `depends_on: redis (service_healthy)`.
  - `infra/docker-compose.prod.yml` adds `restart: unless-stopped` and `logging: *logging`.
- **Rationale**:
  - `make up` (`up -d --build`) and `deploy.sh` (`up -d --remove-orphans`) start it with no script change (FR-601).
  - 128 MB fits within master §5.3's budget.

### D-PF-09 — `/health`: `scheduler` is required; `queues` and `gateway_state` are optional
- **Decision**:
  - `scheduler` (required):
    - `down` when the heartbeat key is absent or its `ts` is older than `stale_s`;
    - `degraded` when a job is late (FR-611a): its last successful dispatch is older than
      `interval_s + late_grace_s`, or it has never been dispatched and `now − holder_since > late_grace_s`;
    - otherwise `ok`.
  - **Why this threshold avoids false deploy failures:**
    - A deploy stops the scheduler for seconds: `deploy.sh` builds first, then recreates the containers.
    - The claims and the `last_dispatch` hash survive in Redis.
    - The new holder writes its heartbeat and dispatches any due job on its first cycle (≤ 5 s).
    - So `degraded` needs a job to have failed to dispatch for 10 minutes beyond its interval, which is a real
      fault: the broker is unreachable, or the job's `send` keeps raising.
    - `deploy.sh` waits up to 180 s for HTTP 200, far longer than a healthy scheduler needs to report `ok`.
  - **Rejected thresholds:**
    - `2 × interval_s + cycle_s`: for a daily job, nobody learns of a missed run for two days; for a 30-second job,
      a one-minute broker hiccup would page.
    - Staying `ok` on lateness: a scheduler that beats but never dispatches would look healthy.
  - `queues` and `gateway_state` (optional): `degraded` on their conditions (FR-612, FR-614), never part of the
    verdict.
- **Rationale**:
  - **A required scheduler gives the external monitor one signal (overall 503), and a scheduler that fails to start
    fails the deploy (F4).** That is intended.
  - Queue age and dead letters have no baseline (WL deferred), so paging on them would be a guess.
- **Amendment**: M0's FR-007 lists `model_runtime` and `telegram_ingestion` as never affecting the verdict. That stays
  true. `scheduler` is a new required component, recorded with a dated note in `specs/001-…/contracts/openapi.yaml`.
- **Alternatives**: An optional scheduler. A dead scheduler would then stay green overall and the monitor would need a
  per-component rule.

- **Amendment (2026-12-13, review)**: the probe also reads `ai:scheduler:lease` and reports `down` unless it equals
  the heartbeat's `holder`. Without it, the "fails the deploy" claim above did not hold: SIGTERM releases the lease
  but leaves the heartbeat for up to `stale_s`, so `deploy.sh`'s first HTTP 200 could come from the old instance's
  heartbeat while the new scheduler never started (§3 step 3 measured 27 s of `ok` after a stop). The cost: a
  handover to a standby shows `down` for up to one cycle.

### D-PF-10 — Queue signals read Dramatiq's layout, pinned by a contract test
- **Decision**: For each queue in `DECLARED_QUEUES = ("default", "moderation_attention", "moderation_classify")`
  (a new constant in `app/infrastructure/queue.py`), the probe reads:

  | Signal | Redis call |
  |---|---|
  | `waiting` | `LLEN dramatiq:{q}` |
  | `delayed` | `LLEN dramatiq:{q}.DQ` |
  | `oldest_waiting_age_s` | `LINDEX dramatiq:{q} 0` → `HGET dramatiq:{q}.msgs id` → `message_timestamp` |
  | `dead_letters` | `ZCARD dramatiq:{q}.XQ` |

  Everything runs in one pipeline. Two tests guard it:
  - **A contract test** enqueues a real message through a `RedisBroker` with a test namespace, dead-letters one, and
    checks the probe's numbers. A Dramatiq upgrade that changes the layout fails it.
  - **A drift test** imports `app.workers.main` and asserts that every declared actor queue is in `DECLARED_QUEUES`.
- **Rationale**: Dramatiq exposes no queue-depth API for the Redis broker. The layout is stable in 2.x and now
  pinned.
- **Alternatives**:
  - Counting `.msgs` with `HLEN`: it includes in-flight messages, so waiting would read high.
  - A Dramatiq middleware writing counters: more moving parts, and blind to messages stuck before it runs.

### D-PF-11 — Gateway state: open breakers by name; lane holder age from a sibling key
- **Decision**:
  - **Breakers**: `SCAN ai:gw:breaker:*:open_until`; the profile ids are mapped to names with one
    `SELECT id, name FROM model_profiles WHERE id = ANY(:ids)`.
  - **Lanes**: `Lane.acquire` writes `ai:gw:lane:{name}:since` = `"{token}|{epoch_ms}"` with the lease's `PX` right
    after a successful claim, and `_renew` extends it with `PEXPIRE`. Release does not touch it, and it expires within
    one lease TTL. The probe trusts it only when its token equals the current lease value, so a leftover key is
    ignored.
  - `degraded` when any breaker is open, or a lane's age exceeds `2 × GATEWAY_CALL_TIMEOUT_S`. A held lane without a
    matching `since` key (a holder from before the deploy) reports `age_s: null`.
- **Rationale**:
  - The lease records no acquisition time (F7).
  - Changing the stored token would break callers and tests that compare it.
  - The sibling key leaves M1's Lua scripts and lease semantics untouched.
- **Alternatives**: Encoding the time into the token, which changes the token's value; a Lua change to release, which
  touches M1's scripts for a health signal.

- **Amendment (2026-12-13, review)**: the `since` write is an `await` between winning the lease and `hold`'s
  `finally`. If the caller is cancelled there, `acquire` now releases the lease before re-raising, so the lane is not
  left held until its TTL (M1 FR-034).

### D-PF-12 — Telegram: the oldest pending update
- **Decision**: The existing pending count query gains `min(received_at)`. That is the same predicate and the same
  partial index (F15). It is exposed as `oldest_pending_update_age_s` (null when there is none).

### D-PF-13 — API documentation off by default
- **Decision**:
  - The setting is `API_DOCS_ENABLED: bool = False`. When it is false, `FastAPI(docs_url=None, redoc_url=None,
    openapi_url=None)`.
  - `.env.example` sets `true`; `.env.production.example` sets `false`.
  - Compose passes `API_DOCS_ENABLED: ${API_DOCS_ENABLED:-false}` to `ai-api`.
- **Rationale**: Off unless asked for: a forgotten setting fails closed (ISS-24).

### D-PF-14 — The settings audit test
- **Decision**: `tests/unit/test_settings_read.py` checks every `Settings.model_fields` name:
  - it must appear as an attribute read in `app/` outside `config.py`; or
  - it must be in `OUTSIDE_CONSUMERS`, a dict of field → (file, reason), and its env alias must appear in that named
    file.

  The dict:

  | Field | Consumer |
  |---|---|
  | `api_port` | `infra/docker-compose.yml` |
  | `worker_processes`, `worker_threads` | `infra/docker-compose.yml` (the worker command) |
  | `moderation_percentile_min_samples` | `apps/ai-control/config/moderation.php` |
  | `moderation_incident_max_age_s` | `apps/ai-control/config/moderation.php` |

- **Rationale**: It catches the next unread setting (ISS-11), and the list cannot drift silently.

### D-PF-15 — Wiring the three `GATEWAY_*` settings, and their runtime impact
- **Decision**:
  - Every `ProfileRegistry(...)` site passes `ttl_s=settings.gateway_profile_cache_ttl_s` (the nine sites, F9).
  - Every bare `Gateway(registry)` site passes `max_retries=settings.gateway_max_retries` and
    `retry_base_s=settings.gateway_retry_base_s`. The sites are `smoke_llm`, `smoke_moderation`,
    `smoke_attention`, `bench_embed` and `qualification`.
  - `classify_message`, `judge_attention` and `classify_chat` keep `max_retries=0`.
  - The `.env` examples gain a comment saying which gateways each setting affects.
- **Rationale**: The defaults equal the hard-coded values (2, 0.5, 30), so nothing changes until an operator changes a
  value. The quickstart has the operator confirm production's three keys before deploying.
- **Runtime impact** (from `gateway.py:339-380`, `registry.py:36-70` and the construction sites):

  | Setting (default) | Where it takes effect | At the default | If raised | If lowered |
  |---|---|---|---|---|
  | `GATEWAY_PROFILE_CACHE_TTL_S` (30) | Every `ProfileRegistry`. In the production workers (`classify_message`, `judge_attention`) a registry is built **per call** ("one gateway per call", O1 and J2), so the cache never outlives one message. | No change | Production: no effect. Long-running scripts (`classify_chat`, `qualification`): an operator's profile switch (`set-model-endpoint.sh`, activating a profile) is picked up up to that many seconds later. | Production: no effect. Scripts: one extra `model_profiles` read per resolve; `0` re-reads on every call. Negligible at today's load. |
  | `GATEWAY_MAX_RETRIES` (2) | Only the bare gateways in the operator's scripts (`smoke_*`, `bench_embed`, `qualification`). **Production workers and `classify_chat` stay at 0.** | No change | Each retry is another model call. It is made **while holding the machine-wide `llm` lane** (`gateway.py:4`: resolve, breaker, lane, attempts, release). A script retrying delays production classification and attention by up to the call deadline (`GATEWAY_CALL_TIMEOUT_S`, 180 s, which bounds all attempts together). Retries of a cut-off answer on a deterministic model usually return the same cut-off (TG-M5 Finding 6), so they are mostly wasted. | `0`: scripts fail on the first transient error; benchmark and qualification runs record more failures and need a rerun. |
  | `GATEWAY_RETRY_BASE_S` (0.5) | The same scripts, and only when `GATEWAY_MAX_RETRIES > 0`. Backoff is `base × 2^(attempt−1)` plus jitter. | No change | Longer waits between attempts, while the lane is held. Scripts run slower and production waits longer for the lane. | Retries hit a struggling runtime faster. On the CPU host that adds load when it is already slow. |

  **Net effect today:**
  - **Production behaviour cannot change through these settings unless production's `.env` holds a non-default
    profile-cache value, and even then the per-call registry makes it a no-op.**
  - The retry pair matters only when the operator runs scripts on the production host. There, raising
    `GATEWAY_MAX_RETRIES` is the one change that can slow live moderation, through the shared lane.
  - The quickstart's pre-deploy check (§2) confirms the three values, and the `.env` comments state this table in
    one line each.
- **Alternatives**: Removing them. They are documented and validated M1 settings, and the scripts' retry is real
  behaviour an operator may want to tune.

- **Amendment (2026-12-13, review)**: the scripts run in the `migrate` service, which did not pass the three
  settings, so they always read the defaults. `migrate` now passes them through, like `ai-classifier`, and a test
  checks both services.

### D-PF-16 — Logging
- **Decision**: `_EXTRA_KEYS` gains `"tenant_id"`, and nothing else. `test_logging_extras.py` already proves unlisted
  keys are dropped. A new test proves `tenant_id` passes and adds a generic unlisted key to the drop cases (FR-624).

### D-PF-17 — The PHP test-database guard
- **Decision**:
  - `phpunit.xml`'s `bootstrap` becomes `tests/bootstrap.php`. It:
    1. requires `vendor/autoload.php`;
    2. boots the application's configuration with `APP_ENV=testing`, so the same `.env.testing` a test would use is
       read;
    3. resolves the default connection's `database` and `host`;
    4. calls `Tests\Support\TestDatabaseGuard::check($database, $host, $runtimeDatabase)`, where `$runtimeDatabase`
       is `DB_DATABASE` parsed from `.env` when that file exists;
    5. on a reason, writes it to STDERR and calls `exit(1)`, so 0 tests run.
  - The rule is stricter than Python's `check_test_database_url` (operator decision, 2026-12-12):
    - the name must be exactly `injaz_ai_test` (`TestDatabaseGuard::REQUIRED_DATABASE`);
    - the host must be `localhost`, `127.0.0.1`, `::1` or empty;
    - the name must differ from the runtime database. This is redundant with the exact name unless `.env` itself
      names `injaz_ai_test`, which would be its own misconfiguration.
  - `tests/Feature/TestDatabaseGuardTest.php` extends plain `PHPUnit\Framework\TestCase` and covers the negative
    cases with no database. It lives under Feature because `check.sh` runs only that suite (F11).
- **Alternatives**: A check in `TestCase::setUp`. It fails each test separately instead of refusing the run, and the
  `DatabaseTransactions` trait connects before a test body.

- **Amendment (2026-12-13, review)**: the guard now judges the whole resolved connection
  (`TestDatabaseGuard::checkConnection`). It refuses a driver other than `pgsql`, and any `connect_via_database`,
  `read` or `write` key, before the name, host and runtime rules. Laravel connects to `connect_via_database` in
  preference to `database`, and a `DB_URL` query string can set any of the three.

### D-PF-18 — Composer scripts
- **Decision**: Delete `"@php artisan migrate --force"` from `setup` and `"@php artisan migrate --graceful --ansi"`
  from `post-create-project-cmd`. Alembic owns the schema, and `ai_control` cannot run DDL.

### D-PF-19 — Remove `n8n`
- **Decision**:
  - Remove the service, `make automation-up`, its `.PHONY` entry and the `n8n` mention in `make down`'s help.
  - Add dated notes to `specs/001-m0-foundation/contracts/make-targets.md` and `docs/runbooks/m0-foundation.md`.
- **Rationale**: Nothing uses it (PD-17), it is unpinned and it is a large, frequently patched surface. It was never
  started in production, because it sits behind a profile.

### D-PF-20 — The one amended test
- **Decision**: `tests/integration/test_health_endpoint.py` adds the three new components to `_ALL_COMPONENTS`, stubs
  their probes and adds cases: a down scheduler gives 503; degraded queues or gateway state give 200. It carries a
  dated "Amended by PF-M1a" note (FR-629).

### D-PF-21 — How A5 is completed
- **Decision**: PF-M1a provides the signals. PF-M0-E2, the host cron that turns `/health` into dead-man pings,
  applies two rules:
  - the overall status is not `ok`; or
  - `telegram_ingestion.ingestion.stood_down` is true, or `seconds_since_last_poll` is over 120.

  These are written in `contracts/health.md` §4 so PF-M0 implements exactly them. SC-604's alerting half is accepted
  with PF-M0.

## §2. Risks

| Risk | Mitigation |
|---|---|
| A Dramatiq upgrade changes the Redis layout | The D-PF-10 contract test fails on upgrade |
| A required scheduler makes `/health` 503 during a deploy's first seconds | The heartbeat is written within one cycle (5 s), well inside `deploy.sh`'s 180 s wait |
| A late job fails a deploy | Lateness needs `interval_s + 10 min` without a successful dispatch (FR-611a). A restart cannot cause it, because claims and last-dispatch times survive and a due job dispatches on the first cycle. When it does fire, a job really is failing to dispatch. |
| Production `.env` holds non-default `GATEWAY_*` values that start taking effect | The quickstart's pre-deploy check of the three named keys |
| Two schedulers started by mistake | D-PF-02: one dispatches, the other waits; tested (SC-601) |

## §3. Development smoke

Run 2026-12-13 by the agent (T642), on the development stack (Docker Desktop on the MacBook), after `make up`
rebuilt every image from the working tree. `make check` ran at the same time; neither touched the other's keys or
databases.

| Step | What was done | Result |
|---|---|---|
| 1 | `make up`, then `docker compose ps` | All eight services up: `postgres`, `redis`, `ai-api`, `ai-worker`, `ai-classifier`, `ai-telegram`, `ai-control` and `ai-scheduler`. No `n8n` service exists. `ai-scheduler` uses 28 MiB of its 128 MiB limit. |
| 2 | `make health` | HTTP 200, overall `ok`. `scheduler` `ok`: heartbeat 3 s old, 0 jobs. `queues` lists the three declared queues; it is `degraded` with 1 dead letter in `default`, which leaves the verdict `ok` (optional). `gateway_state` `ok`, with `llm` and `embed` both free. `telegram_ingestion` `ok`, with `oldest_pending_update_age_s: null` and 0 pending updates. |
| 3 | `docker compose stop ai-scheduler`, then `/health` every 3 s | Still `ok` while the last heartbeat lived. At +27 s: `scheduler: down` ("no heartbeat: the scheduler is not running"), overall `down`, HTTP 503. After `start`, HTTP 200 with a new holder at +3 s. |
| 4 | `--scale ai-scheduler=2` | The new instance logged "scheduler started with 0 jobs; standing by until the lease is free". `docker stop` on the holder: the standby logged "scheduler lease won; dispatching" and `/health` named the new holder at +3 s, because SIGTERM released the lease. `/health` stayed `ok` throughout. Scaled back to 1; one instance holds. (T614 measured the SIGKILL case at 25 s, the TTL + cycle bound.) |
| 5 | `ai-api` recreated with `API_DOCS_ENABLED` `false`, `true` and empty | `false` and empty: `/docs`, `/redoc` and `/openapi.json` all 404. `true`: all three 200. `/health/live` 200 in every case. The values were passed as shell overrides, so `.env` was not edited, and `ai-api` was left on `.env`'s value. This development `.env` holds `false`, not `.env.example`'s `true`. |
| 6 | `.env.testing` edited to `DB_DATABASE=injaz_ai`, then `other_test`; `vendor/bin/phpunit` | Both refused before any test, exit 1: `database name "injaz_ai" is not exactly "injaz_ai_test"`, then the same for `other_test`. The file was restored byte-identical. Also refused: `DB_HOST=db.example.com`, a remote `DB_URL` and a shell `APP_ENV=local`. With the file restored, the Feature suite ran 296 tests, all passing. |

**After the review fixes (2026-12-13):** steps 3 and 4 were recorded before the lease rule (D-PF-09 amendment).
With it, step 3's `docker compose stop` shows `down` at once, not at +27 s. In step 4, `/health` shows `down` from
the holder's stop until the standby's next cycle (≤ 5 s), rather than staying `ok`. These were not re-run.

**Acceptance read from these results** (quickstart §4):
- A9 (SC-601, SC-602, SC-603): the tests, plus steps 3 and 4.
- A6 (SC-605): the test, plus step 5. The production half is quickstart §3 step 3.
- SC-607: step 6.
- A5 (SC-604): the signal half, step 3, where `down` showed within 30 s. The alerting half waits for PF-M0-E2 (G5).
