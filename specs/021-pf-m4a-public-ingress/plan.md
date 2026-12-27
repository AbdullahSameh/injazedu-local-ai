# Implementation Plan: PF-M4a — The public webhook address and the media store

**Branch**: `pf-m4a/public-ingress` (suggested; the operator creates it) | **Date**: 2026-12-26 | **Spec**: [spec.md](spec.md)
**Input**: `specs/021-pf-m4a-public-ingress/spec.md`; the plan of record,
`docs/plan/platform/intelligence-platform-master-plan.md` §14.4 (PF-M4a)

## Summary

A small public service stores signed deliveries, and a store keeps files apart per organisation. Both are closed until WhatsApp and the inbox
arrive.
- **`ai-ingress`:** checks the signature on the bytes, stores through `record_inbound()`, and answers after the commit.
- **Revision `0020`:** one right for one new login: add a delivery.
- **nginx:** one hostname, one path, its own limits and logs.
- **The media store:** two methods, a volume, and a download route that says no to everyone for now.
- **One line in System health,** and a drill for the server.

Approach and alternatives: `research.md` D-PF-96…D-PF-115.

## Technical Context

**Language/Version**: Python 3.12 (`apps/ai-api`), PHP 8.4 with Laravel 12 and Filament 5 (`apps/ai-control`), bash, nginx 1.24.
**Primary Dependencies**: existing only. Starlette is installed already and gets named. One new container from the existing image.
**Storage**: Postgres 16, revision `0020`: one GRANT ([data-model.md](data-model.md)). One new volume, `media-data`. No Redis.
**Testing**: pytest and PHPUnit against `injaz_ai_test` only, with the service's own login. No provider is called. The drill on the server uses
its own temporary database.
**Target Platform**: Docker Compose on the existing VPS. **Operator steps:** a DNS record, the login's script before the deploy, the nginx
script with sudo, the drill.
**Project Type**: web services, workers and an admin panel (modular monolith)
**Performance Goals**: 99 of 100 answers within 1 second at 20 a second (300 ms until 2026-12-27, D-PF-117); every answer within 5 seconds.
**Constraints**:
- Postgres is not restarted; the drill stops by itself (operator, 2026-12-27);
- 200 only after the commit; no body, secret or query in any log;
- the service reads no table and calls no other service;
- 192 MB for the service, 2.0 GB free on the server;
- moderation, figures and the overall answer of `/health` stay as they are.

**Scale/Scope**: about 45 files: 1 revision, about 8 Python source files, about 5 PHP source files, about 12 test files, compose, 3 nginx files,
4 server scripts, documents.

## Constitution Check

*Checked before research and again after design: it passes, with no deviation.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** every row of the answers' table, with the rows counted; commit before 200, with a commit that fails; the database down, hanging and back; Redis down; two copies at once; the login against every table, view and column; up, down and up of `0020` with data; planted words in every log, on every path that fails; the imports; the store's paths, limits and broken writes; the download for each kind of person and each bad row; the new words in both languages. **Measured on the server:** speed, memory, the three-minute stop, HTTPS. **Exempt:** documents; the scripts' messages. |
| 2 | Database tests | `injaz_ai_test` only, through the existing guards; PHP uses `DatabaseTransactions`. The drill is a measurement by the operator, in `injaz_ai_drill_test`, which its script creates and drops; it never touches `injaz_ai`. |
| 3 | `injazedu/` | Not touched. |
| 4 | Git | Operator only: branch, commits, PR, merge, deploy. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Each task maps to PF-M4-E1, E3, E6, E7, E8 and A1–A5, A7, through FR-1301…FR-1332 and SC-1301…SC-1315. |

## Project Structure

### Documentation (this feature)

```text
specs/021-pf-m4a-public-ingress/
├── spec.md                      # with what to approve
├── plan.md                      # this file
├── research.md                  # F75–F88, D-PF-96…D-PF-115, risks
├── data-model.md                # the login, revision 0020, settings
├── quickstart.md                # checks, deploy, drill, secrets, rollback
├── contracts/ingress.md         # W, V, D, S, X, Q, H, T, G, B, N, L
├── contracts/media-store.md     # K, P, R, N, L
├── checklists/requirements.md
└── tasks.md
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0020_ingress_role.py                   # NEW
├── app/
│   ├── ingress_main.py                                     # NEW: the service
│   ├── providers/channels/meta_webhook.py                  # NEW: handshake and signature, pure
│   ├── application/communication/inbox.py                  # the statement (D2)
│   ├── domain/platform/media.py                            # NEW: the port, the key
│   ├── infrastructure/media_store.py                       # NEW: the local volume
│   ├── application/probes/ingress.py                       # NEW: the probe
│   ├── application/{health_parts,health_probes,health_service}.py
│   └── scripts/ingress_drill.py                            # NEW: the drill's sender and its guard
├── pyproject.toml, uv.lock                                 # Starlette named
└── tests/communication/, tests/platform/, tests/health/    # NEW and AMENDED (dated)
apps/ai-control/
├── app/Http/Controllers/DownloadAttachment.php             # NEW
├── app/Models/MessageAttachment.php                        # NEW, read-only
├── app/Policies/MessageAttachmentPolicy.php                # NEW: no, to everyone
├── app/Providers/Filament/AdminPanelProvider.php           # the route
├── config/filesystems.php                                  # the disk `media`
├── app/Support/HealthSentence.php, lang/ar.json            # the words of contract H
└── tests/Feature/                                          # NEW and AMENDED (dated)
infra/
├── docker-compose.yml, docker-compose.prod.yml             # ai-ingress, media-data
├── nginx/hooks.injazedu.co.conf, injazedu-ai-hooks.conf    # NEW
├── nginx/ai.injazedu.co.conf                               # its comment
└── postgres/ingress-role.sql                               # NEW: the login
scripts/
├── check.sh, check_communication.sh                        # the probe's exception; B7, B8
├── ingress_role.sh, check_ingress_logs.sh                  # NEW: the login; the proof of contract Q
└── prod/{ingress-role,set-secret,ingress-drill}.sh         # NEW
    prod/{deploy,init-env}.sh, prod/sudo/02-nginx-certbot.sh
Makefile, .gitignore, .env.example, .env.production.example
docs/**, specs/014…, 018…, 020…, CLAUDE.md                  # dated notes, status
```

**Structure decision:**
- `app/ingress_main.py` is a composition root like `main.py` and `scheduler_main.py`: small, and the only place that knows HTTP, secrets and the
  database together.
- The store's port is in `app/domain/platform`, which the messaging code may import (check 6), and moderation may not.
- The panel keeps its rule: it calls nothing. It reads a file from a disk that it cannot write.

### Implementation order

Each step ends with `make check` green. **One deploy, after step 6.** `tasks.md` has the tasks.

1. **E3, the login and revision `0020`,** tests first, with the changed statement of `record_inbound()`. (the base of US1 and US2)
2. **E1, the service:** signature and handshake, then the answers, then failures and logs, then the boundary rules. (US1, US2)
3. **E7, the public side:** compose, nginx, the secret script. (US2)
4. **E6, the media store** and the download route. (US3; independent of 2 and 3)
5. **Status:** the probe, the part, the words, the deploy script. (US4)
6. **The drill, E8 and polish:** the drill's script, tried in development; the amendments; documents. (US5)

Then the operator: approval of the result, commit and merge, the login's script, the deploy, DNS and nginx, the drill.

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| A separate service and login | The first address that strangers can call | A route in `ai-api`: it holds Redis, the bot's token and rights on every table |
| A drill script of its own | A1 and ISS-50 ask for proof on the server, and leftovers could never be deleted | A hand-made test: easy to leave the service on the wrong database |
| A download route that nobody can use yet | E6 belongs to this milestone, and its checks are the risky part | Building it with the inbox: the same work, with less attention |
