# Quickstart: PF-M1a — Runtime reliability, part a

Every step is the operator's except where marked "agent". Git is the operator's (constitution IV).

## §1 — Development smoke (agent, after `make check` is green)

1. `make up`. Check `docker compose ps`: `ai-scheduler` is running.
2. `make health`. Check:
   - `scheduler` is `ok` with 0 jobs, and its `heartbeat_age_s` is ≤ 5;
   - `queues` lists the three queues;
   - `gateway_state` lists the `llm` and `embed` lanes;
   - `telegram_ingestion` has `oldest_pending_update_age_s`.
3. Stop the scheduler (`docker compose stop ai-scheduler`) and wait 30 s. Then `make health` shows `scheduler: down`
   and overall `down` (HTTP 503). Start it again, and within 10 s the result is `ok`.
4. Two instances: `docker compose up -d --scale ai-scheduler=2`. One holds the lease and the other waits (logs). Stop
   the holder, and the other takes over within 25 s (logs, `make health`). Scale back to 1.
5. API documentation:
   - with `API_DOCS_ENABLED=true` in `.env`, `/docs` is served;
   - with it unset, `curl -s -o /dev/null -w '%{http_code}' localhost:$API_PORT/docs` prints `404`, as do
     `/redoc` and `/openapi.json`.
6. The PHP guard: temporarily set `DB_DATABASE=injaz_ai` in `apps/ai-control/.env.testing` and run
   `vendor/bin/phpunit`. It refuses with a reason and runs 0 tests. Repeat with `DB_DATABASE=other_test`, which is
   also refused, because only `injaz_ai_test` is accepted. Restore the file.
7. Record the results in `research.md` §3.

## §2 — Before deploying (operator)

1. **Confirm the three gateway settings** in production's `.env`. They start taking effect in this release. Read only
   these named keys:
   ```bash
   grep -E '^(GATEWAY_MAX_RETRIES|GATEWAY_RETRY_BASE_S|GATEWAY_PROFILE_CACHE_TTL_S)=' .env
   ```
   The expected values are `2`, `0.5` and `30`, or absent. Any other value becomes active on deploy. What each one
   would change is in `research.md` D-PF-15:
   - live moderation is unaffected by all three;
   - only a raised `GATEWAY_MAX_RETRIES` can slow it, and only while you run scripts on the server, because
     their retries hold the shared model lane.

   Decide whether you want any non-default value.
2. Leave `API_DOCS_ENABLED` unset in production.

## §3 — Deploy (operator)

1. Merge the PR, then run `scripts/prod/deploy.sh`. There is no migration. `deploy.sh` starts `ai-scheduler` with the
   stack and waits for `/health` to be 200, which now includes the scheduler.
2. On the server, run `curl -s localhost:${API_HOST_PORT}/health | python3 -m json.tool`. Check that `scheduler` is
   `ok` with 0 jobs. Note the `queues` dead-letter counts: existing dead letters show as `degraded`, which is
   expected and does not change the overall status.
3. `/docs` answers 404 on the server.

## §4 — Acceptance

| Criterion | How |
|---|---|
| A9 (SC-601, SC-602, SC-603) | Tests, plus §1 steps 3–4 |
| A6 (SC-605) | Test, plus §1 step 5 and §3 step 3 |
| A7 (SC-608) | `make check` green, with the one dated amendment |
| A5 (SC-604) | Signal: §1 step 3. Alerting: when PF-M0-E2's monitor exists (G5), following `contracts/health.md` §4 |

## §5 — Rollback

Deploy the previous image. Stopping or removing `ai-scheduler` stops nothing that runs today. No downgrade is needed:
there is no migration.
