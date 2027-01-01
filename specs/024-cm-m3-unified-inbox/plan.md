# Implementation Plan: CM-M3 — The unified inbox

**Branch**: `cm-m3/unified-inbox` | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md), approved 2026-12-31
**Input**: `specs/024-cm-m3-unified-inbox/spec.md`; the plan of record, `docs/plan/communication/omnichannel-communication-plan.md` §8 and §15 CM-M3

## Summary

A team gets one page on which it reads and answers WhatsApp messages. Most of what it needs is there since CM-M1 and CM-M2; this milestone puts it on a screen and closes the gaps between two people.
- **In the database:** who has a conversation, since when a customer waits, and one order of messages, replies, notes and events, each defined once. One function takes a conversation and stores the reply in the same step.
- **On the page:** a list, a conversation and a customer. A small question every 4 seconds asks whether anything is new, and only what changed is drawn again. What is typed stays in the browser.
- **Files:** pictures, voice and video are shown if their first bytes say what they are. Marked documents open only for some, and each opening is recorded.
- **Proof:** ten simulated agents for 30 minutes, first in development, then once on the server beside the real panel.

Approach and alternatives: `research.md` §2, §3 and §5, D-CM-83…D-CM-130.

## Technical Context

**Language/Version**: PHP 8.4 with Laravel 12, Filament 5.10 and Livewire 4.4 (`apps/ai-control`), Python 3.12 (`apps/ai-api`: the revision, tests and the drill), bash, nginx 1.24, one stylesheet and one script by hand.
**Primary Dependencies**: none new. Alpine comes with Livewire.
**Storage**: Postgres 16, revision `0023` ([data-model.md](data-model.md)). The media store and the uploads folder as they are.
**Testing**: PHPUnit and pytest against `injaz_ai_test` only, with the real logins. No test calls Meta. The browser's part is tried by a list, in a real browser (D-CM-111).
**Target Platform**: Docker Compose on the existing VPS. **Operator steps:** one nginx step with sudo, and the hour for the test with ten agents.
**Project Type**: admin panel on a modular monolith
**Performance Goals**: a new message on the open conversation within 5 seconds and in the list within 15 (FR-1610); 95 % of refreshes under 300 ms with ten agents and 300,000 messages (SC-1608); the same number of questions with 10 and 1,000 conversations (SC-1613).
**Constraints**:
- one press is one message, and a free conversation is taken by exactly one person;
- every act asks again who may do it, inside the step that acts;
- the panel can cancel a waiting reply and can change nothing else of a reply;
- nothing of a stranger is run, and nothing is fetched from another server;
- no text, name, number, file name or searched word in a log, an address or the history;
- four threads and 512 MB for the panel, as today;
- moderation, its figures, labelling, the bot and Channels stay as they are.

**Scale/Scope**: about 90 files: 1 revision, about 30 PHP source files with views, 1 stylesheet, 1 script, about 30 test files, the drill, 1 operator script, documents. Smaller than CM-M2; most of it is the page.

## Constitution Check

*Checked before research and again after design: it passes, with no deviation.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** two replies for one free conversation, 100 times; cancel against send; every act for each role, own and foreign organisation; every right, column by column; what a stranger's text and file could do; each opening of a marked document; stops and taking them back; what is new for whom; planted names and texts in logs and history; the number of questions per page; ten agents. **Exempt:** colours and layout, and the small script in the browser, looked at in the smoke |
| 1, amended 2027-01-01 | Constitution I 1.1.0, from group 7 on | Each open test has one of the six reasons. What goes and what stays: `tasks.md`, "Review of the open test tasks", approved by the operator |
| 2 | Database tests | `injaz_ai_test` only, through the existing guards; PHP uses `DatabaseTransactions`. The load test in development makes `injaz_ai_inbox_test` for itself and drops it |
| 3 | `injazedu/` | Not touched |
| 4 | Git | Operator only: commits, PR, merge, deploy. The Spec Kit Git hooks are skipped. The branch exists since 2026-12-31 at the operator's request |
| 5 | Traceable | Each task maps to CM-M3-E1…E9 and A1…A8 through FR-1601…FR-1657 and SC-1601…SC-1613 |

**R-12** (master §5.5): the Controls table is in the spec.

## Project Structure

### Documentation (this feature)

```text
specs/024-cm-m3-unified-inbox/
├── spec.md                          # approved 2026-12-31
├── plan.md                          # this file
├── research.md                      # F166…F197, D-CM-83…D-CM-130, risks, evidence
├── data-model.md                    # revision 0023, rights, retention
├── quickstart.md                    # smoke, walkthrough, deploy, the test with ten agents, rollback
├── contracts/inbox-page.md          # P, F, C, E, K, M, Q, H, W, N, L
├── contracts/working-together.md    # H, S, T, G, Z, C, Q, O, R, N, L
├── contracts/files.md               # V, R, M, U, N, L
├── contracts/news-and-load.md       # Q, J, X, D, G, N, L
├── checklists/requirements.md
└── tasks.md
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0023_unified_inbox.py                  # NEW
├── app/application/communication/stops.py                  # knows `cleared`
└── tests/{platform,communication,unit,support}/            # NEW and AMENDED (dated)
apps/ai-control/
├── app/Filament/Pages/{Inbox,QuickReplies,InboxLabels}.php # NEW
├── app/Livewire/InboxConversation.php                      # NEW: the conversation with its customer
├── app/Http/Controllers/{InboxNews,DownloadSentFile}.php   # NEW
├── app/Http/Controllers/DownloadAttachment.php, app/Http/Middleware/GuardUploads.php, app/Policies/MessageAttachmentPolicy.php
├── app/Services/{InboxRules,InboxRefused,LockedConversation,InboxService,ReplyService,ConsentService,InboxLabelService,QuickReplyService}.php    # NEW
├── app/Services/TestMessageService.php                     # uses ReplyService
├── app/Support/{InboxList,InboxRow,InboxPulse,InitialsAvatar,InboxTimeline,InboxCustomer,InboxWords,DatabaseError,ShownFile,ShownText,CustomerSearch}.php                      # NEW: reading
├── app/Support/{Permission,Audit,AuditSentence,AuditNames,ReplyResult,TemplateValues}.php
├── app/Models/{InboxLabel,QuickReply}.php                  # NEW
├── resources/views/filament/inbox/                         # NEW
├── public/{css,js}/inbox.{css,js}                          # NEW
├── lang/ar.json
└── tests/                                                  # NEW and AMENDED (dated)
infra/nginx/{ai-control.injazedu.co,injazedu-ai-limits}.conf    # two locations, two zones, two numbers
scripts/
├── check_communication.sh                                  # the new modules, no address of another server in the page
├── dev/inbox_load.py                                       # NEW: ten agents, in development only (amended 2027-01-01)
└── prod/sudo/07-inbox.sh                                   # NEW
docs/**, specs/017…, 020…, 021…, 023…, CLAUDE.md            # dated notes, status
```

**Structure decision:**
- Reading and acting are apart: `app/Support/Inbox*` only reads and chooses words; `app/Services` acts, and only through the database's functions.
- `ReplyService` is the only PHP code that calls `reply_to_conversation` and `enqueue_outbound`.
- No worker, no queue and no Python path of a message changes. The panel's page only looks at what they store.

### Implementation order

Approved by the operator on 2026-12-31. The steps are built in 15 groups, each of which fits a session: [tasks.md](tasks.md), "Groups". Each group ends with `make check` green. **One deploy, after step 7.**

1. **What is measured first, and revision `0023`,** tests first: views, functions, rights, trigger, permissions, retention. (the base of all)
2. **Reading:** the page with its list, conversation and customer, and "anything new?". → *tried in a browser*
3. **Answering and working together:** the field, take, assign, states. → *tried with two browsers*
4. **What became of it:** states, templates, waiting, cancelling, what stands in place of the field.
5. **Files, marks, uploads.** → *tried with a phone*
6. **Stops; notes, labels, quick replies; finding; the number in the menu; history and words.**
7. **nginx, the test with ten agents in development, amendments, faults on purpose, the whole smoke, the review, documents.**

Then the operator: the walkthrough with two people, approval, CM-M2 first, commit and merge, the deploy, the nginx step, and a short smoke on the server (amended 2027-01-01: no drill there).

### What changes in earlier contracts

With the implementation, each as a dated note that keeps the old text (T1762):

| Where | Clauses | Now |
|---|---|---|
| 017 `contracts/panel-access.md` | X2: three pages more; parts of a page are walked too | [the page](contracts/inbox-page.md) P |
| 018 `contracts/audit-history.md` | S: the group "Inbox" | the page H |
| 020 `data-model.md`, `contracts/messaging-core.md` | `take_conversation`; "`cancelled` has no way in yet"; the actions of `contact_consents` | [working together](contracts/working-together.md) T, C, O |
| 020 `contracts/messaging-policy.md` | K: a third word in the state | working together O6 |
| 021 `contracts/media-store.md` | R1–R5, N4; EC-4 | [files](contracts/files.md) V, R, M |
| 023 `contracts/sending.md` | U1: who may upload, and how many at a time | files U |
| 023 `contracts/receiving.md` | S3: `cleared` | working together O6 |
| 023 `contracts/channels-panel.md` | A6: the test message goes through `ReplyService` | working together T6 |
| Multi-tenant §7.2, §10.1 row 7a | permissions of roles; the class exists, its period stays open | data-model §6, §7 |
| Communication plan §8, §15 CM-M3 | the table of the spec's "Provenance" | spec |

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| An address of its own for "anything new?" | Every refresh of the panel goes through one address, so nginx could not give the inbox its own limit (F169) | Livewire's own polling: each time everything is drawn, for each agent, also when nothing happened (F170) |
| A page of our own beside Filament's tables | A list that stays while one answers | Two Filament pages: back and forth for every customer |
| A right of the panel to change a reply, with a trigger | A person must be able to take back what waits for hours | The right alone: a mistake in the panel could send a message twice (F182). A request to the worker: up to 5 seconds in which it may leave |
| A third word for consent | Taking back a mistake must not say that the customer agreed (F187) | `opt_in`: an invented agreement, against Meta's rule |
| A drill with its own panel, nginx and database | Only there the number of SC-1608 means something, and real tables would keep invented customers for good | A Mac only: much faster than the server. **Amended 2027-01-01 (D-CM-132): the Mac only, and the pilot is watched** |
