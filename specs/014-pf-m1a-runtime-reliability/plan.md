# Implementation Plan: PF-M1a — Runtime reliability, part a

**Branch**: `pf-m1a/runtime-reliability` (operator) | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)
**Input**: `specs/014-pf-m1a-runtime-reliability/spec.md`; master plan §14.2, §4.6

## Summary

PF-M1a adds:
- **`ai-scheduler`**, a small Redis-only process that enqueues registered periodic jobs. It is exclusive through a
  holder lease plus per-job interval claims, and it beats a heartbeat. Its registry ships empty; PF-M6b adds the first
  job.
- **Three `/health` components:**
  - `scheduler`, required, so a dead scheduler gives 503;
  - `queues`, optional;
  - `gateway_state`, optional.
- **The oldest pending Telegram update** in `telegram_ingestion`.
- **API documentation off by default.**

It also closes four hygiene items:
- the three unread `GATEWAY_*` settings are wired, with an audit test so no setting goes unread again;
- `tenant_id` joins the log whitelist;
- a PHP test-database guard;
- `artisan migrate` and `n8n` are removed.

There is no schema change, and nothing that runs today changes behaviour. Approach and alternatives: `research.md`
D-PF-01…D-PF-21.

## Technical Context

**Language/Version**: Python 3.12 (`apps/ai-api`); PHP 8.4 with Laravel 12 (`apps/ai-control`), for the guard and
composer only
**Primary Dependencies**: existing only: redis-py (async), Dramatiq 2.2.1 (Redis broker), FastAPI, pydantic-settings,
SQLAlchemy Core, PHPUnit. **No new dependency.**
**Storage**: Redis for ephemeral scheduler keys and one `since` key per lane. Postgres is read only: `model_profiles`
names and the oldest pending `telegram_updates.received_at`.
**Testing**: pytest with real Redis (namespaced keys, cleaned up) and `injaz_ai_test` through the existing guard;
PHPUnit (Feature) on `injaz_ai_test`. Lease and claim tests use an injected clock and cycle, so no real minute-long
sleeps.
**Target Platform**: Docker Compose on the existing VPS (development and production files)
**Project Type**: web service and workers (modular monolith)
**Performance Goals**: `/health` stays within its 1 s per-probe cap; a scheduler cycle takes ≤ 50 ms of Redis work
**Constraints**:
- `ai-scheduler` within 128 MB;
- standby takeover ≤ 25 s;
- heartbeat stale at 30 s;
- no message text in logs or health output.

**Scale/Scope**: about 25 files changed or added; zero production jobs.

## Constitution Check

*Checked before research and again after design: it passes, with no violations.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** the lease (claim, renew, lose, release on SIGTERM), per-job claims (once per interval with two instances, takeover, send failure releasing the claim), registry and settings validation, every new health probe and its status rules (including Redis errors and timeouts), the queue-layout contract against real Dramatiq, the docs toggle, the gateway settings wiring, the settings audit, the log whitelist, and the PHP guard's negative cases. **Exempt:** compose and Makefile edits (checked by the smoke), the `.env` examples, and the docs and runbook notes. |
| 2 | Database tests | Python: `injaz_ai_test` through `TEST_DATABASE_URL` and the session guard (`tests/conftest.py`). PHP: `injaz_ai_test` through `.env.testing`, now also enforced at bootstrap (FR-625). The scheduler itself never touches a database. |
| 3 | `injazedu/` | No. The folder no longer exists (removed by the operator, 2026-12-12). |
| 4 | Git | Operator only: branch (done), commits, PR, merge and deploy. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Every task maps to PF-M1-E1, E4–E8 or acceptance A5, A6, A7 and A9 (master §14.2) through FR-601…FR-631. E9 and A8 are deferred (G22). |

## Project Structure

### Documentation (this feature)

```text
specs/014-pf-m1a-runtime-reliability/
├── plan.md            # this file
├── research.md        # D-PF-01…D-PF-21, facts F1–F15, risks
├── data-model.md      # Redis keys, settings, scheduler states (no schema change)
├── quickstart.md      # smoke, pre-deploy check, deploy, acceptance, rollback
├── contracts/
│   ├── scheduler.md   # S, L, C, G, V, N
│   └── health.md      # new components, monitor guidance for PF-M0
├── checklists/requirements.md
└── tasks.md           # /speckit-tasks
```

### Source code (repository root)

```text
apps/ai-api/
├── app/
│   ├── scheduler_main.py                    # NEW composition root (registry: empty)
│   ├── application/scheduling/              # NEW
│   │   ├── __init__.py
│   │   ├── registry.py                      # JobSpec, validate_registry (pure)
│   │   ├── lease.py                         # holder lease, job claims (Redis scripts)
│   │   └── cycle.py                         # one holder/standby cycle; heartbeat; last dispatch
│   ├── application/probes/
│   │   ├── scheduler.py                     # NEW
│   │   ├── queues.py                        # NEW
│   │   └── gateway_state.py                 # NEW
│   ├── application/health_service.py        # + three optional declared fields
│   ├── application/gateway/lanes.py         # + since key on acquire and renew
│   ├── application/moderation/ingestion_probe.py   # + oldest_pending_update_age_s
│   ├── api/v1/health.py                     # wire the three probes
│   ├── main.py                              # docs toggle
│   ├── infrastructure/config.py             # SCHEDULER_*, HEALTH_QUEUE_OLDEST_DEGRADED_S, API_DOCS_ENABLED
│   ├── infrastructure/logging.py            # + tenant_id
│   ├── infrastructure/queue.py              # + DECLARED_QUEUES
│   ├── workers/tasks/moderation/{classify_message,judge_attention}.py   # registry ttl wiring
│   └── scripts/{smoke_llm,smoke_moderation,smoke_attention,bench_embed,classify_chat}.py, scripts/qualification/__main__.py   # wiring
└── tests/
    ├── scheduling/                          # NEW: registry, lease, claims, cycle, main (SIGTERM)
    ├── unit/test_settings_read.py           # NEW: the audit
    ├── unit/test_config_scheduler.py        # NEW
    ├── unit/test_docs_toggle.py             # NEW
    ├── unit/test_gateway_settings_wiring.py # NEW
    ├── health/                              # NEW: scheduler, queues (layout contract), gateway_state probes
    ├── moderation/ingest/test_health_block.py   # + one case for the new field (additive)
    ├── moderation/test_logging_extras.py        # + tenant_id cases (additive)
    └── integration/test_health_endpoint.py      # AMENDED, dated (FR-629)
apps/ai-control/
├── phpunit.xml                              # bootstrap → tests/bootstrap.php
├── tests/bootstrap.php                      # NEW
├── tests/Support/TestDatabaseGuard.php      # NEW
├── tests/Feature/TestDatabaseGuardTest.php  # NEW
└── composer.json                            # two migrate lines removed
infra/docker-compose.yml, infra/docker-compose.prod.yml   # + ai-scheduler; − n8n; API_DOCS_ENABLED
Makefile                                     # − automation-up
.env.example, .env.production.example        # new settings, comments
specs/001-m0-foundation/contracts/{openapi.yaml,make-targets.md}, docs/runbooks/m0-foundation.md   # dated notes
```

**Structure decision**: The existing layering is kept. Scheduling logic goes in `app/application/scheduling`, a
platform package that is not moderation, so moderation's boundary checks need no change. The registry lives in the
composition root (D-PF-06). Health probes join `app/application/probes`.

### Implementation order

1. **Settings, constants and the logging whitelist.** These are small and unblock everything after them.
2. **Scheduling package, then `scheduler_main.py`, then compose.** This is User Story 1 (P1).
3. **Health probes and the `/health` wiring, with the amended endpoint test.** This is User Story 2 (P1).
4. **The docs toggle.** User Story 3.
5. **The gateway wiring and the settings audit.** User Story 4.
6. **The PHP guard, composer and `n8n` removal.** User Story 5.
7. **Contract and runbook notes, `make check` and the development smoke.**

## Complexity Tracking

No violations.
