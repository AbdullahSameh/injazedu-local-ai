# Intelligence platform: how to run the plans

**Date**: 2026-12-11, updated 2026-12-14 · **For**: the operator and the coding agent · **Status**: implementation
under way (§2). When to deploy: §11.

This runbook explains how to use the five plans: what to read, in what order the milestones run, how each one starts
and finishes, and who does what. It changes no decision. If it ever disagrees with a plan, the plan wins.

---

## 1. The five plans at a glance

| Plan | Read it when you need | Milestones |
|---|---|---|
| [Master plan](../plan/platform/intelligence-platform-master-plan.md) | The big picture, the order of work (§13), the operator action list (§18), and the open decisions and when they return (§19) | PF-M0, PF-M1a/b, PF-M2, PF-M4a/b |
| [Multi-tenant architecture](../plan/platform/multi-tenant-architecture.md) | Tenants, roles, isolation, retention and privacy (§10) | PF-M3, PF-M5, PF-M6a/b, PF-M7…M9 |
| [Omnichannel communication](../plan/communication/omnichannel-communication-plan.md) | WhatsApp, Messenger, Instagram, Telegram DMs, the inbox, Meta setup, ban risk | CM-M0…CM-M8 |
| [Knowledge base and RAG](../plan/knowledge/knowledge-base-rag-plan.md) | Articles, approved answers, search and retrieval | KB-M0…KB-M4 |
| [AI decision engine](../plan/intelligence/ai-decision-engine-plan.md) | The Telegram attention redesign, support assist, automatic replies, workflows | DE-M0…DE-M8 |

Each milestone in a plan has a goal, engineering tasks (`-E#`), operator tasks (`-O#`), acceptance criteria (`-A#`)
and a rollback note. Those are the starting material for its spec.

---

## 2. Where things stand

*Updated 2026-12-30.*
- **Live in production:** the Telegram moderation track, TG-M0…TG-M6. TG-M6 was closed on 2026-12-12 (T553).
- **Step 1, PF-M1a:** live since 2026-12-15 (`d6667b4`). Only T646 (alerting, with PF-M0) is open.
- **Step 2, PF-M6b:** live since 2026-12-15 (`ab9df3b`, revision `0014`), and closed 2026-12-16 after the first
  midnight run (T741). Nothing is approved, so nothing purges.
- **Steps 3 and 3a, PF-M3 and PF-M3.1:** live together since 2026-12-23 (`93f0f5f`, revision `0016`). Only T970 (email
  codes in production) is open.
- **PF-M3.2 (a)**, audit history and system health: live since 2026-12-25 (`681ab83`, revision `0017`). Closed.
- **Step 4, DE-M1a**, the labelling page: live since 2026-12-25 (`75e8d1b`, revision `0018`). Closed. The guide
  and G16 are approved. You postponed the first labelling round; when you want it, follow `specs/019-de-m1a-labelling/quickstart.md`
  §3. DE-M1b needs it, and nothing before the WhatsApp pilot does.
- **Step 5, CM-M1**, the messaging core for WhatsApp: live since 2026-12-26 (`4140e59`, revision `0019`), with nothing switched on.
  Closed: the check after the first nightly count was good (2026-12-27).
- **Step 6, PF-M4a**, the public webhook address and the media store: live since 2026-12-27 (`c385296`, revision `0020`), with no channel
  open. The second drill met the target you approved. Closed on 2026-12-28: no token in nginx's logs, and the next-day check was good.
- **Step 6b, PF-M4b**, channels, Meta apps and encrypted secrets in the panel: live since 2026-12-29 (`093f527`, revision `0021`), with no app and no
  account. Closed on 2026-12-31: the short drill passed, its token is in none of nginx's logs, and production was read again and was good
  (`specs/022-pf-m4b-channels-and-secrets/research.md` §12).
- **Now, step 7, CM-M2**, WhatsApp for real: you approved the spec, the plan and the tasks. It is built and was tried with Meta's test number in development
  (`specs/023-cm-m2-whatsapp-channel/`), not committed and not deployed. Open: the test after 24 silent hours and the independent review. How an owner connects
  WhatsApp stands in [whatsapp-connecting.md](whatsapp-connecting.md).
- **A real app secret** may be entered in production once CM-M2 is deployed: the short drill, which had to pass first, passed on 2026-12-31.
- **You changed the order on 2026-12-27** (master §4.7): PF-M4b moved up, and PF-M5 follows the pilot, before the second organisation, Labbik.
- **Capacity:** on 2026-12-15 a 6,359-message day put model detection 4–5 hours behind. It is recorded as PF-M2
  evidence (master §14.3).
- **The Git tidying in §3 is done** (committed 2026-12-12).

---

## 3. Before the first milestone (once)

**You (Git is yours):**
1. **Commit the removal of `injazedu`.** You removed it on purpose (2026-12-12). Nothing in the code depends on
   it, and `.gitignore` already lists `injazedu/`, so a copy put back later stays out of Git.
2. Commit the TG-M6 spec edits, `specs/013-tg-m6-alerts/quickstart.md` and `tasks.md`. T553 is now ticked.
   Also commit `CLAUDE.md`, whose TG-M6 status now reads closed.
3. Commit the planning package: the four `docs/plan/` folders and this runbook.
4. Create the branch for the first milestone, for example `pf-m1a/runtime-reliability` (the earlier style was
   `m6/alerts`).

**Start the wave-0 tracks now.** They need no code and run alongside everything:

| Track | What you do | Plan |
|---|---|---|
| PF-M0 | Choose off-host backup storage and a monitoring service; schedule the Docker restart; decide fail2ban and where the backup key lives | Master §14.1 |
| CM-M0 | Meta setup: verify the business, create the app, get the test number and the new number, payment method, templates, privacy URLs; **stop bulk broadcasts to people who did not opt in** | Omnichannel §16 |
| KB-M0 | List the content (FAQs, policies, procedures), name owners and approvers, collect real questions | Knowledge §13 |
| DE-M0 | Keep giving dismissal reasons; choose the labellers; approve the labelling guide | Decision §15 |
| Legal review | Retention scope and data residency. Needed before the WhatsApp pilot, not before. | Multi-tenant §10 |

---

## 4. The order of work

One engineering stream, one milestone at a time. You approve each one before it starts.

**To the WhatsApp pilot:**

| Step | Milestone | In one line |
|---|---|---|
| 1 | **PF-M1a** | A scheduler service, health signals and small hygiene fixes |
| 2 | PF-M6b | The retention engine. Telegram text stays archived (option C); nothing is purged without your approval. |
| 3 | PF-M3 | Tenants, the three pilot roles (owner, admin, agent), the audit log, MFA |
| 4 | DE-M1a | The labelling page, limited to about 5 working days. If it overruns, it waits until the pilot has started. |
| 5 | CM-M1 | The messaging core, built with a fake channel |
| 6 | PF-M4a | The public webhook entry point and media storage |
| 6b | PF-M4b | Channels, Meta apps and their secrets, managed in the panel *(moved up on 2026-12-27)* |
| 7 | CM-M2, CM-M3 | The WhatsApp adapter and the inbox |
| 8 | PF-M6a | The privacy minimum for the pilot: erasure, export, raw-body cleanup |
| 9 | **CM-M4** | **The WhatsApp pilot**, about 4 weeks |

**After the pilot** *(2026-12-27)*: PF-M5 (step 9a), then you activate Labbik in the panel (step 9b), with PF-M7 before it if it wants Telegram moderation. *(2026-12-28: not now, so PF-M7 is not needed for it.)* Then
KB-M1, then PF-M1b with PF-M6-E10, then Telegram DMs and Messenger/Instagram, then the AI
evaluation, and so on. The full list of 22 steps is in master §13.2.

**Fixed rules for the order:**
- Channel work never waits for AI.
- PF-M2, the model benchmark, runs whenever you approve a quiet window. It must finish before DE-M1b and KB-M2.

---

## 5. Does every milestone need a spec?

**Yes, every milestone that changes code needs a spec. No, if it is only operator work.**

| Kind of milestone | What to write | Examples |
|---|---|---|
| Engineering | A full Spec Kit spec: spec, plan, research, data model, contracts, quickstart, tasks | PF-M1a, PF-M6b, PF-M3, CM-M1, CM-M2, CM-M3 |
| A split milestone | One spec per part that ships separately | PF-M1a and PF-M1b are two specs |
| Measurement with scripts | A light spec: spec, plan and tasks only | PF-M2, KB-M4 |
| Operator only | No spec. The plan's operator tasks are the checklist. | CM-M0, KB-M0, DE-M0, PF-M0's operator part |
| PF-M0's scripts (backup, health pings, nginx check) | A light spec | — |
| A small fix outside the roadmap | A short plan in `docs/plan/side/`; no spec | The PHP 8.4 move (`docs/plan/side/php-8.4/`); TG-M4.1 was done the same way |

**Why a spec when the plan exists:**
- The plan says **what** and **why**. The spec turns that into testable requirements, exact contracts and a task
  list.
- The spec is where engineering decisions are recorded (its `research.md`).
- The constitution (V) lets the agent build only what an approved Spec Kit task asks for.
- The 13 earlier specs (`specs/001`…`013`) follow this pattern.

**What a spec must not do:**
- Re-decide what the plan already decided.
- Renumber anything. It keeps the plan's IDs, such as `PF-M1-E1` or `PF-M1-A5`, so every task traces back.

**Numbering:** specs use the next free number, in order: `specs/014-pf-m1a-runtime-reliability/`, then `015-…` for
PF-M6b, and so on.

---

## 6. The loop for each milestone

| # | Step | Who | What happens |
|---|---|---|---|
| 1 | **Start** | You | Create the branch and say *"Start PF-M1a."* The agent raises any open decision that returns at this milestone (master §19), and only those. |
| 2 | **Spec** | Agent | `/speckit-specify` writes `spec.md` from the plan's section. **The Spec Kit Git hooks (branch, auto-commit) are skipped**, because Git is yours. |
| 3 | **Clarify** | Agent asks, you answer | `/speckit-clarify`, with blocking questions only (PD-29). Often none. |
| 4 | **Plan** | Agent | `/speckit-plan` writes the plan with the five-question Constitution Check, the decisions, the data model, the contracts and a quickstart. It also updates `CLAUDE.md`'s active feature. |
| 5 | **Tasks** | Agent | `/speckit-tasks`, then `/speckit-analyze` for consistency. |
| 6 | **Approve** | You | Read the spec and the plan once, then approve or correct them. This is the only review gate. |
| 7 | **Build** | Agent | `/speckit-implement`. Tests come first for risky behaviour, and `make check` must be green. Tests use `injaz_ai_test` only. |
| 8 | **Verify** | Agent, then you | The development smoke from the quickstart, then every acceptance criterion checked with evidence. |
| 9 | **Ship** | You | Commit, open the PR, merge, deploy with `scripts/prod/deploy.sh`, and do the milestone's operator tasks. When to deploy, and what never shares a deploy: §11. |
| 10 | **Close** | Agent writes, you commit | Every task in `tasks.md` is done or recorded, and the plan gets a dated status note. Any amendment the milestone owns is applied with a dated note. |

**Phrases that drive the loop:**
- *"Start \<milestone>."* covers steps 1–5.
- *"Approved, implement."* covers steps 7–8.
- *"Close \<milestone>."* covers step 10.

---

## 7. How decisions are made from here (PD-29)

- **The agent decides** ordinary engineering choices inside the approved architecture and records them in the
  spec's `research.md`.
- **You are asked only when** a decision:
  - blocks the current milestone;
  - materially changes the approved architecture;
  - carries a significant security or privacy risk;
  - or cannot be undone.
- **Deferred decisions come back at their milestone**, not before. The table at the end of master §19 lists when.
  None blocks PF-M1a.
- **Approved decisions stay closed** unless the agent finds a real conflict. In that case the agent stops, shows the
  conflict and proposes a fix. Once you approve, the plan gets a dated note.
- **Workload figures stay deferred** until you ask for them.

---

## 8. Rules that hold in every milestone

**The constitution:**
- `injazedu/` is read-only.
- Git belongs to you.
- No test touches a database whose name lacks `_test`.

**Data and AI:**
- No hosted AI without your approval.
- No secrets in the repository.
- No direct access to the production MySQL.

**Retention:**
- **No purge runs** until you have approved its exact scope, reviewed a dry-run count and confirmed the first run
  (MTD-20).
- Telegram text is archived (option C). The policy is reviewed by 2027-12-10, or at the legal review if that comes
  first.

**The panel and messaging:**
- The panel never calls a messaging platform or a model.
- Every outgoing message passes the messaging policy engine.
- No message text, personal data or credential is ever logged.
- AI only advises by default. Automation is switched on per scope, after its gates pass, and only by your decision.

---

## 9. Dates and things to watch

| When | What |
|---|---|
| Now | Wave-0 tracks (§3). Meta's App Review for Messenger and Instagram is slow, so prepare it early. |
| Before 2027-01-15 | PF-M6b is in place. This is no longer a purge date; the engine still lands second because PF-M6a builds on it. |
| Before the pilot (CM-M4) | The legal review is done, backups and monitoring are live (PF-M0), and the privacy minimum is in place (PF-M6a). |
| When CM-M3 and PF-M6a start | Decide the retention periods for identity documents and payment receipts. Until then they are kept, with restricted access. |
| By 2027-12-10 | Review the Telegram retention policy (or at the legal review). |

---

## 10. Starting now: PF-M1a

> **Status (2026-12-13): PF-M1a's engineering is done and verified in development** (`specs/014-…/tasks.md`,
> T601–T643). What is left is yours:
> 1. Check production's three `GATEWAY_*` keys, and leave `API_DOCS_ENABLED` unset (quickstart §2, T644).
> 2. Commit, open the PR, merge and deploy with `scripts/prod/deploy.sh`, then run the post-deploy checks
>    (quickstart §3, T645).
> 3. A5's alerting half follows once PF-M0's monitor exists (T646).
>
> **Next: PF-M6b**, once you say *"Start PF-M6b."*

**What it delivers:**
- an `ai-scheduler` service with its own lease and heartbeat;
- health signals in `/health`;
- `/docs` turned off in production;
- unused settings and log fields cleaned up;
- a PHP test-database guard, with the `artisan migrate` scripts removed.

There is no schema change, and stopping the scheduler stops nothing that runs today.

**Before it starts (you):**
- settle the Git state (§3);
- create the branch;
- then say *"Start PF-M1a."* The spec will be `specs/014-pf-m1a-runtime-reliability/`.

**Before it can be fully accepted (you):**
- **A monitoring service**, so a dead scheduler can alert within 5 minutes (PF-M1-A5; open decision G5).
- **The deployment**, with `scripts/prod/deploy.sh`.

**Deferred (2026-12-11, G22):** CI and branch protection, because they may cost money (branch protection on a
private repository needs a paid GitHub plan). Until you ask for them, `make check`, run before every pull request,
is the gate.

**Next:** PF-M6b, then PF-M3.

---

## 11. When to deploy to production

*Added 2026-12-14.* How: `scripts/prod/deploy.sh <sha>` (production runbook §6). This section is about when.

### 11.1 The rule: one engineering milestone, one deploy

Deploy each engineering milestone soon after it merges, once its Verify step (§6, step 8) has passed. Do not hold
finished milestones back to release several together.

**Why, for this project:**
1. **Most milestones can only close in production.** Examples:
   - PF-M6b's first-night check (T741);
   - PF-M1b's 14-day soak;
   - PF-M4a's ingress drill;
   - the DE-M0 labelling round, which needs DE-M1a's page on production data.

   A milestone held back stays open. The next one is then built on something production has not confirmed.
2. **A rollback gets dearer the more one deploy carries.**
   - `deploy.sh` never migrates down.
   - Undoing a migration means restoring the dump taken before it (production runbook §9). That restore also
     discards every Telegram update, panel act and alert written since the deploy.
   - With one migration per deploy, you know which change failed and exactly what a restore undoes.
3. **The plans already make each milestone safe to ship alone:**
   - migrations only add (master C-3);
   - new behaviour stays off until you switch it on (C-4);
   - Telegram's figures stay identical (C-2).

   A milestone that changes nothing visible in production is normal.
4. **Merged work that is not deployed goes out with the next deploy.** Today `main` holds PF-M1a, not yet
   deployed, so deploying after PF-M6b merges would ship both at once. Deploying soon after each merge is what
   keeps every deploy to one milestone.

**When one deploy may carry two milestones:** both finished within a few days, and at most one of them has a
migration. Never put two migrations in one deploy.

**What is not a deploy:**
- **Operator-only milestones:** CM-M0, KB-M0, DE-M0, and PF-M0's operator part.
- **PF-M2:** its scripts ship like a milestone without a migration. The run itself is a window you approve.
- **Switching something on**, for example:
  - the pilot's sending (`channel_accounts.sending_enabled`);
  - approving a retention class;
  - a DE-M3 or DE-M4 rollout for a group;
  - `TELEGRAM_POLLER_TICK=false` after the soak.

  These are your decisions, made after a deploy and never inside one. Put the deploy and the switch-on on
  different days, so a problem points at one of them.

### 11.2 The schedule, step by step

Step numbers are from master §13.2.

| Step | Deploy | Notes |
|---|---|---|
| 1 | **PF-M1a, now** (`main`, `d6667b4`) | No migration, so rollback is redeploying the previous commit. Watch `/health` for a day or two: the `scheduler` component is ok and its heartbeat is fresh. |
| 2 | **PF-M6b**, once PF-M1a has run cleanly | Run T739 (`scripts/prod/retention-role.sh`) first, or `0014` refuses to run. Deploy in the daytime, so T741's count can be taken before and after the first 00:00 UTC. Due before 2027-01-15. |
| 3 | PF-M3 alone | Sign-in changes (MFA for owner and admin), and `tenant_id` reaches many tables. Enrol MFA the same day. |
| 4 | DE-M1a alone | The labellers work on production data, so the first round (DE-M0-O4) starts only after this deploy. |
| 5 | CM-M1 alone, with nothing switched on | Only the fake adapter exists, so nothing is sent. The new tables and their jobs run empty in production before a real channel arrives. |
| 6 | PF-M4a alone | The first public endpoint. The nginx and secret-file steps are yours. Run the ingress drill: the ingress stopped for 3 minutes loses 0 events (ISS-50). |
| 6b | PF-M4b alone | Create the two keys first (a script), then deploy, then the nginx step and the short drill. No secret is entered before the drill has passed. |
| 7 | CM-M2, then CM-M3, each alone | Sending stays off. CM-M2 is tested with the test number. *2026-12-30:* CM-M2 brings a service, `ai-media`, and one nginx step for uploads to the panel (`06-panel-uploads.sh`). Every switch is off after the deploy. |
| 8 | PF-M6a alone | The last deploy before the pilot. |
| 9 | **CM-M4: no new code.** You switch the pilot on. | Not on the day of a deploy. In the pilot's first week, deploy fixes only. |
| 9a | PF-M5 alone | After the pilot. It changes how every table of the platform is read, so not in the week of another deploy. Labbik is created only after its production check. |
| 10–22 | One milestone per deploy, the same rule | See §11.3 for the pilot's ingress and PF-M1b's soak. The gated steps (DE-M2…DE-M4, DE-M5…DE-M8) deploy with everything off. Switching each one on is a separate decision. |

### 11.3 Time of day, and when to wait

**Deploy on a working day, early enough to watch for an hour and roll back.** Not just before a weekend or a
holiday.

**Do not deploy while:**
- a migration is waiting on the server that you have not read (`deploy.sh` lists it and asks first);
- the previous milestone's production check has not passed yet;
- PF-M1b's 14-day soak is running, except for fixes. A deploy restarts the scheduler and the poller, so read the
  interval-gap report after each one.

**From the pilot on (CM-M4):**
- every deploy restarts the ingress, so keep the restart under 5 minutes (ISS-50);
- deploy outside the support desk's working hours;
- Meta retries a missed webhook, but Messenger switches a webhook off after an hour of failures.

**Before every deploy:**
- `make check` is green on the commit you deploy;
- the milestone's quickstart is open at its production section;
- you know the rollback command, which the previous deploy printed.

### 11.4 Steps 1 and 2, as they went (2026-12-15/16)

1. **PF-M1a** was deployed alone on 2026-12-15 (`d6667b4`, no migration). `/health` gave `ok`, with the scheduler
   alive.
2. **T739:** `ai_retention` was created by sending `infra/postgres/retention-role.sql` over SSH, because the
   script was not on the server until PF-M6b merged.
3. **PF-M6b** was deployed alone the same day (`ab9df3b`). `deploy.sh` dumped the database, then applied `0014`.
4. **T741:** the counts were taken that afternoon, then again after 00:00 UTC (quickstart §3.3, since amended).

Lessons for the next deploys:
- **A role or other cluster-level object that a migration needs** can be created before its code reaches the server,
  by sending its SQL over SSH.
- **Before/after checks in production must allow for live traffic.** Compare only the rows that existed at the
  first check, and explain each change; never expect a whole table to stay identical.
- **Read `/health`'s `queues` after a deploy.** A backlog there is load, not necessarily the deploy. On 2026-12-15
  a traffic spike made the queues look like a deploy problem.
