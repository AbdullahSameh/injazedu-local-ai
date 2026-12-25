# Implementation Plan: PF-M3.2 (a) — Audit history and system health in the panel

**Branch**: `pf-m3.2/audit-and-health` (created by the operator) | **Date**: 2026-12-24 | **Spec**: [spec.md](spec.md)
**Input**: `specs/018-pf-m3-2-audit-and-health/spec.md`; the plan of record,
`docs/plan/platform/side/pf-m3-2-audit-and-health.md` (D1–D7 approved 2026-12-24)

## Summary

The super admin reads who changed what, and whether every part of the system works, in the panel. An owner reads their own
organisation's history.
- **Revision `0017`,** adding only: the table `system_health` and the permission `audit.view`.
- **A recorder in `ai-api`** runs the existing health probes every 30 seconds, applies one stricter rule per part, and
  writes the result. `/health` does not change.
- **Workers name their queues** in the heartbeat, so a stopped classifier is visible at once.
- **Three pages** in the panel, two sharing one table, with one sentence per kind of event in both languages.
- **Two account events,** `user.created` and `user.updated`, from each place that writes accounts.

Approach and alternatives: `research.md` D-PF-83…D-PF-95.

## Technical Context

**Language/Version**: PHP 8.4 with Laravel 12.69 and Filament 5.10.3 (`apps/ai-control`); Python 3.12 with FastAPI,
SQLAlchemy Core and Dramatiq 2.2.1 (`apps/ai-api`); SQL in the revision.
**Primary Dependencies**: existing only. **No new library, container or setting in production's `.env`** (the default
applies).
**Storage**: Postgres 16, revision `0017` ([data-model.md](data-model.md)). Redis: one more field in the worker heartbeat.
**Testing**: pytest and PHPUnit against `injaz_ai_test` only, acting as `ai_app` and `ai_control`; Redis tests under their
own key prefix.
**Target Platform**: Docker Compose on the existing VPS. No superuser step.
**Project Type**: web service, workers and an admin panel (modular monolith)
**Performance Goals**: no query more on any existing page; a fixed number on each new page; one health round per 30 s,
each probe capped at 5 s.
**Constraints**:
- `/health`'s payload, timing and codes stay as they are;
- no moderation change;
- no title, address, error text or credential in the new table, the logs or the screens;
- every new text in English and Arabic.

**Scale/Scope**: about 45 files: 1 revision, about 8 Python source files, about 12 PHP source files, about 18 test files,
compose, `.env.example` and documents. Eight parts, 30 kinds of event, tens of events a day.

## Constitution Check

*Checked before research and again after design: it passes, with no deviation.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** the revision (up, down, up) and every privilege as each real role; separation of two organisations' histories, by address, update, filter and forged id; who may open each screen; the hidden name; every rule of health with its limits; worse after two and better after one; a report that expired; planted personal data; a recorder whose database refuses it; `/health` unchanged; account events by every route, and none on a refused save; a sentence for every action; the moderation figures across `0017`. **Exempt:** colours and column widths, `.env.example`, documents. |
| 2 | Database tests | `injaz_ai_test` only, through the existing guards. PHP uses `DatabaseTransactions`. |
| 3 | `injazedu/` | Not touched. |
| 4 | Git | Operator only: branch, commits, PR, merge, deploy. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Each task maps to PF-M3.2-E1…E6 and A1–A14, through FR-1001…FR-1030 and SC-1001…SC-1015. |

## Project Structure

### Documentation (this feature)

```text
specs/018-pf-m3-2-audit-and-health/
├── plan.md                       # this file
├── research.md                   # F42–F49, D-PF-83…D-PF-95, risks
├── data-model.md                 # revision 0017
├── quickstart.md                 # smoke, deploy, rollback
├── contracts/audit-history.md    # G, W, S, F, E, N, L
├── contracts/system-health.md    # H, R, W, V, N, L
├── checklists/requirements.md
└── tasks.md                      # /speckit-tasks
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0017_audit_view_and_system_health.py   # NEW
├── app/
│   ├── application/
│   │   ├── health_probes.py                                # NEW: the shared list (D-PF-84)
│   │   ├── health_parts.py                                 # NEW: judge() and settle(), pure (D-PF-85, 86)
│   │   ├── health_recorder.py                              # NEW: one round, and the loop
│   │   └── probes/{worker,model_runtime}.py                # processes_by_queue(); a timeout argument
│   ├── api/v1/health.py                                    # uses build_probes()
│   ├── infrastructure/{config,queue}.py                    # the setting; queues in the heartbeat
│   ├── infrastructure/models_health.py                     # NEW: the table
│   └── main.py                                             # lifespan: start and stop the recorder
└── tests/
    ├── health/                                             # NEW: rules, settling, recorder, heartbeat, /health unchanged
    ├── platform/                                           # NEW: migration, privileges, figure snapshot for 0017
    │                                                       # AMENDED (dated): catalogue, tenant triggers
    └── support/{conformance,schema}.py                     # the platform table; the drop
apps/ai-control/
├── app/Models/{AuditEvent,SystemHealthPart}.php            # forOrganisation(); NEW, read-only
├── app/Services/{AccountAudit,MembershipService}.php       # NEW; calls it
├── app/Support/{Audit,AuditSentence,AuditNames,HealthSentence,Permission}.php   # two events; NEW ×3; audit.view
├── app/Filament/Support/AuditTable.php                     # NEW: the shared table
├── app/Filament/Pages/{AuditHistory,SystemAuditHistory,SystemHealth}.php        # NEW, with their views
├── app/Filament/Resources/Users/Pages/{CreateUser,EditUser}.php                 # the account events
├── app/Console/Commands/SeedAdmin.php                      # the account events
├── lang/ar.json
└── tests/                                                  # NEW: AuditHistory*, AuditSentence, SystemHealthPage, AccountAudit
                                                            # AMENDED (dated): AccessMap, catalogue counts, audit list, budget, leakage
infra/docker-compose.yml, .env.example                      # HEALTH_RECORD_INTERVAL_S
docs/**, specs/014…, specs/017…, CLAUDE.md                  # dated notes, status
```

**Structure decision:**
- Rules live in Python, once. The panel shows words and sentences.
- `app/application/health_*.py` does not import moderation. The Telegram probe reaches it through `app.state`, as it
  reaches `/health` today.
- The two history pages share one table class, and differ in their query and columns.

### Implementation order

Each step ends with `make check` green. **One deploy, after step 6.** `tasks.md` has the tasks.

1. **E1, revision `0017`,** tests first, with the permission in PHP's `Permission` and the access rules. (the base of
   every story)
2. **E2 and E3, the recorder:** the shared list, the rules, the heartbeat, the loop. (US2, Python half)
3. **E5, System health.** (US2, panel half)
4. **E5, the sentences and Platform › Audit history.** (US1)
5. **E5, Organisation › Audit history** and the leakage suite. (US3) **E4, account events.** (US4)
6. **E6:** the figure snapshot, the query budget, documents, the development smoke (quickstart §1), then the operator's
   deploy. (US5)

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| A background loop in the API | D2: the report must not depend on the worker, the scheduler or Redis | A scheduled job stops together with what it reports on |
| "Worse after two checks" | "Since when" is what the operator reads. One slow answer would reset it (F48) | Writing each check as it is: about 2,900 chances a day for a false Stopped |
| Two history pages instead of one with a condition | Their queries, columns and access differ, and one shared condition would guard the separation | One page that decides by role: a single mistake would show every organisation's events |
