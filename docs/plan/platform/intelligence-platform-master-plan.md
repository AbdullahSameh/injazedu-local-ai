# InjazEdu Intelligence Platform — master plan

**Date**: 2026-12-07 · **Revised**: 2026-12-10, with your decisions of 2026-12-08 after the planning review (§4.2), your
clarifications of 2026-12-10 (§4.3), your retention approval (§4.4), your final decisions of the same day (§4.5)
and CI deferred on 2026-12-11 (§4.6)
· **Status**: planning complete (2026-12-10, §4.5). *Implementation, 2026-12-16:* steps 1 and 2 (PF-M1a, PF-M6b) are
live in production, and the next step is PF-M3. *2026-12-17:* PF-M3 (step 3) is implemented in development
(`specs/016-pf-m3-tenancy-identity/`), awaiting the operator's approval and the deploy. *2026-12-21:* PF-M3 is merged (PR #27) and not deployed; PF-M3.1 (step 3a,
`specs/017-pf-m3-1-one-panel-roles/`) is implemented in development and not committed. The two deploy together. *2026-12-23:* PF-M3 and PF-M3.1 are live in
production (`93f0f5f`, revision `0016`); email codes are not yet on there (T970). *2026-12-24:* PF-M3.2 (a) is implemented in
development (`specs/018-pf-m3-2-audit-and-health/`). *2026-12-25:* PF-M3.2 (a) is live in production (`681ab83`, revision
`0017`). *2026-12-27:* DE-M1a, CM-M1 and PF-M4a are live (revision `0020`). The order after them changed (§4.7), and PF-M4b's spec awaits your review. *2026-12-28:* you approved
it; its plan and tasks await your review. *2026-12-29:* PF-M4b is built and tested in development, not merged; the review against Meta's documentation is decided (§4.8). *2026-12-30:* PF-M4b is merged (`093f527`, revision `0021`), its production steps not recorded yet; CM-M2 is being built in development (`specs/023-cm-m2-whatsapp-channel/`). *2026-12-31:* PF-M4b is live and closed; CM-M2 is built and tried with Meta's test number, not merged. *Planning-time note:*
nothing in the code, schema, settings, specs, servers or Git history was changed by planning.
· **Asked by**: the operator ("Architecture Review & Implementation Planning" brief). · **Coordinates**: the four
domain plans listed in §0.

**What the 2026-12-08 revision changed** (all five documents)
- **Telegram attention targets AI-primary opening** (OP3), switched on per group only when the evidence passes the
  replacement gates and you decide. Must-open rules are narrow. Moderator replies are sampling signals, not labels.
- **The pilot comes first.** Milestones are split so that only what the pilot needs precedes it: PF-M1a/b,
  PF-M4a/b, PF-M6a/b, DE-M1a/b. KB-M1 is model-free; embeddings move to KB-M2.
- **Retention deadlines drive the order.** PF-M6b, the automated retention engine, lands second, because Telegram
  text captured since go-live reaches D-TG-11's 90 days on 2027-01-15. Rule R-11 binds every later data class.
  No purge runs until you approve its exact scope (2026-12-10).
- **The pilot MVP is trimmed:** three roles; no teams, snooze or panel credentials form; images and documents are
  sent; fixed greeting and away messages without AI; basic labels if they stay simple.
- **No volume is assumed, and none is collected for now.** The workload inputs WL-1…WL-8 (§8.5) are deferred until
  you raise them (2026-12-10); PF-M2 reports capacity ceilings instead of a projected load.

**What the 2026-12-10 clarifications changed** (§4.3)
- **Retention keeps first.** Customer records and conversation history are archived or soft-deleted, not removed,
  where the law allows. A proposed scope per data class (multi-tenant §10.1) awaits your approval, and no purge runs
  before it (PD-28, MTD-20).
- **The workload inputs are deferred** until you raise them. PF-M2 reports ceilings; no volume is requested,
  estimated or collected.
- **A fourth must-open rule:** a relevant direct reply to a moderator opens at once (MO-4, decision plan §6.1).
- **Internal unread tracking stays in the pilot**; read receipts to the customer wait for CM-M7 (OCD-21).
- **One context card per tenant**, with a scope that allows cards per channel, course or department later (KBD-03).

**What your retention approval of 2026-12-10 changed** (§4.4)
- **The retention scope is approved class by class** (multi-tenant §10.1). Two classes stay open: Telegram group
  messages and sensitive documents. Explicit approval before any purge is switched on stays (MTD-20).
- **Telegram's 90-day purge is reconsidered** (multi-tenant §10.2). Recommended: archive, with no time-based purge
  and a review by 2027-12-10. Nothing is purged until you approve the revised scope.
- **Raw payloads are purged only once processed and preserved** (multi-tenant §10.3). For Telegram that is not met
  today: the classifier reads its input only from the payload, so those payloads are kept unless you approve
  PF-M6-E10.
- **Sensitive documents** (identity documents, payment receipts) are marked by staff and form their own class, with
  periods still open (omnichannel OCD-22).
- **Confirmed:** MO-4 as described, synthetic load benchmarking, the evaluation's own counting, internal unread
  tracking and the context card.

**Final decisions of 2026-12-10; planning closed** (§4.5)
- **Telegram group messages: option C.** Archived with no automatic permanent deletion and no name removal, subject
  to the legal review, reviewed by 2027-12-10 or at the legal review, whichever comes first.
- **PF-M6-E10 is approved**, delivered after the pilot starts (with PF-M1b), off its critical path.
- **Sensitive documents:** access restricted; periods deferred to their milestone and the legal review; no automatic
  deletion before your approval.
- **The planning phase is closed** (PD-29). Engineering decisions inside the approved architecture are made and
  recorded in each milestone's spec; open decisions return only when their milestone starts (§19); workload figures
  stay deferred.

**What your decisions of 2026-12-27 changed** (§4.7)
- **PF-M4b comes next, before CM-M2,** and is wider: Meta apps, WhatsApp accounts, numbers, webhook addresses and all their secrets are managed in
  the panel (§14.4, `specs/022-pf-m4b-channels-and-secrets/`).
- **PF-M5 moves up to follow the pilot.** Then the second organisation, Labbik, is activated.

**Inputs read**
- **Code**:
  - `apps/ai-api`: layering, gateway, workers, Telegram provider, moderation domain, scripts, tests.
  - `apps/ai-control`: panel, models, tests.
  - `infra/`: compose files, nginx, initdb.
  - `scripts/`: `check.sh`, `prod/`.
  - Alembic revisions `0001`–`0013`.
- **Rules**: the constitution, `CLAUDE.md`, `AGENTS.md`, the README.
- **Plans**:
  - the core plan;
  - the Telegram plan;
  - the hybrid attention review and the v2 addendum;
  - the Contabo deployment plan and the PHP security audit.
- **Runbooks**: production deployment, M0, M1, operator prerequisites.
- **Specs**: `001`–`013`.
- **External**: official Meta, WhatsApp, Telegram and reference-product pages (Appendix B), checked 2026-12-06/07.

**Probes run**: none against a database, container or server. File reads and greps only.

---

## 0. The planning package

| # | Document | Owns | Milestones |
|---|---|---|---|
| 1 | this file | Vision, current state, target architecture, cross-cutting rules, reliability model, security, AI capacity, workload inputs, compatibility, the PD register, amendments, the issue register, the roadmap, operator actions | PF-M0, PF-M1a, PF-M1b, PF-M2, PF-M4a, PF-M4b |
| 2 | [`multi-tenant-architecture.md`](multi-tenant-architecture.md) | Tenancy, identity, roles, isolation (RLS), the credentials vault design, retention and privacy, legacy migration, usage, SaaS deferrals | PF-M3, PF-M5, PF-M6a, PF-M6b, PF-M7…PF-M9 |
| 3 | [`../communication/omnichannel-communication-plan.md`](../communication/omnichannel-communication-plan.md) | Channels, adapters, contacts, conversations, outbox, messaging policy engine, inbox, Meta onboarding, ban risk | CM-M0…CM-M9 |
| 4 | [`../knowledge/knowledge-base-rag-plan.md`](../knowledge/knowledge-base-rag-plan.md) | Knowledge base, retrieval, evaluation | KB-M0…KB-M4 |
| 5 | [`../intelligence/ai-decision-engine-plan.md`](../intelligence/ai-decision-engine-plan.md) | Decision engine, the Telegram attention redesign, support assist, workflows, handoff, business tools | DE-M0, DE-M1a, DE-M1b, DE-M2…DE-M8 |

**Labels used in all five documents**

| Kind | Labels |
|---|---|
| Evidence | ✅ verified (with evidence) · 💡 recommendation · ⚠ assumption or unverified · ❓ open decision |
| Status | **LIVE** in production · **BUILT-OFF** implemented, switched off by decision · **PARTIAL** implemented, with operator steps open or in limited use · **STOPPED** · **PAUSED** not started, on purpose · **NEW** planned here |
| Task owner | **[E]** engineering (the coding agent, under the constitution) · **[O]** operator (you) |

**IDs**
- Milestones: `PF-M#`, `CM-M#`, `KB-M#`, `DE-M#`.
- Decisions: `PD-##` (here), `MTD-##`, `OCD-##`, `KBD-##`, `DED-##`.
- Issues: `ISS-##`.
- Per milestone: acceptance criteria `<milestone>-A#`, operator tasks `<milestone>-O#`, engineering tasks
  `<milestone>-E#`.
- **Split milestones.** A milestone split on 2026-12-08 keeps its task and acceptance IDs, each labelled (a) or (b):
  PF-M1-E1 (a), PF-M4-E5 (b), PF-M6-E2 (b). DE-M1a and DE-M1b, whose tasks were rewritten, number theirs afresh
  (DE-M1a-E1, DE-M1b-E1). The letters follow the review's naming, not the order: PF-M6b lands before PF-M6a.
- **Local labels** used in this package, and only here:
  - opening policies `OP0`…`OP3` and must-open rules `MO-1`…`MO-4` (decision plan §6.1, §7.1);
  - workload inputs `WL-1`…`WL-8` (§8.5, deferred);
  - benchmark questions, configurations and tasks `PF-M2-B1`…`B7`, `PF-M2-C1`…`C5`, `PF-M2-O1`…`O4` (§14.3);
  - rules `R-1`…`R-12` (§5.5), guarantees `C-1`…`C-12` (§9), open decisions `G1`…`G22` (§19);
  - messaging policy rules `P1`…`P14` (omnichannel §7).

  None of them refers to an existing label with a similar name: TG-M5's P1–P5, TG-M5.1's G1–G6, TG-M5.2's R1–R3,
  TG-M5.3's W-1…W-7, TG-M6's B1–B8, the classification figures C1–C8, or the hybrid review's R1–R12.
- Grep-checked on 2026-12-07, for the new labels on 2026-12-08, and again on 2026-12-09: none of these collide with M0–M13, TG-M0–M10,
  D-TG-NN, FR/SC/T numbers or anything in `docs/`, `specs/` or the code. Nothing existing is renumbered.

---

## 1. Executive summary

- **The base is solid, single-tenant and well tested.**
  - Built on it: the M1 model gateway, and Telegram moderation (capture → derivation → attention → incidents → AI
    classification → alerts).
  - Moderation has been **LIVE** since 2026-10-17.
  - One alert rule (INCIDENT_FLAGGED) has been in daily use since 2026-11-24 (operator-reported).
  - Tests: about 1,226 Python test functions and 252 PHP methods.
- **What the vision needs and does not have yet:**
  - tenancy;
  - a public inbound surface for Meta webhooks;
  - a channel abstraction;
  - a unified inbox;
  - a knowledge base;
  - a decision engine;
  - five operational foundations: off-host backups with a tested restore, monitoring, a scheduler that does not
    depend on the Telegram poller, recovery of lost queue messages, and CI (deferred 2026-12-11, G22).
- **Recommended shape:** a modular monolith in the existing stack. Python domain services and workers, a second
  Filament panel for agents, one Postgres (pgvector included) and Redis. Chatwoot is used as a feature checklist
  only (operator decision Q1).
- **Order. WhatsApp is the first delivery priority** (your decision 5, 2026-12-08):
  1. Reliability and retention: PF-M1a, then PF-M6b, ready before 2027-01-15, the day D-TG-11's 90 days would run
     out. Under option C nothing is purged then (multi-tenant §10.2).
  2. The tenancy foundation (PF-M3), then the labelling page (DE-M1a, timeboxed, yielding to the pilot).
  3. The messaging core, the public ingress, WhatsApp and the inbox, the pilot privacy minimum (PF-M6a), then the
     **WhatsApp pilot on a new dedicated number** (Q2).
  4. After the pilot: the model-free knowledge base (KB-M1), the rest of runtime reliability (PF-M1b), Telegram
     direct messages, then Messenger and Instagram.
  5. The decision engine's evaluation and shadow, the embedding-based knowledge base, then advisory and, where the
     evidence allows, AI-primary Telegram opening per group; support assist, approved replies and workflows.
  6. SaaS productization is deferred.
- **Operator tracks start now**, in parallel with engineering:
  - CM-M0: Meta readiness.
  - PF-M0: the operations baseline.
  - KB-M0: knowledge content.
  - DE-M0: the labelling guide and the labellers from the moderation team.
  - The retention scope (G2; multi-tenant §10.1). The workload inputs (§8.5) are deferred until you raise them.
- **The official API does not prevent bans.** The restricted numbers send bulk broadcasts from the Business app
  (Q4). Moving to the Cloud API fixes nothing unless consent, templates and broadcast governance change too.
  Programme: omnichannel plan §11.
- **AI stays local, on the CPU,** until measured triggers call for a GPU host (Q3).
  - Measurement milestone PF-M2 checks whether the embedding model and the LLM can share the single CPU runtime
    before KB-M2 embeds anything, and replays the projected mixed load (§8).
  - Self-reported model confidence is never a gate. Gates come from independently labelled data.
- **Telegram attention targets AI-primary opening** (OP3): the model becomes the main judge of whether a burst
  needs the team, the rules shrink to a narrow must-open list plus the fallback, and each group runs only the
  opening policy its evidence has earned (decision plan §7). Initial targets: precision ≥ 90%, recall ≥ 95%,
  workload reduction ≥ 60%, zero observed dangerous misses, revisited after the first evaluation.
- **First engineering milestone: PF-M1a — runtime reliability, part a.** A scheduler process with its own lease
  and heartbeat, health signals and hygiene fixes (CI deferred, G22). Then PF-M6b (automated retention) and PF-M3 (tenancy and
  identity). Event recovery and moving the moderation jobs off the poller (PF-M1b) follow the pilot.

---

## 2. Current state, verified

### 2.1 Inventory: implemented, partial, new

| Capability | Status | Evidence | What the plans do with it |
|---|---|---|---|
| M0 foundation (compose, health, DB roles, panel sign-in) | **LIVE** | `specs/001-m0-foundation/` | Keep. Roles and MFA come in PF-M3; health grows in PF-M1a. |
| M1 gateway, generation | **LIVE** (used by moderation) | `specs/002-m1-model-gateway/`; `apps/ai-api/app/application/gateway/` | Keep. Every new model call goes through it. |
| M1 gateway, embeddings | **BUILT-OFF**: only scripts call it, and no vector column exists | `apps/ai-api/app/scripts/bench_embed.py:1-11`; revisions 0001–0013 | Benchmark in PF-M2; used from KB-M2 (KB-M1 is full-text only). |
| TG-M0 domain foundation (normaliser, redactor) | **LIVE** | `apps/ai-api/app/application/moderation/text.py:63-75, 95-105` | Extract to a shared kernel in KB-M1, byte-identical. |
| TG-M1 Telegram ingestion (long poll) | **LIVE** since 2026-10-17 | `specs/004-tg-m1-telegram-ingestion/` | Keep. Recovery amended in PF-M1b (ISS-03). |
| TG-M2 groups and ownership | **LIVE**. T076 (operator walkthrough) is open. | `specs/005-…/tasks.md` | Keep |
| TG-M2.1 group teams | **LIVE** in code. T416/T417 (operator follow-through) open, status ❓ | `specs/012-…/tasks.md` | Keep |
| TG-M3 response tracking (rule set v1, attention items, Live Attention Queue) | **PARTIAL in use.** The team paused the queue around 2026-11-11: 2,533 of 2,873 rule-opened items expired and 7 had a reasoned dismissal (production read, 2026-11-11). | `specs/006-…`; operator | Redesign through DE-M0…DE-M4, toward AI-primary opening per group (ISS-48) |
| TG-M4 incidents, TG-M4.1 👀 resolution | **LIVE**, used daily | `specs/007-…`; revision 0012 | Keep |
| TG-M5 AI classification | **LIVE capability.** `classify_v2` is QUALIFIED on the production host. Activating the `moderation` profile is a panel action. | `docs/runbooks/production-deployment.md:165, 347` | Keep. It shares the runtime (PF-M2). |
| TG-M5.1 AI attention opener | **BUILT-OFF**, superseded by TG-M5.3 | `specs/009-…/spec.md:5` | History |
| TG-M5.2 `classify_v3` | **STOPPED** (FR-216) | `specs/010-…/spec.md:6-9` | History |
| TG-M5.3 attention judgement | Story 1 **LIVE**. The judgement is **BUILT-OFF** (second cycle stopped under W-7′). | `specs/011-…/spec.md:6-11` | DE-M2 freezes a D′ wording instead |
| TG-M6 alerts | **LIVE**. Deployed 2026-11-23 (`1858a03`); one INCIDENT_FLAGGED rule in use since 2026-11-24 and working (operator, 2026-12-07). T553 closed 2026-12-12. | `specs/013-tg-m6-alerts/tasks.md` | Keep. Its tick moves to the scheduler in PF-M1b; doc sync in PF-M0. |
| TG-M7 dashboard, TG-M8 classification review | **PAUSED** | `docs/plan/telegram/telegram-moderation-intelligence.md` | Stay in the TG track |
| TG-M9 n8n and the first authenticated API | **PAUSED** | same | Re-scoped (§15) |
| TG-M10 retention purge | **PAUSED**, not built. D-TG-11's 90-day purge is replaced by option C, archive (2026-12-10; multi-tenant §10.2). | same, §19.2 (`:1278-1294`) | Generalised into PF-M6b, second in the order (ISS-43) |
| Hybrid attention review | Review only, **not implemented** | `docs/plan/telegram/tg-attention-rule-ai-hybrid-review.md` | Absorbed into DE-M0…DE-M4 (DE plan §12) |
| Assessment M2–M12 | **PAUSED**, never started | `docs/plan/core/final-…-plan.md:899-918` | M4's retrieval design is reused by the KB; textbooks and MCQ stay paused |
| Core M13 customer support | **PAUSED** | same, `:914` | Superseded by CM, KB and DE |
| Tenancy, ingress, scheduler, channels, inbox, KB, decision engine, workflows | **NEW** | — | This package |

### 2.2 Architecture facts the plans rely on

The full list is in Appendix A.
- **Stack**:
  - `apps/ai-api`: FastAPI and Dramatiq/Redis, Python 3.12, SQLAlchemy Core, hand-written Alembic.
  - `apps/ai-control`: Laravel 12.69, Filament 5.10.3, Livewire 4.4.8, PHP 8.4, FrankenPHP with 4 threads.
  - One Postgres 16 with pgvector 0.8.6, and Redis 7.4 with AOF.
- **Layering**: `app/{domain,application,providers,infrastructure,api,workers,scripts,prompts}`. Composition roots
  `app/main.py`, `app/workers/main.py`, `app/telegram_main.py` and `app/scripts/*` are exempt from the reverse
  boundary check by directory.
- **Model gateway**:
  - strict JSON-schema output, a closed set of 10 error classes and a per-profile breaker;
  - machine-wide Redis lease lanes `llm` and `embed`, each with capacity 1 (`gateway/lanes.py:1-18`);
  - `model_runs` accounting;
  - one active profile per role (`uq_model_profiles_one_active_per_role`);
  - providers are Ollama/vLLM (OpenAI-compatible) and fake, and endpoints are data (`model_profiles.base_url`).
- **Schema**:
  - 20 tables and 5 views; no functions, triggers or RLS.
  - `ai_app` and `ai_control` have SELECT, INSERT, UPDATE and DELETE on every table
    (`infra/postgres/initdb/01-roles.sql:20-23`).
  - Append-only is enforced by Eloquent hooks and CHECKs.
- **No tenant concept anywhere.** Single-deployment constraints are listed in the multi-tenant plan §1.
- **Panel**:
  - one panel, `admin`; authentication is `users.is_panel_operator` only, with no roles, policies or MFA;
  - it never calls HTTP, Telegram or a model (tested);
  - bilingual, enforced by `PanelTranslationCoverageTest`;
  - no averages and no composite scores (tested).
- **Architecture gate**: `scripts/check.sh` runs ruff, the provider-import rule, moderation checks 1–4, mypy,
  pytest, the test-database migration, PHPUnit Feature and the secret scan. **There is no CI.**

### 2.3 Documentation and repository drift (ISS-40, ISS-41)

✅ Verified, not fixed here (out of scope). PF-M0 fixes it after you approve:
- **`AGENTS.md`** names TG-M5 as the active feature, and its `:79` still says the panel chrome is English/LTR.
- **`README.md:7`** still says "This milestone (M0)".
- **The Telegram token is described as blank** in `docs/runbooks/production-deployment.md:33, 68, 534`,
  `docs/plan/side/contabo-production-deployment-plan.md:24` and `.env.production.example:76`. Telegram has been
  live since 2026-10-17.
- **The Telegram plan header** still says "planning only" (2026-09-08).
- **Spec status lines**: every spec still says `Status: Draft`. The plan.md files of 003, 006, 007 and 008 still
  say "not started".
- **`specs/013-tg-m6-alerts/tasks.md`**: T553 is unchecked, but the rule has been live since 2026-11-24.
  *Closed 2026-12-12 after a read-only check of production.*
- **Git state**:
  - `injazedu/` is a gitlink (`160000 5341130…`) with no `.gitmodules`, and it is missing from the working tree
    (`D injazedu`). Committing that deletes the pointer. *2026-12-12: you removed it on purpose; the deletion is
    committed with the 013 edits. Nothing in the code depends on it, and `.gitignore` already lists `injazedu/`.*
  - `specs/013-tg-m6-alerts/{quickstart,tasks}.md` have uncommitted edits.
  - Git belongs to the operator.
- **`apps/ai-control/composer.json:40, 66`** still run `artisan migrate`. That would fail at the privilege
  boundary (ISS-34).

---

## 3. Vision, scope and non-goals

**Vision.** Every InjazEdu conversation, on every official channel, lands in one place the team can work. Local
AI helps decide what needs a human, and it never acts beyond what it has been measured to do well. The same
software can later serve other organisations, each fully isolated.

**In scope (this package)**
- A SaaS-ready foundation: tenants, memberships, roles, isolation, a credentials vault, usage, retention.
- Official channels: WhatsApp Cloud API, Messenger, Instagram, Telegram direct messages.
- The unified inbox.
- The knowledge base and RAG.
- The decision engine, including the Telegram attention redesign.
- AI-assisted support, workflows and handoff.

**Non-goals**
- Unofficial WhatsApp automation, of any kind, ever.
- WhatsApp groups, calls, email, SMS and web chat. Later channels will use the same adapter contract.
- A visual workflow builder.
- Public signup, billing, pricing, quotas, white-label and Embedded Signup for other companies (deferred, PF-M9).
- Resuming textbook, MCQ or assessment work.
- Any direct access to InjazEdu's MySQL.
- A hosted LLM.

**Anti-goals.** Any of these counts as failure even if the software works:
- the new number is restricted because of how it is used;
- a customer's data is visible to the wrong agent or tenant;
- the AI sends text nobody approved;
- a customer message is lost;
- live moderation breaks or changes behaviour;
- a model call leaves the server without your approval.

---

## 4. Operator decisions recorded

### 4.1 2026-12-07

| # | Question | Decision | Lands in |
|---|---|---|---|
| Q1 | Build the inbox or adopt Chatwoot | **Build in our stack.** Chatwoot is a feature checklist only. | PD-02, OCD-01 |
| Q2 | WhatsApp number for the pilot | **A new dedicated Cloud API number, as a direct developer.** Coexistence waits for the Tech Provider path. | PD-10, OCD-02 |
| Q3 | Where customer-facing AI runs | **Local now, a GPU host later.** No hosted LLM, and the constitution is unchanged. | PD-09, §8, DED-18 |
| Q4 | How the restricted numbers are used | **The Business app by hand, plus bulk broadcasts** | Omnichannel §11, ISS-49 |
| — | TG-M6 in production | One INCIDENT_FLAGGED rule, in use since 2026-11-24, working | §2.1 |

### 4.2 2026-12-08, after the planning review

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | AI-primary attention | **OP3 is the target architecture.** Evidence decides which opening policy may be switched on, per group. | PD-22; decision plan DED-20, §7.1, DE-M4 |
| 2 | Replacement gates | **Approved, with initial targets:** precision ≥ 90%, recall ≥ 95%, workload reduction ≥ 60%, zero observed dangerous misses. Revisited after the first evaluation. | Decision plan DED-25, §7.3; G10 |
| 3 | Labelling | **The first round is 100 rule-opened and 100 rule-declined bursts,** labelled with the moderation team | Decision plan §7.2, DE-M0, DE-M1a; G9 |
| 4 | DE-M1a | **Before CM-M1, provided it does not significantly delay the WhatsApp pilot** | §13.2; decision plan DE-M1a (timeboxed) |
| 5 | Priority | **WhatsApp remains the first delivery priority** | §1, §13.2; PD-27 |
| 6 | MVP | **The trims and three roles (owner, admin, agent) are approved.** Basic labels stay if they add no significant complexity. | PD-23; multi-tenant MTD-07; omnichannel §2, OCD-20 |
| 7 | Media | **Images and documents are sent during the pilot** | Omnichannel CM-M2 |
| 8 | Away messages | **Configurable, fixed greeting and away messages, without AI** | Omnichannel OCD-19, CM-M4; ISS-55 |
| 9 | Raw webhooks | **30-day retention; the purge is implemented in PF-M6a.** *2026-12-10: it runs only after you approve its exact scope.* | Multi-tenant §10, PF-M6a; ISS-54; G2 |
| 10 | Structure | **The milestone splits, re-scopes and revised roadmap are approved** | §13 |
| 11 | Workload inputs | **A read-only Telegram query, and the WhatsApp inputs from you. No production volume is assumed.** *Deferred on 2026-12-10 until you raise it.* | §8.5; PD-26; ISS-62 |
| N1 | Must-open rules | **Narrow, limited to genuinely mandatory cases.** Rule set v1 as a whole is not a must-open floor. | Decision plan DED-21, §6.1; G18 |
| N2 | Moderator replies | **Sampling signals, not automatic ground truth.** A reply does not prove the message needed the team. | Decision plan DED-26, §9 |
| N3 | Decision latency | **Measure the actual delay from a message's arrival to Attention visibility**, not only the preserved first-response timestamps. The two-minute deadline is provisional until benchmarked. | Decision plan DED-27, §7.5; PF-M2-B6; G17; ISS-63 |
| N4 | Retention deadlines | **PF-M6b lands before the earliest applicable retention deadline, the 90-day classes included**, not before the first 12-month class | PD-24; R-11; multi-tenant PF-M6b; ISS-43 |

### 4.3 2026-12-10, clarifications

You agreed with the proposed decisions and design calls of 2026-12-09, with these clarifications.

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | Telegram retention | **The 90 days run from capture.** The first purge does not run until its deletion scope is clarified and you approve it. *Reconsidered in §4.4.* | G19; multi-tenant §10.1 rows 4 and 6, PF-M6-O4; ISS-43 |
| 2 | Workload inputs | **WL-1…WL-8 are deferred until you raise them.** Nothing is requested, estimated or collected meanwhile. | §8.3, §8.5; PD-26; PF-M2; ISS-62 |
| 3 | Decision engine | **Approved, including narrow must-open rules and relevant direct replies to moderators** | Decision plan DED-21, §6.1 (MO-4); G18 |
| 4 | Unified inbox | **Approved.** Internal unread tracking stays in the pilot; read receipts to the provider are deferred. | Omnichannel OCD-21, CM-M3; PD-23 |
| 5 | Privacy and retention | **The mechanisms are agreed, with the data categories separated.** Archiving and soft deletion are preferred for valuable customer records where the law allows. No purge runs, and no irreversible policy is final, until you approve the exact scope. | PD-28; multi-tenant §10, §10.1, MTD-20; G2 |
| 6 | Knowledge base | **Approved. One context card per tenant initially**, extensible later by channel, course or department | Knowledge KBD-03 |

**Confirmed as proposed:**
- the escalation lexicon as an uncertainty reason in groups;
- the deadline D, provisional at 120 s;
- DE-M1a's timebox (≤ 5 working days);
- the first round's rule-declined half, from the moderator-reply strata and a random sample;
- phone numbers visible to the three pilot roles;
- each fixed message at most once per conversation or closed period;
- the export script, and the erasure ledger's off-host copy;
- test bodies kept until PF-M6a's first approved purge.

### 4.4 2026-12-10, the retention approval

You agreed with the updated plans and the keep-first approach, with these adjustments.

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | Customer profiles, identities, conversation history | **Approved:** kept, archived and soft-deleted; no unnecessary permanent deletion | Multi-tenant §10.1 rows 1 and 3 |
| 2 | Consent, opt-out, analytics, audit records | **Approved, subject to the legal review** | Multi-tenant §10.1 rows 2, 10 and 11; G2 |
| 3 | Raw Meta webhooks and Telegram payloads | **Approved, provided the information was processed and preserved** | Multi-tenant §10.1 rows 5 and 6, §10.3; PF-M6-E10, A12; ISS-54 |
| 4 | Telegram group messages | **The 90-day purge is reconsidered**, for the messages' value to evaluation, labelling, history and the decision engine: archiving or a longer period. The first purge waits for your approval of the revised scope. | Multi-tenant §10.2; G20; ISS-43, ISS-65 |
| 5 | Media and attachments | **Approved. Identity documents and payment receipts get a separate policy**; their periods stay open until further review. | Multi-tenant §10.1 row 7a; omnichannel OCD-22; G21 |
| 6 | Working copies, technical logs, backups | **Approved as proposed** | Multi-tenant §10.1 rows 8, 9 and 14 |
| 7 | Erasure requests | **The per-request approval and the legal review stay** | Multi-tenant §10.4 (PF-M6a); G2 |
| 8 | MTD-20 | **Kept:** explicit approval before any permanent deletion is switched on | Multi-tenant MTD-20 |
| 9 | MO-4 | **Approved as described** | Decision plan §6.1; G18 |
| 10 | Workload figures | **Still deferred** until you raise them | §8.5; PD-26 |
| 11 | Synthetic load benchmarking | **Approved** | PF-M2-B6 |
| 12 | AI evaluation | **Counting and measuring within the evaluation period is part of the evaluation**, not deferred workload collection | Decision plan §7.5, §9; DE-M1b |
| 13 | Unread tracking | **Approved** | Omnichannel OCD-21 |
| 14 | Context card | **Approved, with its scope extensibility** | Knowledge KBD-03 |

**Two findings while applying your condition on raw payloads** (multi-tenant §10.3; ✅ verified in the code):
- **For Telegram, "processed" does not prove derivation.** `drain_pending_updates` marks updates processed without
  deriving them (D-TG-64), so the purge also needs a derived row that cites the update.
- **The classifier reads a Telegram message's input only from its payload:** the first-posted text and the
  automatic-forward flag. An edit overwrites the stored text. A purged payload therefore ends reclassification even
  when the text is kept. PF-M6-E10 would preserve that input; until it exists, those payloads are kept.

The second finding also corrected ISS-54: an unprocessed Meta body was to be purged at 30 days like any other. It is
now kept until it is processed or you decide.

### 4.5 2026-12-10, final decisions; planning closed

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | Telegram retention | **Option C:** kept and archived with no automatic permanent deletion, subject to the legal review; reviewed by 2027-12-10 or at the legal review, whichever comes first. **No automatic member-name removal** at this stage. | Multi-tenant §10.1 row 4, §10.2; G19, G20; ISS-43 |
| 2 | PF-M6-E10 | **Approved as a planned technical improvement, off the WhatsApp pilot's critical path** | Multi-tenant §10.3, PF-M6-E10 (with PF-M1b, step 11) |
| 3 | Sensitive documents | **Periods deferred** to the implementing milestone and the legal review; **access restricted**; no automatic permanent deletion before your approval | Multi-tenant §10.1 row 7a, §7.2; omnichannel OCD-22; G21 |
| 4 | Planning | **The planning phase is complete;** no further comprehensive review. How decisions are made from here is PD-29. | PD-29; §19 |

**Engineering calls made under PD-29:**
- "Restricted access" to a marked document means owner, admin (supervisor from CM-M7) and the agent the
  conversation is assigned to; others see a placeholder, and every open is audited (multi-tenant §7.2).
- PF-M6b keeps step 2 although 2027-01-15 is no longer a purge date: PF-M6a, which the pilot needs, builds on it.
- PF-M6-E10 is delivered with PF-M1b (step 11), which also changes Telegram derivation (D-TG-64).

### 4.6 2026-12-11, no paid GitHub features for now

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | CI and branch protection | **Deferred.** You asked that nothing costing money be added now. Branch protection on a private repository needs a paid GitHub plan, and GitHub Actions minutes on a private repository are metered. Until G22 returns, `make check`, run locally before every pull request, stays the gate. | PF-M1-E9, PF-M1-A8, PF-M0-O7 deferred; ISS-39; G22 |

### 4.7 2026-12-27, the panel manages the channels; a second organisation follows the pilot

You work and test on InjazEdu now. Once everything around WhatsApp is finished and tested, you activate a second organisation, Labbik.

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | Order *(2026-12-31: CM-M8a joins after CM-M4, §4.9)* | **PF-M4b → CM-M2 → CM-M3 → PF-M6a → CM-M4 (the pilot on InjazEdu) → PF-M5 → Labbik.** PF-M4b moves up from step 17 and PF-M5 from step 16. If Labbik wants Telegram moderation, PF-M7 comes before that. | §13.2, §13.3 |
| 2 | Secrets | **Access tokens, app secrets, verify tokens and webhook addresses are managed in the panel,** with replacement, rotation, revocation and history. No server script for a channel. | PF-M4b (§14.4); multi-tenant §9, MTD-09 |
| 3 | Meta apps | **Both ways from the beginning:** several organisations on one app, and an organisation with its own. No one-to-one link. Several WhatsApp accounts and numbers per organisation; shared and dedicated webhook addresses. | PF-M4b; omnichannel §5 |
| 4 | Administration | **Shared apps belong to the platform's administration; an organisation's own channel secrets to that organisation's.** | PF-M4b; multi-tenant §7.2 |
| 5 | Embedded Signup | **The design must be ready for it. Building it stays deferred.** | PF-M4b; PF-M9 |

**What Meta's current documentation added** (read 2026-12-27; 022 `research.md` F91–F104): the WhatsApp Business Account has become a *Messaging account*
(templates, bill, webhooks) beside a *WhatsApp account* per number; one delivery can hold several accounts; template and account news always go to the
app's main address; an organisation from another Meta business can use a shared app only after App Review.

**2026-12-28:** you approved PF-M4b's spec. Labbik has its own Meta business, so it brings its own app (G23), and no Telegram moderation for now (G24).  PF-M7 is not needed before Labbik (confirmed the same day).

### 4.8 2026-12-29, the Meta setup for a platform with many businesses

You asked whether the design fits a platform for external businesses, and approved these five after the review (022 `research.md` §11: sources, reasons and what was left out).

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | InjazEdu's Meta app | **InjazEdu's own,** not the platform's. It can become the platform's later; the other way round is not possible | PF-M4b, when the values are entered |
| 2 | The app for other businesses | **In a separate Meta business,** before the first external customer. The platform registers as an independent Tech Provider. You choose the company (G25) | PF-M9 |
| 3 | Who owns a WhatsApp account | **The permanent lock stays. From CM-M2 on only Meta's own check confirms an account;** until then no real account is added in production. A **release** follows before customers sign up by themselves | CM-M2; PF-M9 |
| 4 | Ways to connect | **Embedded Signup version 5** (WhatsApp), **Unified Login** (Instagram, G3), **Facebook Login for Business** (Messenger) | PF-M9; CM-M5 |
| 5 | PF-M4b | **Ships as it is built.** No code changes | PF-M4b |

The order of §4.7 stays. What the review adds to CM-M2: one organisation per confirmed number, acting on Meta's news that an account was disconnected or disabled,
and renewing access tokens that end (omnichannel CM-M2-E14…E16).

### 4.9 2026-12-31, notifications and campaigns; what a stop stops

| # | Topic | Decision | Lands in |
|---|---|---|---|
| 1 | **Notifications and campaigns** | **A milestone of its own, CM-M8a, after the pilot and before PF-M5 and Labbik.** For any organisation and any branch, changeable by each, easy for people without technical knowledge. Courses are one ready-made example, not the design | Omnichannel §15 CM-M8a |
| 2 | One-time passwords | **Later, as CM-M9** | Omnichannel §15 CM-M9 |
| 3 | A customer's stop | **Offers and everything are two things.** An unclear "STOP" stops the offers and is asked about. No stop button is added to templates by itself | CM-M2 (023 EC-14) |
| 4 | Disk | A share for each organisation **before Labbik** | Before step 9b; 023 receiving L9 |

**The order now:** CM-M2 → CM-M3 → PF-M6a → CM-M4 (the pilot) → **CM-M8a** → PF-M5 → Labbik.

**A rule for every milestone from here:** nothing is built for one company or one branch. A spec names its second example from another branch.

---

## 5. Target architecture

### 5.1 Bounded contexts and ownership

| Context | Packages | Owns (writes) | Status |
|---|---|---|---|
| Platform core | `app/{domain,application}/platform`, `app/scheduler_main.py` | tenants, memberships, audit, credentials vault, usage, retention, rollout eras, scheduler (teams: CM-M7, in the communication context) | NEW |
| Webhook ingress | `app/ingress_main.py` (composition root) | `inbound_events` (insert only) | NEW |
| Communication | `app/{domain,application}/communication`, `app/workers/tasks/communication` | channel accounts, contacts and identities, threads and conversations, messages, outbox, statuses, consents, templates, policy decisions | NEW |
| Channel adapters | `app/providers/{whatsapp_cloud,messenger,instagram}`, plus the existing `app/providers/telegram` | platform protocols only, no state | NEW / extended |
| Knowledge | `app/{domain,application}/knowledge` | collections, documents, versions, chunks, embeddings, retrieval runs, evaluation | NEW |
| Intelligence | `app/{domain,application}/intelligence` | context specs, decision runs, calibration, rollout reads, workflow runs | NEW |
| Business integrations | `app/providers/injazedu_api` | nothing. It is a read-only client of the InjazEdu team's API. | NEW (DE-M7) |
| Moderation | existing packages | Telegram groups: attention, incidents, classification, alerts | LIVE, unchanged |
| Assessment | — | — | PAUSED |

**Panels.**
- `admin` (existing, `/admin`) stays the operator's platform and moderation panel.
- `inbox` (new, `/inbox`) is the tenant workspace: inbox, contacts, knowledge, channel settings, team.

### 5.2 Dependency direction and import rules

```
            ┌──────────── platform (tenancy, audit, vault, eras) ◄──────── everyone
            │
communication ──► platform              knowledge ──► platform, gateway
moderation ─────► intelligence ports    intelligence ──► platform, knowledge, gateway
communication ──► intelligence ports    (intelligence imports NO channel domain;
                                          domains implement its ContextSource / ActionSink ports)
providers/* ◄── only their own domain's application layer; composition roots wire everything
```

`scripts/check.sh` gains one check per new context, in the style of moderation checks 1–3:
- a forward allowlist per context;
- a reverse rule: nothing outside a context imports it, except through the ports;
- "no platform SDK outside its provider";
- check 4 (no message text in log lines) extended to communication, knowledge and intelligence.

Moderation's check 1 allowlist gains `app.{domain,application}.intelligence` and `app.application.platform`
(amendment register §11).

### 5.3 Processes and queues

| Service | Role | Public? | Memory budget (proposal) | Status |
|---|---|---|---|---|
| `postgres`, `redis`, `ollama`, `ai-api`, `ai-control` | as today | panel only (via nginx) | unchanged | LIVE |
| `ai-worker` | the `default` queue, plus the new `channel_inbound`, `channel_outbound`, `channel_media` | no | 768m → measure (ISS-21) | LIVE / extended |
| `ai-classifier` | model-bound queues: `moderation_attention`, `moderation_classify`, plus `intelligence`, `knowledge_index` | no | 384m | LIVE / extended |
| `ai-telegram` | moderation bot capture; its tick is removed after the PF-M1b soak | no | 256m | LIVE |
| `ai-scheduler` | periodic jobs and the pending-index dispatchers: born in PF-M1a, running new jobs only (PF-M6b's purge, the inbound dispatcher PF-M4-E4); takes over the moderation tick in PF-M1b | no | 160m | NEW |
| `ai-ingress` | signed webhooks → `inbound_events` (PF-M4a) | **yes**, own hostname | 192m | NEW |
| support-bot poller | Telegram direct messages (CM-M6). It is the same poller code with a per-bot lease. | no | 192m | NEW |
| Reverb (optional) | WebSocket push for the inbox, only if polling measures too costly | via nginx | ~128m | later |

### 5.4 Flows

**Inbound WhatsApp, Messenger or Instagram message**

```
Meta ──POST /webhooks/<provider>──► nginx (hooks host: TLS, body ≤ 4 MB, own rate zone, no body logging)
   ──► ai-ingress: verify X-Hub-Signature-256 (HMAC-SHA256, app secret) over the raw bytes
         ├─ invalid → 401, nothing stored, counter + log line without body
         └─ valid → INSERT inbound_events … ON CONFLICT (provider, body_sha256) DO NOTHING → COMMIT → 200
ai-scheduler dispatcher (every 5 s; amended by CM-M1, 2026-12-26): pending rows (not processed, not recently dispatched)
   → resolve channel account → tenant → process_inbound_event
ai-worker [channel_inbound]: parse → contact + identity → thread → conversation
   → INSERT message (unique per account + provider id) → conversation_events → enqueue media download
   → a fixed greeting or away message, if configured and due (OCD-19: no AI; through the outbox and the policy engine)
   → (from DE-M5, only if the scope's rollout mode allows) enqueue assess_dm on [intelligence]; never blocks
/inbox (Livewire poll) shows the message to the tenant's agents (teams and team visibility arrive in CM-M7)
```

**Agent reply**

```
agent ─► SQL function enqueue_outbound(...) ─► outbound_messages(state=queued) + conversation_event
ai-worker [channel_outbound]: claim (UPDATE … SET state='sending' WHERE state='queued' … RETURNING)
   ─► facts ─► messaging policy engine (pure) ─► policy_decisions row
        ├─ deny / template required ─► state=blocked(reason) — the agent sees why
        └─ allow ─► adapter.send (token decrypted in memory)
              ├─ accepted(provider id) ─► state=accepted (amended by CM-M1, 2026-12-26) ─► status webhooks: delivered / read / failed (forward only)
              ├─ rejected(code)        ─► state=rejected(code); retried only if provably not delivered
              └─ outcome unknown       ─► state=unknown; never resent automatically; reconciled via callback data
```

**AI decision (groups and DMs)**

```
message ─► ① safety and must-open rules (narrow, versioned, never overridden by the model)
  ─► ② engine eligibility (excludes only what cannot or must not be assessed; never rejects a request early)
  ─► ③ context builder (versioned spec; roles, never identities; redacted) ─► context fingerprint
  ─► ④ gateway, llm lane: stage-1 assessment (enums; blind to the rules' verdict and to knowledge)
  ─► ⑤ retrieval only when ④ makes it relevant (DMs; groups only if arm 4 earns it) ─► optional stage 2
  ─► ⑥ decision policy (pure; uncertainty reasons always computed) ─► ⑦ action policy (mode × opening policy;
       any uncertainty reason removes every risky action)
  ─► ⑧ decision_runs (append-only, no text; only the subject's current run may act)
  ─► ⑨ the owning domain's ActionSink executes only the permitted actions (sends pass the messaging policy engine)
  failure, lateness or invalid output ─► fallback: rule set v1 for that burst in groups, a human in DMs
```

**Knowledge retrieval**

```
approved version ─► normalise ─► chunk ─► chunks + tsvector (KB-M1) ─► embed, gateway embed lane ─► vector(768) (KB-M2)
query ─► normalise ─► full-text top-30 (KB-M1: the whole answer, served from a request row)
                  ∥ embed ─► vector top-30 (KB-M2) ─► RRF (k = 60) ─► top-8
   filtered by tenant, collection visibility, audience, approved and current ─► Evidence (retrieval_runs)
```

### 5.5 Cross-cutting rules (contracted when each milestone's spec is written)

- **R-1 — Redis holds nothing that cannot be rebuilt from Postgres.** Every queue has a database-side pending
  source, and dispatchers re-dispatch from it. A pending row is never marked done without the work having been
  done (this amends D-TG-64; ISS-03).
- **R-2 — Two inbound surfaces only:** the staff panel and the signed webhook ingress.
  - The ingress depends on Postgres alone.
  - It answers 200 only after commit.
  - It never logs a body.
- **R-3 — The panel never calls a platform or a model.** Sends, template operations and hybrid retrievals are
  database request rows that Python processes. **Amended by PF-M3.1 (2026-12-20)**. The panel may send security codes and a test
  email to its own accounts, and no other email.
- **R-4 — Every outbound message passes the messaging policy engine.** Platform send calls exist in exactly one
  sender module per channel family, behind runtime guards. This generalises TG-M6's V and N rules.
- **R-5 — No message text, PII, credential or token appears in any log line.** `tenant_id` joins the log
  whitelist.
- **R-6 — Every tenant-owned row carries `tenant_id`,** with composite foreign keys. RLS is enforced before a second
  tenant exists.
- **R-7 — New append-only tables are enforced by privileges:** `REVOKE UPDATE, DELETE, TRUNCATE` from `ai_app` and
  `ai_control`. *Amended 2026-12-08:* the columns a retention class designates as purgeable change only through
  the SECURITY DEFINER functions `purge_content()` and `erase_contact()`. They are owned by the NOLOGIN role
  `ai_retention`, which holds column-level UPDATE on exactly those columns, and every call writes a `purge_events`
  row. Every other fact column stays immutable (multi-tenant §10).
- **R-8 — A state transition shared by PHP and Python is an Alembic-owned SQL function,** so there is one
  definition and no state is computed in PHP.
- **R-9 — AI is advisory by default.** Automation is enabled per scope and per decision, only after its gates pass.
  Modes and eras are database rows with an actor and a time.
- **R-10 — The model sees words and roles, never identities.** This amends TG-M5's "words, never people" for new
  instructions only.
- **R-11 — A data class ships with its retention rule** (added 2026-12-08, amended 2026-12-10). A milestone that
  creates a data class registers it with the retention engine (PF-M6b), with its category, action (keep, archive or
  purge) and proposed period, and ships that code in the same milestone. **A purge is switched on only after you
  approve the class's exact scope** (multi-tenant §10.1, MTD-20), and before its first deadline only if you have.
  The one approved exception to "same milestone": raw webhook bodies (`inbound_events.body`, PF-M4-E2) get their
  30-day purge in PF-M6a (your decision 9), which lands before the pilot's first customer message (ISS-54).
- **R-12 — A feature ships with its controls in the panel** (added 2026-12-20, PF-M3.1). Its operator can switch it on
  and off, change its settings, see its status, test it, control who may use it, and have every change audited, without
  a server command. Each milestone's spec carries a **Controls** table with these six rows. A row left out needs a
  written reason and your approval.

---

## 6. Reliability model: event recovery, idempotency, retries

### 6.1 Principles

1. **Persist, then acknowledge, then process.** Every external input is committed to an append-only table before
   anything else happens.
2. **A database index is the work list; queue messages are an optimisation.** This is R-1.
3. **Every processing step is idempotent on a natural key.** Replaying it changes nothing.
4. **Retry only what is provably safe to retry.** An outbound call whose outcome is unknown is surfaced, never
   repeated automatically.
5. **Nothing fails silently.** A poison input stops after N attempts and becomes visible on a list, in `/health`
   and in alerts.

### 6.2 Recovery per input

| Input | Durable record | Recovery today | Target | Milestone |
|---|---|---|---|---|
| Telegram update (moderation bot) | `telegram_updates`, unique `(bot_id, update_id)` | `drain_pending_updates` marks pending rows processed without deriving them; repair is the manual `rederive_chat` (D-TG-64) | The drain **re-dispatches** `process_update`. An attempt cap and a visible `process_error` follow. | PF-M1b |
| Model classification and judgement | `message_classification_attempts`, judgements | Actor retries. A lost queue message means the message is never classified (fail-open, silent). | Per-actor recovery inventory: sweep inside the live window, or accept the loss and count it | PF-M1b |
| Alert evaluation and delivery | `alerts` (`uq_alerts_dedupe`, delivery claim) | Re-evaluated every tick; unknown outcomes never retried (V rules) | Unchanged. The tick moves to `ai-scheduler`. | PF-M1b |
| Meta webhook | `inbound_events`, unique `(provider, body_sha256)` | — | Ingress commit-then-200. The dispatcher re-dispatches rows not processed within T. Meta's own retries (up to 7 days) cover ingress downtime. Bodies are purged at 30 days (PF-M6a), so a re-derivation works only inside that window (ISS-54). | PF-M4a, CM-M1 |
| Support-bot update | `inbound_events` (provider `telegram_bot`) | — | Same as Meta webhooks | CM-M6 |
| Outbound message | `outbound_messages` state machine | — | Claim, send once, then accepted, rejected or unknown; reconciled by status callback data | CM-M1 |
| Media | `message_attachments.download_state` | — | Retried with backoff while the media id is valid (7 days); the URL is refreshed by id, since a URL lives 5 minutes | CM-M2 |
| Knowledge indexing | `knowledge_version_index.state` | — | Indexing is idempotent per (version, chunker, full-text or profile); a sweep re-dispatches unindexed approved versions | KB-M1 (full-text), KB-M2 (embeddings) |
| Decision assessment | `decision_runs` | — | Idempotent per (subject, context fingerprint, versions): a replayed context is a no-op, a changed context is a new run. Only the subject's current run acts; an older run that finishes later is recorded `superseded`. A run past the deadline is marked `late`: the fallback has already applied, and the late run may add only safe actions (decision plan §7.5, DED-24). | DE-M1b |
| Retention purge | `purge_events`; the class registry | — | Set-based and idempotent per class: a rerun purges what is still due and nothing else | PF-M6b |

### 6.3 Idempotency keys

| Entity | Key |
|---|---|
| Telegram update | `(bot_id, update_id)` |
| Telegram message | `(telegram_chat_id, message_id)` |
| Inbound event | `(provider, body_sha256)` |
| Channel message | `(tenant_id, channel_account_id, provider_message_id)` |
| Status event | `(tenant_id, outbound_message_id, status, provider_timestamp)`<br>**Amended by CM-M1 (2026-12-26)**, EC-8: `(tenant_id, channel_account_id, provider_message_id, status, provider_ts)`, because a status can come before its message is known. |
| Outbound send | `outbound_messages.id`, carried as `biz_opaque_callback_data` (WhatsApp) or message metadata (Messenger/IG) |
| Moderation act | unique `source_update_id` |
| Alert | `uq_alerts_dedupe` |
| Classification | `uq_classification_current` |
| Knowledge chunk | `(tenant_id, version_id, ordinal)` |
| Embedding | `(chunk_id, model_profile_id)` |
| Decision run | `(tenant_id, subject_type, subject_id, context_fingerprint, decision_kind, prompt_sha256, decision_policy_version)`; the current run per subject is the highest `context_seq` (`decision_current`) |
| Decision label | `(tenant_id, subject_type, subject_id, round, labeller_user_id)`<br>**Amended by DE-M1a (2026-12-25)**, EC-7. The **latest** row per person and burst counts. A correction is a new row, so this is not a unique key. A round draws a burst once: `label_samples` is unique on `(tenant_id, round_id, subject_type, subject_id)`. |
| Retention purge | none needed: purging a value already purged is a no-op; each call writes one `purge_events` row (class, table, column, count, id range; no values) |

### 6.4 Retry policy

| Operation | Transient error | Permanent error | Unknown outcome | Where |
|---|---|---|---|---|
| Model call | Gateway retries within one deadline, then actor-level backoff; the breaker opens after 5 failures | Recorded as an attempt; the item stays on the status-quo path | n/a (read-only) | gateway, actors |
| Meta/Telegram send | Retried only if the request never left (connect error, 429 with `retry_after`, 5xx before the write) | `failed(code)`, shown to the agent | `unknown`, no automatic retry | channel sender |
| Media download | Exponential backoff, at most 7 days | `failed`, the agent can ask the customer to resend | n/a | `channel_media` |
| Inbound processing | Dramatiq retries 3 times; the dispatcher re-dispatches after T | After N attempts → `failed` with `process_error`, listed in `/health` and the admin panel, never marked processed | n/a | `channel_inbound` |
| Scheduled job | The next interval runs again; jobs are set-based and idempotent | Logged; the job's heartbeat goes stale → alert | n/a | `ai-scheduler` |

### 6.5 Scheduled jobs (PF-M1a, PF-M1b)

✅ Verified:
- Today the only periodic execution is the tick inside the Telegram poll loop (`app/telegram_main.py:85-88`). Only
  the winner of `tick_lease` — `SET ai:tg:tick:lease … EX … NX`, never released
  (`app/application/moderation/ingest.py:141-150`) — sends `expire_stale_items`, `sweep_unjudged_bursts` and
  `evaluate_alert_rules`.
- `ai-telegram` exits 0 with no token or after a 409 stand-down, and is not restarted (`restart: on-failure`,
  `infra/docker-compose.prod.yml:104-107`). After a stand-down, **alerts, expiry and the sweep therefore stop**
  until someone restarts it (ISS-01, ISS-02).

💡 The work is split in two (approved 2026-12-08):
- **PF-M1a adds `ai-scheduler`,** a small process with its own lease, heartbeat and job registry. It runs only new
  jobs (PF-M6b's purge, then the inbound dispatcher PF-M4-E4), so nothing new depends on the poller, and live moderation is
  untouched.
- **PF-M1b moves the three moderation jobs** (PF-M1-E10, after the pilot). The scheduler calls the same
  `tick_lease`; while both the poller and the scheduler run, the lease guarantees at most one enqueue per interval,
  so the cutover has no gap and no double run (C-5). After a 14-day soak with no missed interval, the poller's tick
  is switched off by a setting, which can restore it.
- Until PF-M1b, ISS-01 stays open: a poller stand-down stops expiry, the sweep and alerts. PF-M1a's health signal
  and PF-M0's monitor make it visible within 5 minutes (PF-M1-A5).

### 6.6 Dead letters and poison inputs

- ⚠ Dramatiq's Redis broker keeps messages that exhaust their retries in a dead-letter set (7 days by default).
  Verify the exact key and TTL at PF-M1a.
- PF-M1a exposes the dead-letter count per queue in `/health`. It also alerts on any increase, and records the
  failing row's `process_error` so nothing depends on Redis to be seen.

### 6.7 Chaos tests (each milestone that adds a queue)

- Flush Redis in the middle of a flow: the system converges from Postgres.
- Kill a worker during a send: the outbound row is `sending` or `unknown`, never sent twice.
- Replay the same webhook 3 times: one message results.
- Deliver statuses out of order: the state only moves forward.
- Stop `ai-telegram`: the scheduled jobs continue.

---

## 7. Security architecture

| Area | Today (✅) | Target (💡) | Milestone |
|---|---|---|---|
| Public surfaces | Panel (`ai-control.injazedu.co`, login rate-limited); `ai.injazedu.co` serves only `GET /health/live` | Plus the webhook ingress on its own hostname, path-allowlisted, with signature checks | PF-M4a |
| FastAPI | No authentication; `/docs` and `/openapi.json` enabled; safe only because it binds to loopback and nginx returns 404 | Docs disabled outside development; any future API route needs authentication | PF-M1a (ISS-24) |
| Panel sign-in | Password only; probed by an exploit tool on 2026-10-22 (`docs/plan/side/php-cve/contabo-php-cve-2026-security-audit.md:42-48`) | MFA required for owner and admin; roles and policies; tenant membership | PF-M3 (ISS-25) |
| Database privileges | Both runtime roles have full DML on every table | Append-only enforced by privilege on new tables; purgeable columns only through the retention functions, owned by NOLOGIN roles (R-7); an insert-only ingress role; legacy tables reviewed | PF-M6b, PF-M3, PF-M4a, PF-M7 (ISS-27, ISS-51, ISS-53) |
| Secrets | `.env` (mode 600) on the server; `api_key_env` indirection | Pilot: the WhatsApp token, app secret and verify token in server secret files. Then per-tenant channel secrets in a sealed-box vault: the panel can write them but never read them; platform secrets in env/secret files; rotation drills | PF-M4a (secret files), PF-M4b (vault; ISS-28)<br>**Amended 2026-12-27** (§4.7). The app secret and the verify token go into the vault too, and the secret files are removed. The webhook service has a key of its own, which opens no access token. |
| Webhook integrity | — | HMAC-SHA256 over raw bytes with a constant-time compare; size limits; no body logs; optional mTLS for WhatsApp; no IP allowlisting (Meta advises against it) | PF-M4a (ISS-29) |
| Attachments | — | Type and size allowlist; stored outside any web root; served after an authorisation check as an attachment with `nosniff`; never rendered inline (SVG, HTML) | CM-M2, CM-M3 (ISS-30) |
| Tenant isolation | — | Composite FKs, the tenant context on every request (Livewire included), actors that verify the subject's tenant, and the application layer of the leakage suite from PF-M3; RLS and the database layer at PF-M5 | PF-M3, PF-M5 (ISS-37, ISS-52, ISS-64) |
| Logs | JSON whitelist of 7 keys; message text banned in moderation (check 4) | Extended to every context; unknown extras rejected in tests; `tenant_id` added | PF-M1a (ISS-12) |
| Host | UFW 22/80/443, key-only SSH, no fail2ban, unattended upgrades for Ubuntu origins only, a Docker restart pending since 2026-10-24, nginx drift | Decide fail2ban; do the restart; reconcile nginx templates with the server | PF-M0 (ISS-26, 31, 32) |
| Supply chain | Images pinned in production except the unused `n8nio/n8n:latest` | Pin or remove n8n; CI on every PR when G22 returns | PF-M1a (ISS-33); ISS-39 deferred |
| AI-specific | Redaction before the model; SHA-pinned prompts; enum outputs | Redaction on every context member; customer text is data, never instructions; no free-text model output reaches a customer except approved answers (DE-M8 is gated) | DE-M1b (ISS-36) |
| Test safety | Python's guard is hard (`app/infrastructure/test_safety.py`); PHP's is configuration only | A PHP runtime guard refuses a database name without `_test` | PF-M1a (ISS-35) |

---

## 8. AI capacity strategy and the runtime benchmark (PF-M2)

### 8.1 Measured today

✅ Production VPS, 2026-10-16 (`docs/runbooks/production-deployment.md:339-356`):

| Measure | Value |
|---|---|
| Model and hardware | `gemma4-e2b` on 5 CPU threads |
| Generation speed | 13.6–18.3 tokens/s |
| Cold load | 17–22 s |
| `classify_v2` latency | median 4,995 ms, p95 8,496 ms (about 12 calls a minute) |
| `attention_v1` latency | median 2,579 ms |
| `gemma4-e4b` | does not fit |
| Load today | ⚠ **Not measured.** "50–150 messages a day" is a pre-launch estimate (`docs/plan/side/contabo-production-deployment-plan.md:157`), and about 120 rule-opened items a day (2,873 in about 24 days) already contradicts it. It stays unmeasured while the workload inputs are deferred (§8.5). *Amended 2026-12-16:* the first production overload is recorded in §14.3, "Production evidence". On 2026-12-15 one group sent 6,359 messages, against 44–123 a day the week before, and classification fell up to about 6.5 hours behind. |

### 8.2 The embedding and LLM performance issue, in plain terms

Both models are installed and both profiles are active: `ollama-gemma4-e2b` (LLM) and `ollama-embeddinggemma-300m`
(embeddings). That is not the problem. The problem is **how the single Ollama server on the VPS is configured to
run them**, and the fact that the embedding side has never run there under load.

1. **One model in memory at a time.**
   - Production sets `OLLAMA_MAX_LOADED_MODELS=1` and `OLLAMA_NUM_PARALLEL=1`. Its own comment reads "One model
     loaded at a time, one request at a time" (`infra/docker-compose.prod.yml:53-81`).
   - When an embedding request arrives while `gemma4-e2b` is loaded, Ollama must unload it, load
     `embeddinggemma`, answer, and then reload `gemma4-e2b` for the next classification. A load measured **17–22 s**
     on this VPS.
   - Today this never happens, because nothing in production calls the embedding model.
   - Once the knowledge base embeds documents and every incoming question, it could happen many times a day. Each
     time, the next moderation classification would wait about 20 s longer.
2. **One pool of CPU cores.**
   - Both models run on the same 5 cores (`cpuset 1-5`).
   - The gateway has separate `llm` and `embed` lanes, so an embedding batch and a classification can be requested
     at the same time. On a CPU they slow each other down.
3. **Longer prompts cost more.**
   - Today's classification prompt is short.
   - The decision engine will send a burst plus surrounding messages, up to about 1,500 tokens.
   - AI-primary opening assesses **every eligible burst**, plus re-assessments when a burst grows or is edited, not
     only the rule-opened ones.
   - On a CPU, reading a long prompt costs time roughly in proportion to its length, and that has never been
     measured here.
4. **Embedding speed on this CPU is unknown.** The only baseline, 15.32 chunks/s, was measured on the Mac
   (`apps/ai-api/app/scripts/bench_embed.py:1-3`).

PF-M2 (§14.3) measures all four on the VPS in a quiet window, with synthetic text, and compares configurations:
- one model resident versus two;
- a separate small embedding runtime;
- one shared lane versus two.

It then fixes the configuration, the knowledge-indexing schedule and the decision engine's token budget **from
numbers**, before KB-M2 and DE-M1b's real-model run depend on them.

### 8.3 Budgets (proposed, confirmed by PF-M2)

**No volume is assumed** (your decision 11), **and none is collected for now:** the workload inputs (§8.5) are
deferred until you raise them (2026-12-10). PF-M2 therefore measures the supply side. PF-M2-B6 raises synthetic load
in steps until a budget below fails, and records each use's **ceiling**: the highest load at which its budget still
held. No plan claims that production stays under a ceiling. Until the inputs are raised again, a use switched on
live is watched against this table (queue wait p95, lane occupancy); a breach lasting 15 minutes alerts, and the
rollback is that use's lower mode.

| Use | Load that PF-M2 steps up | Budget |
|---|---|---|
| Moderation classification (live) | eligible messages per hour | p95 ≤ 9.4 s (today + 10%) under the mixed load; queue wait p95 ≤ 10 s |
| Telegram decision runs (DE-M2 on) | eligible bursts per hour, times the re-assessment factor measured in DE-M1b | enqueue → stored p95 ≤ 30 s in shadow. In advisory or active: visibility latency within the deadline D, provisional 120 s (G17) |
| DM support assist (DE-M5) | inbound messages per hour | p95 ≤ 20 s for a suggestion, otherwise "not ready" |
| KB query embedding (KB-M2 on) | assessed DMs per hour whose intent is answerable | p95 ≤ 500 ms with no LLM reload |
| KB indexing (KB-M2 on) | initial corpus plus edits | off-peak batches, never interleaved with live calls if reloads occur |
| Visibility of a rule-opened item today | — (measured by DE-M1b on its labelled period; the WL-2 query is deferred) | the baseline every opening policy is compared with |

### 8.4 GPU triggers and path

A GPU host is proposed when any of these holds for 7 consecutive days, or a gate needs a model that does not fit:
- DM-assist p95 exceeds its budget;
- `llm` lane occupancy exceeds 60%;
- classification p95 exceeds 9.4 s.

**The quality trigger may fire before the speed ones.** The only attention wording ever qualified ran on e4b, which
"is not an option on this server" (`docs/runbooks/production-deployment.md:323, 355-356`). If DE-M1b shows that e2b
cannot reach the opening targets and a larger model can, that is a gate needing a model that does not fit.

The move is a data change: `model_profiles.base_url` via `scripts/prod/set-model-endpoint.sh`
(`docs/runbooks/production-deployment.md:397-424`), plus a re-qualification. **Not planned:** a hosted LLM and Meta's
Business AI agent. Both are hosted processing that the constitution's local-first rule would need you to approve.

### 8.5 Workload inputs (WL-1…WL-8; deferred on 2026-12-10)

**Deferred until you raise them** (your clarification of 2026-12-10). Nothing in this section is requested,
estimated or collected meanwhile, and the query below is not run. The definitions stay so that the work can resume
unchanged. Until then PF-M2 reports ceilings (§8.3), and no plan states a production volume.

| ID | Input | Source | Used by |
|---|---|---|---|
| WL-1 | Telegram, per day over the last 28 days: messages, engine-eligible messages, bursts, eligible bursts, eligible bursts in the busiest hour, rule-opened items, all items | The read-only query below | §8.3; PF-M2-B5; DE-M2 sizing |
| WL-2 | Telegram: today's delay from a burst's anchor message to its rule-opened item being written (p50, p90, p95, max, count over 10 minutes) | The same query, second statement | A production-wide check of the baseline that DE-M1b measures on its labelled period (decision plan §7.5); G17 |
| WL-3 | WhatsApp inbound messages per day, in the busiest hour, on the busiest weekday, and in the busiest season (registration, exams), with how much a busy week multiplies an ordinary one | You, from the current numbers | CM-M2/CM-M3 sizing; DE-M5; PF-M2-B5 |
| WL-4 | Distinct customers who write per day and per week | You | Contacts and storage growth; PF-M8 |
| WL-5 | The share of inbound messages that are images, voice notes, documents or video | You | The media store and disk (ISS-22); the "not assessable" share (decision plan §6.2) |
| WL-6 | Agent replies per day, and the share sent outside business hours | You | The outbox; the pair-rate guard; FRT targets (G15) |
| WL-7 | The number of agents, their concurrent shifts, and the business hours | You | ISS-19/ISS-20 (panel and nginx load); the away message (OCD-19); CM-M3-A5 |
| WL-8 | Template sends expected per day after the pilot, and the reach of a typical announcement | You | Portfolio limits; billing; CM-M8a |

When you raise them, a count for WL-3…WL-8 from one ordinary week and one busy week is enough, each marked counted
or estimated:
an estimate is used as a range and is replaced by the pilot's own figures.

**The WL-1/WL-2 query.** It reads only. It mirrors TG-M3's burst definition (one sender, one chat and thread,
consecutive messages no more than `MODERATION_BURST_GAP_S` = 90 s apart; `apps/ai-api/app/application/moderation/attention.py:94-150`)
and the engine's eligibility (decision plan §6.2). It was run on `injaz_ai_test` on 2026-12-08: no errors, 0 rows.

```sql
-- WL-1 and WL-2: read-only. Days and hours are Asia/Riyadh. 90 = MODERATION_BURST_GAP_S.
WITH params AS (
  SELECT now() - interval '28 days' AS since, 90 AS gap_s
),
msgs AS (
  SELECT m.telegram_chat_id, m.telegram_user_id, m.message_thread_id, m.message_id, m.sent_at,
         (    NOT m.is_service
          AND NOT m.is_from_moderator
          AND m.text_purged_at IS NULL
          AND u.payload_purged_at IS NULL
          AND char_length(btrim(coalesce(m.normalized_text, ''))) > 2
          AND (m.sender_chat_id IS NULL OR m.sender_chat_id <> c.chat_id)
          AND coalesce((u.payload -> u.update_type ->> 'is_automatic_forward')::boolean, false) = false
         ) AS engine_eligible
  FROM telegram_messages m
  JOIN telegram_chats c   ON c.id = m.telegram_chat_id AND c.is_monitored
  JOIN telegram_updates u ON u.id = m.source_update_id
  CROSS JOIN params p
  WHERE m.telegram_user_id IS NOT NULL
    AND m.sent_at >= p.since
),
marked AS (
  SELECT msgs.*,
         CASE WHEN lag(sent_at) OVER w IS NULL
                OR extract(epoch FROM sent_at - lag(sent_at) OVER w) > (SELECT gap_s FROM params)
              THEN 1 ELSE 0 END AS starts_burst
  FROM msgs
  WINDOW w AS (PARTITION BY telegram_chat_id, telegram_user_id, message_thread_id
               ORDER BY sent_at, message_id)
),
numbered AS (
  SELECT marked.*,
         sum(starts_burst) OVER (PARTITION BY telegram_chat_id, telegram_user_id, message_thread_id
                                 ORDER BY sent_at, message_id) AS burst_no
  FROM marked
),
bursts AS (
  SELECT min(sent_at) AS anchor_at, bool_or(engine_eligible) AS eligible
  FROM numbered
  GROUP BY telegram_chat_id, telegram_user_id, message_thread_id, burst_no
),
msg_daily AS (
  SELECT (sent_at AT TIME ZONE 'Asia/Riyadh')::date AS day,
         count(*) AS messages,
         count(*) FILTER (WHERE engine_eligible) AS eligible_messages
  FROM msgs GROUP BY 1
),
burst_daily AS (
  SELECT (anchor_at AT TIME ZONE 'Asia/Riyadh')::date AS day,
         count(*) AS bursts,
         count(*) FILTER (WHERE eligible) AS eligible_bursts
  FROM bursts GROUP BY 1
),
peak AS (
  SELECT hour::date AS day, max(n) AS busiest_hour_eligible_bursts
  FROM (SELECT date_trunc('hour', anchor_at AT TIME ZONE 'Asia/Riyadh') AS hour, count(*) AS n
        FROM bursts WHERE eligible GROUP BY 1) h
  GROUP BY 1
),
items AS (
  SELECT (a.opened_at AT TIME ZONE 'Asia/Riyadh')::date AS day,
         count(*) FILTER (WHERE a.source = 'rule') AS rule_items,
         count(*) AS all_items
  FROM attention_items a CROSS JOIN params p
  WHERE a.opened_at >= p.since GROUP BY 1
)
SELECT d.day, d.messages, d.eligible_messages,
       coalesce(b.bursts, 0) AS bursts, coalesce(b.eligible_bursts, 0) AS eligible_bursts,
       coalesce(p.busiest_hour_eligible_bursts, 0) AS busiest_hour_eligible_bursts,
       coalesce(i.rule_items, 0) AS rule_items, coalesce(i.all_items, 0) AS all_items
FROM msg_daily d
LEFT JOIN burst_daily b USING (day)
LEFT JOIN peak p USING (day)
LEFT JOIN items i USING (day)
ORDER BY d.day;

-- WL-2: today's rule-opened visibility delay (item row written − anchor message sent), seconds.
SELECT count(*) AS rule_items,
       percentile_cont(0.5)  WITHIN GROUP (ORDER BY extract(epoch FROM created_at - opened_at)) AS p50_s,
       percentile_cont(0.9)  WITHIN GROUP (ORDER BY extract(epoch FROM created_at - opened_at)) AS p90_s,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM created_at - opened_at)) AS p95_s,
       max(extract(epoch FROM created_at - opened_at)) AS max_s,
       count(*) FILTER (WHERE created_at - opened_at > interval '10 minutes') AS over_10_min
FROM attention_items
WHERE source = 'rule' AND opened_at >= now() - interval '28 days';
```

**How to run it.** On the server, from the repository directory, in a read-only session, the same way earlier
production reads were made (`docs/plan/telegram/tg-day-one-investigation-and-link-rule-plan.md:37`):

```sh
scripts/prod/dc exec -T -e PGOPTIONS='-c default_transaction_read_only=on' \
  postgres psql -U postgres -d injaz_ai < wl-query.sql
```

You run it, or approve my running it. It returns counts only: no text, no names, no ids.

**Reading the output**
- Eligible bursts are an **upper bound**. The query approximates "acknowledgement-only" by length (≤ 2 characters);
  the engine uses the v1 stoplist, which excludes more.
- WL-2 measures from the burst's **anchor**, so it is an upper bound when a later member triggered the rules. The
  queue also refreshes every 15 s (`apps/ai-control/app/Filament/Pages/LiveAttentionQueue.php:298`), which adds up to
  15 s before a moderator can see the item.
- The window is the 28 days before the query runs (`params.since`). Eligibility needs the stored text, which is
  kept (option C, multi-tenant §10.2).

---

## 9. Compatibility guarantees during the migration

| # | Guarantee | How it is checked |
|---|---|---|
| C-1 | The full existing Python and PHP suites pass unchanged in every milestone. A test changes only through a dated amendment named in that milestone's spec. | `make check` before every PR (CI deferred, G22) |
| C-2 | Telegram moderation behaviour, screens, URLs, figures and bot silence stay identical. *Amended 2026-12-08:* until DE-M4 switches an opening policy on for a group; from then on, that group's figures are reported per rollout era, and the same SQL still gives the same values for every earlier era. | A figure-snapshot test: same SQL, same values on a fixture database, before and after each schema milestone; per era from DE-M4<br>**Amended by PF-M3.1 (2026-12-20)**. The screens' addresses move to `/admin/injazedu/…`, and every old address redirects. Behaviour, figures and the bot do not change. |
| C-3 | Migrations are expand-only, and nothing existing is dropped or renamed without a separate contract step and approval. Every revision has a downgrade, and `deploy.sh` dumps before migrating. | Migration tests; deploy script |
| C-4 | New behaviour ships behind default-off switches stored in the database (`rollout_eras`, `channel_accounts.sending_enabled`) | Spec acceptance |
| C-5 | The scheduler cutover (PF-M1b) overlaps the poller tick through the shared `ai:tg:tick:lease`. The poller tick is removed only after a 14-day soak, behind a setting that restores it. | PF-M1-A2 (b) |
| C-6 | Existing environment variables keep their meaning; new settings are additive | Settings test |
| C-7 | Legacy tables get `tenant_id` only in PF-M7, defaulting to 1 first, so code that is not yet tenant-aware keeps working | PF-M7 steps |
| C-8 | Redis key names of existing features stay until PF-M7, which renames them in one coordinated deploy with a drain | PF-M7 runbook |
| C-9 | The moderation bot's token, groups and alert group are never touched by communication work; the support bot has its own token | Runtime guard test (CM-M6) |
| C-10 | `/admin` stays; the inbox is a new panel; admin navigation only gains entries<br>**Amended by PF-M3 (2026-12-16)**. `/admin` keeps every screen, address and navigation entry, and gains the MFA step at sign-in (`AdminPanelUnchangedTest`). Its access rule stays `is_panel_operator` alone (MTD-06).<br>**Amended by PF-M3.1 (2026-12-20)**. `/admin` becomes the one panel and the inbox is built inside it. Access is a membership or the super admin mark, each screen needs a permission, and every old address redirects. | PHP tests |
| C-11 | Existing model profiles and roles are unchanged; new roles are added, never repurposed | Seed and constraint tests |
| C-12 | Every milestone documents a rollback, rehearsed in development before production | Spec acceptance |

---

## 10. Decision register (PD)

| ID | Decision | Alternatives rejected | Rationale |
|---|---|---|---|
| PD-01 | A modular monolith in the current stack | Microservices; a separate Node/Go messaging service | One team and one VPS; transactions across contexts; reuses conventions, tests and the gateway |
| PD-02 | Build the inbox; Chatwoot is a checklist (Q1) | Self-host Chatwoot; Chatwoot now and migrate later | Chatwoot needs 4–8 GB and about 5.2 GB is free; one database and provenance; `enterprise/` is licensed, which blocks resale; AI integration depth; no double build |
| PD-03 | Shared-schema tenancy: `tenant_id`, composite FKs, RLS before tenant #2 | Database- or schema-per-tenant; app-only filtering | MTD-01…MTD-05 |
| PD-04 | Two inbound surfaces: panel and signed webhook ingress (separate process and hostname). AI services stay private. | Webhooks into `ai-api`; a tunnel; n8n as the receiver | Meta delivers only by webhook; isolating the public surface keeps the API, models and workers private |
| PD-05 | Telegram stays long-polled. The support bot has its own token and lease; the moderation bot stays silent except alerts. | One bot for both; a Telegram webhook | Webhook and `getUpdates` are exclusive; TG-M6's N rules; separate blast radius |
| PD-06 | The panel never calls a platform or a model (R-3) | Panel calls Meta through Laravel's HTTP client, or calls FastAPI | Keeps a tested invariant (`PanelModerationGuardsTest`, `test_no_outbound.py`) and one sender per channel |
| PD-07 | One deterministic messaging policy engine gates every send (R-4) | Checks scattered per feature | Meta's rules are mechanical; one place to audit and test |
| PD-08 | AI is advisory by default; automation per scope and decision after gates; eras in the database (R-9) | Confidence thresholds; global switches in `.env` | Confidence was uninformative (0.90–1.00 on everything); `.env` history cannot be reconstructed (hybrid R11) |
| PD-09 | Local-first: CPU now, GPU later through `base_url`. No hosted LLM (Q3). | Hosted LLM; Meta Business AI | Constitution; data control; the GPU path is a data change |
| PD-10 | WhatsApp as a direct developer on a new dedicated number. Tech Provider only for SaaS or coexistence (Q2). | Coexistence now; migrating an existing number | No App Review needed; a clean reputation; coexistence needs a Tech Provider or BSP |
| PD-11 | Knowledge is its own domain; only approved versions are retrievable; approved answers are sent verbatim | RAG over raw documents; a KB inside communication | Trust and provenance; reusable by groups, DMs and agents |
| PD-12 | Business data comes only through the InjazEdu team's authenticated, read-only API tools. Never MySQL, never stored in the KB, no InjazEdu logic in the core. | A MySQL replica; syncing LMS data in | Constitution: MySQL is the source of truth and no credentials are held; SaaS-ready |
| PD-13 | `ai-scheduler` owns periodic jobs; the poller keeps capture only (after a soak).<br>**Amended by PF-M3.2 (2026-12-24)**. One exception: the health recorder is a loop in `ai-api`, because it reports on the scheduler and the workers and must not depend on them (018, D-PF-83). | Keep the tick in the poller; host cron; a Dramatiq scheduler extension | ISS-01; the lease makes the overlap safe |
| PD-14 | A media-store port: a tenant-prefixed local volume first, S3-compatible later. Meta URLs are never hot-linked. | Media in Postgres; hot-linking | Media URLs expire in 5 minutes; backup size |
| PD-15 | The operations baseline (PF-M0) precedes the WhatsApp pilot | Pilot first | Customer data and a public surface raise the stakes |
| PD-16 | ID and amendment discipline (§0, §11) | Renumbering; editing specs in place | Traceability; constitution principle V |
| PD-17 | Workflows are deterministic, versioned tenant data. The AI only selects one and fills its slots, and n8n holds no AI logic. | A visual builder; n8n flows; free tool-using agents | Auditability; core §5.1-7 |
| PD-18 | A state transition shared by PHP and Python is an Alembic-owned SQL function (R-8) | Duplicated logic with contract tests; panel calling Python | No state computed in PHP; immediate agent feedback |
| PD-19 | New append-only tables are enforced by privileges (R-7) | Eloquent hooks only | Hooks miss query-builder writes (ISS-27) |
| PD-20 | Reliability before features: PF-M1a is the first engineering milestone. *Amended 2026-12-08:* PF-M1 is split; part b (event recovery, the moderation-job takeover, the soak) follows the pilot. | Tenancy first; all of PF-M1 before the pilot | Alerts are in daily use; part a removes the new work's dependency on the poller and makes a stand-down visible, without delaying the pilot |
| PD-21 | Measure the shared model runtime before the KB and the decision engine depend on it (PF-M2) | Assume it fits | `MAX_LOADED_MODELS=1`; CPU behaviour unmeasured (§8.2) |
| PD-22 | Telegram attention targets **AI-primary opening (OP3)**. OP1 and OP2 are evidence-selected steps. Each group runs the highest policy that has passed its gates there and that you approved. | Filter-only as the end state; replacing the rules in one step | Your decision 1 (2026-12-08); only OP3 both drops rule noise and catches what the rules miss (decision plan DED-20) |
| PD-23 | **The pilot MVP is trimmed:** owner, admin and agent roles; no teams, snooze, panel credentials form, interactive or audio/video sends, or mark-read (read receipts to the customer); internal unread tracking stays (2026-12-10); images and documents are sent; fixed greeting and away messages; basic labels only if simple | The full inbox first | Your decision 6; the pilot needs a working inbox, not a complete one |
| PD-24 | **Retention deadlines drive scheduling.** PF-M6b lands before the earliest applicable deadline (Telegram text, 90 days, due 2027-01-15); every later class follows R-11. *Amended 2026-12-10:* the engine is ready before the deadline, and a purge runs only after your scope approval (PD-28). *Later the same day (§4.4):* the Telegram purge is under review; the engine stays ready by 2027-01-15, so any option can still be applied on time. *Decided (§4.5):* option C; 2027-01-15 is no longer a purge date, and PF-M6b keeps step 2 because PF-M6a builds on it. | Retention after the pilot, before the first 12-month class | Your note N4; data kept past its decided period is a breach of our own decision (D-TG-11), unless you choose to hold it until you approve the scope |
| PD-25 | **Knowledge value before AI.** KB-M1 is model-free: authoring, approval, full-text search, inserting approved answers. Embeddings and hybrid retrieval come in KB-M2, after PF-M2. | The model-dependent KB first | Agents gain approved answers early; no dependence on the unmeasured runtime |
| PD-26 | **No assumed volumes.** Capacity decisions use measured inputs only. *Amended 2026-12-10:* the workload inputs WL-1…WL-8 are deferred until you raise them, so PF-M2 reports each use's ceiling and live uses are watched against the budgets (§8.3); no plan states a production volume. | Estimates | Your decision 11 and your clarification of 2026-12-10; the earlier estimate was already contradicted (§8.1) |
| PD-27 | **WhatsApp is the first delivery priority.** Work placed before the pilot that is not on its path (DE-M1a) is timeboxed and yields to it. | AI first | Your decisions 4 and 5; the business driver is the number restrictions |
| PD-28 | **Keep first; remove only with an approved scope** (2026-12-10). Customer records and conversation history are kept, archived when inactive and soft-deleted rather than removed, where the law allows. Permanent removal is limited to redundant copies, verified erasure requests and classes you decided (D-TG-11), and each runs only after you approve its exact scope (multi-tenant §10.1, MTD-20). *Approved 2026-12-10 (§4.4):* redundant copies go only once processed and preserved; Telegram text is archived with no automatic deletion (option C, §4.5; multi-tenant §10.2, §10.3). | Fixed purge periods for message text, media and contacts | Your clarification of 2026-12-10: valuable customer data and history are not lost unnecessarily |
| PD-29 | **Planning is closed; how decisions are made from here** (2026-12-10). You are asked only about decisions that block the current milestone, materially change the approved architecture, carry a significant security or privacy risk, or are irreversible. Other engineering decisions are made within the approved architecture and the constitution, and recorded in the milestone's spec (its `research.md` decisions) with a dated note in the plan. Non-blocking decisions are deferred to the milestone named in §19 and raised when it starts. Approved decisions are not reopened without a material conflict. Workload figures stay deferred until you request them. | Further review cycles before implementation | Your instruction of 2026-12-10: the architecture, scope, direction and roadmap have been reviewed enough |
| PD-30 | **Everything about a channel is managed in the panel** (2026-12-27, §4.7): Meta apps, accounts, numbers, webhook addresses and their secrets. The panel can write a secret and never read it back. An organisation and a Meta app are not tied to each other: each WhatsApp account says through which app it is connected. | A server script per number; one Meta app for everything; one app per organisation | A second organisation follows the pilot. It may share the app or bring its own. |

---

## 11. Proposed amendments register

Nothing here is edited now. Each amendment is applied by its implementing milestone, as a dated note on the clause
it changes.

| Existing clause | Amendment | Milestone |
|---|---|---|
| Core plan §5.1 rule 5, outbound-only (`docs/plan/core/final-…-plan.md:250`; also D1 `:209`, `:287-301`) | Two inbound surfaces (R-2); private services stay outbound-only | PF-M4a |
| `infra/nginx/ai.injazedu.co.conf` header comment; `docs/runbooks/production-deployment.md:36-37`; TG plan `:1301`; `docs/runbooks/tg-operator-prerequisites.md:164-165` | Name the ingress hostname; Telegram stays polled | PF-M4a |
| D-TG-64 (`specs/005-…/research.md:293`), `apps/ai-api/tests/moderation/actors/test_drain.py:9-14` and `apps/ai-api/tests/moderation/ingest/test_drain.py` (FR-020, SC-021) | The drain re-dispatches instead of marking (R-1). Both tests get dated amendments; "no loss, no duplication, `update_id` order" still holds. | PF-M1b |
| TG-M3 T066 / D-TG-86 (the tick in the poll loop) | Periodic jobs owned by `ai-scheduler`; the poller tick becomes an off-by-default fallback | PF-M1b |
| TG-M6 N rules and `apps/ai-api/tests/moderation/ingest/test_no_outbound.py:122-130` | The moderation bot sends only alerts. The support bot sends only from the communication sender, with its own token and guard. | CM-M6 |
| TG-M5 "the model sees words, never people" | "Words and roles, never identities" (new instructions only) | DE-M1b |
| TG-M5.1 contract O1, "the rules keep the first word" (`specs/009-tg-m5-1-ai-attention/contracts/attention-opening.md:57`), and `ck_attention_ai_link` (`apps/ai-api/alembic/versions/0008_moderation_attention_judgement.py:183-187`) | In a group whose active opening policy is OP2 or OP3, rule set v1's "open" no longer opens by itself: it opens through MO-1, MO-4 or the fallback. Attribution keeps O1 (an item the rules would open stays `source='rule'`). `attention_items.decision_run_id` and a wider check let a decision run open `source='ai'`. TG-M3's queue states and N6 are unchanged. | DE-M4 |
| C-2 (§9) | A group running OP1–OP3 reports its figures per rollout era | DE-M4 |
| Hybrid review phase E ("parked by the model") with its N6 and queue-state amendments; F-2's "strong positive" | Dropped: under OP2/OP3 a burst is not opened and is listed, and N6 stays. F-2 counts label-confirmed positives (decision plan DED-26). | this plan (2026-12-08) |
| `scripts/check.sh` moderation check 1 allowlist | Allow `app.domain.text`, the shared Arabic text kernel that moderation's `text.py` re-exports byte-identically | KB-M1 |
| `scripts/check.sh` moderation check 1 allowlist | Allow the intelligence ports and platform application modules | DE-M2 |
| AE2 (D-TG-186) and N7 "no burst input" | Lifted for the new decision instruction; `attention_v1` history is kept | DE-M2 |
| D-TG-12/13 (no pgvector or RAG in moderation) | Unchanged, unless arm 4 wins and you approve | DE-M2+ |
| Convention "no GRANT in a migration" (`CLAUDE.md`; multi-tenant §5 rule 5) | Add an explicit `REVOKE` for append-only tables (R-7), and the retention grants: column-level UPDATE on purgeable columns for the NOLOGIN `ai_retention`, EXECUTE on the retention functions for the runtime roles | PF-M6b (the first REVOKE and grants), PF-M6a (`erase_contact`)<br>**Amended by PF-M6b (2026-12-13)**. Multi-tenant §5 rule 3 applied by PF-M6b in `0014`. The `erase_contact` grants remain with PF-M6a. |
| TG-M9 (n8n plus the first authenticated API) | Re-scoped: the ingress is the first inbound surface; InjazEdu data comes through outbound tools (DE-M7) | this plan |
| TG-M10 (retention purge) and D-TG-11 (`docs/plan/telegram/telegram-moderation-intelligence.md:1278-1294`) | Generalised into the retention engine, ready before 2027-01-15, with the "hard delete of columns" rule. *Decided 2026-12-10* (§4.5, option C): the text is archived with no automatic deletion and no name removal; payloads purged only once processed and preserved (multi-tenant §10.3). PF-M6b writes D-TG-11's dated amendment note. | PF-M6b<br>**Amended by PF-M6b (2026-12-13)**. Option C and the §10.3 payload conditions applied by PF-M6b in Telegram §19.2. The payload class stays off. |
| TG-M5 classification input P1 and E1 (`specs/008-tg-m5-ai-classification/contracts/classification-pipeline.md`) | With PF-M6-E10 (approved 2026-12-10): once a payload is purged, the classifier reads the preserved first-posted text and forward flag from `telegram_messages` instead of treating the text as removed | PF-M6-E10, with PF-M1b (step 11) |
| Core M13 and its "confidence gate" | Superseded by CM, KB and DE, with empirical calibration | this plan |
| PF-M4a's contracts (`specs/021-…`: the service reads nothing; one address per channel; secret files) and CM-M1's (`specs/020-…` D2, L4: a delivery belongs to one organisation) | The service may read the open addresses with their two encrypted values; an address per app; the vault instead of files; a delivery is split per organisation. The list is in `specs/022-pf-m4b-channels-and-secrets/spec.md`, Provenance. | PF-M4b |

---

## 12. Issue register

Every reliability, scalability, security, infrastructure, data and operations issue found during the review, with
its milestone and a measurable acceptance criterion. Evidence paths are repo-relative. RB is
`docs/runbooks/production-deployment.md`; SA is `docs/plan/side/php-cve/contabo-php-cve-2026-security-audit.md`; CP
is `docs/plan/side/contabo-production-deployment-plan.md`.

| ID | Cat. | Issue | Evidence | Milestone | Acceptance (measurable) |
|---|---|---|---|---|---|
| ISS-01 | Reliability | Scheduled jobs (expiry, sweep, alert evaluation) run only inside the Telegram poll loop | `apps/ai-api/app/telegram_main.py:85-88`; `…/moderation/ingest.py:141-150` | PF-M1b | With `ai-telegram` stopped, all three jobs are enqueued every interval (no gap > 2 × `MODERATION_TICK_INTERVAL_S`). Production: 14 days with no gap > 60 s. |
| ISS-02 | Reliability | After a 409 stand-down the poller exits 0, is not restarted, and nothing alerts | `infra/docker-compose.prod.yml:104-107` | PF-M0, PF-M1a | Stand-down drill → alert ≤ 5 min; `/health` shows the stand-down state |
| ISS-03 | Reliability | The pending-index drain marks rows processed without deriving them (D-TG-64) | `apps/ai-api/app/workers/tasks/moderation/drain_pending_updates.py:27-55` | PF-M1b | A test drops `process_update` for each update kind; after the drain every row is derived; a second re-dispatch creates no duplicates |
| ISS-04 | Reliability | A lost queue message for other actors (e.g. `classify_message`) is unrecoverable or silent | actor inventory (Appendix A) | PF-M1b | A recovery inventory per actor. A Redis-flush chaos test either converges or increments a counted "accepted loss" metric. |
| ISS-05 | Reliability | No operations monitoring or alerting | SA:802 | PF-M0, PF-M1a | Induced outages (API, panel, worker heartbeat, poller, scheduler) each alert ≤ 5 min |
| ISS-06 | Reliability | Backups are same-disk dumps plus a whole-VPS copy; restore never tested | CP:207; SA:597-601, 797 | PF-M0 | Monthly drill restores into a scratch database with matching row counts; RPO ≤ 24 h, RTO ≤ 2 h (proposed) |
| ISS-07 | Reliability | Dead-lettered queue messages are invisible | no monitoring | PF-M1a | Dead-letter count per queue in `/health`; a forced failure alerts within 1 min of exhausting its retries |
| ISS-08 | Reliability | Telegram keeps updates only 24 h; a longer outage loses them | `docs/runbooks/tg-operator-prerequisites.md:19-22` | PF-M0 | Poller-dead alert ≤ 5 min (based on poll heartbeat, not message arrival) |
| ISS-09 | Reliability | Single host, no HA; Messenger disables a webhook after 1 h of failures | §5; Meta docs | PF-M0, CM-M5 | Resubscribe drill restores delivery ≤ 30 min after a simulated 70-min outage |
| ISS-10 | Reliability | Unknown send outcomes need visibility and reconciliation on the new channels | TG-M6 V-rule pattern | CM-M1 | An injected timeout after the write → `unknown`, no automatic resend; a later status callback reconciles it |
| ISS-11 | Reliability | `GATEWAY_MAX_RETRIES`, `GATEWAY_RETRY_BASE_S` and `GATEWAY_PROFILE_CACHE_TTL_S` are never read | `apps/ai-api/app/infrastructure/config.py:49-55` | PF-M1a | A test: every Settings field has a reader or is marked compose-only |
| ISS-12 | Reliability | Log extras outside the whitelist are dropped silently (`category`, `nonce`) | `apps/ai-api/app/infrastructure/logging.py:10-18` | PF-M1a | Tests fail on a non-whitelisted extra |
| ISS-13 | Reliability | `model_runs.job_id` and `prompt_version_id` are never written | `apps/ai-api/app/infrastructure/models.py:36-62` | DE-M1b | Every `decision_runs` row references its `model_run_id`; the two columns are documented or populated |
| ISS-14 | Capacity | One model in memory (`MAX_LOADED_MODELS=1`): embedding calls will unload the LLM (reload 17–22 s) | `infra/docker-compose.prod.yml:53-81`; RB:339-356 | PF-M2 | Reload count and latency measured under a mixed load; the chosen config keeps classification p95 ≤ 9.4 s |
| ISS-15 | Capacity | Separate `llm` and `embed` lanes allow concurrent CPU contention | `apps/ai-api/app/application/gateway/lanes.py:1-18` | PF-M2 | Interference measured (LLM p95 with versus without a concurrent embedding batch); lane policy decided |
| ISS-16 | Capacity | Embedding throughput on the VPS is unmeasured | `apps/ai-api/app/scripts/bench_embed.py:1-3` | PF-M2 | Query p50/p95 and chunks/s on the VPS, n ≥ 30 per cell |
| ISS-17 | Capacity | LLM latency against prompt length is unmeasured | RB:347 (short prompts only) | PF-M2 | p50/p95 for inputs of 300, 800, 1,500 and 3,000 tokens |
| ISS-18 | Capacity | One machine-wide `llm` lane serves every AI feature | `lanes.py:1-18` | DE-M1b, DE-M2, DE-M5 | Under a synthetic DM backlog, live moderation's queue wait p95 ≤ 10 s |
| ISS-19 | Capacity | FrankenPHP has 4 threads, against Livewire polling | `apps/ai-control/docker/prod/Caddyfile:7-9` | CM-M3 | 10 simulated agents: poll p95 < 300 ms, 0 × 5xx, thread use < 70% |
| ISS-20 | Capacity | nginx's per-IP 10 r/s zone is shared by agents behind one office IP | `infra/nginx/injazedu-ai-limits.conf:5-7` | CM-M3 | 10 agents from one IP for 30 min → 0 × 429 |
| ISS-21 | Capacity | Memory headroom: limits ≈ 10.2 GiB on an 11 GiB host, about 5.2 GB free | `infra/docker-compose.prod.yml`; RB:354 | PF-M4a, CM-M4 | Steady MemAvailable ≥ 2.0 GB and swap-in ≈ 0 over 7 days after the new services |
| ISS-22 | Capacity | Disk growth: 96 GB at 44%; media; raw text; `chat_member` volume | SA:532; CP:127 | PF-M0, PF-M6b | Disk alert at 75%; growth projection per data class |
| ISS-23 | Capacity | One global incidents advisory lock | `apps/ai-api/app/application/moderation/locks.py:45-62`; `apps/ai-control/app/Models/ModerationIncident.php:213` | PF-M7 | Lock keyed by tenant in both languages; contention test across two tenants |
| ISS-24 | Security | FastAPI is unauthenticated, with `/docs` and `/openapi.json` enabled | `apps/ai-api/app/main.py:32-49` | PF-M1a | Production config → 404 for `/docs`, `/redoc`, `/openapi.json` (test) |
| ISS-25 | Security | Public panel with password-only sign-in; an exploit probe seen | SA:42-48 | PF-M3 | Owner and admin cannot finish sign-in without a second factor<br>**Amended by PF-M3.1 (2026-12-20)**. PF-M3 alone no longer closes this. It closes when the super admin minimum in production is email code or stronger. |
| ISS-26 | Security | No fail2ban | SA:455-460 | PF-M0 | Decision recorded; if adopted, a ban after N failures is verified |
| ISS-27 | Security | Runtime roles hold full DML on every table; append-only rests on Eloquent hooks only | `infra/postgres/initdb/01-roles.sql:20-23` | PF-M6b, PF-M3, PF-M7 | Privilege tests: UPDATE and DELETE refused on append-only tables for `ai_app` and `ai_control` |
| ISS-28 | Security | No store for per-tenant channel secrets | `.env.example`; `model_profiles.api_key_env` | PF-M4b (a server secret file until then) | The panel writes tokens and cannot read them (test); a rotation drill passes<br>**Amended 2026-12-27.** No secret was ever stored in a server file; PF-M4b comes before CM-M2 |
| ISS-29 | Security | The public webhook surface is new attack surface | — | PF-M4a | Invalid signature → 401 and 0 rows; > 4 MB → 413; no body in any log (test); TLS check passes |
| ISS-30 | Security | Attachment safety: malware and active content | — | CM-M2, CM-M3 | Disallowed types rejected; served as attachments with `nosniff`; SVG and HTML never inline (tests) |
| ISS-31 | Security | nginx server files drifted from the repo (415 multipart rule; certbot edits) | SA:71-72 | PF-M0 | Templates reconciled; remaining diff limited to certbot-managed lines and recorded |
| ISS-32 | Security | A Docker restart pending since 2026-10-24; unattended upgrades cover Ubuntu origins only | SA:80-82, 554-558 | PF-M0 | Restart done in a window; upgrade policy for the Docker and nginx origins decided |
| ISS-33 | Security | The unused `n8nio/n8n:latest` image is unpinned | `infra/docker-compose.yml:234-239` | PF-M1a | Pinned or removed |
| ISS-34 | Security | `composer.json` scripts call `artisan migrate` | `apps/ai-control/composer.json:40, 66` | PF-M1a | Removed; a PHP test asserts the migrations folder holds only its README |
| ISS-35 | Security | PHP test-database safety is configuration only | `apps/ai-control/phpunit.xml`; `.env.testing` | PF-M1a | The PHP test base refuses a database name without `_test` (test) |
| ISS-36 | Security | More text in the model context raises PII and prompt-injection exposure | — | DE-M1b | Redaction applied to every context member (test); outputs enum-only; instructions pinned |
| ISS-37 | Security | Cross-tenant leakage once tenant #2 exists | — | PF-M5 | Leakage suite green (database, panel, workers, retrieval, Redis, storage) |
| ISS-38 | Security | Meta and Telegram token lifecycle (expiry, revocation) | — | CM-M2, CM-M5 | Expiry alert ≥ 7 days ahead; a revocation drill pauses sending within 1 min |
| ISS-39 | Infra | No CI | no `.github/` | Deferred 2026-12-11 (G22) | Until then `make check` runs locally before every PR. When it returns: every PR runs the gate with Postgres and Redis service containers; required check on `main` |
| ISS-40 | Infra | Documentation drift | §2.3 | PF-M0 | A grep for the stale statements returns 0 |
| ISS-41 | Infra | Git working tree: `D injazedu`, uncommitted 013 edits | `git status` | PF-M0 (O) | Clean status before the first PF branch. *2026-12-12: the `injazedu` removal is deliberate; commit it with the 013 edits.* |
| ISS-42 | Infra | Settings history lives in `.env`, so eras cannot be reconstructed | hybrid review R11 | DE-M2 | Every mode change has a database row with actor and time |
| ISS-43 | Data | Telegram text is kept indefinitely; no purge (TG-M10 not built). D-TG-11's 90 days would run out on 2027-01-15 for text captured at go-live (2026-10-17); replaced by option C on 2026-12-10. | CP:127; TG plan `:1278-1294` | PF-M6b, before 2027-01-15 | Option C (2026-12-10): PF-M6b registers the text as an archive class with no purge; the daily job nulls no Telegram text or name (query); the figure snapshot is unchanged; the policy is reviewed by 2027-12-10 or at the legal review |
| ISS-44 | Data | Backups hold personal data; encryption undecided | `docs/runbooks/tg-operator-prerequisites.md:62` | PF-M0 | Encrypted off-host; key custody documented |
| ISS-45 | Data | ⚠ Data residency for users in Saudi Arabia on an EU-hosted VPS (PDPL); legal question | host timezone Europe/Berlin (SA:533) ⚠ | PF-M6a (O) | Your decision recorded before CM-M4 |
| ISS-46 | Data | No tenant concept; single-deployment uniques | §2.2 | PF-M3, PF-M7 | Conformance and leakage suites green |
| ISS-47 | Data | No knowledge store (pgvector unused) | revisions 0001–0013 | KB-M1 | Schema plus tests; unapproved content never retrievable |
| ISS-48 | Product | Rule-opened noise made the attention queue unworkable (2,533 of 2,873 expired; queue paused) | production read 2026-11-11 | DE-M0…DE-M4 | A group's active opening policy meets the replacement targets with 0 confirmed dangerous misses (decision plan §7.3) |
| ISS-49 | Product | WhatsApp restrictions caused by bulk broadcasts from the Business app (Q4) | operator | CM-M0 (O), CM-M8a | No unsolicited broadcasts from the go-live date; CM-M8a sends only to consented recipients |
| ISS-50 | Reliability | Deploys and maintenance restart services. Inbound events must survive an ingress restart, and Messenger's 1-hour webhook disable must never be reached. | `scripts/prod/deploy.sh`; Meta webhook docs | PF-M4a, CM-M4 | A deploy drill that stops the ingress for 3 minutes loses 0 events (counted after Meta's retries). The deploy runbook states an ingress restart budget under 5 minutes. |
| ISS-51 | Data | Purging needs a write path that append-only privileges remove (R-7 revokes UPDATE) | R-7 | PF-M6b | Runtime roles cannot UPDATE a purgeable column directly (privilege test); `purge_content()` changes only designated columns and writes `purge_events` with no values (test) |
| ISS-52 | Security | Livewire update requests (`/livewire/update`) can run without the page middleware that sets the tenant context | Livewire request model ⚠ (verify Filament 5's persistent-middleware API) | PF-M3 | The context is set on every request, Livewire included, and asserted empty on platform pages; a Livewire update without a context returns 0 tenant rows (test) |
| ISS-53 | Security | A SECURITY DEFINER function owned by `ai_migrator` would run with DDL rights | R-8; multi-tenant §6.3 | PF-M6b, PF-M3 | Every definer function is owned by a NOLOGIN least-privilege role and sets `search_path`; a test lists owners from `pg_proc` |
| ISS-54 | Data | Raw webhook bodies exist from PF-M4a and CM-M2's test number, but their 30-day purge comes in PF-M6a (your decision 9); after purging, an event can no longer be re-derived | R-11; §6.2 | PF-M6a | PF-M6a lands before CM-M4, so no customer body is stored without its purge; once you approve its scope, its first run purges every processed-and-preserved body older than 30 days, test traffic included; an unprocessed or failed event alerts at 25 days and is kept until it is processed or you decide (test; multi-tenant §10.3, corrected 2026-12-10) |
| ISS-55 | Product | Moving from the Business app loses its greeting and away messages | your decision 8 | CM-M4 | Greeting once per new conversation, away message once per conversation per off-hours period, never after an opt-out, pair rate respected, no AI (tests) |
| ISS-56 | Data | A restore from backup brings back erased contacts | backups keep 12 monthly copies (PF-M0-E1) | PF-M6a, PF-M0 | After a drill restore, re-applying the erasure ledger leaves 0 rows with an erased contact's personal data (drill check) |
| ISS-57 | Data | Alert excerpts posted to the moderators' Telegram group are copies outside our database | `specs/013-tg-m6-alerts/contracts/alerting.md` U4, L4 | PF-M6b | The U4 edit keeps its 90 days from capture (`MODERATION_TEXT_RETENTION_DAYS`) whatever the Telegram option (multi-tenant §10.1 row 4a); the PII inventory lists the alert group and L4 (forwards outlive the edit); no sent alert shows an excerpt older than 90 days or of purged text (query) |
| ISS-58 | Product | Classification eligibility E3 drops captioned media, which the engine must assess | `apps/ai-api/app/domain/moderation/classification.py:76` | DE-M1b | A captioned screenshot is assessed; a bare image is recorded "not assessable" and follows the fallback (tests); E1–E8 unchanged |
| ISS-59 | Product | In first-match decision policies, a confident-looking match could bypass uncertainty | decision plan DED-23 | DE-M1b | Invariant test over every enum combination: a run with any uncertainty reason permits no risky action |
| ISS-60 | Data | The first decision-run key could not hold a re-assessment after a new burst member or an edit | decision plan DED-24 | DE-M1b | A replayed context creates no second run; a changed context creates one; an older run finishing later is `superseded` and acts on nothing (tests) |
| ISS-61 | Capacity | Retrieval ran before the assessment that decides whether it is needed | decision plan DED-10 | DE-M1b | No `retrieval_runs` row for a run whose stage-1 intent is not answerable (test) |
| ISS-62 | Capacity | Volumes were assumed (50–150 messages a day) | §8.1 | PF-M2 | No volume is assumed. PF-M2 reports each use's ceiling before DE-M1b's real-model run and KB-M2; the comparison with real volumes waits until you raise the workload inputs (deferred 2026-12-10) |
| ISS-63 | Product | An item opened after the model decides becomes visible later than a rule-opened one, while FRT stays back-dated to the anchor | decision plan §1, §7.5 | DE-M1b, DE-M2, DE-M4 | Visibility latency (arrival → visible) reported per opening policy; the deadline D set by you from PF-M2-B6 and DE-M2 numbers (G17) |
| ISS-64 | Security | An actor trusting a `tenant_id` passed in a queue message could act across tenants | multi-tenant §8 | PF-M3 | Actors load the subject with `tenant_id = :t AND id = :id` and refuse a mismatch; a forged pair is refused and logged (test) |
| ISS-65 | Data | Labels and hand review need Telegram text that D-TG-11 would purge at 90 days | D-TG-11; decision plan §7.2 | DE-M0, DE-M1a, DE-M2 | Option C keeps the text (multi-tenant §10.2); redacted evaluation sets are kept like the text (G19) |

---

## 13. Roadmap

### 13.1 Milestone catalogue

Types: **E** = engineering, **O** = operator-led, **M** = measurement. "Needs" lists hard dependencies only.

| Milestone | Name | Plan | Type | Needs | Unlocks |
|---|---|---|---|---|---|
| PF-M0 | Operations baseline | master | O + E | — | CM-M4 |
| PF-M1a | Runtime reliability, part a: scheduler process, health signals, hygiene (CI deferred, G22) | master | E | — | PF-M6b, PF-M4a, CM-M1, PF-M1b |
| PF-M1b | Runtime reliability, part b: event recovery, the moderation-job takeover, the soak | master | E | PF-M1a | — |
| PF-M2 | Model runtime benchmark and mixed-load replay | master | M (O window) | — (WL-1…WL-8 deferred; reports ceilings) | KB-M2; DE-M1b's real-model numbers |
| PF-M3 | Tenancy and identity foundation (three pilot roles) | multi-tenant | E | — | PF-M3.1 |
| PF-M3.1 | One panel, custom roles and security settings (added 2026-12-20; `docs/plan/platform/side/pf-m3-1-one-panel-roles-security.md`) | side | E | PF-M3 | DE-M1a, CM-M1, KB-M1, PF-M4a |
| PF-M3.2 | (a) Audit history and system health in the panel; (b) panel controls for older features, after CM-M1 (added 2026-12-23; (a) live in production since 2026-12-25, `specs/018-pf-m3-2-audit-and-health/`; plan `docs/plan/platform/side/pf-m3-2-audit-and-health.md`) | side | E | PF-M3.1; (b) CM-M1 | — |
| PF-M4a | Public ingress and media store; tokens in server secret files. *Live 2026-12-27, closed 2026-12-28; the files go away with PF-M4b.* | master | E + O | PF-M1a, PF-M3 | CM-M2, PF-M6a, PF-M4b |
| PF-M4b | Channels, Meta apps and encrypted secrets, managed in the panel (widened 2026-12-27, §4.7; `specs/022-pf-m4b-channels-and-secrets/`) | master | E + O | PF-M4a, CM-M1, PF-M3.1 | CM-M2, CM-M5, PF-M9 |
| PF-M5 | Isolation hardening (RLS, the database layer of the leakage suite) | multi-tenant | E | CM-M1; after the pilot (§4.7) | tenant #2: Labbik |
| PF-M6a | Pilot privacy minimum: erasure, export, ledger, the 30-day raw-body purge | multi-tenant | E + O | PF-M6b, PF-M4a, CM-M1 | CM-M4 |
| PF-M6b | Automated retention: engine, registry, the Telegram classes (text archived under option C; ready before 2027-01-15) | multi-tenant | E + O | PF-M1a | PF-M6a, CM-M8a; every later data class (R-11) |
| PF-M7 | Legacy (moderation) tenancy migration | multi-tenant | E | PF-M5 | tenant #2 using moderation |
| PF-M8 | Usage accounting | multi-tenant | E | CM-M4 | PF-M9 |
| PF-M9 | SaaS productization (deferred) | multi-tenant | E + O | PF-M4b, PF-M5, PF-M7, PF-M8 | — |
| CM-M0 | Meta and channel readiness | omnichannel | O | — | CM-M2, CM-M4, CM-M5 |
| CM-M1 | Messaging foundation (fake adapter) | omnichannel | E | PF-M1a, PF-M3 | CM-M2, CM-M3, PF-M6a |
| CM-M2 | WhatsApp Cloud API adapter (text, templates, images, documents) | omnichannel | E | CM-M1, PF-M4a, PF-M4b (since 2026-12-27), CM-M0 (test number) | CM-M4 |
| CM-M3 | Unified inbox MVP (three roles, no teams) | omnichannel | E | CM-M1 | CM-M4, KB-M1, KB-M3 |
| CM-M4 | WhatsApp pilot, with greeting and away messages | omnichannel | O + E | CM-M2, CM-M3, PF-M0, PF-M6a | CM-M5, CM-M6, CM-M7, DE-M5, PF-M8 |
| CM-M5 | Messenger and Instagram | omnichannel | E + O | CM-M4, App Review (CM-M0). PF-M4b, which Instagram Login's refreshed tokens need, is done by then (§4.7) | — |
| CM-M6 | Telegram direct support | omnichannel | E + O | CM-M3; scheduled after the pilot (PD-27) | — |
| CM-M7 | Inbox operations: teams, supervisor and viewer roles, snooze, routing, SLAs, analytics | omnichannel | E | CM-M4 | — |
| CM-M8a | Notifications and campaigns, for any organisation (added 2026-12-31, §4.9; the first version of CM-M8) | omnichannel | E + O | CM-M3, CM-M4, PF-M6b | CM-M9 |
| CM-M8 | More for campaigns: series, groups by behaviour, other channels | omnichannel | E + O | CM-M8a | — |
| CM-M9 | One-time passwords (added 2026-12-31) | omnichannel | E | CM-M8a | — |
| KB-M0 | Content and evaluation set | knowledge | O | — | KB-M1 (content), KB-M2 (evaluation set) |
| KB-M1 | Knowledge foundation, model-free: authoring, approval, full-text search, insert into the composer | knowledge | E | PF-M3, CM-M3 | KB-M2; DE-M1b arm 4s (the context card) |
| KB-M2 | Embeddings, hybrid retrieval, evaluation, playground | knowledge | E + O | KB-M1, KB-M0, PF-M2 | KB-M3; DE-M1b arm 4 |
| KB-M3 | Knowledge suggestions in the inbox | knowledge | E | KB-M2, CM-M3 | DE-M5 |
| KB-M4 | Reranker and Arabic tuning (optional) | knowledge | M + E | KB-M2 | — |
| DE-M0 | Ground truth: guide, labellers, the first round (100 + 100) | decision | O | — (the first round needs DE-M1a) | DE-M1b |
| DE-M1a | Labelling page and sampler (timeboxed) | decision | E | PF-M3 | DE-M0's first round, DE-M1b |
| DE-M1b | Decision contracts, context builder, evaluation harness (four arms × OP0–OP3) | decision | E + M | DE-M1a, DE-M0's first round, PF-M3; PF-M2 for real-model numbers (KB-M1 for arm 4s, KB-M2 for arm 4) | DE-M2, DE-M5 |
| DE-M2 | Telegram blind shadow on every eligible burst | decision | E + O | DE-M1b (gate 1) | DE-M3 |
| DE-M3 | Telegram advisory display, with "the model would open" | decision | E + O | DE-M2 (gate 2) | DE-M4 |
| DE-M4 | Telegram opening policy per group, OP1–OP3 (gated, not assumed) | decision | E + O | DE-M3 (gate 3); your decision per group | — |
| DE-M5 | Support assist in the inbox | decision | E + O | CM-M4, KB-M3, DE-M1b | DE-M6 |
| DE-M6 | Approved automatic replies | decision | E + O | DE-M5 | DE-M7 |
| DE-M7 | Workflows and InjazEdu tools | decision | E + O | DE-M6, the InjazEdu API (built by the InjazEdu team) | DE-M8 |
| DE-M8 | Grounded generative answers (gated) | decision | E + O | DE-M7, gates; possibly a GPU | — |

### 13.2 Execution order

**Wave 0 — now (operator tracks, no code):**
- PF-M0 (operator parts), CM-M0, KB-M0;
- DE-M0's guide, its `harm_if_missed` definition (G16) and the labellers;
- the legal review (G2), needed before CM-M4. Retention is otherwise decided (§4.4, §4.5), and the workload
  inputs are deferred (§8.5).

**Default single engineering stream** (revised and approved 2026-12-08; amended 2026-12-27, §4.7). You approve each milestone before it starts.
The step numbers stay, because other documents name them; a step that moved has a letter.

| Step | Milestone | Note |
|---|---|---|
| 1 | PF-M1a | Scheduler process, health signals, hygiene (CI deferred, G22) |
| 2 | PF-M6b | Automated retention, ready before 2027-01-15. Telegram text archived (option C); a purge class runs only after your scope approval and confirmation. |
| 3 | PF-M3 | Tenancy and identity, three pilot roles |
| 3a | PF-M3.1 | One panel, custom roles, security settings (added 2026-12-20). Deployed together with PF-M3. PF-M3.2, audit history and system health in the panel, follows it. |
| 4 | DE-M1a | Labelling page, **timeboxed** (proposed ≤ 5 working days). If it would take longer or delay the pilot, it resumes after CM-M4 starts (your decision 4). Once it is live, the first round (100 + 100) is labelled alongside the next steps. |
| 5 | CM-M1 | Messaging foundation |
| 6 | PF-M4a | Ingress and media store; the WhatsApp token in a secret file (*2026-12-27:* never put there; PF-M4b) |
| **6b** | **PF-M4b** | *Moved from step 17 (2026-12-27).* Channels, Meta apps and encrypted secrets in the panel, so CM-M2 needs no server script to register a number |
| 7 | CM-M2, CM-M3 | CM-M3 alongside CM-M2 if a second stream exists; otherwise CM-M2 first |
| 8 | PF-M6a | The pilot privacy minimum |
| 9 | **CM-M4 pilot** | On InjazEdu. About 4 weeks; engineering continues from step 9a |
| **9.1** | **CM-M8a** | *Added 2026-12-31 (§4.9).* Notifications and campaigns, on InjazEdu first, made for any organisation |
| **9a** | **PF-M5** | *Moved from step 16 (2026-12-27).* RLS on every table of the platform and of messaging. The database refuses a second real organisation until it is live |
| **9b** | **Activate Labbik** (operator) | When everything around WhatsApp is tested on InjazEdu: create the organisation, its channels and its members in the panel. Its test number first. A share of the disk for each organisation is there before (§4.9). **PF-M7 comes before this if Labbik wants Telegram moderation** |
| 10 | KB-M1 | Model-free knowledge, during Messenger's App Review |
| 11 | PF-M1b, PF-M6-E10 | Event recovery, the moderation-job takeover, the 14-day soak; Telegram payload preservation (off the pilot's critical path) |
| 12 | CM-M6, then CM-M5 | Telegram direct messages need no App Review |
| 13 | DE-M1b | After the first round, and after PF-M2 for real-model numbers |
| 14 | KB-M2 | Needs PF-M2 |
| 15 | DE-M2 | Blind shadow on every eligible burst |
| 16 | — | *PF-M5 moved to step 9a (2026-12-27)* |
| 17 | — | *PF-M4b moved to step 6b (2026-12-27)* |
| 18 | KB-M3, DE-M3, CM-M7 | |
| 19 | DE-M5, DE-M6, DE-M7 | |
| 20 | DE-M4 | Only when its gates are met, per group, and you decide |
| 21 | CM-M9, CM-M8, PF-M7, PF-M8 | PF-M7 only when a second tenant needs moderation, and then before it is activated (9b) |
| 22 | KB-M4, DE-M8, PF-M9 | Optional or gated |

**PF-M2** runs whenever you approve a window (the script is engineering, the window is yours). It must report before
DE-M1b's real-model numbers and before KB-M2.

**Parallel opportunities, if there is a second stream:**
- PF-M2 alongside anything.
- CM-M3 alongside CM-M2.
- DE-M0's labelling alongside everything once DE-M1a is live.
- KB-M1 any time after PF-M3 and CM-M3.
- DE-M1b any time after the first round and PF-M3 (real-model numbers after PF-M2).

**Rules for the order**
- Channel work never waits on AI or RAG. DE-M1a is the only AI work before the pilot; it is timeboxed and yields to
  the pilot (PD-27).
- A milestone that creates a data class ships its purge (R-11), and PF-M6b's engine is in place before any class
  reaches its first deadline (PD-24).
- *2026-12-27:* PF-M5 now comes before the KB and DE tables. Those are then born with RLS and its policy, which the conformance test requires.
- Tables that KB and DE add before PF-M5 are born with `tenant_id` and composite keys; PF-M5 enables RLS on them with
  the rest, and `create_tenant()` refuses a second real tenant until it has (multi-tenant MTD-18).

### 13.3 Dependency graph

```
Wave 0 (operator, now): CM-M0 · PF-M0 · KB-M0 · DE-M0 guide and labellers · the retention scope (G2)

To the pilot (the critical path)
  PF-M1a ──► PF-M6b ──────► PF-M3 ──► DE-M1a ──► CM-M1 ──┬──► PF-M4a ──► PF-M4b ──► CM-M2 ──┐
             ready before             timeboxed          │                                  ├──► PF-M6a ──► CM-M4 pilot
             2027-01-15                                  └─────────────────────► CM-M3 ─────┘                  ▲
  CM-M0 (test number) ──► CM-M2                PF-M0 (backups, monitoring) ────────────────────────────────────┘

After the pilot
  CM-M4 pilot ──► CM-M8a ──► PF-M5 ──► Labbik (first PF-M7, if it wants Telegram moderation)   (2026-12-31, §4.9)
  CM-M4 ──► CM-M6 ──► CM-M5 (App Review)      CM-M4 ──► CM-M7 · PF-M8 ──► PF-M9      CM-M8a ──► CM-M9 · CM-M8
  PF-M1a ──► PF-M1b                           PF-M4b ──► PF-M9           PF-M5 ──► PF-M7
  PF-M3 + CM-M3 ──► KB-M1 ──► KB-M2 (+ KB-M0, PF-M2) ──► KB-M3 ──┐
  DE-M1a + first round ──► DE-M1b (PF-M2 for real numbers) ──────┼──► DE-M5 (+ CM-M4) ──► DE-M6 ──► DE-M7 ──► DE-M8
                              └──► DE-M2 ──► DE-M3 ──► DE-M4 (per group, gated)
  PF-M2: any time; reports before DE-M1b's real-model run and before KB-M2
```

### 13.4 Cross-plan dependencies

| Consumer plan | Depends on | Through | What exactly |
|---|---|---|---|
| Omnichannel | Master | PF-M1a → CM-M1 | `ai-scheduler` for dispatchers and periodic jobs; reliability rules R-1…R-5 |
| Omnichannel | Master | PF-M4a → CM-M2 | Ingress and media store (the server secret files are replaced by PF-M4b before use, 2026-12-27). `inbound_events` and its dispatcher (PF-M4-E2, E4) arrive with CM-M1 in the default order (§14.4). |
| Omnichannel | Master | PF-M4b → CM-M2 | *Since 2026-12-27:* Meta apps, accounts, connections, tokens, addresses and numbers as rows, the vault that the sender opens, and deliveries sorted per organisation. CM-M2 adds every call to Meta. |
| Omnichannel | Master | PF-M0 → CM-M4 | Backups and monitoring before customer data |
| Omnichannel | Multi-tenant | PF-M3 → CM-M1 | `tenants`, memberships, the three pilot roles, the audit log, tenancy conventions (teams: CM-M7) |
| Omnichannel | Multi-tenant | PF-M6a → CM-M4 | Erasure and export, the ledger, the suppression record, the 30-day raw-body purge, the residency decision |
| Omnichannel | Multi-tenant | PF-M6b → CM-M1 onward, CM-M8a | The retention engine every new data class registers with (R-11) |
| Knowledge | Multi-tenant | PF-M3 → KB-M1 | `tenant_id`; editing and approval by owner and admin until supervisors exist (CM-M7) |
| Knowledge | Multi-tenant | PF-M6b → KB-M1 | `purge_content()` and the engine, for the stored-query class (90 days, approved 2026-12-10; R-11) |
| Knowledge | Master | PF-M2 → KB-M2 | Runtime configuration, indexing schedule, query-embedding budget |
| Knowledge | Omnichannel | CM-M3 → KB-M1 (composer insert), KB-M3 (suggestions) | The inbox composer and conversation view |
| Decision engine | Master | PF-M2 → DE-M1b | Token budget per decision, lane priorities, the mixed-load replay (PF-M2-B6) |
| Decision engine | Multi-tenant | PF-M3 → DE-M1a, DE-M1b | `tenant_id` on `decision_labels`, then on `decision_runs` and `rollout_eras` |
| Decision engine | Knowledge | KB-M1 → DE-M1b arm 4s; KB-M2 → arm 4; KB-M3 → DE-M5 | The context card, evidence objects, approved answers, the answerability gate |
| Decision engine | Omnichannel | CM-M4 → DE-M5; CM-M1 → DE-M6 | Conversations, the outbox, and the messaging policy engine as the final send gate; OCD-19's greeting and away facts, so DE-M6 never duplicates them |
| Multi-tenant | Omnichannel, Knowledge, Decision engine | PF-M5 | RLS covers every table those plans add |
| Moderation (existing) | Decision engine | DE-M1a, DE-M2, DE-M4 | DE-M1a's sampler reads moderation tables (read-only); DE-M2: moderation's `ContextSource` and the AE2 amendment; DE-M4: moderation's `ActionSink`, `decision_run_id` and the O1 amendment |

---

## 14. Platform runtime milestones owned by this plan

### 14.1 PF-M0 — Operations baseline (wave 0; gate for the CM-M4 pilot)

**Goal.** Protect what is live and make the pilot safe.

**Operator tasks**
- **PF-M0-O1** Choose an off-host backup target: an S3-compatible bucket at another provider or region. Create
  credentials and keep them in the server's `.env`, never in the repo.
- **PF-M0-O2** Choose an external monitoring service (uptime checks and dead-man pings) and an alert channel to you.
- **PF-M0-O3** Schedule a maintenance window: the pending Docker restart (ISS-32) and the fail2ban decision
  (ISS-26).
- **PF-M0-O4** Approve the documentation sync (§2.3).
- **PF-M0-O5** Resolve the Git state: the `injazedu` gitlink and the uncommitted 013 edits (ISS-41). *Decided
  2026-12-12: the folder is removed on purpose; commit its deletion and the 013 edits.*
- **PF-M0-O6** Decide backup encryption key custody: an offline copy that is not only on the VPS (ISS-44).
- **PF-M0-O7** After PF-M1a delivers the workflow file, enable GitHub Actions and branch protection on `main`
  (ISS-39). *Deferred 2026-12-11 (§4.6, G22): no paid GitHub features for now.*

**Engineering tasks**
- **PF-M0-E1** A backup script: encrypted `pg_dump -Fc`, off-host upload, keeping 30 daily and 12 monthly copies.
  Add a freshness check and a restore-drill script, with a runbook section. From PF-M6a on, the drill also
  re-applies the erasure ledger to the restored copy (ISS-56): a backup may hold purged or erased data for up to 12
  months, and the PII inventory says so.
- **PF-M0-E2** A host cron that turns internal `/health` into dead-man pings, plus the monitoring runbook.
- **PF-M0-E3** Reconcile the nginx templates with the live server files (ISS-31).
- **PF-M0-E4** The documentation sync, after O4 (ISS-40).

**Acceptance**
- **PF-M0-A1** A restore drill restores last night's dump into a scratch database, with matching row counts per
  table.
- **PF-M0-A2** Induced outages of the API, the panel, the worker heartbeat and the poller each alert within 5
  minutes.
- **PF-M0-A3** Backups are encrypted and off-host. An alert fires when the newest backup is older than 26 hours.
- **PF-M0-A4** The nginx diff between repo and server is recorded and limited to certbot-managed lines.
- **PF-M0-A5** The stale-statement grep returns 0.
- **PF-M0-A6** The Docker restart is done and the fail2ban decision is recorded.
- **PF-M0-A7** A disk-usage alert fires at 75%.

**Rollback.** Not applicable. These are additive operational tools.

### 14.2 PF-M1a and PF-M1b — Runtime reliability

Split on 2026-12-08 (PD-20). Task and acceptance IDs are kept, each labelled with its part.

> **Status (2026-12-15): PF-M1a is live in production.** It was deployed 2026-12-15 (`d6667b4`, T645), and
> `/health` gave `ok` with the scheduler alive. Only T646 is open. *The 2026-12-13 status follows.*
> Spec: `specs/014-pf-m1a-runtime-reliability/`.
> - **Engineering done:** E1 and E4–E8 (tasks T601–T643).
>   - `make check` is green: 1976 Python tests passed, 9 skipped, 2 deselected; 296 PHP Feature tests passed.
>   - The development smoke passed (research §3).
> - **Engineering choices:**
>   - `n8n` was removed, not pinned (D-PF-19).
>   - The `GATEWAY_*` settings were wired, not removed (D-PF-15).
>   - The scheduler's registry is empty; PF-M6b adds the first job.
> - **The operator's steps:**
>   - PF-M1-O2: the pre-deploy check of the three `GATEWAY_*` keys, then the deploy (T644, T645).
>   - A5's alerting half, with PF-M0-E2 (T646).
> - PF-M1b has not started.

| Part | When | Tasks | Acceptance |
|---|---|---|---|
| **PF-M1a** (the first engineering milestone) | Step 1 | E1, E4–E8 (E9 deferred, G22) | A5, A6, A9; A7 (A8 deferred) |
| **PF-M1b** | After the pilot (step 11) | E2, E3, E10 | A1–A4; A7 |

**Goal.**
- (a) New periodic work never depends on the Telegram poller, and a poller stand-down is visible within 5 minutes.
- (a) Every failure is visible. (CI is deferred, G22; `make check` stays the gate.)
- (b) The moderation jobs leave the poller, and lost Telegram updates become recoverable.

There is no schema change, except possibly one additive column for the update attempt counter (E2).

**Engineering tasks**
- **PF-M1-E1 (a) `ai-scheduler`.**
  - A composition root `app/scheduler_main.py`, a service in both compose files, its own Redis lease, and a
    heartbeat with a timestamp.
  - A registry of jobs: interval → actor. In part a it runs only new jobs (PF-M6b's purge first). The moderation
    tick stays in the poller until E10.
- **PF-M1-E2 (b) Event recovery (amends D-TG-64).**
  - `drain_pending_updates` re-dispatches `process_update` for pending rows instead of marking them.
  - An idempotency review and tests for each update kind: message, edited_message, message_reaction, chat_member,
    callback_query. Covers ordering (an edit before its message) and repeats.
  - An attempt cap: after N failures the row keeps `processed_at` NULL with `process_error` set, is excluded from
    re-dispatch, and is counted.
- **PF-M1-E3 (b) Recovery inventory.**
  - Per actor: how a lost message recovers, with a table in the spec.
  - Add a live-window sweep where it is cheap; otherwise an "accepted loss" counter.
  - A Redis-flush chaos test.
- **PF-M1-E4 (a) Health signals in `/health`**:
  - scheduler heartbeat age;
  - poller last-poll age and stand-down state;
  - pending-update count and oldest age;
  - queue depth and oldest message age per queue;
  - dead-letter counts;
  - breaker-open profiles;
  - lane holder age.
- **PF-M1-E5 (a)** Disable `/docs`, `/redoc` and `/openapi.json` outside development (ISS-24).
- **PF-M1-E6 (a)** Wire or remove the unread `GATEWAY_*` settings. A test ensures every Settings field is read
  (ISS-11).
- **PF-M1-E7 (a)** Logging: add `tenant_id` to the whitelist, ready for PF-M3. Tests reject a non-whitelisted extra
  (ISS-12).
- **PF-M1-E8 (a)** A PHP test-database runtime guard (ISS-35). Remove the `artisan migrate` composer scripts
  (ISS-34). Pin or remove `n8n` (ISS-33).
- **PF-M1-E9 (a)** A CI workflow (`.github/workflows/check.yml`) running the same gate with Postgres (pgvector) and
  Redis service containers (ISS-39). Enabling it is PF-M0-O7. *Deferred 2026-12-11 (§4.6, G22).*
- **PF-M1-E10 (b) The takeover.**
  - The scheduler takes over `expire_stale_items`, `sweep_unjudged_bursts` and `evaluate_alert_rules` through the
    existing `tick_lease`.
  - A setting `TELEGRAM_POLLER_TICK` stays true during the soak and false afterwards (C-5).

**Operator tasks**
- **PF-M1-O1 (b)** Approve the D-TG-64 and D-TG-86 amendments.
- **PF-M1-O2 (a, b)** Deploy each part with `scripts/prod/deploy.sh`. For part b, watch the 14-day soak (heartbeat
  and interval-gap report).
- **PF-M1-O3 (b)** Approve setting `TELEGRAM_POLLER_TICK=false` after the soak.

**Acceptance**
- **PF-M1-A1 (b)** With `ai-telegram` stopped for 10 minutes in development, all three jobs are enqueued every
  interval. In production, 14 days pass with no interval gap over 60 s.
- **PF-M1-A2 (b)** Running the poller tick and the scheduler together never enqueues a job twice in one interval
  (test).
- **PF-M1-A3 (b)** After a dropped `process_update` (each kind), the drain derives the row; re-dispatching twice
  creates no duplicate rows.
- **PF-M1-A4 (b)** A poison update stops after N attempts, shows in `/health`, and is never marked processed.
- **PF-M1-A5 (a)** A poller stand-down or a dead scheduler alerts within 5 minutes (with PF-M0's monitor).
- **PF-M1-A6 (a)** `/docs` returns 404 in the production configuration (test).
- **PF-M1-A7 (a, b)** The existing suites pass unchanged, apart from part b's dated D-TG-64 test amendment, and the
  figure snapshot is identical (C-1, C-2).
- **PF-M1-A8 (a)** CI runs the gate on pull requests. *Deferred with E9 (G22).*
- **PF-M1-A9 (a)** A job registered with the scheduler runs once per interval, never twice across two scheduler
  instances (lease test), and its heartbeat goes stale within 2 intervals when the job stops (test).

**Compatibility and rollback**
- (a) The scheduler runs only new jobs; stopping it stops nothing that runs today.
- (b) The lease-shared overlap means the scheduler can be stopped at any time and the poller tick still runs. The
  drain change is rolled back by deploying the previous image.

### 14.3 PF-M2 — Model runtime benchmark (measurement only)

**Goal.** Answer §8.2 with numbers on the production VPS, then fix the runtime configuration and the budgets.
Questions and configurations carry the `PF-M2-` prefix (renamed 2026-12-08, so that they never read as TG-M6's
B1–B8 or the classification figures C1–C8).

**Production evidence (recorded 2026-12-16).** This is the first measured overload of the model path. It comes from
read-only production queries; `specs/015-pf-m6b-retention-engine/research.md` §3 holds the deploy context.

*The spike.* On 2026-12-15 the monitored group ("الرخصة المهنية عام") received 6,359 messages. The seven days before
saw 44–123 a day. Messages per hour (UTC):

| Hour | 12:00 | 13:00 | 14:00 | 15:00 | 16:00 | 17:00 | 18:00 | 19:00 |
|---|---|---|---|---|---|---|---|---|
| Messages | 381 | 513 | 2,181 | 1,606 | 649 | 253 | 201 | 197 |

*The queue.*
- `ai-classifier` (one thread, one `llm` lane) stayed saturated from about 14:00 to 23:08 UTC.
- Classification throughput topped out at 437–637 an hour. That is 4,835 calls on `ollama-gemma4-e2b-moderation`,
  0 failed, at p50 5,479 ms and p95 12,992 ms.
- **The p95 is over §8.3's 9.4 s classification budget.** §8.1's 2026-10-16 figures were p50 4,995 ms and p95
  8,496 ms.
- At 14:20 UTC, `/health` showed `moderation_classify` with 358 waiting (oldest 518 s) and `moderation_attention`
  with 270 waiting.
- No attention judgement was recorded, because the judgement is off. Every model call was a classification.
- The last live classification more than 60 s late came at 23:08 UTC. The queues were empty by 2026-12-16.

*The latency.* Median detection delay per hour of classification:

| Hour (UTC) | 13:00 | 14:00 | 15:00 | 16:00 | 17:00 | 18:00 | 19:00 | 20:00 | 21:00 | 22:00 |
|---|---|---|---|---|---|---|---|---|---|---|
| Median delay | 21 s | 18 min | 60 min | 1.8 h | 2.6 h | 3.2 h | 4.0 h | 4.6 h | 5.1 h | 4.3 h |

The worst single delay was 23,475 s (6.5 h).

*The effect on incidents.*
- The model opened 12 incidents during the backlog. Seven were detected 1.5–5 hours after the message: 588, 589
  and 592–596.
- Five of those were already resolved by a moderator's restriction, within about a minute of the message, before
  the model saw them: 588, 589 and 593–595. They opened as resolved and, correctly, sent no alert. TG-M6's
  `incident_flagged` fires only for an open or acknowledged incident, and that behaviour is unchanged.
- The other two (592, 596) alerted about 4 hours late.
- The moderators' own actions were unaffected. The cost was the model's value as a detector during the spike.

*What it means for PF-M2.* One busy day is enough to push e2b on 5 CPU threads past its classification ceiling. B6's
stepped replay should include a step at about 2,200 messages an hour, the peak observed here. A4's "drains within
15 minutes" is the right bar: this backlog took about 9 hours.

*Options to evaluate later (not decided; none changes alert behaviour).* PF-M2's report weighs these:
- **A fast detection path for adverts.** A deterministic, model-free check would open SPAM_OR_AD incidents ahead
  of the queue, and the model would keep classifying everything else.
  - The link rule (revision `0010`, `docs/plan/telegram/tg-day-one-investigation-and-link-rule-plan.md`) already
    does this for a regular member's link: its incidents 590, 591 and 597 opened within about a second throughout.
  - The spike's adverts carried a phone number, not a link. The candidate is a new rule version over the contact
    signals the advert guard already detects (R4b: phone, mention, forward, redacted contact).
  - Like the link rule, it would be deterministic and never part of a prompt (TG-M5's Finding 7).
  - It must pass its own false-positive gate on real messages before it opens anything.
- **Classifying newest first, or dropping to catch-up past a lateness bound,** so that a spike does not delay live
  detection for hours. A late classification would be recorded as measurement only, like `catch_up`.
- **More classification capacity:** a second classifier thread only if B4 shows the lane allows it, or the GPU path
  (§8.4).

**Questions**
- **PF-M2-B1 — co-residency.**
  - With `MAX_LOADED_MODELS=1`, does an embedding request unload `gemma4-e2b`, and how long does the next LLM call
    take?
  - With `MAX_LOADED_MODELS=2`, do both models fit inside the Ollama limit (6.5 GB) and the host's free memory?
- **PF-M2-B2 — embedding speed.** On 5 CPU threads:
  - single short Arabic query latency (16–64 tokens), p50/p95, n = 100;
  - batch throughput for 256- and 512-token chunks (batch 32), n = 10 batches.
- **PF-M2-B3 — LLM latency against prompt length.**
  - Inputs of 300, 800, 1,500 and 3,000 tokens.
  - Structured output of about 60 tokens; temperature 0; `reasoning_effort: none`.
  - n = 30 per size; prefill and decode rates.
- **PF-M2-B4 — interference.** B3 at 1,500 tokens while a B2 batch runs, and the reverse.
- **PF-M2-B5 — capacity model.** *Deferred with the workload inputs (2026-12-10).* When you raise them, calls per
  day at p95 for each use in §8.3 are built from WL-1…WL-8 (§8.5), never from an estimate, and set against B6's
  ceilings.
- **PF-M2-B6 — stepped mixed-load replay through the real queues** (approved 2026-12-10, §4.4). Synthetic traffic through `ai-classifier` with
  the proposed actor priorities (decision plan §5): classification, decision runs on eligible bursts with
  re-assessments, and DM assessments; each use alone, then all together in equal shares of lane time, raised in
  steps until a §8.3 budget fails. No step is presented as production load. Reported per step: queue wait p95 per
  queue, lane occupancy, end-to-end moderation latency and **visibility latency** (arrival → an item would be
  visible), the input to the deadline D (G17). Reported per use: its **ceiling**, the last step at which its budget
  held.
- **PF-M2-B7 — prompt cache.** The same instruction repeated against alternating instructions (classification and
  decision) on one model slot: prefill time with and without a warm cache, n = 30 each.

**Configurations compared**

| Config | Setup |
|---|---|
| PF-M2-C1 | Current |
| PF-M2-C2 | `MAX_LOADED_MODELS=2` within 6.5 GB |
| PF-M2-C3 | `MAX_LOADED_MODELS=2` with a higher limit, only if MemAvailable allows (the E4B protocol, RB §8) |
| PF-M2-C4 | A second, small Ollama container dedicated to embeddings |
| PF-M2-C5 | Embeddings serialised through the `llm` lane |

**Engineering tasks**
- **PF-M2-E1** `app/scripts/bench_runtime.py`, extending `bench_embed.py`. It runs through the gateway, so lanes and
  accounting are included. It uses synthetic Arabic text only and records `ollama ps`, `docker stats` and
  MemAvailable.
- **PF-M2-E2** The report template and the decision record.

**Operator tasks**
- **PF-M2-O1** Approve a quiet window (e.g. 02:00–04:00 Asia/Riyadh).
- **PF-M2-O2** Run the supplied commands on the server; configuration switches are made through the compose
  override.
- **PF-M2-O3** Share the output.
- **PF-M2-O4** *Deferred on 2026-12-10:* the workload inputs (§8.5) are not requested until you raise them.

**Acceptance**
- **PF-M2-A1** The report covers B1–B7 for every configuration that fits, with n ≥ 30 per cell and p50/p95.
- **PF-M2-A2** The chosen configuration and its rationale are recorded as dated notes on KBD-06 and DED-18.
- **PF-M2-A3** At the chosen configuration's reported ceilings, classification p95 ≤ 9.4 s and query-embedding p95
  ≤ 500 ms hold. Either no LLM reload occurs in an hour of steady mixed load at the ceiling, or indexing is
  restricted to an off-peak window.
- **PF-M2-A4** No production disruption: the moderation backlog drains within 15 minutes after the window.
- **PF-M2-A5** B6 reports visibility latency per proposed opening policy at each step, and §8.3 records each use's
  ceiling (ISS-62). The comparison with real volumes waits for the workload inputs.

**Rollback.** Configuration returns to PF-M2-C1. No code path changes.

### 14.4 PF-M4a and PF-M4b — Public ingress, media store, credentials vault

**Goal.** The first public inbound surface and media storage (a), then per-tenant secrets (b). PF-M4a needs PF-M1a
(scheduler) and PF-M3 (tenancy).

Split on 2026-12-08. Task and acceptance IDs are kept, each labelled with its part.

| Part | When | Tasks | Acceptance |
|---|---|---|---|
| **PF-M4a** | Step 6, before CM-M2 | E1–E4, E6–E8 | A1–A5, A7 |
| **PF-M4b** | Step 6b, before CM-M2 (moved from step 17 on 2026-12-27, §4.7) | E5, E9, E10–E16 | A6, A8–A15 |

**In the default order CM-M1 (step 5) comes before PF-M4a (step 6),** so PF-M4-E2's `inbound_events` revision and
PF-M4-E4's dispatcher are delivered with CM-M1, unchanged in definition and keeping their IDs. PF-M4a then adds the
public ingress (E1), the `ai_ingress` role (E3), the media store (E6), the nginx host (E7) and the amendments (E8).
If PF-M4a ever runs first, they stay in PF-M4a.

**Until PF-M4b**, the pilot's WhatsApp System User token, the Meta app secret and the webhook verify token live in
server secret files (mode 600, outside the repository, read only by the ingress and the sender), the way the
Telegram token lives in `.env` today. The panel shows only the channel account's status, never a token.
**Amended 2026-12-27** (§4.7). No real secret was ever put in those files. PF-M4b comes before the first one, and removes them.

**PF-M4b, widened on 2026-12-27** (§4.7; `specs/022-pf-m4b-channels-and-secrets/`). Goal: an owner connects their organisation's WhatsApp in the
panel, whether its Meta app is shared or its own, and nobody can read a secret back. In short:
- A **Meta app** belongs to the platform, which gives it to organisations, or to one organisation.
- A **WhatsApp account** (Meta now says Messaging account; the WABA ID) belongs to one organisation. A **connection** joins it with an app and an
  access token. So organisations and apps have no fixed link.
- Every app has a **webhook address** of its own; an organisation can have a dedicated one on a shared app, for messages only (Meta's rule).
- **Two keys on the server:** the webhook service opens app secrets and verify tokens; the worker opens access tokens and app secrets. The panel opens
  nothing.
- **No call to Meta.** Receiving and sending stay locked until CM-M2.

**2026-12-28:** the spec is approved, and the plan and tasks are written (`specs/022-pf-m4b-channels-and-secrets/plan.md`, `tasks.md`). They settle what §9 of the
multi-tenant plan left open: `channel_credentials` becomes `vault_secrets` and `vault_sealed`, one sealed value per reader. The button for a dedicated address comes with
CM-M2, because only a call to Meta can enter one there.

**2026-12-28, later:** you approved the plan and the tasks with its four changes, and asked three questions (022 `research.md` §9): what belongs to nobody is
kept after 7 days and can be looked at again by hand; taking a confirmation back stops the routing at once, and what one organisation received is never given to
another; Labbik's own app needs no App Review (F119). Built and tested in development the same day; not merged, not deployed.

**2026-12-28, last change:** you decided that a confirmed WhatsApp account belongs to its organisation for ever (022 `spec.md`, D-PF-161). It can be suspended and resumed,
and nobody can move it, by the panel or by the database's ordinary logins. An organisation's own app is locked in the same way (D-PF-162). A mistaken confirmation is
undone by hand (022 `quickstart.md` §8), and CM-M2 opens receiving only after Meta itself has confirmed the account. PF-M6a brings the tool for a mistake after which
messages were stored; until then nothing may delete rows of `inbound_event_parts`, because the recovery's check reads them.

**2026-12-29:** PF-M4b is merged (`093f527`, revision `0021`). *2026-12-31:* it is live (deployed 2026-12-29), O5–O7 are done and the short drill passed; closed. CM-M2 changes some of its clauses: only
Meta confirms an account, a confirmed number exists once in the whole system, the worker may store a token that Meta renewed, and the button for a dedicated address moves to PF-M9
(`specs/023-cm-m2-whatsapp-channel/plan.md`, "What changes in earlier contracts").

**Engineering tasks**
- **PF-M4-E1 (a) `ai-ingress`.**
  - A composition root `app/ingress_main.py`: a minimal ASGI app with no Redis, gateway or model import, enforced
    by a new check.sh rule.
  - Routes: `GET /webhooks/{provider}` (the `hub.*` handshake) and `POST /webhooks/{provider}`.
  - Verifies `X-Hub-Signature-256` over the raw body with a constant-time compare; limit 4 MB.
  - `INSERT … ON CONFLICT DO NOTHING`, commit, then 200. Any database error → 503, so Meta retries.
- **PF-M4-E2 (a) The `inbound_events` table** (platform-level, append-only by privilege):
  - provider, `received_at`, `body_sha256`, `body jsonb`;
  - `signature_ok` (true only);
  - `dispatched_at`, `processed_at`, `attempts`, `process_error`;
  - `parse_complete`: true only when every entry and change in the body was a known type and produced its rows. The
    raw-body purge needs it (multi-tenant §10.3, added 2026-12-10);
  - `body_purged_at`: `body` is a purgeable column of the 30-day raw-body class, registered with the retention
    engine here and purged from PF-M6a (R-11's approved exception; ISS-54).
  - **Amended by CM-M1 (2026-12-26)**: a `state` column (`pending`, `processed`, `failed`, `unroutable`). Built in revision `0019`.
- **PF-M4-E3 (a)** A role `ai_ingress` with INSERT only on `inbound_events`, plus sequence usage.
  **Amended by PF-M4a (2026-12-27)**. INSERT on four columns only, and no sequence right: an identity column needs none. The login
  is created on the running database by a script, so Postgres is not restarted (revision `0020` holds its one GRANT).
- **PF-M4-E4 (a)** A dispatcher job in `ai-scheduler`. Every 1 s it re-dispatches rows that are not processed and
  were not dispatched within T, using `FOR UPDATE SKIP LOCKED`, and stops at the attempt cap.
  **Amended by CM-M1 (2026-12-26)**, EC-6: every 5 s, the scheduler's own round. T is 60 s and the cap is 5. The scheduler only sends the task
  `dispatch_channel_work`, because it opens no database connection (014 S3).
- **PF-M4-E5 (b)** The credentials vault: `channel_credentials` with sealed boxes (MTD-09), key ids and a rotation
  procedure. The pilot token moves from its secret file into the vault, and the file is removed.
  **Amended 2026-12-27.** Also the app secret and the verify token, each sealed for the service that reads it (multi-tenant §9). A sealed value
  that is over is erased; its history stays. There is no file to move.
- **PF-M4-E6 (a)** A media-store port with a local-volume implementation: content-addressed, tenant-prefixed paths
  and an authorised download route in the panel. Media files are a data class (R-11): CM-M2 registers their rule, kept with the
  conversation (multi-tenant §10.1 row 7); CM-M3 adds the sensitive-documents class (row 7a, OCD-22).
  **Amended by PF-M4a (2026-12-27)**. The download route says no to everyone until CM-M3 gives it the permission of its inbox.
- **PF-M4-E7 (a)** An nginx template `infra/nginx/hooks.injazedu.co.conf`:
  - a path allowlist;
  - a 4 MB body limit;
  - its own rate zone;
  - no request-body logging;
  - optional mTLS later.
- **PF-M4-E8 (a)** Apply the amendments for core §5.1-5, the nginx comment and the runbooks (§11).
- **PF-M4-E9 (b)** The panel's channel credentials form (moved from CM-M2-E7): an owner or admin pastes a token,
  the panel seals it with the public key and stores only the sealed box.
  **Amended 2026-12-27.** It becomes the page Organisation › Channels, with replacing, revoking, end dates and the state of each secret.
- **PF-M4-E10 (b)** *Added 2026-12-27, like E11–E16.* Meta apps, and which organisation may use a platform app: the page Platform › Meta apps.
- **PF-M4-E11 (b)** Webhook addresses, one per app and dedicated ones. `ai-ingress` finds the app by the address and opens its secrets from the
  vault, with one narrow right to read. The files, `set-secret.sh` and the address without a key go away.
- **PF-M4-E12 (b)** WhatsApp accounts, their connections and their numbers. An account counts once it is confirmed: by a super admin now, by Meta's
  answer from CM-M2 on.
- **PF-M4-E13 (b)** Deliveries sorted by content and checked against the app that signed them. One that holds several organisations is split
  (closes 020 L4). A repeat is recognised within one app.
- **PF-M4-E14 (b)** The permission `channels.manage`, the feature "Channels", and a sentence for every act in the history.
- **PF-M4-E15 (b)** The state of each address and secret, recorded by `ai-api` for the panel.
- **PF-M4-E16 (b)** The dated notes in 017, 020 and 021, the runbooks, the nginx file and the drill for the new addresses.

**Operator tasks**
- **PF-M4-O1 (a)** Pick the hostname (proposed `hooks.injazedu.co`) and create the DNS A record.
- **PF-M4-O2 (a)** Run the sudo nginx and certbot script.
- **PF-M4-O3 (a, b)** (a) Put the Meta app secret, the webhook verify token and the pilot's System User token in the
  server's secret files. (b) Put the vault private key there, then enter the token through the form.
  **Amended 2026-12-27.** (a) was never done and is dropped. (b) is O5 and then the panel, once the values from Meta are at hand (CM-M0).
- **PF-M4-O4 (a)** Approve the amendments.
- **PF-M4-O5 (b)** *Added 2026-12-27, like O6–O8.* Run the script that creates the two keys, once.
- **PF-M4-O6 (b)** Run the nginx step for the new addresses.
- **PF-M4-O7 (b)** Run the short drill, before the first real secret.
- **PF-M4-O8 (b)** Approve the spec, with its changes to earlier contracts. *Done 2026-12-28.*

**Acceptance**
- **PF-M4-A1 (a)** Synthetic signed payloads at 20 r/s for 10 minutes on the VPS: p99 acknowledgement < 300 ms and
  0 lost.
  **Amended by PF-M4a (2026-12-27)**, approved by the operator. 99 % within 1 second, every answer within 5 seconds, and nothing lost. A
  delivery that got 503 and is stored when it is sent again is not lost. 300 ms was our own choice, and the server's shared host pauses it
  at the start of a minute (021 `research.md` F90, §4.12). Meta names no time for WhatsApp, and 5 seconds for Messenger.
- **PF-M4-A2 (a)** An invalid signature returns 401 with 0 rows; a body over 4 MB returns 413.
- **PF-M4-A3 (a)** With the database down → 503, then recovery with no loss. With Redis down → events persist and
  are processed after recovery.
- **PF-M4-A4 (a)** The ingress cannot SELECT, UPDATE or DELETE (privilege test). Its image imports no gateway or
  model module (check).
- **PF-M4-A5 (a)** No body, token or secret appears in any log (test).
- **PF-M4-A6 (b)** The panel can store a token and cannot read it back (test). A key-rotation drill passes.
- **PF-M4-A8 (b)** *Added 2026-12-27, like A9–A15.* Two organisations on one app: each gets exactly its own messages, also from one delivery.
- **PF-M4-A9 (b)** A delivery signed by one app changes nothing for an account that is connected only to another.
- **PF-M4-A10 (b)** An organisation with its own app, several accounts and several numbers is set up in the panel without a server command.
- **PF-M4-A11 (b)** An app secret is replaced while deliveries arrive, and none is lost.
- **PF-M4-A12 (b)** A revoked secret, a switched-off address and a withdrawn app stop working within 30 seconds.
- **PF-M4-A13 (b)** *Replaces A4 for the ingress's rights.* Its login may add a delivery and read the open addresses, and nothing else; its key opens no
  access token.
- **PF-M4-A14 (b)** No secret is in a page, page state, session, log, queue or audit row, also after an error.
- **PF-M4-A15 (b)** Every act leaves one audit event. What Embedded Signup returns can be stored without changing a key or a rule (test).
- **PF-M4-A7 (a)** The ingress container stays ≤ 192 MB; host MemAvailable stays ≥ 2.0 GB (ISS-21).

**Rollback.**
- (a) Remove the nginx server block. The ingress is independent; Meta retries for days. The tables are additive.
- (b) The sender keeps reading the secret file until the vault copy is verified; reverting means restoring the file.
  **Amended 2026-12-27.** Nothing sends or receives before CM-M2, so there is nothing to keep. The revision can be undone until the first Meta app
  is registered; after that, switch an app or address off.

### 14.5 Constitution Check (the milestones in this file)

| Milestone | 1. High-risk behaviour tested · exempt | 2. Database tests | 3. `injazedu/` | 4. Git | 5. Traceable |
|---|---|---|---|---|---|
| PF-M0 | Backup and restore scripts are tested by the drill (A1); docs exempt | None; the drill uses a scratch database on the server, never `injaz_ai` | No | Operator (O5, O7) | This plan §14.1 |
| PF-M1a | Scheduler lease and heartbeat, job registry, health signals, docs-off, settings readers, PHP guard; CI deferred (G22) | `injaz_ai_test` through `TEST_DATABASE_URL` / `.env.testing` (existing guard) | No | Operator: branch, commits, PR, deploy | §14.2; a spec under `specs/0NN-pf-m1a-…` |
| PF-M1b | Lease overlap with the poller tick, drain re-dispatch, idempotency per update kind, attempt cap, Redis-flush chaos test | `injaz_ai_test` (existing guard) | No | Operator | §14.2; its own spec |
| PF-M2 | The benchmark and replay scripts are measurement-only; their parsing is unit-tested; results exempt | None; they write `model_runs` on production only in the approved window, with synthetic text | No | Operator | §14.3 |
| PF-M4a | Signature verification, size limits, dedupe, commit-before-200, privileges, dispatcher, secret files never logged | `injaz_ai_test` | No | Operator | §14.4; a spec |
| PF-M4b | Vault write-only from the panel, sealing, key rotation, the credentials form; since 2026-12-27 also: deliveries split per organisation, the check of the signing app, the ingress's rights, replacing and revoking under load | `injaz_ai_test` (`DatabaseTransactions` for PHP) | No | Operator | §14.4; a spec |

---

## 15. Relationship to existing plans (what changes)

| Existing plan or decision | Change | Why |
|---|---|---|
| Core plan §5.1 rule 5 (outbound-only) | Amended: two inbound surfaces (R-2) | Meta delivers only by webhook |
| Core plan M2–M12 (assessment) | Stays **PAUSED**. M4's retrieval design (chunking, embeddings tables, HNSW, RRF, gates) is reused for support knowledge only. | The brief: assessment stays paused, no textbooks or MCQ |
| Core plan M13 (customer support) | Superseded by CM-M1…M8, KB-M1…M4 and DE-M5…M8. Its "confidence gate" is replaced by empirical calibration. | Confidence is uncalibrated |
| Core plan M11/M12 (n8n) | Not used for AI or workflows (PD-17). n8n may stay for non-AI integrations. | Core §5.1-7 |
| Core plan §7 (the InjazEdu internal API: Sanctum PAT, HMAC, Idempotency-Key) | Kept, and made a dependency of DE-M7, for the InjazEdu team to build | Principle III; PD-12 |
| TG plan TG-M7/TG-M8 | Stay in the TG track, unchanged | Independent |
| TG plan TG-M9 | Re-scoped (§11) | The ingress replaces its first inbound API |
| TG plan TG-M10 and D-TG-11 | Generalised into PF-M6b, second in the order, ready before 2027-01-15; the 90-day purge is replaced by option C, archive (§4.5) | One retention service for all data; the text keeps its value for evaluation and history |
| D-TG-01 (long polling) | Kept for Telegram | No inbound path is needed for Telegram |
| D-TG-12/13 (no RAG in moderation) | Kept unless DE-M1b's arm 4 wins and you approve | Evidence first |
| D-TG-64 (drain marks processed) | Amended in PF-M1b | ISS-03 |
| Hybrid review phases A–D | Absorbed into DE-M0…DE-M3 | DE plan §12 |
| Hybrid review phase E ("parked by the model") | Superseded by DE-M4's opening policies: an unopened burst is listed, never parked | DE plan DED-14 |
| Hybrid review phase R (rule set v2) | Stays independent in the TG track | DE plan §12 |
| TG-M5.1 contract O1 and TG-M5.3's opening | Amended per group by DE-M4 (§11) | AI-primary target (PD-22) |
| TG-M6 N rules | Scoped by bot in CM-M6 | The support bot |

## 16. Responsibility matrix (one owner per capability)

| Capability | Owner document | Milestones |
|---|---|---|
| Scheduler, recovery, health signals, CI (deferred, G22) | master | PF-M1a, PF-M1b |
| Model runtime capacity, the mixed-load replay and GPU triggers | master | PF-M2 |
| Workload inputs (deferred on 2026-12-10) | master §8.5 | — |
| Backups, monitoring, host hygiene | master | PF-M0 |
| Ingress process and nginx | master (provider verification and parsing: omnichannel) | PF-M4a |
| Credentials vault, implementation and form; Meta apps, webhook addresses, the Channels page (2026-12-27) | master (design: multi-tenant MTD-09) | PF-M4b |
| Tenancy, identity, roles, MFA, audit, RLS, retention engine and classes, erasure and export, usage, legacy migration | multi-tenant | PF-M3, PF-M5, PF-M6a, PF-M6b, PF-M7…PF-M9 |
| Channel adapters, contacts, conversations, outbox, statuses, consents, templates | omnichannel | CM-M1…M2, M5…M6 |
| **Messaging policy engine** (window, templates, consent, rate, quality) | omnichannel | CM-M1 onward |
| Fixed greeting and away messages (no AI) | omnichannel | CM-M4 |
| Inbox UI, assignment, notes, labels, quick replies, teams, inbox analytics | omnichannel | CM-M3, CM-M7 |
| Notifications, campaigns and the ban-risk programme | omnichannel | CM-M0, CM-M8a |
| Knowledge content model, indexing, retrieval, evaluation, playground | knowledge | KB-M0…M4 |
| Labelling page, sampler and labels | decision engine | DE-M1a |
| **Decision and action policies**, must-open rules, calibration, rollout eras, opening policies | decision engine | DE-M1b onward |
| Telegram attention redesign | decision engine (moderation implements the sinks) | DE-M0…M4 |
| Support assist, approved replies, workflows, handoff, business tools | decision engine | DE-M5…M8 |

The boundary between the two policies: the **decision engine's action policy** decides whether the AI may do
something in a given scope. The **messaging policy engine** decides whether a message may be sent at all, whoever
wrote it. A send needs both.

## 17. SaaS strategy: SaaS-ready, not SaaS-complete

**Built now**
- `tenant_id` and composite FKs everywhere new.
- RLS before tenant #2.
- Memberships, roles and MFA (three roles in the pilot; supervisor and viewer with CM-M7).
- Per-tenant channel accounts and sealed credentials (the vault in PF-M4b), with shared or own Meta apps, laid out so that Embedded Signup can fill
  the same rows (2026-12-27).
- Tenant-aware jobs, Redis keys, storage paths, logs and caches.
- Usage events from facts.
- Retention per tenant.
- Manual tenant provisioning (an operator script).
- Tenant-scoped knowledge, prompts selection, rollout eras and workflows.
- InjazEdu-specific logic stays tenant configuration or an external API tool.

**Deferred (PF-M9)**
- Public signup.
- Billing, pricing and quotas.
- Embedded Signup for other companies (the Tech Provider path), and coexistence for customers.
  *2026-12-29 (§4.8):* version 5, with the platform app in a separate Meta business; first Business Verification, App Review and the release of an account.
- White-label.
- A self-service tenant console beyond the inbox settings.
- Data-processing agreements.
- Dedicated deployments as a product (MTD-14).

## 18. Consolidated operator action list

| When | Action | Milestone |
|---|---|---|
| Now | Choose the off-host backup storage and the monitoring service; set your alert channel | PF-M0-O1, O2 |
| Now | Schedule the Docker restart; decide fail2ban; decide backup key custody | PF-M0-O3, O6 |
| Now | Approve the documentation sync; commit the `injazedu` removal (deliberate, 2026-12-12) and the 013 edits | PF-M0-O4, O5 |
| Now | Meta: verify the business portfolio; create the app; get the test number; buy the dedicated number; payment method; system user token; templates; privacy and data-deletion URLs; link the Page and the Instagram account; prepare App Review | CM-M0 (omnichannel §16) |
| Now | **Stop bulk broadcasts from the Business-app numbers** to people who did not opt in; plan how the new number is announced | CM-M0, ISS-49 |
| Now | Knowledge: inventory the content; name owners and approvers; collect real questions, including ones the KB cannot answer | KB-M0 |
| Now, then before DE-M1a | Ground truth: keep reasoned dismissals going whenever the queue is used; before DE-M1a, name the labellers from the moderation team and approve the labelling guide and the dangerous-miss definition | DE-M0-O1…O3, G16 |
| PF-M1a | Deploy | PF-M1-O2 |
| PF-M6b | For each purge class you switch on: approve its registered scope, review its dry-run count, confirm its first run; until then nothing is purged | PF-M6-O4; MTD-20 |
| When CM-M3 and PF-M6a begin | The periods for identity documents and payment receipts, after the legal review | PF-M6-O5; G21 |
| PF-M3 | Confirm the three pilot roles; enrol MFA | multi-tenant §14 |
| DE-M1a | Approve the labelling page; label the first round (100 + 100) with the moderation team | DE-M1a-O1, DE-M0-O4 |
| PF-M4a | DNS and certificate for the ingress host; ~~the app secret, verify token and pilot token in the server's secret files~~ (dropped 2026-12-27: PF-M4b); approve the amendments | PF-M4-O1…O4 |
| Before CM-M4 | The legal view on the retention scope and on data residency (PDPL); approve the raw-body class's scope | PF-M6a, ISS-45, G2 |
| CM-M2…M4 | Configure the webhook in the Meta app; write the greeting and away texts and the business hours; provide two agents for the walkthrough; choose the pilot team; decide go-live; review daily; sign off | omnichannel §16 |
| PF-M2 | Approve a quiet window and run the benchmark and the replay | PF-M2-O1…O3 |
| PF-M1b | Approve the D-TG-64/86 amendments; watch the 14-day soak; turn off the poller tick | PF-M1-O1…O3 |
| CM-M5, CM-M6 | Submit App Review; set Conversation Routing; create the support bot | omnichannel §16 |
| KB-M1, KB-M2 | Author and approve content (KB-M1); review the evaluation (KB-M2) | knowledge §13 |
| PF-M4b, before CM-M2 | Approve the spec; run the key script, the nginx step and the short drill; enter the values from Meta in the panel | PF-M4-O3 (b), O5–O8 |
| After the pilot | Approve and deploy CM-M8a; verify the business at Meta; ask for the agreement on the forms | CM-M8a-O1…O3 |
| After that | Approve and deploy PF-M5; then activate Labbik in the panel | PF-M5, step 9b |
| DE-M1b…M8 | Approve the must-open list, instruction freezes, lifting AE2, targets, era changes, displays, opening policies per group, automations, approved answers and disclosure texts | decision plan §15 |
| DE-M7 | Ask the InjazEdu team to build the authenticated read-only API | DE-M7 |
| Later | Decide whether moderation becomes a SaaS product, and when to take the Tech Provider path | PF-M7, PF-M9 |
| When you ask | CI and branch protection (paid GitHub features) | PF-M0-O7, G22 |
| Every milestone | Git: branch, commit, PR, merge; deploy with `scripts/prod/deploy.sh` | constitution IV |

## 19. Risks and open decisions

| Risk | Effect | Control |
|---|---|---|
| A single engineering stream | The roadmap is long | Waves; operator tracks in parallel; channels never wait on AI |
| CPU capacity | AI features too slow | PF-M2 numbers; budgets; GPU triggers (§8.4) |
| Meta review and verification delays | Messenger/IG and later SaaS slip | Start CM-M0 now; reorder CM-M5 and CM-M6 if needed |
| Bans continue on the new number | The pilot fails | The ban-risk programme (omnichannel §11) |
| Scope creep into SaaS | Delay | §17 deferral list |
| Regression of live moderation | Team disruption | C-1…C-12, figure snapshots, `make check` before every PR |
| Shared VPS neighbours | Contention, maintenance outages | Memory and CPU checks (ISS-21); second-host trigger (❓ G14) |
| Telegram text kept with no end date | Students' messages, payment problems included, held longer than D-TG-11 intended | Limited use, no new copies but the redacted sets, the alert excerpt still removed at 90 days, the legal review and a fixed review date; option B as the fallback (multi-tenant §10.2) |
| AI-primary opening hides a real request | A member is not answered | The gates and targets, MO-1 and MO-4, the U → R fallback, "Not opened by the model" with open by hand, the weekly audit; one confirmed dangerous miss drops the group to advisory (decision plan §7) |
| Labelling capacity is small | The gates take long to reach | Targeted strata; the first round sizes the next; the gates are on counts, not dates |
| e2b cannot reach the opening targets | AI-primary stays off, or needs a GPU | OP1/OP2 where they pass; the quality trigger (§8.4) |

**Open decisions**, carried by the domain plans:
- **G1** The ingress hostname.
- **G2** Retention scope and residency. *Decided 2026-12-08:* 30 days for raw webhook bodies. *2026-12-10:* keep
  first; archive and soft delete where the law allows; no purge runs and no irreversible rule is final until you
  approve each class's exact scope (multi-tenant §10.1). *Approved 2026-12-10 (§4.4)* class by class, except the
  Telegram group messages (G20) and the sensitive documents' periods (G21). Open: the legal review, on which
  consent, opt-out, analytics and audit records depend, and residency.
- **G3** The Instagram login path. **Decided 2026-12-29 (§4.8):** Unified Login. CM-M5 first checks it for an organisation's own account.
- **G4** Telegram Business connection.
- **G5** The backup and monitoring vendors.
- **G6** The role matrix, and MFA for agents. *Decided 2026-12-08 for the pilot:* owner, admin and agent. Open: MFA
  for agents; supervisor and viewer with CM-M7.
  **Amended by PF-M3 (2026-12-16)**. MFA for agents decided 2026-12-16: optional. The matrix is confirmed as each capability's
  default, which owners and admins adjust per tenant (multi-tenant MTD-07, MTD-11). Open: supervisor and viewer with
  CM-M7.
  **Amended by PF-M3.1 (2026-12-20)**. MFA is a minimum per organisation, for every role. Roles are created per organisation.
- **G7** Whether moderation becomes a SaaS product.
- **G8** KB approvers, and whether four eyes are required.
- **G9** Who labels DE-M0, and how much. *Decided 2026-12-08:* you and the moderation team; a first round of 100
  rule-opened and 100 rule-declined bursts. Open: the size of later rounds, after the first.
- **G10** Precision targets per automated decision. *Decided 2026-12-08 for Telegram opening:* precision ≥ 90%,
  recall ≥ 95%, workload reduction ≥ 60%, zero observed dangerous misses, revisited after the first evaluation.
  Open: the DM targets.
- **G11** How long the blind period lasts.
- **G12** When to take the Tech Provider path. *2026-12-29 (§4.8):* how is decided, when is open: before the first external customer.
- **G13** Broadcast caps.
- **G14** A second host.
- **G15** Pilot FRT targets.
- **G16** The written definition of a dangerous miss (`harm_if_missed`, decision plan §7.2). *Decided 2026-12-25:* the text of
  `docs/runbooks/labelling-guide.md` §4.
- **G17** The decision deadline D, provisional at 120 s, set after PF-M2-B6 and DE-M2 measure visibility latency.
- **G18** The must-open list and any addition, each with measured precision. *2026-12-10:* MO-1…MO-4 approved,
  MO-4 being relevant direct replies to moderators (decision plan §6.1); MO-4 approved as described (§4.4).
- **G19** How long redacted evaluation sets are kept. *Decided 2026-12-10:* retention clocks run from capture, and
  the sets are kept like the text they come from (option C, G20).
- **G20** Telegram group messages (multi-tenant §10.2). *Decided 2026-12-10 (§4.5):* option C, archived with no
  automatic permanent deletion, subject to the legal review, reviewed by 2027-12-10 or at the legal review,
  whichever comes first; no name removal; PF-M6-E10 approved, after the pilot.
- **G21** The periods for sensitive documents, separately for identity documents and payment receipts
  (multi-tenant §10.1 row 7a). *Deferred 2026-12-10* to CM-M3, PF-M6a and the legal review.
- **G22** CI and branch protection (ISS-39). *Deferred 2026-12-11 (§4.6):* no paid GitHub features for now;
  `make check` before every PR stays the gate.
- **G23** Labbik's Meta setup: in InjazEdu's Meta business, or in its own. *Added 2026-12-27.* PF-M4b covers both. Its own business with its own app needs
  no App Review. Its own business on the shared app needs App Review, Advanced Access and Business Verification.
  **Decided 2026-12-28:** its own Meta business, not InjazEdu's. So it brings its own Meta app, and no App Review is needed.
- **G24** Whether Labbik uses Telegram moderation. If so, PF-M7 comes before its activation. *Added 2026-12-27.*
  **2026-12-28:** maybe later, not now. PF-M7 is not needed before Labbik's activation.
- **G25** The company that owns the platform's Meta business. *Added 2026-12-29 (§4.8).* Not InjazEdu's Meta business. Not answered by Meta's pages: whether one company can verify
  a second one.

**When each open decision returns** (PD-29). None blocks PF-M1a. Each is raised when its milestone starts, not
before.

| Decision | Returns at | Blocks |
|---|---|---|
| G1 ingress hostname | PF-M4a | PF-M4a (DNS and certificate) |
| G2 legal review, residency | Before CM-M4 (PF-M6a) | The pilot |
| G3 Instagram login path | Decided 2026-12-29 (Unified Login); two questions at CM-M5 | — |
| G4 Telegram Business connection | CM-M6 | — (the bot path works without it) |
| G5 backup and monitoring vendors | PF-M0, operator track | PF-M1-A5 acceptance; the pilot (PD-15) |
| G6 MFA for agents | PF-M3<br>**Amended by PF-M3 (2026-12-16)**. Decided: optional for agents.<br>**Amended by PF-M3.1 (2026-12-20)**. Set per organisation. | — |
| G7 moderation as a product | When a second tenant needs moderation | PF-M7 |
| G8 KB approvers, four eyes | KB-M1 | KB-M1 |
| G9 later label rounds | After DE-M1a's first round | — |
| G10 DM precision targets | DE-M5 | DE-M6 |
| G11 blind period | DE-M2 | DE-M3 |
| G12 Tech Provider path | PF-M9 | — |
| G13 broadcast caps | CM-M8a | CM-M8a |
| G14 second host | When a capacity trigger fires (§8.4) | — |
| G15 pilot FRT targets | CM-M4 | — (reported either way) |
| G16 dangerous-miss definition | Decided 2026-12-25 (labelling guide §4) | — |
| G17 decision deadline D | DE-M2 | DE-M4 |
| G21 sensitive-document periods | CM-M3, PF-M6a, the legal review | — (kept until set) |
| G22 CI and branch protection | When you ask | — (`make check` is the gate) |
| G23 Labbik's Meta setup | Decided 2026-12-28 (its own Meta business and app) | — |
| G24 Labbik and Telegram moderation | When Labbik asks for it (2026-12-28: not now) | — (PF-M7 is not needed before step 9b) |
| G25 company of the platform's Meta business | PF-M9 | The first external customer |

---

## Appendix A — Consolidated technical assessment (brief §9)

1. **Implementation status.** §2.1. The status as reported matches the code, except:
   - TG-M5.1, TG-M5.2 and TG-M5.3 are respectively superseded, stopped and switched off, not "done";
   - TG-M6's T553 was unchecked while the feature was live (closed 2026-12-12);
   - TG-M2 and TG-M2.1 have operator steps open.
2. **Reusable components.**
   - The gateway: lanes, breaker, accounting, fake providers, embeddings.
   - Normaliser and redactor.
   - Idempotency idioms: ON CONFLICT, claims, guarded updates, `UPDATE … RETURNING`.
   - Cross-language advisory locks.
   - TG-M6's at-most-once delivery with unknown outcomes.
   - The pending-index pattern, once fixed.
   - SHA-pinned prompts and the qualification tooling.
   - Bilingual panel conventions and their tests.
   - `deploy.sh`, `init-env.sh`, `check.sh`.
3. **Missing components.**
   - Tenancy.
   - The ingress.
   - The scheduler.
   - Channel adapters.
   - The communication schema.
   - The inbox.
   - The vault.
   - The media store.
   - The knowledge schema and retrieval.
   - The decision engine.
   - Workflows.
   - Monitoring, off-host backups, CI and the retention purge.
4. **Technical debt.**
   - ISS-03, ISS-11, ISS-12, ISS-13, ISS-33, ISS-34, ISS-35.
   - Stale docs (§2.3).
   - Global Redis keys and a global lock (ISS-23).
5. **Schema ownership.** Alembic owns all DDL as `ai_migrator`. New domains follow the same rule. SQL functions
   are allowed for shared transitions (R-8), and append-only is enforced by privilege (R-7).
6. **Domain boundaries.** §5.1–5.2. Intelligence imports no channel domain, and ports invert the dependency.
7. **Architecture rules.** The existing check.sh rules are kept and extended (§5.2). The amendments are in §11.
8. **Authentication, authorisation and tenancy.** Today: one flag, no roles, no MFA. Target: memberships, a role
   matrix, policies, MFA, Filament tenancy on `/inbox` and RLS (multi-tenant plan).
9. **Communication processing.** Persist, acknowledge, process; adapters; outbox; the policy engine (omnichannel
   plan).
10. **AI processing.** All of it goes through the gateway, asynchronously and never in a request path, as
    structured enums under versioned policies with eras (decision plan).
11. **Public webhook versus private AI services.** The ingress is the only new public process. It touches Postgres
    only. Workers, the API and the models stay private.
12. **Deployment.** The same compose and `deploy.sh` flow. New services: `ai-scheduler`, `ai-ingress`, the
    support-bot poller. A new nginx host and certificate.
13. **Queues.** New queues: `channel_inbound`, `channel_outbound`, `channel_media` on `ai-worker`; `intelligence`
    and `knowledge_index` on `ai-classifier`. Priorities: live moderation first.
14. **Concurrency.** One model lane machine-wide (deployment policy, not a domain rule). Claims use
    `SKIP LOCKED`; locks are advisory and per tenant from PF-M7.
15. **AI capacity.** §8.
16. **Security.** §7.
17. **Privacy.** No text in logs; redaction before models; roles, not identities; retention per data class;
    erasure, export and the ledger (PF-M6a).
18. **Backups.** PF-M0.
19. **Retention.** Keep first: archive and soft delete where the law allows; a purge only with your approved scope
    (multi-tenant §10.1, PD-28). PF-M6b: the engine, the registry and the Telegram classes (text archived, option C), ready
    before 2027-01-15; raw payloads only once processed and preserved (multi-tenant §10.3).
    PF-M6a: the pilot minimum, including the 30-day raw-body class, archive and soft delete. Every later class ships
    with its retention rule (R-11).
20. **Build versus reuse.** Build the inbox (PD-02). Reuse Meta's official APIs, Postgres FTS and pgvector, Filament
    and Livewire, and libsodium. There is no third-party CXM.
21. **Risks and open decisions.** §19 and each domain plan.

**Actor recovery inventory (input to PF-M1-E3)**

| Actor | Durable source | Lost-message effect today |
|---|---|---|
| `process_update` | `telegram_updates` pending index | Marked done by the drain (ISS-03) |
| `evaluate_attention` | Burst re-evaluated by `sweep_unjudged_bursts` | Recovered by the sweep |
| `match_response` | The lookback in `open_item` | Partly recovered |
| `classify_message`, `judge_attention` | Attempts tables | Not recovered (live window lost) |
| `expire_stale_items`, `evaluate_alert_rules` | Set-based, every tick | Recovered next tick |
| `deliver_alert` | `alerts` delivery state | Re-claimed per V rules |
| `refresh_alert` | Next evaluation | Recovered |
| `answer_alert_press` | Callback within its validity | Lost after expiry (harmless) |

## Appendix B — Sources (checked 2026-12-06/07)

**WhatsApp (developers.facebook.com)**
- `/docs/whatsapp/pricing` and `/docs/whatsapp/pricing/updates-to-pricing`
- `/docs/whatsapp/messaging-limits`
- `/docs/whatsapp/access-tokens`
- `/docs/whatsapp/cloud-api/overview`, `/get-started`, `/guides/set-up-webhooks`, `/reference/messages`,
  `/reference/media`
- `/docs/whatsapp/embedded-signup` and `/docs/whatsapp/embedded-signup/onboarding-business-app-users`
- `/docs/whatsapp/solution-providers/get-started-for-tech-providers`
- `/docs/whatsapp/overview/policy-enforcement`
- `/documentation/business-messaging/whatsapp/business-scoped-user-ids/`, `/throughput`, `/changelog`
- `/documentation/business-messaging/whatsapp/solution-providers/app-review`

**WhatsApp policy and terms**
- business.whatsapp.com/policy
- whatsapp.com/legal/business-solution-terms

**Graph webhooks:** developers.facebook.com/docs/graph-api/webhooks/getting-started

**Messenger (developers.facebook.com)**
- `/docs/messenger-platform/webhooks`, `/policy/policy-overview`, `/send-messages/message-tags`,
  `/handover-protocol`, `/instagram`
- `/documentation/business-messaging/messenger-platform/conversation-routing`, `/reference/send-api`

**Instagram (developers.facebook.com)**
- `/docs/instagram-platform/overview` and `/docs/instagram-platform/instagram-api-with-instagram-login/messaging-api`
- `/documentation/business-messaging/instagram-messaging/app-review`

**Telegram:** core.telegram.org/bots/api, `/api-changelog`, `/features`, `/faq`

**Reference products**
- github.com/chatwoot/chatwoot (`LICENSE`, `enterprise/LICENSE`), developers.chatwoot.com
- romanh.net
- apps.shopify.com/ibots

**Read again on 2026-12-27 for PF-M4b:** the pages listed in `specs/022-pf-m4b-channels-and-secrets/research.md` §1.

Unverified items are marked ⚠ where they are used, and are re-checked when their milestone starts.
