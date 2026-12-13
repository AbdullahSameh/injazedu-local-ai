# Intelligence platform: how to run the plans

**Date**: 2026-12-11 · **For**: the operator and the coding agent · **Status**: planning closed (PD-29), implementation
not started.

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

- **Planning is closed.** Nothing new is built yet.
- **Live today:** the Telegram moderation track, TG-M0…TG-M6. TG-M6 was closed on 2026-12-12 (T553).
- **Git needs tidying first:**
  - the `injazedu` folder was removed on purpose (2026-12-12), and the deletion is not committed yet;
  - two TG-M6 spec files have uncommitted edits;
  - the five plans and this runbook are untracked.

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
| 7 | CM-M2, CM-M3 | The WhatsApp adapter and the inbox |
| 8 | PF-M6a | The privacy minimum for the pilot: erasure, export, raw-body cleanup |
| 9 | **CM-M4** | **The WhatsApp pilot**, about 4 weeks |

**After the pilot:** KB-M1, then PF-M1b with PF-M6-E10, then Telegram DMs and Messenger/Instagram, then the AI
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
| 9 | **Ship** | You | Commit, open the PR, merge, deploy with `scripts/prod/deploy.sh`, and do the milestone's operator tasks. |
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
