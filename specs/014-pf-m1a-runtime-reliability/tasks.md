# Tasks: PF-M1a — Runtime reliability, part a

**Input**: `specs/014-pf-m1a-runtime-reliability/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-601…SC-609). Tests come before implementation within each story.
**IDs**: T601… The plan's own IDs (PF-M1-E#, PF-M1-A#) and the spec's FR and SC numbers are cited on each task.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T### [P?] [US#?] Description with file path`. `[P]` means it touches different files and depends on
no unfinished task.

Unless a task says otherwise, paths are relative to the repository root, and Python paths are under
`apps/ai-api/`.

---

## Phase 1: Setup (shared settings and constants)

- [X] T601 Add the settings to `apps/ai-api/app/infrastructure/config.py`, following `data-model.md` §2:
  - the settings: `SCHEDULER_CYCLE_S` (5), `SCHEDULER_LEASE_TTL_S` (20), `SCHEDULER_HEARTBEAT_STALE_S` (30),
    `SCHEDULER_LATE_GRACE_S` (600), `HEALTH_QUEUE_OLDEST_DEGRADED_S` (900) and `API_DOCS_ENABLED` (false);
  - the validators:
    - 1 ≤ cycle ≤ 10 (FR-606);
    - lease TTL ≥ 3 × cycle;
    - stale ≥ lease TTL;
    - grace ≥ max(120, lease TTL + cycle) (FR-611a);
    - queue threshold ≥ 60;
  - each failure must name the variable, as the existing ones do (FR-609).
- [X] T602 [P] Write `apps/ai-api/tests/unit/test_config_scheduler.py`:
  - the defaults load;
  - each validator rejects its bad value, with the variable named in the message, including `SCHEDULER_CYCLE_S=11`
    and a grace below the lease TTL plus one cycle;
  - `API_DOCS_ENABLED` parses `true` and `false`.
- [X] T603 [P] Add `DECLARED_QUEUES = ("default", "moderation_attention", "moderation_classify")` to
  `apps/ai-api/app/infrastructure/queue.py` (D-PF-10).
  - Write `apps/ai-api/tests/health/test_declared_queues.py`. It sets `DATABASE_URL` and `REDIS_URL` as
    `tests/integration/test_health_endpoint.py` does, imports `app.workers.main`, and asserts that every
    `dramatiq.get_broker().get_declared_queues()` name without the `.DQ` suffix is in `DECLARED_QUEUES`.
  - Create `apps/ai-api/tests/health/__init__.py`.
- [X] T604 [P] Update `.env.example` and `.env.production.example`:
  - add the five new settings, with `API_DOCS_ENABLED=true` in `.env.example` and `false` in the production example;
  - add a one-line comment above each `GATEWAY_*` line, summarising research D-PF-15's impact table:
    - the profile cache: no production effect, because the workers build a registry per call;
    - the retries: scripts only, and retries hold the shared model lane;
    - the backoff: only when retries > 0.

## Phase 2: Foundational (blocks the health work)

- [X] T605 In `apps/ai-api/app/application/health_service.py`, add three optional declared fields to
  `ComponentReport`, each `dict[str, Any] | None = None` with a comment: `scheduler`, `queues` and `gateway_state`
  (`contracts/health.md` H3). `aggregate` stays unchanged.

---

## Phase 3: User Story 1 — periodic work runs without the Telegram poller (P1) 🎯 MVP

**Goal**: `ai-scheduler` dispatches registered jobs once per interval, independent of `ai-telegram` (PF-M1-E1,
FR-601…FR-610).
**Independent test**: the tests below, plus quickstart §1 step 4.

### Tests (write first; they fail until the implementation lands)

- [X] T606 [P] [US1] Write `apps/ai-api/tests/scheduling/test_registry.py`, covering `validate_registry`:
  - an empty registry is valid;
  - duplicate names, a name outside `[a-z0-9_]+` and `interval_s < cycle_s` each raise with the job named (V2, V3).

  Create `apps/ai-api/tests/scheduling/__init__.py`.
- [X] T607 [P] [US1] Write `apps/ai-api/tests/scheduling/test_lease.py` against real Redis (`REDIS_URL`). Use a
  per-test key prefix, and delete the keys in teardown as `tests/gateway/conftest.py` does. Cover:
  - claim, then a second claim fails;
  - renew by the holder succeeds;
  - renew and release by a stale token return 0 and leave the new holder's lease intact (L2, L3);
  - a job claim is exclusive until its PX expires;
  - releasing a job claim deletes only the caller's own claim.
- [X] T608 [P] [US1] Write `apps/ai-api/tests/scheduling/test_cycle.py`, covering `run_cycle`:
  - **Setup**: real Redis with a **per-test key prefix** (`f"t_sched_{uuid4().hex}"`, passed as `run_cycle`'s
    `prefix`), so a development `ai-scheduler` running against the same Redis is never touched. Delete the keys in
    teardown. Use sub-second timings (interval 300 ms, cycle 50 ms, lease TTL 200 ms) and fake `send` callables
    that record calls.
  - **SC-601 / G1**: two instances cycling for 30 intervals produce exactly one send per interval;
  - **SC-603 / L4**: stopping the holder's cycles lets the standby take over within TTL + cycle, and no interval is
    sent twice;
  - **D-PF-04**: a `send` that raises releases its claim, and the next cycle sends;
  - **C4**: one failing job does not stop another job or the heartbeat;
  - **C2, C3**: the heartbeat JSON fields are written, including `holder_since`, `stale_s` and `late_grace_s`, and
    `last_dispatch` is set; a standby writes no heartbeat;
  - **SC-602a**: a fresh instance taking over keeps the previous `last_dispatch` (no reset), and dispatches a due job
    on its first holder cycle;
  - **C5**: a Redis error raised inside the cycle surfaces as a handled error result, and the process-level loop
    keeps going (unit, with a fake Redis raising `ConnectionError`).
- [X] T609 [P] [US1] Write `apps/ai-api/tests/scheduling/test_scheduler_main.py`:
  - **L3, D-PF-07**: cancelling the running loop (as SIGTERM does) releases the lease and returns normally;
  - **FR-608, N4**: startup with no `TELEGRAM_BOT_TOKEN` succeeds, and the module never calls `make_engine` (assert
    with monkeypatch);
  - **FR-609**: an invalid registry entry exits 1 with the job's name.

### Implementation

- [X] T610 [US1] Create `apps/ai-api/app/application/scheduling/__init__.py` and `registry.py`:
  - the frozen dataclass `JobSpec(name: str, interval_s: float, send: Callable[[], object])`;
  - the pure function `validate_registry(jobs, cycle_s)`, which raises `ValueError` naming the first bad entry
    (data-model §3).
- [X] T611 [US1] Create `apps/ai-api/app/application/scheduling/lease.py`:
  - key builders with a `prefix="ai:scheduler"` parameter;
  - `claim_lease`, `renew_lease` and `release_lease`, using the compare-and-set Lua of
    `app/application/moderation/ingest.py:75-88`, re-declared here because scheduling may not import moderation;
  - `claim_job(name, interval_ms)` and `release_job(name)`, compare-and-`DEL`.
  - **Done when**: T607 passes.
- [X] T612 [US1] Create `apps/ai-api/app/application/scheduling/cycle.py`:
  - a `SchedulerState` (role STANDBY or HOLDER, token);
  - `async run_cycle(redis, state, jobs, *, lease_ttl_ms, heartbeat_ttl_s, late_grace_s, cycle_s, now,
    prefix="ai:scheduler") -> SchedulerState`, implementing `contracts/scheduler.md` L1–L2 and C1–C4. Every key
    is built from `prefix`;
  - the heartbeat payload (with `holder_since` kept in `SchedulerState` from the moment the lease is won, plus
    `stale_s` and `late_grace_s`) and the `last_dispatch` hash from `data-model.md` §1;
  - log lines carry `extra={"actor": job.name}` only (N2).
  - **Done when**: T608 passes.
- [X] T613 [US1] Create the composition root `apps/ai-api/app/scheduler_main.py`:
  - load settings, `configure_logging`, `dramatiq.set_broker(make_broker(settings))`;
  - `REGISTRY: tuple[JobSpec, ...] = ()`, with a comment that PF-M6b adds the first entry;
  - `validate_registry`, exiting 1 on error;
  - the loop: `run_cycle` every `SCHEDULER_CYCLE_S`; on a Redis error, back off by doubling up to 30 s (C5);
  - SIGTERM handling copied from `app/telegram_main.py:208-227`, with lease release in `finally` (L3);
  - `if __name__ == "__main__": main()`;
  - no `make_engine` and no moderation import (N3).
  - **Done when**: T609 passes.
  - **Done 2026-12-13. Notes on what differs from the text above:**
    - The registry is a function, `build_registry() -> tuple[JobSpec, ...]`, not a module-level `REGISTRY`. An
      actor binds to the broker active when its module is imported, so PF-M6b's actor import must run after
      `set_broker`, inside the function.
    - The loop (`run_forever`: cycle, C5 back-off, lease release in `finally`) lives in `cycle.py`, so T608 tests it
      directly. `scheduler_main` calls it.
    - `JobSpec.send` is typed `Callable[[], object]`, so an actor's `.send` (which returns a message) type-checks.
    - The lease scripts' release returns 1 only when it deleted. The poll lease's script always returns 1.
    - The heartbeat is written with `PX` = stale seconds × 1000 (the same TTL as `EX`), so tests can use sub-second
      values.
    - One INFO line at start: "scheduler started with N jobs; standing by until the lease is free". This makes a
      standby visible in its logs (quickstart §1 step 4).
    - `tests/scheduling/conftest.py` adds the per-test prefix and Redis fixtures. T608's log assertion attaches to
      the module's logger, as `test_classification_logs.py` does, because Alembic's `fileConfig` disables loggers
      when a migration test runs earlier in the session.
- [X] T614 [US1] Add the `ai-scheduler` service:
  - to `infra/docker-compose.yml`: `build: ../apps/ai-api`, `command: ["python", "-m", "app.scheduler_main"]`, env
    `DATABASE_URL`, `REDIS_URL`, `LOG_LEVEL`, `SCHEDULER_CYCLE_S`, `SCHEDULER_LEASE_TTL_S`,
    `SCHEDULER_HEARTBEAT_STALE_S` and `SCHEDULER_LATE_GRACE_S` (with `:-` defaults), `mem_limit: 128m`, `depends_on: redis (service_healthy)`;
  - to `infra/docker-compose.prod.yml`: `restart: unless-stopped` and `logging: *logging` (D-PF-08, FR-601).
  - **Done 2026-12-13.** `docker compose config` renders the merged production service as specified. In development
    (quickstart §1 step 4, scheduler only):
    - one instance holds the lease and writes the heartbeat, with `jobs: {}`;
    - with two instances, the second logs that it is standing by;
    - `docker stop` on the holder: the standby takes over in 4 s, because SIGTERM released the lease;
    - SIGKILL on the holder: the standby takes over in 25 s, which is the TTL + cycle bound;
    - the service was scaled back to 1.

    T642 still runs the full smoke.
- [X] T615 [US1] Run `scripts/check.sh`'s boundary steps and confirm the reverse-boundary check (check 2) covers
  `app/application/scheduling/`. It scans `app/application/` outside the moderation directories, so no edit should
  be needed. Record the result in this task.
  - **Result (2026-12-13): covered, with no edit.**
    - The boundary steps pass on the real tree: checks 1–4 are OK.
    - A probe file planted at `app/application/scheduling/_boundary_probe.py`, containing
      `from app.application.moderation import ingest`, was flagged by check 2 ("Architecture violation: an
      assessment-side module imports moderation"). The probe was then removed.
    - The provider-import rule finds nothing in the new files.
    - The secret scan's assignment pattern finds nothing in the new files.

**Checkpoint**: US1 is complete. The scheduler runs with an empty registry, and a test job proves G1 and L4.

---

## Phase 4: User Story 2 — the operator can see when something has stopped (P1)

**Goal**: `/health` reports the scheduler, queues, gateway state and the oldest pending update (PF-M1-E4,
FR-611…FR-618).
**Independent test**: the tests below, plus quickstart §1 steps 2–3.

### Tests (write first)

- [X] T616 [P] [US2] Write `apps/ai-api/tests/health/test_scheduler_probe.py`, covering
  `app.application.probes.scheduler.check` with real Redis and a prefix:
  - no heartbeat gives `down`;
  - `ts` older than the heartbeat's `stale_s` gives `down`;
  - fresh with zero jobs gives `ok`;
  - a job dispatched `interval + late_grace − 1` s ago gives `ok`; one dispatched `interval + late_grace + 1` s
    ago gives `degraded`, with the job named in `detail` (FR-611a);
  - a never-dispatched job with `now − holder_since` ≤ `late_grace` gives `ok`; just over it gives `degraded`;
  - the thresholds come from the heartbeat payload, not from `ai-api` settings;
  - `required` is True;
  - the payload carries only the fields in `contracts/health.md` §1 (H2).
  - **Done 2026-12-13.** Two cases beyond the list: an unreadable heartbeat reports `down`, and the payload never
    carries the host or the full token. `holder` is the token's first 8 characters, as in the contract's example
    (`3f2a…`): it identifies the instance without publishing the lease's fencing value (H2).
    `tests/health/conftest.py` adds the per-test prefix, Redis and `injaz_ai_test` engine fixtures.
- [X] T617 [P] [US2] Write `apps/ai-api/tests/health/test_queues_probe.py`, the layout contract (D-PF-10). Build a
  `RedisBroker(url=REDIS_URL, namespace="t_pfm1a_<uuid>")`, declare the three queues, then:
  - enqueue two messages on one queue and check `waiting` = 2 and `oldest_waiting_age_s` ≥ 0;
  - enqueue a message with a delay and check `delayed` = 1;
  - dead-letter one message (consume it with a `ConsumerThread`-free `broker.consume(...)`, then `nack`) and check
    `dead_letters` = 1 and `degraded`;
  - an oldest age above `HEALTH_QUEUE_OLDEST_DEGRADED_S` gives `degraded`;
  - `required` is False.

  Delete the namespace keys in teardown.
  - **Done 2026-12-13.** The broker is never made global, so no other test's actors are affected. An extra case
    checks that no message argument or actor name reaches the payload (H2).
- [X] T618 [P] [US2] Write `apps/ai-api/tests/health/test_gateway_state_probe.py` with real Redis and
  `injaz_ai_test`, inserting a `model_profiles` row in a rolled-back transaction or using the existing gateway
  fixtures:
  - an `open_until` key gives the profile's name in `open_breakers` and `degraded`;
  - a lease plus a matching `since` key gives `age_s`;
  - a mismatched `since` gives `age_s: null`;
  - an age above `2 × GATEWAY_CALL_TIMEOUT_S` gives `degraded`;
  - `required` is False.
  - **Done 2026-12-13.** The profile row is committed and deleted in teardown. A rolled-back transaction would not
    work, because the probe reads through its own connection.
- [X] T619 [P] [US2] Write `apps/ai-api/tests/gateway/test_lane_since.py`:
  - `Lane.acquire` writes `…:since` as `"{token}|{ms}"` with a PX ≤ the lease TTL;
  - the watchdog's renewal extends it;
  - the existing `tests/gateway` lane tests pass unchanged.
- [X] T620 [P] [US2] Add cases to `apps/ai-api/tests/moderation/ingest/test_health_block.py` (additive):
  `oldest_pending_update_age_s` is None with no pending rows, and is ≥ the age of a pending row's `received_at`.
- [X] T621 [US2] Amend `apps/ai-api/tests/integration/test_health_endpoint.py`, with a dated "Amended by PF-M1a
  (FR-629, D-PF-20)" note at the top:
  - add `scheduler`, `queues` and `gateway_state` to `_ALL_COMPONENTS`;
  - stub their probes `ok`;
  - add cases:
    - scheduler `down` gives HTTP 503 and overall `down`;
    - scheduler `degraded` (a late job) gives HTTP 503 and overall `degraded`;
    - queues or gateway state `degraded` gives HTTP 200 and overall `ok`;
    - **G1 (FR-615, US2 scenario 5)**: a new probe that raises, or exceeds the 1 s cap, shows that component `down`
      with a reason, and the endpoint still answers. The answer is 503 for `scheduler` and 200 for `queues`.

### Implementation

- [X] T622 [P] [US2] Create `apps/ai-api/app/application/probes/scheduler.py`: `REQUIRED = True`, and
  `async check(redis, *, now=time.time, prefix="ai:scheduler") -> ComponentReport`.
  - It follows `contracts/health.md` §1 and FR-611a.
  - `stale_s`, `late_grace_s`, `cycle_s` and `holder_since` are read from the heartbeat payload.
  - **Done when**: T616 passes.
- [X] T623 [P] [US2] Create `apps/ai-api/app/application/probes/queues.py`: `REQUIRED = False`, and
  `async check(redis, *, queues=DECLARED_QUEUES, namespace="dramatiq", oldest_degraded_s, now=time.time)`, with
  one pipeline per D-PF-10. **Done when**: T617 passes.
  - **Done 2026-12-13.** It uses two pipelines, not one: the counts and head ids first, then the head bodies. The
    `HGET` needs the id that `LINDEX` returns. A body fetched and acknowledged between the two gives
    `oldest_waiting_age_s: null`.
- [X] T624 [US2] In `apps/ai-api/app/application/gateway/lanes.py`:
  - after a successful claim in `acquire`, `SET {key_prefix}:lane:{name}:since "{token}|{epoch_ms}" PX ttl_ms`;
  - in `_renew`, `PEXPIRE` it after the renew eval;
  - change no Lua script and no token value (D-PF-11).
  - **Done when**: T619 passes and `tests/gateway` is unchanged and green.
  - **Done 2026-12-13.** Both writes are best-effort (`RedisError` suppressed), so this information-only key can
    never turn a won claim into an error that leaves the lease held with no one to release it. `PEXPIRE` runs only
    after a successful renew. `tests/gateway` is green, with its one existing session-order skip.
- [X] T625 [US2] Create `apps/ai-api/app/application/probes/gateway_state.py`: `REQUIRED = False`, and
  `async check(redis, engine, *, lanes=("llm", "embed"), call_timeout_s, now=time.time)`. It scans
  `ai:gw:breaker:*:open_until`, maps ids to names with one `model_profiles` query, and reads lease and `since` per
  lane. **Done when**: T618 passes.
  - **Done 2026-12-13.** A `key_prefix="ai:gw"` parameter lets tests use their own keys. The database is queried
    only while a breaker is open, so the common case reads Redis only. An id with no row shows as `#id`.
- [X] T626 [US2] In `apps/ai-api/app/application/moderation/ingestion_probe.py`, extend the pending query with
  `min(received_at)` and add `oldest_pending_update_age_s` to both return shapes, including
  `_EMPTY_BOT_SCOPED_FIELDS` (D-PF-12). **Done when**: T620 passes.
  - **Done 2026-12-13.** The age is computed before the `state_row is None` branch, so a bot with pending rows but
    no state row also reports it.
- [X] T627 [US2] In `apps/ai-api/app/api/v1/health.py`, add three `ProbeSpec`s:
  - `scheduler` (required), which takes no settings because its thresholds come from the heartbeat;
  - `queues` with `settings.health_queue_oldest_degraded_s`;
  - `gateway_state` with `settings.gateway_call_timeout_s` and the engine.

  Each probe returns its payload in its declared `ComponentReport` field. Add
  `HEALTH_QUEUE_OLDEST_DEGRADED_S: ${HEALTH_QUEUE_OLDEST_DEGRADED_S:-900}` to `ai-api`'s environment in
  `infra/docker-compose.yml`. **Done when**: T621 passes.
  - **Done 2026-12-13.** The ordering is `database`, `broker`, `worker`, `scheduler`, `model_runtime`, `queues`,
    `gateway_state`, then `telegram_ingestion`. `ai-api` also receives
    `GATEWAY_CALL_TIMEOUT_S: ${GATEWAY_CALL_TIMEOUT_S:-180}`, the workers' own default. Without it, an operator's
    non-default timeout would reach the workers but not the probe, and the lane limit would be judged against
    180 s.
  - **Development check (quickstart §1 step 2)**, after rebuilding `ai-api`:
    - HTTP 200, overall `ok`;
    - `scheduler` is `ok`, with a heartbeat 3 s old and 0 jobs;
    - `gateway_state` is `ok`, with both lanes free;
    - `telegram_ingestion` has `oldest_pending_update_age_s: null`;
    - `queues` is `degraded` (optional, so the verdict stays `ok`): development holds 16 dead letters in `default`
      and 947 in `moderation_classify`, within Dramatiq's 7-day retention.

    Step 3, stopping the scheduler, is left to T642.
- [X] T628 [US2] Amend `specs/001-m0-foundation/contracts/openapi.yaml` with a dated "Amended by PF-M1a" note:
  - add `scheduler`, `queues` and `gateway_state` to the `HealthReport.components` properties;
  - state that `scheduler` is required while the other two are optional (FR-618).
  - **Done 2026-12-13.** Also amended: the components' presence list, and three optional payload fields on
    `ComponentStatus`. The note is in the `/health` description. The file still parses.

**Checkpoint**: US2 is complete. A stopped scheduler gives 503 within 30 s; queues and gateway state are visible.

---

## Phase 5: User Story 3 — production exposes nothing it does not need (P2)

**Goal**: The documentation pages are off unless enabled (PF-M1-E5, FR-619, FR-620).

- [X] T629 [P] [US3] Write `apps/ai-api/tests/unit/test_docs_toggle.py`:
  - with `API_DOCS_ENABLED` unset, `/docs`, `/redoc` and `/openapi.json` return 404 (SC-605);
  - with it `true`, `/docs` returns 200;
  - `/health/live` is unaffected either way.

  Build the app through `create_app()` with env set, as `test_health_endpoint.py` does.
  - **Done 2026-12-13.** It covers all three paths for unset, `false` and `true`, and `/health/live` for each
    value. The test first moves to an empty working directory, so a developer's `.env` (docs on, `.env.example`)
    can never stand in for "unset".
- [X] T630 [US3] In `apps/ai-api/app/main.py`, pass `docs_url`, `redoc_url` and `openapi_url` as `None` unless
  `settings.api_docs_enabled`. In `infra/docker-compose.yml`, add `API_DOCS_ENABLED: ${API_DOCS_ENABLED:-false}` to
  `ai-api`'s environment. **Done when**: T629 passes.
  - **Done 2026-12-13.** T629 passes, and `test_health_endpoint.py` is unchanged and green.

---

## Phase 6: User Story 4 — settings and logs mean what they say (P2)

**Goal**: No unread setting, the three `GATEWAY_*` wired, and `tenant_id` logged (PF-M1-E6, E7; FR-621…FR-624).

- [X] T631 [P] [US4] Write `apps/ai-api/tests/unit/test_gateway_settings_wiring.py`, an AST scan of `app/`:
  - every `ProfileRegistry(...)` call passes `ttl_s=`;
  - every `Gateway(...)` call passes `max_retries=`;
  - in `classify_message.py`, `judge_attention.py` and `scripts/classify_chat.py`, `max_retries` is the literal `0`.

  Add one behavioural case: a `ProfileRegistry` built with `ttl_s=5` re-resolves after 5 s, using an injected clock if
  the class has one, otherwise a fake session factory counting calls.
  - **Done 2026-12-13.** It is stricter than the list above:
    - the values must be the settings themselves (`….gateway_profile_cache_ttl_s`, `….gateway_max_retries`), not
      just the keywords;
    - outside the three overrides, `retry_base_s=….gateway_retry_base_s` must sit beside `max_retries`;
    - floors of 9 registry sites and 8 gateway sites stop the scan from passing by finding nothing.

    The behavioural case uses the registry's own injected clock and a session factory counting reads.
- [X] T632 [US4] Wire the settings:
  - pass `ttl_s=settings.gateway_profile_cache_ttl_s` at every `ProfileRegistry(` site:
    `app/workers/tasks/moderation/classify_message.py` (two sites), `judge_attention.py` (two sites), and
    `app/scripts/{classify_chat,smoke_moderation,smoke_llm,smoke_attention,bench_embed}.py`;
  - pass `max_retries=settings.gateway_max_retries, retry_base_s=settings.gateway_retry_base_s` at every bare
    `Gateway(registry)` site: `app/scripts/{smoke_moderation,smoke_attention,smoke_llm,bench_embed}.py` and
    `app/scripts/qualification/__main__.py`;
  - leave `classify_chat.py`'s `max_retries=0`, adding only the registry `ttl_s`.

  Load settings where a script does not already have them. **Done when**: T631 passes and the existing script tests
  pass.
  - **Done 2026-12-13.** Every script already loaded settings. `bench_embed`'s `_time_through_gateway` gains a
    `settings` parameter, because it builds its gateway in a helper. The scripts' `_PinnedRegistry` (smoke and
    qualification, `--profile`) has no cache, so it takes no TTL and is not a `ProfileRegistry` site.
- [X] T633 [P] [US4] Write `apps/ai-api/tests/unit/test_settings_read.py` (D-PF-14):
  - for each `Settings.model_fields` name, assert it appears as `.{name}` in a `.py` file under `app/` other than
    `infrastructure/config.py`, or is in `OUTSIDE_CONSUMERS`;
  - for each allowlisted field, assert its env alias appears in the named consumer file.

  This is SC-606. It fails until T632 lands.
  - **Done 2026-12-13.** Against `app/` at `8954726` it fails, naming `gateway_max_retries`,
    `gateway_retry_base_s`, `gateway_profile_cache_ttl_s` and `api_docs_enabled`; with T630 and T632 it passes.
    `OUTSIDE_CONSUMERS` holds D-PF-14's five fields and no others. Two extra cases: every entry must name a real
    field, and an unread name is reported by name. A read is matched as `\.{field}\b`, so a longer field name
    cannot vouch for a shorter one.
- [X] T634 [P] [US4] Add cases to `apps/ai-api/tests/moderation/test_logging_extras.py` (additive):
  `extra={"tenant_id": 1}` appears in the JSON, and `extra={"tenant": 1}` does not (FR-623, FR-624).
  - **Done 2026-12-13.** The drop cases are `tenant`, `tenant_name`, and ISS-12's `category` and `nonce`, each
    logged beside `tenant_id`.
- [X] T635 [US4] Add `"tenant_id"` to `_EXTRA_KEYS` in `apps/ai-api/app/infrastructure/logging.py`, and nothing
  else. **Done when**: T634 passes.
  - **Done 2026-12-13.** After Phases 5 and 6, ruff and mypy are clean, and the full Python suite gives 1976 passed,
    9 skipped and 2 deselected. `make check` (with the PHP suite and the secret scan) is still T641's.

---

## Phase 7: User Story 5 — tests and tooling cannot touch the wrong database (P2)

**Goal**: A PHP guard at bootstrap, no `artisan migrate` and no `n8n` (PF-M1-E8, FR-625…FR-628).

- [X] T636 [P] [US5] Write `apps/ai-control/tests/Feature/TestDatabaseGuardTest.php`, extending
  `PHPUnit\Framework\TestCase` with no app and no database. Cover `TestDatabaseGuard::check`:
  - `injaz_ai_test` on `localhost` passes, with no reason;
  - `injaz_ai` fails;
  - **`other_test`, `injaz_ai_test2` and `INJAZ_AI_TEST` each fail: only the exact name passes** (FR-625);
  - host `db.example.com` fails;
  - a name equal to the runtime database fails;
  - an empty host passes.
  - **Done 2026-12-13.** 17 cases, all without an application or a database. Beyond the list: a name with
    surrounding whitespace, `:memory:` and an empty name fail; `127.0.0.1`, `::1` and a null host pass; a blank or
    absent runtime database passes. Before T637 every case errored on the missing class.
- [X] T637 [US5] Create `apps/ai-control/tests/Support/TestDatabaseGuard.php`, namespace `Tests\Support`, covered by
  the existing `autoload-dev` mapping. It has:
  - `public const REQUIRED_DATABASE = 'injaz_ai_test'`;
  - `public static function check(string $database, ?string $host, ?string $runtimeDatabase): ?string`.

  The name check is exact and case-sensitive. Host and runtime checks follow `app/infrastructure/test_safety.py`
  (D-PF-17). **Done when**: T636 passes.
  - **Done 2026-12-13.** T636 passes (17 tests). The order is name, then host, then runtime database, so a reason
    names the first rule broken. A host is local only as `localhost`, `127.0.0.1`, `::1`, empty or absent, compared
    exactly.
- [X] T638 [US5] Create `apps/ai-control/tests/bootstrap.php`:
  - require `vendor/autoload.php`;
  - boot the app's configuration under `APP_ENV=testing`;
  - read the default connection's `database` and `host`;
  - parse `DB_DATABASE` from `.env` if it exists;
  - call the guard, and on a reason `fwrite(STDERR, …)` and `exit(1)`.

  Set `bootstrap="tests/bootstrap.php"` in `apps/ai-control/phpunit.xml`. **Done when**: the Feature suite still runs
  in full, and quickstart §1 step 6 refuses (SC-607).
  - **Done 2026-12-13.** How the configuration is resolved:
    - Only Laravel's `LoadEnvironmentVariables` and `LoadConfiguration` bootstrappers run: no provider, facade or
      error handler. The application is flushed afterwards, so each test still builds its own.
    - The connection is merged through `ConfigurationUrlParser`, as the database manager does, so a `DB_URL` is
      judged too.
    - `APP_ENV` is not forced. phpunit.xml sets it to `testing`, but a shell `APP_ENV=local` (which would make the
      tests read `.env`) is refused rather than masked.
    - The runtime database is `DB_DATABASE` from `.env`, parsed with `Dotenv::parse` without loading it.
  - **Results:**
    - The Feature suite runs in full: 296 tests, the 279 existing plus T636's 17.
    - These are refused with exit 1 and 0 tests run, each naming its reason:
      - quickstart §1 step 6, with `.env.testing` edited to `DB_DATABASE=injaz_ai`, then to `other_test` (the file
        was restored byte-identical);
      - `DB_HOST=db.example.com`;
      - `DB_URL=pgsql://…@db.example.com:5432/injaz_ai_test`;
      - a shell `APP_ENV=local`.
- [X] T639 [P] [US5] In `apps/ai-control/composer.json`, remove `"@php artisan migrate --force"` from `setup` and
  `"@php artisan migrate --graceful --ansi"` from `post-create-project-cmd` (FR-627). Run `composer validate` and
  confirm the lock file is not reported stale.
  - **Done 2026-12-13.** No `migrate` remains in `composer.json`. `composer validate` reports it valid, with exit 0
    and no lock warning: scripts are not part of the lock's content hash. `post-create-project-cmd` keeps its other
    two steps.
- [X] T640 [P] [US5] Remove `n8n` (D-PF-19, FR-628):
  - delete the `n8n` service from `infra/docker-compose.yml`;
  - in `Makefile`, delete the `automation-up` target, its `.PHONY` entry and the `n8n` mention in `down`'s help text;
  - add dated "Amended by PF-M1a" notes in `specs/001-m0-foundation/contracts/make-targets.md` and
    `docs/runbooks/m0-foundation.md`.
  - **Done 2026-12-13.**
    - The contract and runbook rows for `make automation-up` are struck through, with a dated removal note.
    - The runbook's `make up` row no longer promises an `n8n` that stays off.
    - `docker compose config --services` no longer lists it.
    - No `n8n` or `automation` remains in `Makefile`, `infra/` or `.env*`.
    - Earlier specs (001, 003) and the core plan still mention n8n as history; they are left as written.

---

## Phase 8: Polish, verification and operator steps

- [X] T641 Run `make check`. It must be green: ruff, the boundaries, mypy, pytest, the PHP Feature suite and the
  secret scan. Record the pass counts here (SC-608: the only changed existing test is T621's).
  - **Done 2026-12-13: green, exit 0, "ALL CHECKS PASSED".**
    - ruff: clean. Boundary checks: OK. mypy: no issues in 112 source files.
    - pytest: 1976 passed, 9 skipped, 2 deselected (2 min 57 s).
    - PHP Feature: 296 tests, 3978 assertions (279 existing plus T636's 17).
    - The secret scan: clean.
  - **SC-608, checked with `git diff main`:**
    - Within PF-M1a, the only existing test changed is `test_health_endpoint.py` (T621, one line replaced).
    - `test_health_block.py` (T620) and `test_logging_extras.py` (T634) only gain cases.
    - No snapshot or fixture file changed.
    - The branch also carries `236f15f`, the secret-scan fix committed before PF-M1a's phases. It renamed two
      private constants that `tests/moderation/alerts/` imports and reshaped one fixture argument. The assertions
      are unchanged.
- [X] T642 Run the development smoke, quickstart §1 steps 1–6, and record the results in `research.md` §3.
  - **Done 2026-12-13.** All six steps passed. The details are in `research.md` §3:
    - the scheduler went `down` (HTTP 503) 27 s after being stopped, and was `ok` again 3 s after a start;
    - a standby took over 3 s after the holder's SIGTERM;
    - the docs paths gave 404 with the setting off or unset, and 200 with it on;
    - the PHP guard refused `injaz_ai` and `other_test` with 0 tests run.
- [X] T643 Close-out documentation:
  - a dated status note on PF-M1a in master plan §14.2;
  - the `CLAUDE.md` status line;
  - `docs/runbooks/intelligence-platform-runbook.md` §10 (PF-M1a done, next PF-M6b).
  - **Done 2026-12-13.** Each note says the engineering is done and the operator's T644–T646 remain.
  - Left as written:
    - the master plan's and the runbook's header status lines ("implementation not started");
    - the runbook's §2.

    They are documentation drift for PF-M0-E4's sync, outside this task.
- [X] T647 Review fixes (2026-12-13), after an adversarial review of the working tree. Each test was written first and
  watched to fail:
  - the `scheduler` probe reads the lease and reports `down` unless it is held by the heartbeat's writer
    (`tests/health/test_scheduler_probe.py`; FR-611, `contracts/health.md` §1, D-PF-09);
  - the `migrate` service passes the three `GATEWAY_*` settings, so the operator's scripts read them
    (`tests/unit/test_gateway_settings_wiring.py`; FR-621, D-PF-15);
  - `Lane.acquire` releases the lease when it is cancelled during the `since` write
    (`tests/gateway/test_lane_since.py`; D-PF-11);
  - a failed send's log line carries the job's interval (`tests/scheduling/test_cycle.py`; FR-607);
  - the PHP guard refuses a non-`pgsql` driver and any `connect_via_database`, `read` or `write` override
    (`TestDatabaseGuardTest.php`; FR-625, D-PF-17).

  Reviewed and left open:
  - SC-601 says "exactly once per interval". The claim design meets G2: consecutive sends are `interval_s` to
    `interval_s + cycle_s` apart. A job whose interval is not a multiple of the cycle therefore runs less often than
    its interval suggests. Reword SC-601 or align claims to interval boundaries before PF-M6b adds a job.
  - The 30 s takeover and `down` bounds hold at the default timings only. Validation enforces the ordering, not the
    30 s.
  - `GATEWAY_PROFILE_CACHE_TTL_S=0` makes a worker resolve the profile twice per message. A profile switch between
    the two reads would mislabel that prediction. Nothing sets 0 today.
  - A crash between a job's claim and its send loses that interval, and a lost broker reply can send twice. The
    window is sub-millisecond. PF-M6b's job bodies should be safe to run twice.
  - The `queues` age reads the head message, and the settings audit matches attribute names by text. Both are
    informational.
- [X] T644 *(operator)* Run the pre-deploy check: confirm production's three `GATEWAY_*` keys and leave
  `API_DOCS_ENABLED` unset (quickstart §2). *Done by the operator, 2026-12-13.*
- [X] T645 *(operator)* Commit, open the PR, merge and deploy with `scripts/prod/deploy.sh` (PF-M1-O2). Run the
  post-deploy checks in quickstart §3. *2026-12-13: committed, merged to `main` (PR #24, `d6667b4`).
  2026-12-15: deployed by the operator.*
  - `/health` returned `ok`, with `scheduler` ok, 0 jobs and a 0 s heartbeat.
  - Dead letters were 0 on every queue.
  - 2026-12-16: `/docs`, `/redoc` and `/openapi.json` answer 404 on the server.
- [ ] T646 *(operator, with PF-M0)* A5's alerting half: once the monitoring service is chosen (G5) and PF-M0-E2's
  cron exists, confirm a stopped scheduler and a stood-down poller each alert within 5 minutes
  (`contracts/health.md` §4).

---

## Dependencies

- **Phase 1** (T601–T604) comes first. T601 blocks T602, T609, T613 and T616–T618.
- **Phase 2** (T605) blocks T622, T623, T625 and T627.
- **US1** (T606–T615) and **US2** (T616–T628) can run in parallel after Phases 1–2. T616's fixtures write the heartbeat
  directly, so US2 does not need US1's code.
- **US3** (T629–T630), **US4** (T631–T635) and **US5** (T636–T640) are independent of each other and of US1 and US2.
- **Phase 8** comes after every story. T644 and T645 come after T641 and T642; T646 waits for PF-M0.

## Parallel examples

- After T601: T602, T603 and T604 together.
- US1 tests T606, T607, T608 and T609 together, then T610, T611, T612 and T613 in order.
- US2 tests T616–T620 together. T622 and T623 together, while T624 and then T625 run in sequence.
- US3, US4 and US5 entirely in parallel with each other.

## Implementation strategy

1. **MVP**: Phases 1–3 (the scheduler). PF-M6b can build on it.
2. **Visibility**: Phase 4 makes the scheduler observable. Ship US1 and US2 together; a scheduler nobody can see is
   half the value.
3. **Hygiene**: Phases 5–7, small and independent.
4. **Verify**: Phase 8. The operator deploys once, with everything.
