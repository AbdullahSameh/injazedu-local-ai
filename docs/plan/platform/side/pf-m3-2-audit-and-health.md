# PF-M3.2 (a) — Audit history and system health in the panel

> **Status (2026-12-24): approved, D1–D7 included (operator). The spec's EC-1…EC-8 are approved too,
> EC-2 with a change. Implemented in development, not committed.** What is left is the operator's: commit, deploy and the
> production checks (T1036, T1037). Evidence: the spec folder's `research.md` §4.
>
> **Order:** after PF-M3.1, before DE-M1a and CM-M1 (agreed 2026-12-20, `pf-m3-1-one-panel-roles-security.md` §7).
> **Branch:** `pf-m3.2/audit-and-health`. **Spec:** `specs/018-pf-m3-2-audit-and-health/`.
>
> **Two parts.** Part (a), this file, is the two screens. Part (b), the panel controls for older features, comes after
> CM-M1 with its own plan (§8).

**In one line:** the super admin sees who changed what, and whether every part of the system is working, without a
server command.

Labels: **D** decision, **E** engineering work, **O** operator step, **A** acceptance check. They are local to this file.
⚠ marks what the spec must still verify.

---

## 1. Why

- PF-M3 and PF-M3.1 record 28 kinds of event: sign-ins, roles, members, organisations, switches and security settings.
  No screen shows them. Rule R-12 asks for a history in the panel, and PF-M3.1 left it to this milestone.
- "Is it working?" is answered today by `make health` on the server. On 2026-12-15 the model fell hours behind, and
  nothing in the panel showed it.

## 2. What the code does today

| Finding | Where |
|---|---|
| The panel cannot reach the health report. It has no Redis or API address, and calling the API from the panel was already rejected. | `infra/docker-compose.yml` (`ai-control`); master plan PD-06 |
| The API is the only process that has every health check connected. It runs as one process. | `app/main.py`; `app/api/v1/health.py` |
| **`/health` calls Telegram `ok` even after the bot has stopped itself** (the 409 stand-down). Only the `stood_down` field inside says so. | `ingestion_probe.py:235-247`; 014 `contracts/health.md` §4 |
| **`/health` calls the workers `ok` while any one of them runs.** If `ai-classifier` stops, nothing says so until a message has waited 15 minutes. | `probes/worker.py`; `infrastructure/queue.py` |
| The health report carries group titles (`bot_not_admin_in`) and raw error text. | `ingestion_probe.py`; `health_service.py` |
| Sign-ins, password changes and MFA events belong to no organisation (`tenant_id` is NULL). | `RecordSignIn.php`; 017 `data-model.md` §15 |
| Creating an account, or changing its name or email, is not audited. A password change is. | `CreateUser.php`; `EditUser.php` |
| Changes to model profiles, alert rules, groups and moderators are not audited either. | their `Pages/` and `Resources/` |
| Owner and admin were already chosen as the roles that see the audit log. | multi-tenant plan §7.2 |

## 3. Decisions (approved 2026-12-24)

- **D1 — Two history screens.**
  - *Platform › Audit history*: everything, for super admins.
  - *Organisation › Audit history*: that organisation's own events, for whoever holds a new permission, `audit.view`.
    Owner and Admin hold it by default, as multi-tenant §7.2 says. Sign-ins are not shown here, because they belong to
    no organisation.
- **D2 — The API records its own health report in Postgres every 30 seconds, and the panel reads it.** Earlier the agent
  suggested the scheduler. That was the weaker choice (§4).
- **D3 — The screen is stricter than `/health`.** It shows a stopped bot as stopped, and each worker on its own line.
  `/health` keeps its answers, because `deploy.sh` and the coming monitor rely on them.
- **D4 — Account changes become audited:** an account created, and a name or email changed. The event says which field
  changed, never the value. This matters once email codes are on (T970): whoever can change an address can receive the
  codes.
- **D5 — A super admin who is not a member is shown as "Platform"** in an organisation's history, without their name. The
  Platform screen shows the name.
- **D6 — Health shows the present only:** the state of each part, and since when. No graph, no stored history, and no
  alert. Alerts to you stay with PF-M0's outside monitor, because this screen is down whenever the server, the database
  or the panel is.
- **D7 — R-12 rows left out, with reasons:**

  | Row | Audit history | System health |
  |---|---|---|
  | Switch | Left out: history that can be switched off proves nothing | Left out: `.env` only (`HEALTH_RECORD_INTERVAL_S`, 0 is off) |
  | Settings | Left out: there is nothing to set | Left out: the limits stay in `.env` until part (b) |
  | Status | The newest event is at the top | The screen itself, with "checked … ago" |
  | Test | Change something, and see it appear | Left out: it checks itself every 30 seconds |
  | Access | Super admin; `audit.view` | Super admin |
  | History | It is the history. Nobody can edit or delete a row; the database refuses it. | "Since when" per part |

## 4. How the health report reaches the panel

| Way | For | Against |
|---|---|---|
| **The API writes it (D2, recommended)** | It has every check already. It depends on neither the workers nor the scheduler, so it can report them dead. | The API gains a small background loop |
| The scheduler starts a job that a worker runs | The usual place for periodic work (PD-13) | If the worker, the scheduler or Redis stops, the report stops too. The screen would go stale exactly when it is needed, without saying which part failed. |
| The panel calls the API | Nothing to store | Rejected in PD-06, and a tested rule |
| The panel reads Redis | No Python change | The limits would exist twice, in Python and PHP |

The loop never disturbs the API: an error in it is logged and the next round tries again. If the API itself stops, the
screen says "No report since …" instead of showing old green lines.

## 5. The screens

```
Platform › Audit history                                        [Organisation ▾] [Person ▾] [Kind ▾] [From] [Until]
┌──────────────────┬───────────┬───────────────┬────────────────────────────────────────────────────────┐
│ 2026-12-23 19:10 │ Abdullah  │ InjazEdu      │ Changed Omar's role: Admin → Telegram moderator         │
│ 2026-12-23 19:02 │ Abdullah  │ —             │ Signed in                                              │
│ 2026-12-23 18:55 │ —         │ —             │ Failed sign-in, unknown account                         │
│ 2026-12-23 18:40 │ Command   │ —             │ Gave Abdullah the super admin mark                      │
└──────────────────┴───────────┴───────────────┴────────────────────────────────────────────────────────┘

Platform › System health                                                    Needs attention · checked 12 s ago
┌───────────────────┬──────────────────┬──────────────┬─────────────────────────────────────────────────┐
│ Database          │ Working          │ since 12-21  │                                                 │
│ Redis             │ Working          │ since 12-21  │                                                 │
│ Worker            │ Working          │ since 12-23  │                                                 │
│ AI classifier     │ Stopped          │ since 19:04  │ New messages are not being classified            │
│ Scheduler         │ Working          │ since 12-23  │ Daily retention: last started 16 h ago           │
│ Queues            │ Needs attention  │ since 18:50  │ Classification: 358 waiting, oldest 8 min         │
│ AI model          │ Working          │ since 12-21  │ ollama-gemma4-e2b                                │
│ Telegram bot      │ Working          │ since 12-23  │ Last asked Telegram 4 s ago · 0 waiting            │
└───────────────────┴──────────────────┴──────────────┴─────────────────────────────────────────────────┘
```

**Audit history**
- One plain sentence per event, in English or Arabic. A test fails when an event has no sentence.
- Names come from the ids at the time of reading, so a renamed person or role shows today's name.
- Read-only: no edit, no delete and no export.
- An event kind that code no longer writes (`role_permission.changed`) is still shown, by its key.

**System health**
- Three words only: Working, Needs attention, Stopped. The top line is the worst of them.
  - *Changed by the operator (2026-12-24): a fourth word, Unknown, for a part that cannot be checked, such as the workers
    while Redis is down (018 EC-2).*
- Python decides each word, by one rule per part. The panel only shows it.
- It refreshes every 15 seconds.
- No group title and no raw error text is stored or shown. It says "The bot is not an administrator in 2 groups", with a
  link to Groups.
- No problem badge in the menu. It would add a query to every page, and the query budget has no room for one.

## 6. Engineering

- **PF-M3.2-E1 — Revision `0017`, adding only.**
  - `system_health`, platform-level, one row per part: state, numbers, `checked_at`, `since`. `ai_app` may insert and
    update it, `ai_control` may only read it, and nobody deletes. No GRANT is needed.
  - The permission `audit.view`, given to each organisation's Admin role (the Owner holds everything). This follows 017's
    rule for a later permission.
- **PF-M3.2-E2 — The recorder in `ai-api`.** A loop started with the app. It runs the existing checks, applies D3's rules,
  and stores codes and numbers only. Setting: `HEALTH_RECORD_INTERVAL_S`, default 30.
- **PF-M3.2-E3 — Workers by name.** The heartbeat also says which queues its process serves, so the recorder can tell
  `ai-worker` from `ai-classifier`. *Verified 2026-12-24: Dramatiq gives the middleware that list once the worker has booted (018
  research F43), so nothing is set in compose.*
- **PF-M3.2-E4 — Account events:** `user.created` and `user.updated` (`name`, `email` as booleans), in `Audit`'s list.
- **PF-M3.2-E5 — The three screens,** with Arabic, permissions in the access walk, and no query per row.
- **PF-M3.2-E6 — Tests and documents:** the leakage suite covers the organisation's history, and §9's notes are written.

**Order:** E1 → E2 and E3 → E4 → E5 → E6, with one deploy at the end.

## 7. Operator steps and acceptance

**Operator**
- **PF-M3.2-O1** Approve §3.
- **PF-M3.2-O2** Create the branch. Later: commit, open the PR, merge, and deploy it alone (revision `0017`).
- **PF-M3.2-O3** Work through the table below, A5 and A6 in development only.

| # | Do this | You should see |
|---|---|---|
| A1 | Change a member's role, then open Platform › Audit history | The change at the top, in one sentence |
| A2 | Open Organisation › Audit history as the owner | InjazEdu's events only: no sign-ins, nothing of another organisation |
| A3 | Open its address as a Telegram moderator | Refused, and missing from the menu |
| A4 | Change a test account's email, then look at the history | "Changed …'s email address", without either address |
| A5 | Stop `ai-classifier` in development | Within 2 minutes: AI classifier, Stopped. After starting it again: Working. |
| A6 | Stop `ai-api` in development | Within 2 minutes: "No report since …" |
| A7 | Open System health as an organisation owner | Refused, and missing from the menu |
| A8 | Switch the panel to Arabic | Both screens in Arabic |

**Checked by tests**
- **A9** `make check` is green, and the moderation figures are identical.
- **A10** In a second organisation, no event of the first is shown, a forged update included.
- **A11** A bot that has stood down is "Stopped" on the screen, while `/health` answers as before.
- **A12** No email address, group title, error text or credential is in `system_health` or on either screen.
- **A13** `ai_control` cannot write `system_health`, and neither runtime role can change or delete an audit row.
- **A14** `0017` goes down and up again.

**Rollback.** Downgrade to `0016` with the current version first, then deploy the earlier one. Only `system_health` and the
new permission are lost.

**Limits to know about**
- "Last started" is when a job was sent to the worker, not proof that it finished.
- The three moderation jobs inside the Telegram poller have no line of their own until PF-M1b.
- Server disk, memory and backups are not shown. PF-M0 can add them as new rows.
- When row-level security arrives, PF-M5 must give the Platform history another way to read across organisations. This
  joins the same note about Organisations and Users (017 `panel-access.md` L2).

**Constitution check**

| Question | Answer |
|---|---|
| 1. High-risk behaviour tested | Separation between organisations, permissions, privileges, nothing personal stored, a dead part shown as dead |
| 2. Database tests | `injaz_ai_test` only, through the existing guards |
| 3. `injazedu/` | Not touched |
| 4. Git | The operator's |
| 5. Traceable | This file, then its own spec |

## 8. Left for part (b), after CM-M1

- Panel controls for the features listed in PF-M3.1's plan §7: AI-opened questions, the classification instruction and
  thresholds, time limits, and retention.
- The Telegram set-up check (`make tg-doctor`). It calls Telegram, so the panel must ask Python to run it (R-3).
- Audit events for model profiles, alert rules, groups and moderators.
- The health limits as panel settings.

## 9. What this amends

Each gets a dated note when the spec is written.

| Clause | Change |
|---|---|
| Master PD-13 | Periodic *work* belongs to the scheduler. The health recorder is the exception, because it watches the scheduler. |
| MTD-04 | One more platform-level table: `system_health` |
| 017 FR-920 and contract X2 | 22 permissions, and three more screens |
| 017 FR-949 and `data-model.md` §15 | Two more events: `user.created`, `user.updated` |
| 017 contract L2 | Platform › Audit history joins the list for PF-M5 |
| PF-M3.1 plan §7 | "Which only read" is true of the screens. Health also needs E2 and E3, in Python. |

**Not changed:** `/health` and its rules, moderation, figures, the bot, alerts and sign-in.
