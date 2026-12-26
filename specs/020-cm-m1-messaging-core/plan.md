# Implementation Plan: CM-M1 — The messaging core, with a fake channel

**Branch**: `cm-m1/messaging-core` (suggested; the operator creates it) | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)
**Input**: `specs/020-cm-m1-messaging-core/spec.md`; the plan of record,
`docs/plan/communication/omnichannel-communication-plan.md` §15 (CM-M1)

## Summary

Customer messages are stored once, replies leave at most once and only when the rules allow it, and stop means stop. All of it is
proven with a fake channel.
- **Revision `0019`,** adding only: 18 tables, three views, the shared transition functions, six retention classes.
- **A pure core:** `policy_v1`, the state rules, the stop and start words, the normalised events.
- **A dispatcher every 5 seconds** that reads Postgres and hands out work, and two tasks: process a delivery, send a reply.
- **The channel contract** and a fake channel in the tests. The application's own list of channels is empty.
- **One line in System health,** Messaging. No other screen.

Approach and alternatives: `research.md` D-CM-01…D-CM-22.

## Technical Context

**Language/Version**: Python 3.12 with SQLAlchemy Core and Dramatiq (`apps/ai-api`); PL/pgSQL in the revision; PHP 8.4 with
Laravel 12 and Filament 5 for the words of System health and the tests of the shared functions (`apps/ai-control`).
**Primary Dependencies**: existing only. **No new library, container or setting in `.env`.** Two queues on the existing
`ai-worker`.
**Storage**: Postgres 16, revision `0019` ([data-model.md](data-model.md)). Redis holds queues and one short mark, never a truth.
**Testing**: pytest and PHPUnit against `injaz_ai_test` only, acting as `ai_app` and `ai_control`. No provider is ever called.
**Target Platform**: Docker Compose on the existing VPS. No superuser step.
**Project Type**: web service, workers and an admin panel (modular monolith)
**Performance Goals**: a delivery processed, and an allowed reply sent, within 15 seconds; an idle dispatcher costs two small
indexed queries, and one more per organisation.
**Constraints**:
- no text, name, address, provider's number or error text in a log, an event, a decision or a health note;
- no channel call without a recorded `allow`, and none after an unknown outcome;
- communication and moderation import nothing from each other;
- `purge_content()` and the Telegram classes stay byte for byte.

**Scale/Scope**: about 60 files: 1 revision, about 18 Python source files, 1 PHP source file, about 24 test files, documents.

## Constitution Check

*Checked before research and again after design: it passes, with no deviation.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** the revision (up, down, up; refused with customer data) and every privilege as each real role; every delivery three times and in every order; two real sessions on one reply, one contact and one conversation; each outcome of a send, with the channel's calls counted; every order of the statuses; each rule at its limits; every stop and start word and 40 near misses; a worker that dies at each step; Redis emptied; every function against another organisation's rows; no text in logs; the figures across `0019`. **Exempt:** documents, the wording of agents' sentences until a screen shows them. |
| 2 | Database tests | `injaz_ai_test` only, through the existing guards. PHP uses `DatabaseTransactions`. |
| 3 | `injazedu/` | Not touched. |
| 4 | Git | Operator only: branch, commits, PR, merge, deploy. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Each task maps to CM-M1-E1…E7, PF-M4-E2 and E4, and A1–A9, through FR-1201…FR-1238 and SC-1201…SC-1214. |

## Project Structure

### Documentation (this feature)

```text
specs/020-cm-m1-messaging-core/
├── spec.md                          # with the three parts to approve
├── plan.md                          # this file
├── research.md                      # F60–F74, D-CM-01…D-CM-22, risks
├── data-model.md                    # revision 0019
├── quickstart.md                    # checks, deploy, rollback
├── contracts/messaging-policy.md    # F, R, V, K, N, L
├── contracts/messaging-core.md      # A, I, D, P, C, O, S, B, H, N, L
├── checklists/requirements.md
└── tasks.md
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0019_messaging_core.py                 # NEW
├── app/
│   ├── domain/communication/                               # NEW, pure
│   │   ├── events.py                                       #   normalised events, ParsedBody, SendOutcome, SendRequest
│   │   ├── policy.py                                       #   SendFacts, policy_v1, Verdict
│   │   ├── keywords.py                                     #   keywords_v1, the comparison form
│   │   └── sending.py                                      #   what follows each outcome, the pauses
│   ├── application/communication/                          # NEW
│   │   ├── inbox.py                                        #   record_inbound()
│   │   ├── accounts.py                                     #   whose number a delivery names
│   │   ├── dispatch.py                                     #   the dispatcher's pass
│   │   ├── processing.py                                   #   one delivery
│   │   ├── contacts.py                                     #   person, addresses, thread
│   │   ├── sending.py                                      #   the only caller of send()
│   │   └── health.py                                       #   the counts of the Messaging line
│   ├── providers/channels/{base,registry}.py               # NEW: the contract; the empty list
│   ├── infrastructure/{queue,logging}.py                   # two queues; four log keys
│   ├── workers/tasks/channels.py                           # NEW: the three tasks
│   ├── workers/main.py, scheduler_main.py, main.py         # the tasks, the job, the health probe
│   ├── application/platform/…                              # load_tenant_subject: two tables
│   └── application/{health_parts,health_probes}.py         # the part, the queues, the job
└── tests/communication/, tests/platform/, tests/support/   # NEW, with fake_channel.py; AMENDED (dated)
apps/ai-control/
├── app/Support/HealthSentence.php, lang/ar.json            # the words of contract H
└── tests/Feature/                                          # AMENDED (dated)
infra/docker-compose.yml                                    # ai-worker: three queues
scripts/check.sh, scripts/check_communication.sh            # check 6, NEW
scripts/check_tenant_context.sh                             # the one exception of check 5
docs/**, specs/014…, 015…, 016…, 018…, CLAUDE.md            # dated notes, status
```

**Structure decision:**
- `app/workers/tasks/channels.py` is the only place that knows both sides: it passes moderation's normaliser to the stop words
  (D-CM-12).
- The shared changes of a conversation are SQL functions, so that the panel (CM-M3) and the workers cannot differ (R-8).
- The Python side writes plain SQL, as the retention engine does, so there is no second description of the tables in Python.
- `app/application/communication/sending.py` is the only caller of a channel, so "never without an allow" has one place.

### Implementation order

Each step ends with `make check` green. **One deploy, after step 7.** `tasks.md` has the tasks.

1. **E1, revision `0019`,** tests first, with its functions, privileges, retention classes and conformance. (the base of every
   story)
2. **E2 and E3, the pure core and the channel contract,** with the fake channel. (US3's rules, US4's words)
3. **E4, receiving:** the dispatcher's first half, processing, contacts and conversations. (US1)
4. **E5, sending:** the dispatcher's second half, the send, the statuses. (US2, US3)
5. **E6, stop and start,** joined to receiving and sending. (US4)
6. **Failure and health:** Redis emptied, dead workers, the Messaging line. (US5)
7. **E7 and polish:** the checks, the figure snapshot, documents, the smoke, then the operator's deploy. (US6)

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| 18 tables at once | The operator approves the model once, and CM-M2, CM-M3 and PF-M4a build on it in turn | Tables per milestone: four approvals, and conversations without their notes, labels and consents |
| Functions in the database | The panel and the workers change the same conversations | Two implementations in two languages would drift (R-8) |
| One task without an organisation | A delivery has none until its account is found | One dispatcher per organisation cannot find the organisation of a delivery |
| A dispatcher besides the queues | A queue can lose its content; a customer's message may not get lost | Redis as the only list (R-1) |
