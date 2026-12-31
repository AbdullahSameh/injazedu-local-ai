# Implementation Plan: CM-M2 — WhatsApp, for real

**Branch**: `cm-m2/whatsapp-channel` (suggested; the operator creates it) | **Date**: 2026-12-29 | **Spec**: [spec.md](spec.md), approved 2026-12-29
**Input**: `specs/023-cm-m2-whatsapp-channel/spec.md`; the plan of record, `docs/plan/communication/omnichannel-communication-plan.md` §15 CM-M2

## Summary

The messaging core gets its first real channel. Meta itself confirms accounts and numbers, messages and files come in, replies go out within WhatsApp's rules, and the system notices by itself
when an account is blocked or a token ends.
- **Asking Meta:** every question is a row in Postgres. The panel or a job adds it, the worker asks, and the answer decides. News from Meta is only a reason to ask.
- **Receiving:** a pure reader for Meta's deliveries, a safer rule for whose phone number it is, a stop that holds for the organisation, and limits so that no app stops the others.
- **Files:** a new service, `ai-media`, fetches incoming files and uploads outgoing ones, away from messages and moderation.
- **Replying:** `policy_v2` with "wait" as a real answer, one table for all of Meta's errors, and a test message that is an ordinary reply.
- **The panel:** a page for each number and account, two switches, warnings, history, System health.

Approach and alternatives: `research.md` §3, D-CM-23…D-CM-65.

## Technical Context

**Language/Version**: Python 3.12 (`apps/ai-api`), PHP 8.4 with Laravel 12, Filament 5 and Livewire 4 (`apps/ai-control`), bash, nginx 1.24.
**Primary Dependencies**: none new. `httpx` and PyNaCl are there (D-CM-65).
**Storage**: Postgres 16, revision `0022` ([data-model.md](data-model.md)); the volume `media-data`; a new volume `uploads-data`. Redis for Dramatiq only.
**Testing**: pytest and PHPUnit against `injaz_ai_test` only, with the real logins. Meta is played by a scripted server inside the tests; no automatic test calls Meta. The test number is used by hand, in development.
**Target Platform**: Docker Compose on the existing VPS. **Operator steps:** one nginx step with sudo (uploads to the panel), and the values at Meta.
**Project Type**: web services, workers and an admin panel (modular monolith)
**Performance Goals**: a delivery is processed within 5 seconds as a rule and 15 at most (SC-1515); 95 % of files are stored within 60 seconds (SC-1503); a delivery of 1,000 changes is read in under half a second (FR-1520).
**Constraints**:
- no account counts without Meta's answer, whoever asks and with whichever login;
- a reply leaves at most once, and only after an `allow` in the step before it;
- no token, secret, PIN, name, number, text or address of a call in a log, an error or the history;
- the panel calls nobody; the public service gains one column and one field of its view, and no other right;
- everything is off after the deploy; moderation, its figures and the existing pages stay as they are.

**Scale/Scope**: about 130 files: 1 revision, about 20 Python and 25 PHP source files, about 50 test files with fixtures, 1 service, 1 operator script, documents. Somewhat larger than PF-M4b.

## Constitution Check

*Checked before research and again after design: it passes, with no deviation.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** every way to confirm an account, by each login; every right, column by column; each documented message, status, news and error; whose message it is when phone numbers and IDs change; a stop across numbers; a reply at most once when the worker dies at each step; a file that is wrong, late, too large or from a strange server; planted secrets everywhere; one organisation at its limit beside another; the renewal of a token in the middle of sending. **Exempt:** colours and layout, looked at in the smoke; Meta's own behaviour, tried with the test number |
| 2 | Database tests | `injaz_ai_test` only, through the existing guards; PHP uses `DatabaseTransactions`. The smoke uses development |
| 3 | `injazedu/` | Not touched |
| 4 | Git | Operator only: branch, commits, PR, merge, deploy. The Spec Kit Git hooks are skipped |
| 5 | Traceable | Each task maps to CM-M2-E1…E16 and A1…A12 through FR-1501…FR-1562 and SC-1501…SC-1516 |

**R-12** (master §5.5): the Controls table is in the spec.

## Project Structure

### Documentation (this feature)

```text
specs/023-cm-m2-whatsapp-channel/
├── spec.md                          # approved 2026-12-29
├── plan.md                          # this file
├── research.md                      # F129…F165, D-CM-23…D-CM-65, risks, evidence
├── data-model.md                    # revision 0022, rights, services and volumes
├── quickstart.md                    # smoke, the test number, deploy, real values, rollback
├── contracts/asking-meta.md         # G, Q, A, B, C, R, T, M, N, L
├── contracts/receiving.md           # P, I, S, W, F, X, N, L
├── contracts/sending.md             # O, U, M, E, R, D, N, L
├── contracts/channels-panel.md      # P, A, C, D, R, H, S, W, N, L
├── checklists/requirements.md
└── tasks.md
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0022_whatsapp_channel.py               # NEW
├── app/
│   ├── domain/communication/
│   │   ├── events.py                                       # AccountNews, IdentityChange, file name
│   │   ├── policy.py                                       # policy_v2 beside policy_v1
│   │   ├── templates.py                                    # NEW: template_fits
│   │   └── files.py                                        # NEW: the kind of a file by its first bytes
│   ├── providers/channels/
│   │   ├── base.py, registry.py                            # Credentials, upload_media; "whatsapp_cloud"
│   │   └── whatsapp_cloud/{graph,parse,send,errors,media,account}.py    # NEW: the only caller of Meta
│   ├── application/communication/
│   │   ├── meta_questions.py, meta_state.py                # NEW: Q, A, B; C, M, T
│   │   ├── files.py                                        # NEW: downloads, uploads, tidying
│   │   ├── contacts.py, processing.py, accounts.py         # I, S, W
│   │   ├── sending.py, dispatch.py                         # O, D; questions and files handed out
│   │   ├── credentials.py                                  # app secret, PIN, a renewed token
│   │   └── upkeep.py, health.py, channel_status.py         # hourly questions, load of apps, notes
│   ├── application/{health_parts,health_service}.py        # the part "files", the notes, the jobs
│   ├── infrastructure/{vault,media_store,queue}.py         # seal(); tidy; channel_media
│   ├── ingress_main.py                                     # body_bytes, over_limit, two large places per app
│   ├── workers/tasks/channels.py                           # ask_meta, fetch_file, upload_reply_file, channel_upkeep, tidy_files
│   └── scheduler_main.py                                   # two jobs
└── tests/{unit,communication,platform,health,support}/     # NEW and AMENDED (dated); support/scripted_meta.py, fixtures/meta/
apps/ai-control/
├── app/Filament/Pages/{ChannelNumberDetails,WhatsappAccountDetails}.php              # NEW
├── app/Filament/Pages/{Channels,MetaApps,MetaAppDetails}.php, Concerns/              # tests, switches, banner; Confirm goes
├── app/Services/{MetaQuestionService,TestMessageService}.php                         # NEW
├── app/Services/{ChannelService,ChannelRules,MetaAppService,SecretService}.php
├── app/Support/{ChannelWarnings,MetaWords,TemplateValues}.php                        # NEW: R4; W2–W5; the fields of a template
├── app/Support/{ChannelStatus,ChannelsOverview,Audit,AuditSentence,AuditNames,HealthSentence,Vault}.php
├── app/Models/                                             # NEW: MetaQuestion, MetaConnectionState, MetaNumber, MetaAppLoad, MessageTemplate, Contact, Conversation…
├── config/filesystems.php, config/livewire.php             # the folder for uploads; 100 MB
├── docker/prod/php.ini, Dockerfile.prod, lang/ar.json
└── tests/                                                  # NEW and AMENDED (dated)
infra/
├── docker-compose.yml, docker-compose.prod.yml             # ai-media, uploads-data
└── nginx/ai-control.injazedu.co.conf                       # one location for uploads
scripts/
├── check_communication.sh, check_tenant_context.sh         # new modules, private names, two actors
└── prod/deploy.sh, prod/sudo/06-panel-uploads.sh           # the new service; NEW
docs/**, specs/018…, 020…, 021…, 022…, CLAUDE.md            # dated notes, status
```

**Structure decision:**
- `whatsapp_cloud/` is the only code that knows Meta's words and addresses. It gets credentials for one call, and no database.
- What Meta says is stored by the worker alone; what follows from it (blocked, confirmed, steps, a stop, the rules) is decided once, in SQL or in the pure domain. PHP chooses words.
- `app/workers/tasks/channels.py` stays the only place that joins the channel with Dramatiq, and moderation imports nothing of it.

### Implementation order

Each step ends with `make check` green. **One deploy, after step 7.** The three steps in which the test number is tried are marked.

1. **Revision `0022`,** tests first: tables, triggers, rights, views, functions, conformance. (the base of all)
2. **Connect** (E10, E13, E14, E12, E16): the caller of Meta, questions, confirming, registering, switches, renewal, and their pages. → *try with the test number*
3. **Receive** (E1, E3): the reader, limits per app, people, stop, news, files. → *try with the test number*
4. **Reply** (E2, E4, E5, E6): `policy_v2`, uploads, sending, errors, templates, the test message. → *try with the test number*
5. **Stay connected** (E9, E15): blocking and releasing from every side, warnings, System health. Then the lists of templates, quality and limits (E4).
6. **History, access and words** across all pages; the release: `ai-media`, nginx, the deploy script.
7. **Amendments, faults on purpose, the whole smoke, the review, documents.**

Steps 2, 3 and 4 need the step before them only for the try. Their code depends on step 1.

Then the operator: approval of the result, commit and merge, the deploy, the nginx step, and later the real values.

### What changes in earlier contracts

With the implementation, each as a dated note that keeps the old text (T1590):

| Where | Clauses | Now |
|---|---|---|
| 022 `spec.md`; `contracts/channels-panel.md` | FR-1406, FR-1423, EC-4; P2, A3, A4, A11, A12, S7, R1, R4, R5, N3, L1–L3, L5 | [the panel](contracts/channels-panel.md) |
| 022 `data-model.md`, `research.md` | rights of `ai_app` and `ai_control`; D-PF-152, D-PF-159 | data-model §3, §7 |
| 022 `contracts/deliveries.md`; `webhook-addresses.md` | F1, C4; D5, W (503 for an app over its limit) | [receiving](contracts/receiving.md) W, X |
| 022 `contracts/vault.md` | who may seal; O4 | [asking Meta](contracts/asking-meta.md) R, T |
| 020 `spec.md`; `contracts/messaging-core.md` | FR-1207, FR-1222, FR-1228; C2, O, H2 | receiving I; [sending](contracts/sending.md) O, D |
| 020 `contracts/messaging-policy.md`; `data-model.md` | F, R, L2; `message_templates`, `channel_accounts` | sending R; receiving S; data-model §2, §3 |
| 021 `contracts/media-store.md` | K2 (who writes), L1 | receiving F; sending U |
| 018 `contracts/system-health.md`, `audit-history.md` | H1, H3, the jobs; S | the panel S, H |
| 017 `contracts/panel-access.md` | X2: two pages more | the panel P |
| multi-tenant §5 rule 3, §10 | two rights; two classes of row 7 | data-model §6, §7 |
| Communication plan §15 | E1's folder; E3's queue; E11's dedicated address; P6 "in Redis" | D-CM-31, D-CM-41, D-CM-44, D-CM-56 |
| `scripts/check_tenant_context.sh` | two more actors without an organisation: `channel_upkeep`, `tidy_files` | they find the organisation, as the dispatcher |

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| A new service, `ai-media` | A file of 100 MB would hold a thread of replies, alerts and moderation for minutes | A queue in `ai-worker`: its threads are shared, and its memory is too small |
| Questions as rows | The panel may not call Meta, and an answer must survive a crash and be seen by everyone | A call from the panel (R-3 forbids it); Redis: lost at a restart, and not in the history |
| Two homes for "not usable": paused and blocked | Meta's "fine again" must not start what a person has paused | One state: whoever writes last wins |
| A second policy beside the first | Old decisions name `policy_v1`, and must stay explainable | Changing `v1`: its hash and old decisions would no longer fit |
| The worker may write a sealed token | A token with an end date would otherwise stop the organisation every 60 days (D-PF-169) | Renewal by hand: one forgotten date, and no reply leaves any more |
| A volume between panel and file service | The panel must not write in the customers' files | One volume for both: a mistake in the panel could overwrite what a customer sent |
