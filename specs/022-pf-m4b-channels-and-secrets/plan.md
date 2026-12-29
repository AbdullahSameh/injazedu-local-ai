# Implementation Plan: PF-M4b — Channels, Meta apps and encrypted secrets

**Branch**: `pf-m4b/channels-and-secrets` (created by the operator) | **Date**: 2026-12-28 | **Spec**: [spec.md](spec.md), approved 2026-12-28
**Input**: `specs/022-pf-m4b-channels-and-secrets/spec.md`; the plan of record,
`docs/plan/platform/intelligence-platform-master-plan.md` §14.4 (PF-M4b) and §4.7

## Summary

WhatsApp accounts, numbers, Meta apps, webhook addresses and their secrets move from server files into the panel, for any number of organisations.
Nothing is received or sent yet.
- **The vault:** the panel encrypts a secret for the service that needs it, and cannot read it back. Two key pairs, made and rotated by one script.
- **Apps, accounts, connections:** an organisation's right to an app is a row, and foreign keys hold everything to it. An account counts only when confirmed, and then belongs to its organisation for ever (D-PF-161).
- **An address per app:** the public service knows from the address which app's secret to check. It reads one view, and can still do nothing but add
  a delivery.
- **Sorting by organisation:** one delivery gets a part per place (account and number), each with its organisation, its own state and tries. A part counts only through the app that
  signed it.
- **Two pages:** Channels for an organisation, Meta apps for the platform. History, status, one permission, one feature.

Approach and alternatives: `research.md` D-PF-118…D-PF-152.

## Technical Context

**Language/Version**: Python 3.12 (`apps/ai-api`), PHP 8.4 with Laravel 12 and Filament 5 (`apps/ai-control`), bash, nginx 1.24.
**Primary Dependencies**: one new: PyNaCl 1.6.2 (sealed boxes; wheels for our platforms, F110). PHP uses its own libsodium.
**Storage**: Postgres 16, revision `0021`: 12 tables, 2 views, 2 functions ([data-model.md](data-model.md)). Two key folders on the server. No Redis.
**Testing**: pytest and PHPUnit against `injaz_ai_test` only, with the real logins. The channel is CM-M1's fake one, extended by accounts. Meta is
never called.
**Target Platform**: Docker Compose on the existing VPS. **Operator steps:** the key script before and after the deploy, the nginx script with sudo,
the short drill.
**Project Type**: web services, workers and an admin panel (modular monolith)
**Performance Goals**: at 20 a second, 99 of 100 answers within 1 second and all within 5 (SC-1410); a change of a secret or a switch counts within
30 seconds.
**Constraints**:
- no value of a secret leaves the panel's form, and no key is where the panel or `ai-api` runs;
- the public service stays under 192 MB, and may add a delivery and read one view;
- an organisation never sees or learns of another's part, account or number;
- receiving and sending stay locked in the database;
- moderation, its figures, all existing pages with their number of queries, and `/health` stay as they are;
- Postgres is not restarted; each organisation's change writes one audit event.

**Scale/Scope**: about 110 files: 1 revision, about 14 Python source files, about 30 PHP source files, about 35 test files, 1 key script, nginx and
its script, the drill, documents. About twice PF-M4a.

## Constitution Check

*Checked before research and again after design: it passes, with no deviation.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** every combination of own, shared, ended and unconfirmed when sorting; one organisation's failure beside another's; every right of all three logins, column by column; planted secrets in everything that comes out, also after each error; a value sealed by PHP and opened by Python, and the reverse; a secret replaced, leaked, revoked and rotated under traffic; two people at once; every row of the answers' table; the list of addresses when the database is slow, down and back; each act's permission, organisation, audit event and sentence; up, down and up of `0021`. **Measured:** speed and memory on the server, rotation in development. **Exempt:** documents; the scripts' messages; how the pages look. |
| 2 | Database tests | `injaz_ai_test` only, through the existing guards; PHP uses `DatabaseTransactions`. The drill uses `injaz_ai_drill_test`, which its script creates and drops. The smoke uses development with a synthetic organisation. |
| 3 | `injazedu/` | Not touched. |
| 4 | Git | Operator only: commits, PR, merge, deploy. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Each task maps to PF-M4-E5, E9…E16 and A6, A8…A15, through FR-1401…FR-1444 and SC-1401…SC-1414. |

**R-12** (master §5.5): the Controls table is in the spec.

## Project Structure

### Documentation (this feature)

```text
specs/022-pf-m4b-channels-and-secrets/
├── spec.md                          # approved 2026-12-28
├── plan.md                          # this file
├── research.md                      # F91…F118, D-PF-118…D-PF-152, risks, evidence
├── data-model.md                    # revision 0021, rights, what PF-M5 needs
├── quickstart.md                    # checks, deploy, the real values, rollback, keys
├── contracts/vault.md               # K, S, O, C, E, R, B, N, L
├── contracts/webhook-addresses.md   # A, W, V, D, T, H, X, Q, G, B, N, L
├── contracts/deliveries.md          # P, F, D, C, T, U, N, L
├── contracts/channels-panel.md      # P, A, C, S, R, H, T, N, L
├── checklists/requirements.md
└── tasks.md
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0021_channels_and_secrets.py           # NEW
├── app/
│   ├── infrastructure/vault.py                             # NEW: opens; the only module that does
│   ├── scripts/vault_keys.py                               # NEW: create, rotate, new, status
│   ├── ingress_main.py                                     # addresses instead of files; /status
│   ├── application/communication/
│   │   ├── addresses.py                                    # NEW: the list of open addresses
│   │   ├── inbox.py                                        # record_inbound with app and address
│   │   ├── accounts.py                                     # resolve_delivery_part
│   │   ├── dispatch.py, processing.py                      # parts per organisation
│   │   ├── credentials.py                                  # NEW: which token a number sends with
│   │   ├── upkeep.py                                       # NEW: check, end, erase
│   │   ├── channel_status.py                               # NEW: status of addresses and secrets
│   │   └── health.py                                       # two counts more
│   ├── application/probes/ingress.py                       # reads /status too
│   ├── application/{health_parts,health_service}.py        # two notes; the step after a round
│   ├── domain/communication/events.py                      # Place, business_account
│   ├── providers/channels/base.py                          # places() instead of accounts()
│   ├── workers/tasks/channels.py, scheduler_main.py        # process_inbound_part, vault_upkeep
│   └── main.py                                             # wires the recorder
├── pyproject.toml, uv.lock                                 # PyNaCl
└── tests/communication/, tests/platform/, tests/health/, tests/support/    # NEW and AMENDED (dated)
apps/ai-control/
├── app/Filament/Pages/{Channels,MetaApps,MetaAppDetails}.php               # NEW
├── app/Filament/Pages/Concerns/{HandlesSecrets,ManagesMetaApps}.php        # NEW: S2, and what two pages share
├── app/Services/{ChannelService,MetaAppService,SecretService,ChannelRefused}.php    # NEW
├── app/Support/{Vault,VaultHasNoKey,ChannelStatus}.php                     # NEW
├── app/Models/                                             # NEW: 11, without a sealed value in any
├── app/Support/{Permission,Audit,AuditNames,AuditSentence,HealthSentence}.php
├── config/channels.php, lang/ar.json                       # NEW; the words of the contract
├── resources/views/filament/pages/channels/                # NEW: the box of the verify token, the steps
└── tests/                                                  # NEW and AMENDED (dated)
infra/
├── docker-compose.yml, docker-compose.prod.yml             # key folders; the panel's setting
└── nginx/hooks.injazedu.co.conf, injazedu-ai-hooks.conf    # the pattern; the log without the key
scripts/
├── check.sh, check_communication.sh, check_tenant_context.sh, check_ingress_logs.sh
├── vault_keys.sh                                           # NEW
└── prod/{vault-keys,ingress-drill,deploy,init-env}.sh, prod/sudo/05-hooks-address.sh
    prod/set-secret.sh                                      # REMOVED
Makefile, .gitignore, .env.example, .env.production.example
docs/**, specs/017…, 018…, 020…, 021…, CLAUDE.md            # dated notes, status
```

**Structure decision:**
- `app/infrastructure/vault.py` is the only module that can open a secret, and check 6 says who may load it. The panel's `App\Support\Vault` is the
  only one that can seal.
- `App\Services` does every act; the pages only ask. So CM-M2 and Embedded Signup call the same rules.
- What an address may do is decided in one view, whose a part is in one function, what a number still needs in one view (R-8). PHP computes none of it.

### Implementation order

Each step ends with `make check` green. **One deploy, after step 8.** `tasks.md` has the tasks.

1. **Revision `0021`,** tests first: tables, rights, the two views and functions, the conformance test. (the base of all)
2. **E5, E9, the vault:** opening, sealing in PHP, the key script with its rotation, and the proof that both languages fit. (US3, US4)
3. **E11, the public service by address:** the list, the answers, `/status`; the files of PF-M4a go away. (US1, US4)
4. **E13, sorting:** places, parts, states, the hourly look. (US2)
5. **E10, E12, E14, the panel:** services, then the two pages, history, permission and feature, words. (US1, US2, US6)
6. **E15, status:** checks, counts, the job, System health. (US5)
7. **E16, the release:** nginx and its script, the short drill, the proof of the logs. (US7)
8. **Amendments, faults on purpose, smoke, documents.**

Steps 3 and 4 depend only on 1 and 2, and not on each other. Step 5 needs 2. Step 6 needs 3 and 5.

Then the operator: approval of the result, commit and merge, the keys, the deploy, nginx, the drill.

**Changed with the approval (2026-12-28):** a part is one place of a delivery (D-PF-154), "Look for the owner again" (D-PF-153), and an independent
review before the end (T1483). `research.md` §9.

### What changes in earlier contracts

With the implementation, each as a dated note that keeps the old text (T1467):

| Where | Clauses | Now |
|---|---|---|
| 021 `contracts/ingress.md` | W1–W4, W6, S1–S4, D1, N3, X2, X4, T1, T2, B7, B8, G, L3 | [webhook addresses](contracts/webhook-addresses.md) |
| 020 `contracts/messaging-core.md` | I1 (two columns more), D2, P3, P4, L4, H2 | [deliveries](contracts/deliveries.md), T and H of the addresses |
| 020 `data-model.md` §1; multi-tenant MTD-03 | the unique rules of numbers and deliveries | data-model §1, §4 |
| 017 `contracts/panel-access.md` | X2 (three screens), R5 (a fifth permission) | [the panel](contracts/channels-panel.md) P, A1 |
| 018 `contracts/audit-history.md`, `system-health.md` | S, F5; H1, H3, the jobs | the panel H; the addresses H |
| multi-tenant §5 rule 3, §9 | two rights for `ai_ingress`; no cache of 5 minutes | data-model §6, D-PF-150 |
| `scripts/check_tenant_context.sh` (check 5) | the second actor without an organisation | D-PF-146 |

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| Two key pairs | The public service must not be able to open an access token | One pair: a break-in at the only address strangers can call would let somebody write to customers |
| Twelve tables | An app, an account and a token are linked many to many (operator, 2026-12-27) | Columns on `channel_accounts`: a shared app, a second app during a move, and Embedded Signup would each change the keys |
| A view with its owner's rights | The public service must read the addresses and nothing else | Rights on the tables: it would read all organisations' apps and secrets' history |
| Parts of a delivery | One delivery of a shared app can hold several organisations' messages (F92, F94) | Splitting the body on arrival: the public service would have to understand it, and the signed original would be lost |
