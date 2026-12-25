# Implementation Plan: DE-M1a — Labelling page and sampler

**Branch**: `de-m1a/labelling` (suggested; the operator creates it) | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)
**Input**: `specs/019-de-m1a-labelling/spec.md`; the plan of record, `docs/plan/intelligence/ai-decision-engine-plan.md` §13

## Summary

People label a fair sample of real bursts, blind, in the panel.
- **Revision `0018`,** adding only: rounds, strata, sampled bursts, append-only labels and one result view.
- **A sampler** in Python rebuilds the period's bursts, puts each in one stratum with rule set v1, and draws with a seed.
- **A scheduled job** every minute draws a round that the panel requested.
- **Two screens:** Labelling (blind) and Label rounds (start, follow, settle, close, export).
- **A guide** in English and Arabic, with the proposed meaning of "harm if missed" (G16).

Approach and alternatives: `research.md` D-DE-01…D-DE-15.

## Technical Context

**Language/Version**: PHP 8.4 with Laravel 12 and Filament 5 (`apps/ai-control`); Python 3.12 with SQLAlchemy Core and Dramatiq
(`apps/ai-api`); SQL in the revision.
**Primary Dependencies**: existing only. **No new library, container, queue or setting in `.env`.**
**Storage**: Postgres 16, revision `0018` ([data-model.md](data-model.md)).
**Testing**: pytest and PHPUnit against `injaz_ai_test` only, acting as `ai_app` and `ai_control`.
**Target Platform**: Docker Compose on the existing VPS. No superuser step.
**Project Type**: web service, workers and an admin panel (modular monolith)
**Performance Goals**: a round ready within two minutes; a fixed number of queries on each new page; one small query a minute
when no round waits.
**Constraints**:
- the sampler reads moderation tables and writes none;
- the labelling page reads no table that holds an outcome or a model reading;
- no text, title or name in the new tables or the logs;
- no percentage, average or score on a screen;
- every new text in English and Arabic.

**Scale/Scope**: about 50 files: 1 revision, about 8 Python source files, about 16 PHP source files, about 18 test files, the
guide and documents.

## Constitution Check

*Checked before research and again after design: it passes, with no deviation.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** the revision (up, down, up; refused with labels) and every privilege as each real role; every stratum and the order of its rules; the sharing, over random populations; the same seed twice; the exact weights; a draw that fails half way; blindness, by page, page data and queries; two people and two labels; every pair of answers; access by address, update, feature and organisation; counts against a hand count; no text in tables and logs; the moderation figures across `0018`. **Exempt:** layout and colours, the guide's prose, documents. |
| 2 | Database tests | `injaz_ai_test` only, through the existing guards. PHP uses `DatabaseTransactions`. SC-1103's comparison on development is a manual, read-only step of the smoke. |
| 3 | `injazedu/` | Not touched. |
| 4 | Git | Operator only: branch, commits, PR, merge, deploy. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Each task maps to DE-M1a-E1…E5, DE-M0-E1 and A1–A5, through FR-1101…FR-1135 and SC-1101…SC-1115. |

## Project Structure

### Documentation (this feature)

```text
specs/019-de-m1a-labelling/
├── plan.md                      # this file
├── research.md                  # F51–F59, D-DE-01…D-DE-15, risks
├── data-model.md                # revision 0018
├── quickstart.md                # smoke, deploy, first round, rollback
├── contracts/sampling.md        # R, F, S, A, C, J, N, L
├── contracts/labelling.md       # X, B, Q, V, D, E, N, L and every string
├── checklists/requirements.md
└── tasks.md                     # /speckit-tasks
docs/runbooks/labelling-guide.md # DE-M0-E1, for approval
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0018_labelling.py                      # NEW
├── app/
│   ├── domain/moderation/label_frame.py                    # NEW, pure: BurstFacts, stratum_of()
│   ├── application/moderation/label_frame.py               # NEW: read_frame(), read_context(); reads only
│   ├── domain/labelling.py                                 # NEW, pure: shares, allocate(), draw()
│   ├── application/labelling/rounds.py                     # NEW: draw_requested_round()
│   ├── infrastructure/models_labelling.py                  # NEW: the tables
│   ├── workers/tasks/labelling.py                          # NEW: draw_label_rounds(tenant_id)
│   ├── workers/main.py, scheduler_main.py                  # the actor; the job
│   └── application/health_parts.py                         # JOBS
└── tests/labelling/, tests/platform/, tests/support/       # NEW; AMENDED (dated)
apps/ai-control/
├── app/Models/{LabelRound,LabelStratum,LabelSample,DecisionLabel}.php               # NEW
├── app/Services/{LabelRoundService,LabelService,LabelRefused}.php                   # NEW
├── app/Support/{LabelBurst,LabelCounts,LabellingGuide}.php                          # NEW: the blind reader; counts; the guide
├── app/Support/{Audit,AuditSentence,HealthSentence,OrganisationAccess,Permission}.php
├── app/Filament/Pages/{Labelling,LabelRounds,LabelRoundDetails}.php                 # NEW, with their views
├── lang/ar.json
└── tests/                                                  # NEW: Labelling*, LabelRound*; AMENDED (dated): lists and counts
docs/**, specs/014…, 017…, 018…, CLAUDE.md                  # dated notes, status
```

**Structure decision:**
- `app/domain/labelling.py` and `app/application/labelling/` import nothing from moderation. The task in `app/workers/` gives
  them moderation's reader, as a port (D-DE-03).
- `LabelBurst` is the only PHP code that reads message text for a labeller. It selects named columns of `telegram_messages` and
  `telegram_users.is_bot`, and nothing else, so blindness has one place.
- The draw runs in `tenant_transaction`, on one connection, so row-level security in PF-M5 needs no change here.

### Implementation order

Each step ends with `make check` green. **One deploy, after step 6.** `tasks.md` has the tasks.

1. **E1, revision `0018`,** tests first, with the permissions, the feature and its guard in PHP. (the base of every story)
2. **E2, the sampler and the job.** (US1, Python half)
3. **Label rounds: start and status.** (US1, panel half)
4. **E3, the Labelling page and the guide.** (US2)
5. **E4, disagreements,** then **E5, counts, closing and export.** (US3, US4)
6. The figure snapshot, the query budget, documents, the development smoke, then the operator's deploy. (US5)

The first round can start after step 4. If the timebox runs out, step 5 can follow later without a new revision.

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| Three tables beside `decision_labels` | A round must be started and followed in the panel, N and n must be kept, and both people must see the same messages | Everything in one table: weights repeated in each label, and nothing to show before the first label |
| A scheduled job for a rare act | The panel has no other way to ask Python for work | A command breaks R-12; a new HTTP path needs its own authentication |
| Code in three places | Checks 1, 2 and 5, which are project rules | One module would break one of them |
