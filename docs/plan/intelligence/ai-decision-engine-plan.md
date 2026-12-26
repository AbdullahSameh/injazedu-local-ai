# AI decision engine: group attention, support assist, workflows

**Date**: 2026-12-07 · **Revised**: 2026-12-10, with your decisions of 2026-12-08, and your clarifications, retention approval and
final decisions of 2026-12-10 (master plan §4.2–§4.5) ·
**Status**: planning only. Nothing is implemented. · **Part of**: the planning package led by
[`../platform/intelligence-platform-master-plan.md`](../platform/intelligence-platform-master-plan.md), where the
labels, IDs, rules R-1…R-12, guarantees C-1…C-12 and issues ISS-NN are defined. · **Builds on**:
[`../telegram/tg-attention-rule-ai-hybrid-review.md`](../telegram/tg-attention-rule-ai-hybrid-review.md), absorbed
here (§12). · **Owns**: DE-M0, DE-M1a, DE-M1b, DE-M2…DE-M8 and decisions DED-01…DED-27.

**What changed on 2026-12-08**
- **The target is AI-primary** (OP3, §7.1). The model is the main judge of whether a message needs a person; the
  rules become a narrow must-open list, the fallback and the baseline. You approved this as the target; the
  evidence decides, per group, which opening policy may actually be switched on.
- **Must-open rules are narrow** (§6.1). Rule set v1 is not the floor.
- **Labels decide; outcomes only pick what gets labelled** (DED-26). A moderator's reply is a sampling signal.
- **Replacement gates with your initial targets** (§7.3): precision ≥ 90%, recall ≥ 95%, workload reduction ≥ 60%,
  zero observed dangerous misses. They are revisited after the first evaluation.
- **Visibility latency is measured**, from a message's arrival to the item being visible; the decision deadline is
  provisional (§7.5).
- **Four plan defects fixed:** uncertainty could be bypassed by first-match order (§6.5); the run key could not
  hold a re-assessment (§8); retrieval came before the assessment that decides whether it is needed (§5); the
  rule-declined "targeted" sample was empty by construction (§9).

**What changed on 2026-12-10** (master plan §4.3)
- **Approved, with a fourth must-open rule** (§6.1): MO-4 opens a relevant direct reply to a moderator at once.
  Other replies to moderators stay a context fact and a sampling stratum.
- **The workload inputs are deferred.** The evaluation computes its own sampling weights and today's visibility
  baseline from its labelled period (§7.5, §9); nothing else is collected.
- **DE-M1 is split.** DE-M1a (the labelling page and sampler) comes early, before CM-M1, timeboxed. DE-M1b is the
  harness. DE-M2 assesses every eligible burst. DE-M3 adds a "the model would open" list. DE-M4 switches on an
  opening policy per group. The "parked by the model" state is dropped.

**What your retention approval of 2026-12-10 changed** (master plan §4.4)
- **MO-4 is approved as described** (§6.1).
- **The evaluation's own counting is approved:** DE-M1b's sampling weights and today's visibility baseline,
  measured within its labelled period, are part of the evaluation, not workload collection (§7.5, §9).
- **Telegram text may be kept.** D-TG-11's 90-day purge is under review; the recommended option archives the text
  with no time-based purge (multi-tenant §10.2). Unless you choose the 90-day purge, label rounds no longer race it.

**Final decisions of 2026-12-10; planning closed** (master plan §4.5, PD-29)
- **Telegram text is archived with no automatic permanent deletion** (option C), so labelling, re-evaluation and
  replay keep their history.
- **PF-M6-E10 is approved** (after the pilot): once built, a message whose payload was purged can still be
  reclassified.

---

## 0. Executive summary

- **One engine decides what a message needs**, in Telegram groups and in direct conversations. Its answer is one of
  nine decisions (§4).
- **The pipeline, in order** (§5):
  1. safety and must-open rules: mandatory, deterministic, never overridden;
  2. eligibility: excludes only what cannot or must not be assessed, and never rejects a valid request early;
  3. the model's assessment, with versioned conversation context;
  4. knowledge retrieval, only when the assessment makes it relevant;
  5. the decision policy (pure, versioned);
  6. the action policy (pure; rollout mode per scope; uncertainty blocks every risky action);
  7. the owning domain acts: open an item, route to a person, or nothing.
- **The model never decides alone.** It returns enums. Self-reported confidence is never a gate. Gates are measured
  on independently labelled data.
- **Telegram attention moves from "rules open" to "the model judges"**, in steps the evidence must earn:
  OP0 rules (today) → OP1 the model adds → OP2 the model filters → **OP3 the model is primary** (§7.1). Every step
  has a measured gate, a blind period, an advisory period and a rollback that takes effect within a minute.
- **Path for groups:**
  1. DE-M0: labelling guide and labellers (you and the moderation team), now.
  2. DE-M1a: the labelling page and sampler, early. The first round is 100 rule-opened and 100 rule-declined bursts.
  3. DE-M1b: contracts and the four-arm evaluation, reported for OP0–OP3.
  4. DE-M2: blind shadow on every eligible burst.
  5. DE-M3: advisory display, including "the model would open" for bursts the rules declined.
  6. DE-M4: an opening policy switched on per group, gated, by your decision.
- **Then direct-message support, after the WhatsApp pilot:** DE-M5 assist → DE-M6 approved automatic replies →
  DE-M7 workflows and read-only InjazEdu tools → DE-M8 grounded generated answers (gated, possibly on a GPU).
- **Everything runs locally** (Q3) on the shared CPU model lane. PF-M2 measures whether assessing every eligible
  burst fits beside live moderation; the GPU stays measurement-driven (master §8.4).

---

## 1. Verified findings

| Fact | Status | Evidence |
|---|---|---|
| Group attention opening is **rules only**: rule set v1 opens; AI-assisted opening is switched off (both settings blank) | **LIVE** / **BUILT-OFF** | `specs/011-tg-m5-3-attention-judgement/spec.md:6-11`; `CLAUDE.md` TG-M5.3 status |
| Rule set v1 opens on surface cues: any `؟`/`?` or one of a fixed word list, unless the whole text is an acknowledgement; then a mention of or reply to a moderator | **LIVE** | `apps/ai-api/app/domain/moderation/attention.py:152-177` |
| **The rules miss implicit requests.** "الشهادة حقتي فيها خطأ في الاسم" ("my certificate has a mistake in my name") gives `evaluate = False` (run locally on 2026-12-08, no database) | ✅ Checked | Appendix A |
| **The noise is semantic.** In `real-attention-fresh-v1.jsonl` (37 curated lines under D′, not random), 23 of 27 rule-opened lines are `discussion`, and 17 of the 25 non-`asking` ones carry `؟`/`?` | Measured | hybrid review §1 |
| The team paused the Live Attention Queue: since 2026-10-18, **2,533 of 2,873** rule-opened items expired and **7** had a reasoned dismissal | **PARTIAL** in use | production read 2026-11-11 (operator) |
| AE2 skips the judgement on every message whose own words open the rules; on the development database **19 of 19** rule-opened items have no attention record | **LIVE** by design (D-TG-186) | `apps/ai-api/app/domain/moderation/attention_judgement.py:36-49`; hybrid review §0 |
| `attention_v1` encodes Policy D, not D′. It qualified only on **e4b**, and e4b "is not an option on this server" | History | hybrid review §0; `docs/runbooks/production-deployment.md:323, 355-356` |
| Under D′ **no wording has qualified**, even for the narrower "add" role (W-7′ stop) | History | `docs/plan/telegram/tg-m5-3-attention-v2-addendum.md`; `CLAUDE.md` TG-M5.3 status |
| Only **7** clear labelled rule-opened positives exist; F-1 needs at least 30 | Measured | hybrid review §1, §9 |
| `open_item` can already open `source='ai'` on the rules' own anchor and clock: `opened_at` is the anchor message's time, and an item opened late back-fills responses that already arrived. **Waiting for the model does not change first-response time.** | **BUILT-OFF** path | `apps/ai-api/app/application/moderation/attention.py:212-221, 289-458` |
| A `source='ai'` item must link to exactly one classification or judgement (`ck_attention_ai_link`); a decision run is neither | **LIVE** constraint | `apps/ai-api/alembic/versions/0008_moderation_attention_judgement.py:183-187` |
| Rule attribution: "an item both would open is always `source='rule'`" (O1) | **LIVE** contract | `specs/009-tg-m5-1-ai-attention/contracts/attention-opening.md:57`; `apps/ai-api/app/application/moderation/attention.py:323-324` |
| A moderator can open any message by hand (`source='operator'`, FR-054) | **LIVE** | `apps/ai-control/app/Filament/Pages/LiveAttentionQueue.php:463-480` |
| Classification eligibility E3 drops **every** media message, captioned or not, though the rules read captions | **LIVE** | `apps/ai-api/app/domain/moderation/classification.py:69-88` (E3 at `:76`); `apps/ai-api/app/application/moderation/messages.py:108-114, 128-137` |
| A burst is one sender's consecutive messages in one chat and thread, split where two are more than `MODERATION_BURST_GAP_S` apart (default 90 s); the first member is the anchor | **LIVE** | `apps/ai-api/app/application/moderation/attention.py:94-150`; `apps/ai-api/app/infrastructure/config.py:67` |
| **Visibility is measurable:** `attention_items.created_at` records when an item was written; the queue refreshes every 15 s | **LIVE** | `apps/ai-api/alembic/versions/0005_moderation_attention.py:26-100`; `LiveAttentionQueue.php:298` |
| Moderator replies are stored (`reply_to_message_id`), so "a moderator replied and no item opened" can be found by query | **LIVE** | `apps/ai-api/app/application/moderation/attention.py:165-187` |
| Telegram text, payloads and non-moderator names have a **90-day** retention decision (D-TG-11), never enforced. *2026-12-10:* replaced by option C: the text is archived with no automatic permanent deletion, subject to the legal review (multi-tenant §10.2). The classifier reads its input from the raw payload; PF-M6-E10 preserves it before any payload purge (multi-tenant §10.3). | Decided: archive | `docs/plan/telegram/telegram-moderation-intelligence.md:1278-1294`; `apps/ai-api/app/application/moderation/classification.py:180-198` |
| Self-reported confidence sat at 0.90–1.00 on everything | Measured | `specs/008-tg-m5-ai-classification/research.md` §0, fact 2 |
| CPU: `classify_v2` median 4,995 ms, p95 8,496 ms; `attention_v1` median 2,579 ms; 13.6–18.3 tokens/s | Measured on the VPS | `docs/runbooks/production-deployment.md:339-356` |
| Volumes are **not measured**: the 50–150 messages a day figure is a pre-launch estimate, and ~120 rule-opened items a day (2,873 in about 24 days) already contradicts it | ⚠ Assumption | `docs/plan/side/contabo-production-deployment-plan.md:157`; master §8.5 (WL-1, deferred on 2026-12-10) |
| Reusable: strict JSON-schema output; SHA-pinned instructions with an allowlist; `make qualify`; pure eligibility and routing; rule set v1 and its stoplist; Story 1's `close_reason` ("Member discussion") | **LIVE** | `apps/ai-api/app/domain/moderation/classification.py`; `specs/011-…/contracts/dismissal-reasons.md` |
| `model_runs.job_id` and `prompt_version_id` are never written | Debt (ISS-13) | `apps/ai-api/app/infrastructure/models.py:46-47` |
| Direct-message channels | **NEW** | omnichannel plan |

**Corrections to the first version of this plan** (found in the 2026-12-08 review, fixed here): uncertainty last in
first-match policies; a run key without the context; retrieval before the assessment; a rule-declined "targeted"
sample that the rules themselves would have opened.

---

## 2. Scope and non-goals

**In scope**
- Telegram group attention, with **AI-primary opening (OP3) as the target** under Policy D′, reached through OP1 and
  OP2 only as far as the evidence allows.
- Direct-message support: assist, approved replies, workflows, handoff, read-only business tools.
- Grounded generated answers, gated, last.

**Non-goals**
- An autonomous agent, or a general-purpose assistant.
- **The model closing anything.** N6 stays: the model closes nothing. A burst the model does not open is never
  closed; it stays listed and can be opened by hand.
- Changing how incidents are opened. TG-M5's classification route stays as it is.
- Changing live moderation before a policy is qualified **and** you approve it for a group (C-2).
- Training or fine-tuning on WhatsApp data.
- A hosted LLM (Q3).
- A visual workflow builder.
- Free-text model output reaching a customer before DE-M8's gates.
- Confidence thresholds.

---

## 3. Decisions (DED)

| ID | Decision | Rejected | Rationale |
|---|---|---|---|
| DED-01 | A pure core plus two **ports**: `ContextSource` and `ActionSink`. Moderation and communication implement them. Intelligence imports no channel domain. | An engine that reads moderation and communication tables directly | Dependency inversion; the existing boundary checks |
| DED-02 | Nine decisions, each with a defined scope (§4). `UNCERTAIN` is a derived report, not a competing outcome (DED-23). | One "needs response" flag | DMs and groups need different actions |
| DED-03 | The model returns an **assessment of enums**. A pure, versioned **decision policy** maps it to a decision. Safety and must-open rules win. | The model choosing the decision | Policy changes without re-qualifying the model; every step testable |
| DED-04 | **The deterministic layer runs first** (§6): safety and must-open rules (narrow, DED-21), the engine's eligibility (DED-22), the link rule, the mandatory-escalation lexicon, the messaging policy, N6. Rule set v1 stays as the baseline (OP0), the fallback and evaluation arm 1. **It is not a floor.** | Letting the model override safety rules; keeping all of v1 as must-open | Safety must be explainable; v1's surface cues are the noise |
| DED-05 | **Confidence never gates.** Calibration is empirical, per cell (model, instruction SHA, context spec, policy, decision, scope), on independent labels: Wilson 95% intervals for proportions; the rule of three for misses. You approve targets per decision and era (§7.3). | Confidence thresholds | 0.90–1.00 on everything (§1) |
| DED-06 | "Uncertain" is **derived from facts** (§7.4), never answered by the model | An "uncertain" output | The hybrid review's finding |
| DED-07 | **Asymmetric fail-open.** A failure, invalid output or a missed deadline gives the status quo: rule set v1 for that burst in groups, a human in DMs. | Retrying until an answer | The safe outcome is today's behaviour |
| DED-08 | Every assessment is an append-only `decision_runs` row **with no text**. `opened_at` is never re-dated; FRT and existing figures are preserved; subjects nobody opened stay listable. | Updating items in place | History and C-2 |
| DED-09 | **Context specs** are versioned (§6.3): TG v1 = the burst, its reply chain and up to 5 earlier messages within 10 minutes. DM v1 = the last 6 turns plus facts. **Roles, never identities** (R-10). Budget ≤ 1,500 input tokens, confirmed by PF-M2. | A message alone; whole histories | The noise is about context; CPU cost grows with length |
| DED-10 | **Retrieval follows the assessment.** Stage 1 assesses without knowledge. Retrieval runs only when stage 1 makes it relevant (an answerable DM intent). A stage-2 re-assessment with evidence exists only where arm 4 earns it (§5). | Retrieval before or on every message | CPU; the policy needs the assessment to know whether evidence is needed |
| DED-11 | **Four arms** (rules; AI alone; AI + context; AI + context + knowledge) are evaluated on labelled rule-opened **and** rule-declined bursts, and each is reported under every opening policy OP0–OP3 (§9) | Measuring one variant, or only rule-opened items | A replacement must be judged on both what it removes and what it adds |
| DED-12 | **Rollout modes in the database:** `off`, `offline`, `shadow`, `advisory`, `active`, per (tenant, scope, decision), as `rollout_eras` rows with actor, time, versions and gate evidence. For groups the active era also names the opening policy. Rollback is a new era. | Dated `.env` settings | `.env` history cannot be reconstructed (hybrid R11; ISS-42) |
| DED-13 | The supersession table against the hybrid review (§12) | — | Traceability |
| DED-14 | **Automation forms.** Groups: the only automated act is **not opening** a burst (OP2, OP3); the burst stays listed on "Not opened by the model" and can be opened by hand. There is no "parked" state. DMs: fixed approved texts and **verbatim approved answers** first (DE-M6); generated answers last (DE-M8). | A parked state; free generation first | No new queue state, no N6 amendment; the least risky actions come first |
| DED-15 | **Workflows** are versioned JSON state machines, approved as tenant data. Steps: ask, read-only tool, deterministic branch, reply, handoff, end. The model only selects a workflow and fills validated slots. A human can take over at any step. | Free tool-using agents; n8n flows | Auditability (PD-17) |
| DED-16 | **Handoff** is structured: intent, slots, reason codes, workflow step, evidence ids. An approved notice goes to the customer. Business hours apply. There is **no automatic return to the bot** in v1. | Generated summaries | No unverified prose |
| DED-17 | Instruction files (`decide_tg_v1.md`, `decide_dm_v1.md`, …) are SHA-pinned and allowlisted, in the style of `classify_vN`. Outputs are enums. **No free-text rationale is stored.** | Storing model reasoning | Text in records is a privacy and logging risk |
| DED-18 | **Capacity:** all model work shares the one `llm` lane. Priority order (deployment policy, measured by PF-M2-B6): live classification and live (advisory/active) group assessment > DM decisions > group shadow > indexing. GPU triggers are in master §8.4. | A second runtime now | Measured first (PF-M2) |
| DED-19 | **Meta compliance:** disclosure on automated messages, an always-available human escape, positioning as InjazEdu support (never a general assistant), no training on WhatsApp data (Business Solution Terms §4.7 ⚠ read with counsel) | — | Policy risk (omnichannel §11) |
| DED-20 | **AI-primary is the target architecture** for group attention: OP3, `open = MO ∨ A ∨ (U ∧ R)` (§7.1). OP1 and OP2 are evidence-selected steps toward it. Each group runs the highest policy its evidence has earned and you have approved. | Filter-only as the end state; replacing the rules in one step | Your 2026-12-08 decision; only OP3 can catch what the rules miss *and* drop their noise |
| DED-21 | **Must-open rules are narrow and versioned** (`must_open_v1`, §6.1): MO-1 and MO-4 in groups (an explicit mention of a moderator; a relevant direct reply to one, added 2026-12-10); MO-2 and MO-3 in DMs (a request for a person; the escalation lexicon). Each rule's precision is measured on the labels; adding one needs evidence and your approval. | Rule set v1 as the floor | Your 2026-12-08 note and 2026-12-10 approval; v1's question marks and word list are the noise |
| DED-22 | **The engine has its own eligibility** (§6.2), narrower than TG-M5's E1–E8, which stay unchanged for classification. Captioned media is assessed; bare media is not assessable and follows the fallback. | Reusing E1–E8 | E3 drops captioned screenshots, which the rules already read |
| DED-23 | **Uncertainty is an action gate.** The decision policy always computes its uncertainty reasons, independently of the decision. The action policy removes every risky action when any reason exists. Invariant: *reasons ≠ ∅ ⇒ permitted ∩ RISKY = ∅*, tested over every enum combination. | Uncertainty as the last first-match rule | In first-match order a confident-looking match bypassed uncertainty (the defect at the first version's §6.3) |
| DED-24 | **Re-assessment is a new run.** Each run carries a `context_fingerprint`, a `context_seq` and a `trigger`. Only the subject's current run may act, under the subject's lock; an older run that finishes late is recorded `superseded` and does nothing (§8). | One run per subject and version | A new burst member or an edit changes the context but kept the old key |
| DED-25 | **Replacement gates** (§7.3): offline, blind shadow and advisory, with your initial targets of precision ≥ 90%, recall ≥ 95%, workload reduction ≥ 60% and zero observed dangerous misses, plus no more misses than the rules. Revisited after the first evaluation. | F-gates for the filter role only | Replacing the opener must be judged on misses and workload together |
| DED-26 | **Labels decide; outcomes only choose what is labelled.** A moderator's reply, a dismissal or an expiry is a sampling signal and never ground truth. | Counting outcomes as positives | A reply does not prove a message needed the team |
| DED-27 | **Visibility latency is a measured figure**: from a message's arrival to the item being visible in the queue. The decision deadline D is provisional (120 s) until PF-M2-B6 and DE-M2 measure it, and you set it (G17). | Judging only by preserved first-response timestamps | FRT is back-dated by design; a moderator still sees the item later |

---

## 4. The decisions

| Decision | Groups (Telegram) | DMs | Meaning | Who acts · automation (only after gates) |
|---|---|---|---|---|
| `HUMAN_ATTENTION` | ✓ | ✓ (the default) | A team member should look | A human. Opening is always permitted. |
| `MEMBER_DISCUSSION` | ✓ | — | Members talking among themselves, or a question that is not the team's (D′) | Advisory; under OP2/OP3 the burst is not opened and is listed (DE-M4) |
| `AUTO_REPLY` | — | ✓ | A fixed approved text fits: acknowledgement, handoff notice | DE-M6. Greeting and away messages are **not** AI decisions: communication sends them deterministically (OCD-19). |
| `KNOWLEDGE_REPLY` | — | ✓ | An approved answer matches; generated answers come later | Verbatim: DE-M6. Generated: DE-M8. |
| `WORKFLOW` | — | ✓ | A known procedure fits (e.g. certificate status) | DE-M7 |
| `WAIT_FOR_CONTEXT` | ✓ | ✓ | Not final yet: a negative while the burst is still open, or an incomplete DM | No action; re-assessed on the next member, at burst close or after T |
| `NO_ACTION` | ✓ | ✓ | Nothing is needed (a social message; "thanks" after an answer) | Groups: not opened under OP2/OP3, listed. DMs: advisory "no reply needed" hint. |
| `MODERATION_REQUIRED` | ✓ (recorded only; TG-M5/TG-M4 keep their own route) | ✓ (label plus a human) | Spam, adverts, abuse | **Never automated by this engine** |
| `UNCERTAIN` | ✓ | ✓ | Reported when a run's uncertainty reasons are non-empty (§7.4) | Only safe actions: in groups the rules decide; in DMs a human |

---

## 5. Architecture and flow

```
incoming message (Telegram group burst member │ direct message)
 ① SAFETY & MUST-OPEN (must_open_v1) ── hit ──► fixed outcome; the model may label it, never override it
      groups: MO-1 explicit mention of a moderator, MO-4 relevant direct reply to one → open now (source='rule')
      DMs:    MO-2 "a person, please" / MO-3 escalation lexicon → HUMAN_ATTENTION, no automation
              opt-out keywords → communication records the opt-out (OCD-18), no reply but the confirmation
 ② ELIGIBILITY (engine_eligibility_v1, §6.2) ── not assessable ──► fallback: groups → rule set v1; DMs → a human
      never "rejected": an ineligible message keeps today's path
 ③ CONTEXT  ContextSource.context(ref, spec): versioned, redacted, roles not identities ──► context_fingerprint
      the same fingerprint already assessed under the same versions → no new call (idempotent)
 ④ ASSESSMENT, stage 1  gateway, llm lane, strict JSON schema of enums; never sees the rules' verdict or knowledge
 ⑤ RETRIEVAL, only when ④ makes it relevant
      DMs: an answerable intent → approved answers and articles (knowledge plan) → evidence facts
      groups: none in v1; only if arm 4 earns it → ④′ stage-2 re-assessment with evidence
 ⑥ DECISION POLICY (pure, versioned) → decision + uncertainty reasons (always computed, §6.4)
 ⑦ ACTION POLICY (pure)  mode × opening policy × decision × reasons × calibrated cell → permitted actions (§6.5)
 ⑧ INSERT decision_runs (append-only, no text); apply only if this run is still the subject's current run
 ⑨ ActionSink.apply(permitted) — the owning domain acts:
      moderation: open_item │ leave unopened, listed │ nothing     communication: route │ suggest │ outbox (P13)
 any failure, invalid output, or no decision by deadline D ──► fallback (DED-07), recorded with its reason
```

```python
class ContextSource(Protocol):
    def subject(self, ref: SubjectRef) -> SubjectFacts: ...                       # ids, scope, times, channel
    def context(self, ref: SubjectRef, spec: ContextSpec) -> ContextBundle: ...   # redacted lines with roles + facts

class ActionSink(Protocol):
    def apply(self, run: DecisionRunRef, decision: Decision, permitted: frozenset[Action]) -> AppliedActions: ...
```

**Triggers.** A group burst is assessed when a member arrives, when a member is edited (the rules already
re-evaluate edits, `apps/ai-api/app/application/moderation/attention.py:311-314`), and when the burst closes. A DM is assessed per inbound message. Each
trigger whose context fingerprint is new produces a run (§8).

**Queues and priority** (Dramatiq actor priority on `ai-classifier`; a lower number runs first, as today). This is
deployment policy, set from PF-M2-B6, not a domain rule:

| Actor | Priority |
|---|---|
| `judge_attention`, `classify_message` | 0 and 10 (unchanged) |
| `assess_tg` (advisory or active: what the queue shows depends on it) | 5 (proposed; B6 decides) |
| `assess_dm` | 20 |
| `assess_tg_shadow` | 30 |
| knowledge indexing | 40 |

Evaluation runs never share the live worker. They run as a command in an approved window.

---

## 6. The deterministic layer, eligibility, context and policies

### 6.1 Safety and must-open rules (`must_open_v1`, DED-21)

| ID | Scope | Rule | Effect | Why it is mandatory |
|---|---|---|---|---|
| MO-1 | Groups | The burst contains an explicit mention of an active moderator of that group (an @username or a text mention), and is not acknowledgement-only (v1's stoplist order, R1) | Opens at once, `source='rule'`, whatever the model says | A member summoned a person by name. The model must not decide that a summons needs no answer. |
| MO-2 | DMs | An explicit request for a person ("موظف", "بشري", "agent", "human", …), matched whole-word on the normalised text | `HUMAN_ATTENTION`; no automated reply until a human has replied | WhatsApp requires a clear path to a human (omnichannel §1.2) |
| MO-3 | DMs | The **mandatory-escalation lexicon** (versioned, Arabic and English, tenant-extendable): complaints, refund or payment disputes, legal threats, safety and self-harm, privacy requests, harassment | `HUMAN_ATTENTION` with a priority; **never automated** | Harm if mishandled |
| MO-4 | Groups | A **relevant direct reply to a moderator** (added 2026-12-10): the burst contains a Telegram reply to a message from an active moderator of that group; that moderator message was itself a reply to a message from this member; and the burst is not acknowledgement-only (R1) | Opens at once, `source='rule'`, whatever the model says | The member is answering the team in an exchange the team started. The model must not decide that it needs no answer. |

**MO-4's test of relevance is deterministic,** approved as described on 2026-12-10: a direct reply, to an
active moderator, in an exchange that moderator had with this member, and not acknowledgement-only. It reads stored
reply links only, so it needs no text and survives any Telegram purge. A moderator's @-mention of the member is
left out of v1: a mention is resolved from text and a username, and a member without a username cannot be resolved.
MO-4's precision is measured like MO-1's (§9); if it is noisy, or if the replies it leaves out show misses, it is
narrowed or widened with your approval (G18).

**Not must-open, on purpose:**
- question marks and the v1 word list (the measured noise);
- a reply to a moderator's message that was not part of an exchange with the member, such as an announcement or a
  post to the whole group. It stays a context fact the model sees (`replies_to_moderator`) and a sampling stratum
  (§9). Many such replies are thanks or chat after an announcement;
- the escalation lexicon **in groups**. There it is an uncertainty reason (§7.4): a hit forbids "leave unopened", so
  a sensitive burst never falls below what the rules would do.

**Measured like everything else.** Each MO rule's precision on the labels is reported (§9). A noisy rule goes to you
for removal; a new rule needs evidence and your approval (G18).

**Also unchanged and outside the engine:** opt-out handling (OCD-18), the messaging policy engine (P1–P14), TG-M4/TG-M5
incidents and the link rule, N6.

### 6.2 Eligibility for the engine (`engine_eligibility_v1`, DED-22)

| Message | Engine | TG-M5 classification (E1–E8, unchanged) |
|---|---|---|
| Service message; text removed by retention; the group itself or its linked channel; a moderator's own message; a bot | Not assessed | Excluded (E1, E2, E5–E7) |
| Acknowledgement-only text (v1's stoplist matcher) | Not assessed: the rules decline it too | Excluded (E8) |
| **Media with a caption** | **Assessed** (the caption is the text) | Excluded (E3) |
| Media without text (a screenshot, a voice note, a sticker) | **Not assessable** (no vision or speech model): groups follow rule set v1, which declines it; DMs go to a human | Excluded (E3, E4) |
| Everything else with text | Assessed | Eligible |

"Not assessable" is recorded on the run, so the count of such bursts is visible (§9). A limitation, not a rejection.

### 6.3 Context specs

| Spec | Members | Facts (no text) | Budget |
|---|---|---|---|
| `tg_ctx_v1` | The burst (TG-M3's definition, §1) in order, each member's **current** text; the replied-to message; up to K = 5 earlier chat messages within T = 10 min. Each line is `[role] text`, role ∈ {asker, member, moderator, bot}. | Burst still open; replies to a moderator; a moderator already replied; a member already replied; several askers | ≤ 1,500 tokens; oldest context dropped first; truncation is an uncertainty reason |
| `tg_ctx_v1c` (arm-4 variant "4s") | As `tg_ctx_v1`, plus the tenant's approved **context card** (knowledge plan KBD-03) in the system message | — | + ≤ 300 tokens |
| `dm_ctx_v1` | The last N = 6 turns, roles ∈ {customer, agent, bot, workflow} | Channel; window open or closed; conversation status; business hours; a human already replied; a fixed greeting or away message was already sent | ≤ 1,500 tokens |

Every member is **redacted** (URLs, emails, handles, long digit runs) and display-normalised. **No names, user ids,
phone numbers, chat titles or course names** are included (R-10; TG plan §15.5's separation). The spec version and
the context fingerprint are stored on every run. Classification keeps reading the first-posted text (TG-M5 P1); the
engine reads the current text, because the decision is about what the team sees now.

### 6.4 Assessment schemas and decision policies (v1 drafts, frozen in DE-M2 and DE-M5)

**`decide_tg_v1`** (Policy D′):
- `function`: `asking` / `discussion` / `informing` / `social` / `offering` / `other`;
- `addressee`: `the_team` / `a_member` / `outside_institution` / `unclear`;
- `answered_in_context`: `yes` / `no` / `unclear` (recorded for evaluation only in v1);
- `moderation_signal`: `none` / `spam_or_ad` / `abuse`.

```python
def decide_tg(a: TgAssessment, f: TgFacts) -> Decision:          # tg_policy_v1, pure
    reasons = uncertainty_reasons(a, f)                            # §7.4: always computed, before any mapping
    if a.moderation_signal != "none":
        return Decision("MODERATION_REQUIRED", reasons)           # recorded; TG-M5/TG-M4 keep the route
    if needs_team(a):
        return Decision("HUMAN_ATTENTION", reasons)               # decided at once, even mid-burst
    if f.burst_open:
        return Decision("WAIT_FOR_CONTEXT", reasons)              # a negative waits for the burst to close
    if a.function == "social":
        return Decision("NO_ACTION", reasons)
    return Decision("MEMBER_DISCUSSION", reasons)                 # discussion; asking a member or outside (D0)

def needs_team(a) -> bool:
    return (a.function == "asking" and a.addressee in {"the_team", "unclear"}) \
        or a.function in {"informing", "offering", "other"}       # never "not opened" until measured separately
```

A positive is acted on as soon as it is assessed, so it is visible quickly. A negative becomes final only at burst
close, so a burst is never judged on its greeting alone.

**`decide_dm_v1`**:
- `intent`: a key from the tenant's intent catalogue, or `other`;
- `needs_human_signal`: `none` / `complaint` / `refund_dispute` / `legal` / `safety` / `privacy_request` / `angry`;
- `language`: `ar` / `en` / `other`;
- `urgency`: `routine` / `urgent`;
- `is_complete`: `yes` / `no`.

```python
def decide_dm(a: DmAssessment, f: DmFacts, ev: Evidence | None) -> Decision:   # dm_policy_v1, pure
    reasons = uncertainty_reasons(a, f, ev)                        # always computed first
    if f.must_open_hit or a.needs_human_signal != "none":          # MO-2, MO-3, or the model's own signal
        return Decision("HUMAN_ATTENTION", reasons, priority=urgent_if(a))
    if a.is_complete == "no":
        return Decision("WAIT_FOR_CONTEXT", reasons)              # next message, or after 2 minutes
    if is_acknowledgement_intent(a) and f.answered_exchange:
        return Decision("NO_ACTION", reasons)
    if answerable(a) and ev is not None and ev.approved_answer_match:
        return Decision("KNOWLEDGE_REPLY", reasons)
    if workflow_intent(a) and f.approved_workflow:
        return Decision("WORKFLOW", reasons)
    return Decision("HUMAN_ATTENTION", reasons)
```

The fixed greeting and away messages are communication's (OCD-19), not a decision of this engine. `AUTO_REPLY` never
duplicates them (the `dm_ctx_v1` fact).

### 6.5 The action policy and the uncertainty invariant (DED-23)

```python
RISKY = {
    "tg": {"leave_unopened"},                                       # the model decides a burst needs nobody
    "dm": {"auto_send", "send_knowledge", "start_workflow", "mark_no_reply_needed"},
}

def permitted(d: Decision, mode: Mode, policy: OpeningPolicy, cell: Cell) -> frozenset[Action]:   # pure
    acts = ACTIONS[mode][policy][d.kind]
    if d.reasons or not cell.calibrated or mode != "active":
        acts -= RISKY[d.scope]
    return acts
```

- **Invariant:** if a run has any uncertainty reason, it permits no risky action. Tested exhaustively over every
  combination of the assessment enums, facts, modes and policies (the spaces are finite).
- **Opening is never risky.** `HUMAN_ATTENTION` may open an item even with reasons; the worst case is a false open,
  which is today's behaviour.
- In DMs, routing to a person, setting a priority and showing a suggestion are safe; everything that sends, starts a
  workflow or tells the agent no reply is needed is risky.

---

## 7. Opening policies, labels, gates and fallback

### 7.1 The opening-policy ladder (DED-20)

Per burst: **MO** = a must-open rule hit (§6.1); **R** = rule set v1 opens; **A** = the decision is
`HUMAN_ATTENTION`; **N** = a final `MEMBER_DISCUSSION` or `NO_ACTION` with no uncertainty reason; **U** = a negative
with a reason, a failure, an invalid output, a burst that is not assessable, or no decision by deadline D.

| Policy | Rule | What changes | Built in |
|---|---|---|---|
| **OP0** rules (today) | `open = R` | Nothing | live |
| **OP1** the model adds | `open = R ∨ A` | Catches what the rules miss; keeps all their noise | DE-M4 (the TG-M5.1/5.3 path, rebuilt on decision runs) |
| **OP2** the model filters | `open = MO ∨ (R ∧ ¬N)` | Drops rule noise; catches nothing new | DE-M4 |
| **OP3** AI-primary (the target) | `open = MO ∨ A ∨ (U ∧ R)` | Drops rule noise **and** catches misses; the rules decide only when the model cannot | DE-M4 |

- **A burst that is not opened is never closed** (N6). Under OP2 and OP3 it appears on **"Not opened by the model"**
  (DE-M4-E2), with the existing open-by-hand action (`source='operator'`, FR-054).
- **Uncertainty never opens fewer items than today:** U falls back to R.
- **Attribution keeps O1.** An item the rules would open is recorded `source='rule'` whichever layer let it open;
  `source='ai'` means the rules declined and the model opened it; `source='operator'` is by hand. The decision run
  records which layer decided (MO, A or the U fallback). Opening `source='ai'` from a decision run needs
  `attention_items.decision_run_id` and a wider `ck_attention_ai_link` (DE-M4-E1).
- **The contract amendment is narrower than before:** in a group whose active policy is OP2 or OP3, rule set v1's
  "open" no longer opens by itself; it opens through MO-1, MO-4 or the fallback (master §11, TG-M5.1 O1). TG-M3's queue
  states and N6 are unchanged.
- **Figures** are reported per rollout era once a group runs OP1–OP3, because the opener changed (C-2 as amended in
  master §11).
- **Per group.** Each group runs the highest policy that has passed its gates in that group and that you approved.

### 7.2 Labels and the labelling protocol (DED-26; your decision 3)

- **Who:** you and the moderation team, through the DE-M1a labelling page. Labellers see the burst, its reply
  context and up to 5 earlier messages (what the model sees). They do **not** see whether an item existed, who
  answered, or any model output.
- **The label:** `needs_team` (yes / no / unclear) under D′, with `function` and `addressee` as diagnostics, and
  `harm_if_missed` (yes / no) on positives.
- **A dangerous miss** is a burst labelled `needs_team = yes` and `harm_if_missed = yes` that a policy leaves
  unopened. The written definition of `harm_if_missed` (proposed: payment or refund problems, blocked access to a
  course or exam, certificate errors, deadline-bound requests, complaints, safety) is yours to approve (G16).
- **First round:** 100 rule-opened and 100 rule-declined bursts (§9 strata). It measures base rates; it is not
  enough for the gates. At the curated set's rate (about 4 of 27 rule-opened lines asking the team) 100 rule-opened
  bursts hold roughly 15 positives, so the gates' 100 positives need the targeted strata of §9 and later rounds.
- **Agreement:** 20 bursts of each round are labelled by two people. You adjudicate disagreements; the agreement
  count is reported.
  **Amended by DE-M1a (2026-12-25)**, `specs/019-de-m1a-labelling/spec.md` EC-4 and EC-8:
  - 20 of **each half** are labelled twice, 40 in all, as DE-M0-O4 says. The number is a setting of the round.
  - People disagree when `needs_team` or `harm_if_missed` differs. The two diagnostics do not count. A holder of "Manage label
    rounds" settles it, without seeing names.
- **Timing:** the Telegram text is archived with no time-based purge (option C, multi-tenant §10.2), so rounds need
  not race a purge. Labels keep ids only. A redacted evaluation set, kept outside the repository like today's fixture sets, preserves the text that
  qualified a cell (its period is G19).

### 7.3 Replacement gates and targets (DED-25; your decision 2)

**The targets, initial and revisited after the first evaluation:**

| Measure | Definition (weighted by the §9 strata) | Initial target |
|---|---|---|
| Precision | Opened bursts labelled `needs_team = yes` ÷ opened bursts | ≥ 90% (point estimate; the Wilson 95% interval is always reported) |
| Recall | Positives opened ÷ all positives, across rule-opened **and** rule-declined bursts | ≥ 95%, **and** no lower than OP0's recall on the same labels |
| Workload reduction | 1 − (items per week under the policy ÷ items per week under OP0), same period | ≥ 60% |
| Dangerous misses | Labelled dangerous positives left unopened | 0 observed; the rule-of-three bound (≈ 3/n at 95%) is reported |

**Three gates before a policy is switched on in a group:**
1. **Offline (DE-M1b):** the policy meets every target on the labelled set, and its estimated misses per week are no
   higher than the rules' own.
2. **Blind shadow (DE-M2):** F-2 generalised: at least 100 label-confirmed positives across both rule outcomes, with
   0 confirmed dangerous misses, and the targets still met on the shadow period's labels.
3. **Advisory (DE-M3):** F-3: no rise in dangerous disagreements while moderators see the reading, the override
   rate reported, and the workload and precision targets holding.

**Then your decision per group** (DE-M4). OP2 needs gates 1–3 for its filter role; OP1 needs them for its additions;
OP3 needs them for both.

**For DM decisions** (`AUTO_REPLY`, `KNOWLEDGE_REPLY`, workflow selection): the Wilson 95% lower bound of precision
≥ your target per decision (G10, still open), with n ≥ the agreed minimum, and mandatory-escalation recall of 100%
on the lexicon test set.

### 7.4 Uncertainty reasons (DED-06)

Computed on every run, independently of the decision:
- the context was truncated;
- several askers are in the burst;
- the language is mixed or unknown;
- a key assessment field is `unclear`;
- **groups:** an escalation-lexicon term is present (§6.1);
- retrieval is empty, degraded or has a low margin;
- the run finished after deadline D;
- the message was edited after the assessment's context was built;
- the burst or message was not assessable (§6.2);
- no calibration exists for the cell.

### 7.5 Fallback, the decision deadline and visibility (DED-07, DED-27)

| Situation | Groups | DMs |
|---|---|---|
| Model down, breaker open, invalid output | U: rule set v1 decides (OP3), or the policy's rule side (OP1, OP2) | `HUMAN_ATTENTION` |
| No decision for the burst's current context **D after its last member** | U, as above. D is provisional at **120 s** (90 s burst gap plus model time) until measured (G17). | `HUMAN_ATTENTION` after D |
| Recorded | `decision_runs.error_class`, `late`, the fallback reason | Same |

**Visibility latency** = the moment the item exists in the queue (`attention_items.created_at`; the page refreshes
every 15 s) minus the arrival of the burst member whose content made it a positive. It is reported per opening
policy: p50, p90, p95, the maximum, and the share over D.
- **Today's baseline (OP0)** is measured by DE-M1b on its labelled period: item written minus anchor message sent,
  an upper bound when a later member triggered the rules. It uses WL-2's definition (master §8.5); the standalone
  WL-2 query is deferred with the other workload inputs.
- **In shadow (DE-M2)** each policy's would-be visibility is computed from run completion times.
- **In active (DE-M4)** it is measured from the items themselves.
- First-response time is unaffected by design (§1), and that is exactly why visibility is measured separately.

### 7.6 Drift in `active`

- A weekly audit sample that you and the moderation team label: 20 "Not opened by the model" bursts per active
  group, plus 20 automated DM replies once DE-M6 is active.
- **One confirmed dangerous miss drops that group or cell back to `advisory` automatically** (an era row with actor
  `system`), and alerts you.
- Precision, recall and workload are re-estimated monthly per group from the audit and disagreement samples.

---

## 8. Rollout modes, eras and the data model

**Modes:** `off` (not computed) → `offline` (evaluation only) → `shadow` (computed live, recorded, not displayed) →
`advisory` (displayed to humans, no action) → `active` (permitted actions run).

**Scopes:** `tenant`, `telegram_chat`, `channel_account`, `team`.

**Changes:** only through the SQL function `set_rollout_mode(...)` (R-8), owner or admin only, audited.

| Table | Purpose | Key columns |
|---|---|---|
| `rollout_eras` (AO) | Every mode change | `tenant_id`, `scope_type`, `scope_id`, `decision_kind` (`tg_attention` / `dm_support`), `decision`, `mode`, `opening_policy` (`OP0`…`OP3`, groups only), `model_profile_id`, `prompt_version`, `prompt_sha256`, `context_spec_version`, `decision_policy_version`, `must_open_version`, `targets jsonb`, `gate_evidence jsonb`, `started_at`, `set_by` (user or `system`), `reason` |
| view `rollout_current` | The latest era per (tenant, scope, kind, decision) | — |
| `decision_runs` (AO, no text) | Every assessment | `tenant_id`, `subject_type` (`telegram_burst` / `conversation_message`), `subject_id` (the anchor or message id), scope, kind, `trigger` (`first_seen` / `new_member` / `edited` / `burst_closed` / `timer` / `manual` / `offline`), `context_fingerprint`, `context_seq`, `context_last_message_at`, the versions above, `model_run_id`, `retrieval_run_id`, `deterministic_rule` (MO id or eligibility reason), `assessment jsonb` (enums only), `decision`, `uncertain_reasons text[]`, `era_id`, `mode`, `opening_policy`, `actions_permitted`, `actions_applied`, `apply_state` (`applied` / `superseded` / `not_applied`), `late`, `error_class`, `latency_ms`, timestamps |
| view `decision_current` | The latest run per subject by `context_seq` | — |
| `decision_labels` (AO) | Independent human labels (§7.2) | `tenant_id`, `subject_type`, `subject_id`, `round`, `stratum`, `weight_n`, `weight_N`, `policy` (`D_prime`, …), `needs_team`, `function`, `addressee`, `harm_if_missed`, `blind bool`, `labeller_user_id`, `labelled_at`<br>**Amended by DE-M1a (2026-12-25)**, EC-9. Four tables, built as `specs/019-de-m1a-labelling/data-model.md` says: `label_rounds` (with `policy`), `label_strata` (N and n once per stratum and week), `label_samples` (the subject, its stratum and the ids shown) and `decision_labels`. `kind` replaces `blind`: a `label` is always blind, a `settlement` never. |
| `intent_catalogue` | Tenant configuration, versioned | key, Arabic and English names, `mandatory_escalation`, linked approved answers and workflows, `automation_allowed` |
| `escalation_lexicon_versions` | Platform default plus tenant terms | version, normalised terms, category |
| `workflow_definitions` (AO versions), `workflow_runs`, `workflow_run_events` (AO), `tool_calls` (AO, no payloads) | DE-M7 | — |

**The run key (DED-24).**
- `context_fingerprint` = SHA-256 of (context spec version ‖ the ordered `(message id, text version)` pairs ‖ the
  facts used ‖ under `tg_ctx_v1c`, the context card's version id).
- `UNIQUE (tenant_id, subject_type, subject_id, context_fingerprint, decision_kind, prompt_sha256,
  decision_policy_version)`. The same context replayed is a no-op; a changed context is a new run.
- **Only the current run acts.** The actor takes the subject's lock (`attention:chat:{id}` for groups, as today),
  re-reads `decision_current`, and applies only if its run is still current; otherwise it records `superseded`.
- **Legacy subjects.** Telegram tables have no `tenant_id` until PF-M7, so `decision_runs` and `decision_labels` carry
  `tenant_id = 1` and plain subject ids with no foreign key (a documented legacy bridge in the conformance test).

**The outcome figure (C11 generalised).** A view `decision_outcomes` joins each run to its human outcome:
- groups: replied, dismissed with a reason, expired, or opened by hand from "Not opened by the model";
- DMs: an agent replied, accepted, edited or ignored the suggestion, or the customer asked for a person.

It reports a decision × outcome × era table, **in counts only**: no averages, no composite scores. Outcomes are
evaluation signals, never labels (DED-26).

---

## 9. Evaluation: four arms × four opening policies

| Arm | What runs |
|---|---|
| 1 | Rule set v1 alone, as live (= OP0) |
| 2 | AI alone: the message, no context (a D′ wording) |
| 3 | AI + context (`tg_ctx_v1`) |
| 4s | AI + context + the static context card (`tg_ctx_v1c`). Needs KB-M1's card. |
| 4 | AI + context + retrieved knowledge (stage 2). Needs KB-M2. |

**Sampling** (weighted strata; each stratum's weight is N/n, so every figure is an unbiased estimate for the period):

```
eligible bursts in the period (all groups in scope)
 ├─ rules open ────────────────────────────► random sample, stratified by group and week
 │                                            (MO-1 hits and MO-4 hits form their own strata, to measure each
 │                                             rule's precision; so do other replies to a moderator, which
 │                                             only the model decides under OP3)
 └─ rules decline
     ├─ any arm says HUMAN_ATTENTION ─────► label all          (the model's claimed catches; from DE-M1b on)
     ├─ a moderator replied, no item ─────► label all          (a sampling signal, never a positive by itself)
     ├─ acknowledgement-only replies ─────► sample              (to a moderator, where R1's stoplist won)
     └─ the rest ─────────────────────────► random sample       (misses nobody caught)
```

- **The first round** (100 + 100) has no model output yet, so its rule-declined half comes from the moderator-reply
  strata and the random rest. The "any arm" stratum starts once DE-M1b's arms have run.
- **Amended by DE-M1a (2026-12-25)**, `specs/019-de-m1a-labelling/spec.md` EC-2, EC-3, EC-10 and EC-11, with the exact rules in its `contracts/sampling.md`:
  - one round covers one group, so several groups mean several rounds;
  - each week of the period counts equally, and N and n are stored per stratum and week;
  - "a moderator replied, no item" becomes "a moderator replied directly within 24 hours". It is sampled, not labelled whole, and
    the sampler never reads whether an item existed;
  - acknowledgements to a moderator are a stratum of their own, so DE-M1b can leave them out.
- **Fixed from the first version:** its "targeted" rule-declined sample (question marks, interrogatives) was empty by
  construction, because the rules open on exactly those.

**Measured per arm and policy**
- Precision, recall, workload (items per week), misses per week, dangerous misses (§7.3).
- Each must-open rule's own precision (MO-1, MO-4).
- Not-assessable bursts per week (§6.2).
- **Visibility latency** per policy (§7.5).
- Latency p50/p95 of the model call and of enqueue → stored, CPU-seconds per day, tokens in and out, lane occupancy.
- Wilson intervals for proportions; bootstrap intervals for differences between arms and policies.

**`make eval-decisions ARM=… POLICY=… SET=…`**
- Read-only.
- With the fake provider it is reproducible bit for bit (a test).
- Real numbers come from the VPS in an approved window, after PF-M2.

**Freeze protocol** (reused from TG-M5.2):
- at most 2 tuning rounds on a tuning set;
- the frozen file is SHA-pinned;
- validation on a held-out set;
- a stop condition if the gates fail, recorded as TG-M5.2 and TG-M5.3 did.

**DM evaluation** (DE-M5, after the pilot), on a labelled sample of conversations:
- intent accuracy;
- **mandatory-escalation recall**: 100% on the lexicon test set; model misses on the rest reported;
- `KNOWLEDGE_REPLY` precision (Wilson lower bound);
- in advisory: acceptance, edit and ignore rates.

---

## 10. Direct-message support

### 10.1 Assist (DE-M5)

A suggestion card in the conversation view shows:
- the intent;
- a suggested priority (and a team once teams exist, CM-M7);
- suggested articles or an approved answer (knowledge plan);
- a "no reply needed" hint;
- a mandatory-escalation banner.

Agents accept, edit or ignore, and those are recorded as outcomes. **No customer-visible change.**

### 10.2 Approved automatic replies (DE-M6)

- **What may be sent:**
  - fixed tenant texts per language: acknowledgement ("received; a colleague will reply"), handoff notice;
  - **verbatim** approved answers per intent.
  - Greeting and away messages are already sent deterministically by communication from the pilot on (OCD-19);
    this engine never repeats them.
- **Activation:** each intent is activated separately, only with an `active` era carrying its gate evidence.
- **Every automated message carries:**
  - an approved disclosure line in Arabic or English;
  - a human escape: "agent", "موظف" or "بشري" hands off at once (MO-2).
- **Limits:** at most one automated reply per customer message, and at most 2 automated replies in a row before a
  human is required (❓).
- Every send passes policy rule P13 and every other P rule.

### 10.3 Workflows (DE-M7)

- **Steps:**
  - `ask`: an approved text, plus a slot validated by an enum or regex;
  - `tool`: a read-only allowlisted call;
  - `branch`: deterministic;
  - `reply`: approved text with slots filled in;
  - `handoff`;
  - `end`.
- **Example, certificate status:** ask for the registered email → validate → verify ownership through a one-time
  code flow → look up the certificate status → reply with the approved text → end.
- **Guarantees:**
  - a human can take over at any step;
  - a timeout hands off;
  - a definition is immutable once approved.
- Workflow slots are a data class (90 days, approved 2026-12-10; multi-tenant plan §10.1 row 9), registered with the retention engine in DE-M7
  (R-11).

### 10.4 Handoff (DED-16)

- The agent sees a structured card: intent, slots, reason codes, the workflow step and evidence ids.
- The customer gets the approved notice.
- Business hours apply.
- On Messenger, our app is the routing default (OCD-14).

### 10.5 Business tools (PD-12)

- `app/providers/injazedu_api` is a **read-only** client of an authenticated API that **the InjazEdu team builds**:
  Sanctum personal access token, HMAC signature, `Idempotency-Key`, per the core plan §7.
- **Never MySQL.**
- Accounts are linked through a one-time code flow. **A phone match alone is never proof of identity.**
- Only minimal status facts are kept in the workflow run, purged per PF-M6b.

### 10.6 Grounded generated answers (DE-M8, gated)

- Generated only from **customer-visible approved evidence**, with citations.
- Subject to the answerability gate and a human-labelled faithfulness evaluation.
- First as drafts for agents. Automatic later, and only for narrow intents after gates.
- May need a GPU (master §8.4).

---

## 11. Safety, security, compliance and capacity

- **Prompt injection:**
  - member and customer text is data inside the user message, delimited;
  - instructions live only in the SHA-pinned system message;
  - outputs are strict enums;
  - no tool or action is chosen from free text; slot values are validated;
  - **there are no write tools in v1**.
- **Privacy:**
  - every context member is redacted (ISS-36);
  - roles, never identities (R-10);
  - no text in `decision_runs` or logs (check 4 extended to intelligence);
  - labels carry ids only; evaluation text lives in redacted sets outside the repository.
- **Automation abuse:** per-conversation limits, the escalation lexicon, the human escape, disclosure.
- **Meta compliance:** DED-19. Calibration labels are evaluation data, not training data. No fine-tuning is
  planned.
- **Capacity:**
  - AI-primary means **every eligible burst** is assessed, not just rule-opened ones, plus re-assessments on new
    members and at burst close. No volume is assumed: PF-M2 reports the ceiling (master §8.3),
    and the workload inputs are deferred (master §8.5);
  - queue priorities (§5);
  - budgets in master §8.3;
  - DE-M1b-A5 and DE-M2-A4 measure the real cost;
  - live moderation's p95 must stay ≤ 9.4 s (ISS-18);
  - **quality may force a GPU before speed does:** the only attention wording ever qualified ran on e4b, which this
    host cannot hold (§1). That is master §8.4's quality trigger, and it stays measurement-driven.

---

## 12. Supersession against the hybrid review

| Item in `tg-attention-rule-ai-hybrid-review.md` | Status here |
|---|---|
| §0: AE2 excludes rule-opened messages | **Applies.** AE2 is lifted for the new instruction only, in DE-M2, with a dated amendment. `attention_v1`'s history is unchanged. |
| The filter role as the end state | **Superseded** by AI-primary (OP3) as the target (DED-20). The filter is OP2, one evidence-selected step. |
| Policy D′ | **Applies**: the labels and `decide_tg_v1` |
| R2: never show `attention_v1` | **Applies** |
| Phase A: blind human baseline and labelling | **Becomes DE-M0**, with the DE-M1a page |
| Phase B: measure candidates on rule-opened text | **Generalised** into DE-M1b's four arms × OP0–OP3, on rule-opened *and* rule-declined bursts |
| Phase C: filter instruction, blind shadow, lift AE2, C11 | **Becomes DE-M2, with context, on every eligible burst.** This supersedes N7 ("no burst input") and the per-message reading for the new instruction, unless arm 2 beats arm 3. |
| Phase D: display (D-1…D-5) | **Becomes DE-M3**, plus "the model would open". D-3's dated setting is replaced by `rollout_eras`. |
| Phase E: "parked by the model" | **Superseded.** No parked state: under OP2/OP3 a burst is not opened and is listed (DED-14). The N6 and queue amendments for parking are dropped. |
| Phase R: rule-set v2 | **Stays independent** in the TG track |
| "Uncertain is derived" | **Applies** (DED-06), now as an action gate (DED-23) |
| D-1, D-2, D-4, D-5 | **Apply.** D-3 via eras. |
| C11 | **Generalised**: decision × outcome × era (§8) |
| F-1…F-3 | **Apply**, generalised to both rule outcomes and to the four targets (§7.3) |
| F-2's "strong positive" (a direct reply, or kept and answered) | **Superseded** by label-confirmed positives (DED-26). Outcomes choose what is labelled. |
| §5.2 item-level reading | Becomes a view over `decision_runs` per item |
| §6 "no DDL for phases A–D" | **Superseded.** `decision_runs`, `rollout_eras` and `decision_labels` are new tables; DE-M4 adds `attention_items.decision_run_id`. The other attention tables stay untouched. |
| R1–R12 | Carried. R11 is closed by eras. |
| §14 Q1: who labels, how many | **Decided 2026-12-08:** you and the moderation team; first round 100 + 100 (G9) |
| Q2: F-1/F-2 thresholds | **Decided 2026-12-08** as §7.3's gates and targets (revisited after the first evaluation) |
| Q3: what is a strong positive | **Answered:** a label-confirmed positive (DED-26) |
| Q4: measure the stopped V2 candidates | Proposed: include them as arm-2 variants in DE-M1b if cheap |
| Q5: a new frozen version under D′, D7 as is | Proposed: yes, through its own approval in DE-M2 |
| Q6: how to record the display era | **Answered:** `rollout_eras` in the database |
| Q7: where to show the reading | Proposed: the queue first (DE-M3) |
| Q8: multi-message items | Proposed: shown, with "several askers" as an uncertainty reason |
| Q9: `offering` on a rule item | Proposed: `HUMAN_ATTENTION`, reading "check the classification"; never left unopened |
| Q10: Phase R now | Your decision; independent of this plan |

---

## 13. Milestones

### DE-M0 — Ground truth (operator, starts now)

**Operator**
- **DE-M0-O1** Keep reasoned dismissals going whenever the queue is in use ("Member discussion" and the others).
  They are outcome signals for the strata, not labels.
- **DE-M0-O2** Name the labellers from the moderation team, and agree how many bursts each can label per week.
- **DE-M0-O3** Approve the labelling guide and the `harm_if_missed` definition (G16). *Done 2026-12-25.*
- **DE-M0-O4** Once DE-M1a is live, label the first round: 100 rule-opened and 100 rule-declined bursts, with 20 of
  each double-labelled, and adjudicate the disagreements.

**Engineering**
- **DE-M0-E1** The labelling guide under D′, with worked examples (Appendix A) and the dangerous-miss definition
  (documentation only).

**Acceptance**
- **DE-M0-A1** The guide and the definition are approved.
- **DE-M0-A2** The first round is complete, with per-stratum counts and the agreement count reported.

### DE-M1a — Labelling page and sampler (early, timeboxed)

> **Status (2026-12-25):** live in production (`75e8d1b`), as `specs/019-de-m1a-labelling/`, revision `0018`. E1–E5 are done. The
> guide and G16 are approved. The first round (DE-M0-O2, O4) is postponed by the operator: the WhatsApp work comes first.

**Needs:** PF-M3 (`tenant_id` conventions). **Timing:** before CM-M1, **timeboxed** (proposed ≤ 5 working days).
If it would take longer, or would delay a pilot milestone, it pauses and resumes after CM-M4 starts (your
decision 4).

**Engineering**
- **DE-M1a-E1** `decision_labels` (AO, REVOKE; the legacy-bridge note in §8).
- **DE-M1a-E2** The read-only sampler: eligible bursts of the last 28 days, built with TG-M3's burst definition,
  split into §9's strata, with N and n stored per stratum.
- **DE-M1a-E3** A labelling page in `/admin` for linked accounts: one burst at a time, its reply context and up to
  5 earlier messages, blind to item, outcome and model; bilingual; `dir="auto"` per field.
  **Amended by DE-M1a (2026-12-25)**, EC-6: for holders of the permission "Label messages", not for linked accounts. Rounds have their own permission,
  "Manage label rounds", and a feature switch, "Labelling".
- **DE-M1a-E4** Double-labelling and adjudication.
- **DE-M1a-E5** An export of label counts per stratum (no text).

**Operator**
- **DE-M1a-O1** Approve the page, then start the first round (DE-M0-O4).

**Acceptance**
- **DE-M1a-A1** The page never shows whether an item existed, who answered or any model output (test).
- **DE-M1a-A2** Labels hold no text (schema test); UPDATE and DELETE are refused (privilege test).
- **DE-M1a-A3** Strata and weights reproduce exactly from the stored N and n (test).
- **DE-M1a-A4** Moderation's screens, figures and behaviour are unchanged (figure snapshot; C-2).
- **DE-M1a-A5** Translation coverage passes; no average or composite anywhere.

**Rollback.** Hide the page; the table is additive.

### DE-M1b — Contracts, context builder and the evaluation harness

**Needs:** DE-M1a and DE-M0's first round, PF-M3, and PF-M2 for real-model numbers. Arm 4s needs KB-M1's context
card; arm 4 needs KB-M2.

**Engineering**
- **DE-M1b-E1** The decision taxonomy contract, `must_open_v1`, `engine_eligibility_v1` and the assessment schemas.
- **DE-M1b-E2** The pure decision and action policies, with the uncertainty invariant tested exhaustively (DED-23).
- **DE-M1b-E3** The ports, and moderation's `ContextSource` (`tg_ctx_v1`, `tg_ctx_v1c`).
- **DE-M1b-E4** `decision_runs` with the run key, `decision_current`, and the superseded rule (DED-24).
- **DE-M1b-E5** `make eval-decisions` for four arms × OP0–OP3 and its report (§9), including visibility latency
  from run times.
- **DE-M1b-E6** Candidate instructions (not frozen).
- **DE-M1b-E7** `model_run_id` linkage (ISS-13).
- **DE-M1b-E8** Redaction of every context member (ISS-36).
- **DE-M1b-E9** The R-10 amendment, for new instructions only.
- **DE-M1b-E10** `scripts/check.sh` rules for intelligence.

**Operator**
- **DE-M1b-O1** Approve the taxonomy, the must-open list (G18) and the policies.
- **DE-M1b-O2** Approve an evaluation window on the VPS.
- **DE-M1b-O3** Review the report and revisit the targets (your decision 2).

**Acceptance**
- **DE-M1b-A1** The report is reproducible from pinned versions and SHAs: identical with the fake provider (test).
- **DE-M1b-A2** Planted PII in any context member never reaches the request (test).
- **DE-M1b-A3** No identity (user id, username, name, chat title) appears in any request (test).
- **DE-M1b-A4** Arms 1–3 (and 4s, 4 when available) are reported under OP0–OP3 on both rule outcomes, with
  intervals, against §7.3's targets.
- **DE-M1b-A5** CPU-seconds, model latency and enqueue → stored latency per arm are measured on the VPS.
- **DE-M1b-A6** Nothing is dispatched live; existing behaviour and figures are unchanged.
- **DE-M1b-A7** The invariant test covers every combination; a replayed context creates no second run.

**Rollback.** Nothing is live.

### DE-M2 — Telegram blind shadow on every eligible burst

**Needs:** DE-M1b, with gate 1 met for at least one policy.

**Engineering**
- **DE-M2-E1** Freeze `decide_tg_v1` through the protocol (§9).
- **DE-M2-E2** Lift AE2 for it, with the dated amendments (master §11).
- **DE-M2-E3** Live `assess_tg_shadow` on **every eligible burst** in scope, with re-assessment triggers. Recorded,
  never displayed. The rule-declined sample is mandatory: the weekly strata of §9 are labelled.
- **DE-M2-E4** `rollout_eras`, `set_rollout_mode` and an operator-only mode page.
- **DE-M2-E5** `make shadow-report`: gate-2 progress, the outcome figure, and each policy's would-be workload and
  visibility latency.

**Operator**
- **DE-M2-O1** Approve the freeze.
- **DE-M2-O2** Approve the AE2 amendment.
- **DE-M2-O3** Switch the mode to `shadow`.
- **DE-M2-O4** Label the weekly strata and hand-review every disagreement, while the text is kept (multi-tenant
  §10.2).

**Acceptance**
- **DE-M2-A1** No existing screen, figure or bot behaviour changes (figure snapshot; C-2).
- **DE-M2-A2** Every eligible burst in scope gets a run, or a recorded failure, with enqueue → stored p95 ≤ 30 s.
- **DE-M2-A3** Gate-2 progress is reported weekly, per group.
- **DE-M2-A4** Live classification p95 stays ≤ 9.4 s and its queue wait p95 ≤ 10 s during the shadow (ISS-18).
- **DE-M2-A5** Every mode change is an era row with actor and time (ISS-42).
- **DE-M2-A6** Would-be visibility latency is reported per policy, as the input to G17.

**Rollback.** Mode `off`.

### DE-M3 — Telegram advisory display

**Needs:** DE-M2, with gate 2 met for the cell.

**Engineering**
- **DE-M3-E1** A display-only column in the Live Attention Queue, per D-1, D-2, D-4 and D-5, shown only in the
  `advisory` era.
- **DE-M3-E2** **"The model would open"**: a read-only list of rule-declined bursts the model reads as
  `HUMAN_ATTENTION`, each with the existing open-by-hand action.
- **DE-M3-E3** The outcome figure page.
- **DE-M3-E4** The bilingual wording, with no percentages.

**Operator**
- **DE-M3-O1** Approve the wording.
- **DE-M3-O2** Switch to `advisory`.
- **DE-M3-O3** Brief the moderators.
- **DE-M3-O4** Keep reasoned dismissals going.

**Acceptance**
- **DE-M3-A1** D-1…D-5 tests pass. The column never filters, sorts, hides or pre-selects.
- **DE-M3-A2** Translation coverage passes; no average or composite anywhere.
- **DE-M3-A3** The outcome figure is reported per era.
- **DE-M3-A4** Gate 3 is monitored: no rise in dangerous disagreements; the override rate and opens-by-hand from
  "the model would open" are reported.

**Rollback.** Mode `shadow`.

### DE-M4 — Telegram: an opening policy per group (gated, not assumed)

**Needs:** DE-M3, gates 1–3 met for the chosen policy in that group, and **your explicit decision** per group.

**Engineering**
- **DE-M4-E1** Moderation's `ActionSink` for OP1, OP2 and OP3, through `open_item`, with `attention_items.decision_run_id`
  and the wider `ck_attention_ai_link` (an expand-only revision; dated amendments to TG-M5.1's O1 and TG-M5.3's data
  model, master §11).
- **DE-M4-E2** **"Not opened by the model"**: a listable view of bursts the rules would have opened and the active
  policy did not, with the existing open-by-hand action. Nothing is closed or expired by the model.
- **DE-M4-E3** The audit sample and the automatic fallback to `advisory` (§7.6).
- **DE-M4-E4** Figures per rollout era (C-2 as amended).

**Operator**
- **DE-M4-O1** Decide per group, and set the deadline D (G17).
- **DE-M4-O2** Label the weekly audit sample with the moderation team.

**Acceptance**
- **DE-M4-A1** 0 confirmed dangerous misses in the audit samples over the agreed period.
- **DE-M4-A2** Every burst the policy did not open is listable and can be opened by hand.
- **DE-M4-A3** Rollback by era takes effect within 1 minute.
- **DE-M4-A4** FRT figures are computed exactly as before; visibility latency per policy is reported.
- **DE-M4-A5** The workload and precision targets hold in the first 4 weeks, per group.

**Rollback.** Mode `advisory`, which restores OP0 for the group at once. Nothing needs restoring: no burst was closed.

### DE-M5 — Support assist in the inbox

**Needs:** CM-M4, KB-M3 and DE-M1b.

**Engineering**
- **DE-M5-E1** `dm_ctx_v1` and communication's ports.
- **DE-M5-E2** The `decide_dm_v1` candidate, frozen after a shadow cycle on pilot conversations.
- **DE-M5-E3** The intent catalogue and the escalation lexicon v1 (MO-3), with MO-2's keywords.
- **DE-M5-E4** Shadow, then advisory: the suggestion card (§10.1).

**Operator**
- **DE-M5-O1** Draft the intent catalogue.
- **DE-M5-O2** Approve the lexicon and the human-request keywords.
- **DE-M5-O3** Label a pilot sample.
- **DE-M5-O4** Switch the modes.

**Acceptance**
- **DE-M5-A1** In shadow, every inbound DM in scope gets a run, or a recorded failure, within p95 ≤ 20 s.
- **DE-M5-A2** Lexicon recall is 100% on its test set.
- **DE-M5-A3** In advisory, acceptance, edit and ignore rates are reported per intent.
- **DE-M5-A4** No customer-visible send (test).
- **DE-M5-A5** Live moderation p95 is unaffected (ISS-18).

**Rollback.** Mode change.

### DE-M6 — Approved automatic replies

**Needs:** DE-M5.

**Engineering**
- **DE-M6-E1** `AUTO_REPLY` texts and verbatim approved answers per intent (§10.2).
- **DE-M6-E2** The disclosure line, the human escape and the limits.
- **DE-M6-E3** Activation per intent, with gate evidence in the era.

**Operator**
- **DE-M6-O1** Approve the texts and the disclosure wording.
- **DE-M6-O2** Choose the targets (G10).
- **DE-M6-O3** Activate per intent.
- **DE-M6-O4** Review the weekly audit.

**Acceptance**
- **DE-M6-A1** Every automated send passes the policy engine with disclosure and a human escape (tests).
- **DE-M6-A2** The gate evidence is recorded in the era row.
- **DE-M6-A3** Complaints, refunds, legal and safety messages are never auto-answered (test plus a live audit).
- **DE-M6-A4** "موظف" or "agent" hands off within one message.
- **DE-M6-A5** Rollback per intent takes effect within 1 minute.
- **DE-M6-A6** No automated reply duplicates a greeting or away message already sent (test).

**Rollback.** Mode `advisory` for that intent.

### DE-M7 — Workflows and InjazEdu tools

**Needs:** DE-M6, and the InjazEdu team's API.

**Engineering**
- **DE-M7-E1** The workflow engine and its tables, with workflow slots registered as a retention class (90 days,
  approved 2026-12-10; R-11).
- **DE-M7-E2** `app/providers/injazedu_api` (read-only).
- **DE-M7-E3** The code-flow account linking.
- **DE-M7-E4** Two or three first workflows.

**Operator**
- **DE-M7-O1** Ask the InjazEdu team for the read-only API (core plan §7).
- **DE-M7-O2** Approve the workflows.
- **DE-M7-O3** Activate them.

**Acceptance**
- **DE-M7-A1** A workflow runs end to end on a fake API.
- **DE-M7-A2** Tool calls are read-only (allowlist test), time-bounded and logged without payloads.
- **DE-M7-A3** Linking requires the code flow.
- **DE-M7-A4** A human can take over at every step.
- **DE-M7-A5** An approved definition is immutable.
- **DE-M7-A6** Slots older than their period are purged (test).

**Rollback.** Mode change; the workflows are disabled.

### DE-M8 — Grounded generated answers (gated)

**Needs:** DE-M7, the gates, and possibly a GPU host.

**Engineering**
- **DE-M8-E1** Generation from approved evidence, with citations; drafts for agents first.
- **DE-M8-E2** Faithfulness evaluation.

**Operator**
- **DE-M8-O1** Label the faithfulness set.
- **DE-M8-O2** Decide on activation.
- **DE-M8-O3** Decide on GPU hosting (Q3).

**Acceptance**
- Set at the time, at minimum:
  - citation coverage 100%;
  - faithfulness and answerability against approved targets;
  - your decision.

### Constitution Check

| Milestone | 1. High-risk behaviour tested · exempt | 2. Database tests | 3. `injazedu/` | 4. Git | 5. Traceable |
|---|---|---|---|---|---|
| DE-M0 | None (operator) · docs exempt | None | No | Operator | §13 DE-M0 |
| DE-M1a | Blindness of the page, labels without text, REVOKE, strata and weights, figure snapshot | `injaz_ai_test` (`DatabaseTransactions` for PHP; the Python guard) | No | Operator | §13 DE-M1a; its own spec |
| DE-M1b | Policies (pure), the uncertainty invariant, the run key, redaction, no identities, reproducibility, harness arithmetic | `injaz_ai_test`; model scripted (fake provider) | No | Operator | §13 DE-M1b; its own spec |
| DE-M2 | Shadow dispatch, re-assessment, the AE2 lift, eras, figure snapshot, priority | `injaz_ai_test` | No | Operator | §13 DE-M2 |
| DE-M3 | D-1…D-5, "the model would open", wording, translation | `injaz_ai_test` (`DatabaseTransactions`) | No | Operator | §13 DE-M3 |
| DE-M4 | OP1–OP3 opening, "not opened" listing, open by hand, audit fallback, the revision's upgrade and downgrade | `injaz_ai_test` | No | Operator | §13 DE-M4 |
| DE-M5 | DM policy, lexicon, no-send | `injaz_ai_test` | No | Operator | §13 DE-M5 |
| DE-M6 | Disclosure, escape, limits, per-intent rollback, no duplicate greeting | `injaz_ai_test` | No | Operator | §13 DE-M6 |
| DE-M7 | Read-only tools, linking, takeover, immutability, slot purge | `injaz_ai_test`; fake API | No (the InjazEdu API is built by its own team) | Operator | §13 DE-M7 |
| DE-M8 | Citation and faithfulness checks | `injaz_ai_test` | No | Operator | §13 DE-M8 |

---

## 14. Deployment, migration and rollback

- Every capability ships with its mode `off`. Turning it on is an era row (R-9, DED-12).
- Instructions are new files with new versions and SHA pins. **No existing instruction is ever edited.**
  `classify_v1`, `classify_v2` and `attention_v1` stay as they are.
- The schema is expand-only. The attention, classification and incident tables are untouched until DE-M4, which adds
  one nullable column and widens one check; the new tables are additive.
- Existing figures are identical throughout DE-M1a…DE-M3. DE-M3 adds a separate column, list and page. From DE-M4,
  a group's figures are reported per era (C-2 as amended).
- **Rollback** at every stage is a lower mode, effective within one evaluation cycle (≤ 1 minute). Code rollback is
  the previous image.

## 15. Operator actions

| When | Action | Ref |
|---|---|---|
| Now | Keep reasoned dismissals going; name the labellers; approve the guide and the dangerous-miss definition | DE-M0-O1…O3, G16 |
| DE-M1a | Approve the page; label the first round (100 + 100) with the moderation team | DE-M1a-O1, DE-M0-O4 |
| DE-M1b | Approve the taxonomy, the must-open list and the policies; an evaluation window; review the report; revisit the targets | DE-M1b-O1…O3, G18 |
| DE-M2 | Approve the freeze and the AE2 amendment; switch to shadow; weekly labels and disagreement review | DE-M2-O1…O4 |
| DE-M3 | Approve the wording; switch to advisory; brief the moderators | DE-M3-O1…O4 |
| DE-M4 | Decide per group; set the deadline D; label the weekly audit | DE-M4-O1, O2, G17 |
| DE-M5 | Intent catalogue; lexicon; pilot labels; modes | DE-M5-O1…O4 |
| DE-M6 | Texts, disclosure, targets (G10), activation per intent, audit | DE-M6-O1…O4 |
| DE-M7 | Request the InjazEdu API; approve and activate workflows | DE-M7-O1…O3 |
| DE-M8 | Faithfulness labels; activation; GPU hosting | DE-M8-O1…O3 |

## 16. Risks, alternatives, limitations and open decisions

| Risk or trade-off | Control |
|---|---|
| e2b never reaches OP3's targets | The evidence picks OP2 or OP1 per group, or a bigger model on a GPU (the quality trigger, master §8.4) |
| A real request is hidden under OP2 or OP3 | MO-1 and MO-4, the U → R fallback, "Not opened by the model" with open by hand, the weekly audit; one confirmed dangerous miss drops the group to advisory |
| Items become visible later, after the decision | First-response time is unchanged (§1); visibility latency is measured and bounded by D, which you set from measurements (G17) |
| Labelling load on a small team | Disagreement and moderator-reply strata concentrate positives; the first round measures base rates before sizing more; the page |
| Text purged before it is labelled | Option C keeps the text (multi-tenant §10.2); redacted evaluation sets |
| Low volume makes gate 2 slow (hybrid R12) | The gate is on count, not a date; the period is reported |
| Automation bias once advice is visible | Blind era first; no pre-selected action; gate 3 |
| CPU contention slows moderation | Priorities; budgets; DE-M2-A4; PF-M2-B6; GPU triggers |
| Figures change meaning when the opener changes | Figures per era; O1 attribution kept |
| Prompt injection | Enums only; no write tools; redaction |
| Meta policy on AI | DED-19; scoped positioning; counsel on §4.7 |
| The InjazEdu API is late | DE-M7 waits; DE-M5/M6 do not depend on it |

**Alternatives considered**
- **Filter only (OP2 as the end):** safer, but it cannot catch the requests the rules miss.
- **Rule set v2 (phase R):** cheap and independent, but it cannot fix noise that is about meaning.
- **A small local classifier in front of the LLM:** only if PF-M2 shows the CPU cannot assess every eligible burst.
  It would never be trained on WhatsApp data (§4.7).
- **A GPU now:** not justified until a quality or capacity trigger fires (master §8.4).

**Limitations**
- English and Arabic only.
- Bare media is not assessable (no vision or speech model).
- No learning from outcomes without a new era.
- Calibration is valid only for its cell.

**Open decisions**
- G10: DM targets per automated decision.
- G11: how long the blind period lasts.
- G16: the dangerous-miss definition. *Decided 2026-12-25:* the labelling guide §4.
- G17: the decision deadline D.
- G18: the must-open list.
- The intent catalogue.
- The disclosure text.
- The limit on consecutive automated replies.

---

## Appendix A — Worked examples

Made-up text. Rule results were checked by running `evaluate` locally on 2026-12-08, and G7–G8 on 2026-12-10 (no database); the model's
readings are illustrative.

| | Message | Rule set v1 | Expected reading | OP0 (today) | OP3 (target) |
|---|---|---|---|---|---|
| G1 | هل في أحد جرب دورة إكسل في معهد ثاني؟ ("Has anyone tried an Excel course at another institute?") | opens (`؟`, هل) | asking · outside institution | opens (noise) | not opened, listed |
| G2 | متى يبدأ التسجيل في الدفعة الجديدة؟ ("When does registration for the new cohort open?") | opens | asking · the team | opens | opens |
| G3 | الشهادة حقتي فيها خطأ في الاسم ("My certificate has a mistake in my name") | declines | informing · the team | **missed** | opens |
| G4 | شكراً للجميع 🌹 ("Thanks, everyone"), not on the stoplist as a whole | declines | social | — | no action |
| G5 | A member mentions a moderator by name | opens | — | opens | opens (MO-1) |
| G6 | The model is down during G2 | opens | — | opens | opens (U → R) |
| G7 | A member replies to a moderator's answer to them: ما زال لا يعمل ("It still doesn't work") | opens (reply to a moderator) | asking · the team | opens | opens (MO-4) |
| G8 | A member replies to a moderator's announcement: مبروك للجميع ("Congratulations, everyone") | opens (reply to a moderator) | social | opens (noise) | not MO-4; the model decides: no action |
| D1 | كم رسوم دبلوم المحاسبة؟ ("What are the accounting diploma fees?") | — | fees · complete → an approved answer found | — | suggested; sent verbatim only from DE-M6, after its gates |
| D2 | أبغى استرجاع المبلغ ("I want a refund") | — | MO-3: refund | — | a human, priority, never automated |
| D3 | تمام شكراً ("OK, thanks"), after an answer | — | thanks | — | "no reply needed" hint |
| D4 | A voice note | not assessable | — | — | a human |
| D5 | The model is down | — | — | — | a human |

## Appendix B — Sources

**Repository** (✅ checked 2026-12-08)
- `docs/plan/telegram/tg-attention-rule-ai-hybrid-review.md` (§0, §1, §5.3, §7, §8, §9, §12, §14)
- `docs/plan/telegram/tg-m5-3-attention-v2-addendum.md`
- `specs/008-tg-m5-ai-classification/` (research §0)
- `specs/009-tg-m5-1-ai-attention/contracts/attention-opening.md` (O1)
- `specs/011-tg-m5-3-attention-judgement/` (spec, contracts)
- `apps/ai-api/app/domain/moderation/`, `apps/ai-api/app/application/moderation/attention.py`
- `apps/ai-api/alembic/versions/0005_moderation_attention.py`, `0008_moderation_attention_judgement.py`
- `apps/ai-control/app/Filament/Pages/LiveAttentionQueue.php`
- `docs/runbooks/production-deployment.md` §8
- `docs/plan/telegram/telegram-moderation-intelligence.md` §19.2 (D-TG-11)
- `docs/plan/core/final-injazedu-local-ai-code-agent-implementation-plan.md` §7

**External** (checked 2026-12-06/07)
- whatsapp.com/legal/business-solution-terms (§4.7)
- business.whatsapp.com/policy
- developers.facebook.com/docs/messenger-platform/policy/policy-overview

**Methods**
- Wilson score interval: Wilson (1927).
- Rule of three: Hanley and Lippman-Hand (1983).
