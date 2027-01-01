# Omnichannel communication and the unified inbox

**Date**: 2026-12-07 · **Revised**: 2026-12-10, with your decisions of 2026-12-08, and your clarifications, retention approval and
final decisions of 2026-12-10 (master plan §4.2–§4.5) · **Status**:
planning only. Nothing is implemented. · **Part of**: the planning package led by
[`../platform/intelligence-platform-master-plan.md`](../platform/intelligence-platform-master-plan.md). Labels, IDs,
the rules R-1…R-12, the compatibility guarantees C-1…C-12 and the issue register ISS-NN are defined there. Tenancy
conventions come from [`../platform/multi-tenant-architecture.md`](../platform/multi-tenant-architecture.md). ·
**Owns**: CM-M0…CM-M9 and decisions OCD-01…OCD-22.

**What changed on 2026-12-08**
- **WhatsApp stays the first delivery priority** (PD-27). After the pilot, Telegram direct messages (CM-M6) go
  before Messenger and Instagram (CM-M5), which wait on App Review.
- **The pilot MVP is trimmed** (PD-23): three roles (owner, admin, agent), no teams, no snooze, no interactive,
  audio or video sends, no mark-read. Teams, supervisor and viewer roles, snooze and phone masking move to CM-M7.
- **Images and documents are sent in the pilot** (CM-M2), alongside text and templates.
- **Fixed greeting and away messages, without AI** (OCD-19, CM-M4).
- **Basic labels stay in the pilot** if they add no significant complexity (OCD-20).
- **Tokens live in server secret files until PF-M4b.** The panel credentials form moved from CM-M2 to PF-M4b.
- **Every data class ships with its purge** (R-11). CM-M4 needs PF-M6a; CM-M8a needs PF-M6b.

**What changed on 2026-12-10** (master plan §4.3)
- **Internal unread tracking stays in the pilot** (OCD-21): each user's own read position, never sent to the
  customer. Read receipts to the provider (mark-read) wait for CM-M7.
- **Conversation history and contacts are kept first:** archived when inactive, soft-deleted rather than removed,
  and anonymised only on a person's verified erasure request (multi-tenant §10.1). No purge of message text, media
  or contacts is planned unless you approve one.
- **Phone numbers visible to the three pilot roles:** confirmed.

**What your retention approval of 2026-12-10 changed** (master plan §4.4)
- **Contacts, conversation history and unread tracking: approved** as kept, archived and soft-deleted.
- **Raw webhook bodies are purged only once processed and preserved** (multi-tenant §10.3). `inbound_events` gains
  `parse_complete`; an unprocessed, failed or partly parsed body is kept and alerted, never purged at 30 days.
- **Sensitive documents** (identity documents, payment receipts) are marked by staff and form their own retention
  class; their periods stay open (OCD-22, CM-M3-E8).

**Final decisions of 2026-12-10; planning closed** (master plan §4.5, PD-29)
- **Sensitive documents:** access is restricted (owner, admin, and the agent the conversation is assigned to; every
  open audited); their periods are deferred to CM-M3, PF-M6a and the legal review; no automatic permanent deletion
  before your approval (OCD-22).

**What your decisions of 2026-12-27 changed** (master plan §4.7; `specs/022-pf-m4b-channels-and-secrets/`)
- **PF-M4b comes before CM-M2.** Numbers, Meta apps, webhook addresses, tokens and app secrets are managed in the panel. No server secret file and no
  registration script.
- **Several organisations:** they may share a Meta app or have their own, with several WhatsApp accounts and numbers each. A second organisation,
  Labbik, follows the pilot and PF-M5.
- **Meta has changed its account model and its webhook rules** (§1.2, last item). CM-M2 is adapted below.

**What your decisions of 2026-12-29 changed** (master plan §4.8; 022 `research.md` §11)
- **InjazEdu's Meta app is its own,** not the platform's. The app for other businesses comes with PF-M9, in a separate Meta business.
- **From CM-M2 on only Meta's own check confirms a WhatsApp account.** CM-M2 also allows a number in one organisation only, and acts when a customer disconnects.
- **The ways to connect are settled:** Embedded Signup version 5, Unified Login for Instagram (G3), Facebook Login for Business for Messenger.

---

## 0. Executive summary

- **The goal:** official channels only — WhatsApp Cloud API first, then Messenger, Instagram and Telegram direct
  messages — landing in **one inbox** the team works in, built in our stack (Q1).
- **The pilot runs on a new, dedicated WhatsApp number**, connected as a direct developer (Q2). That needs no App
  Review and no Tech Provider.
- **The core design:**
  - one append-only raw inbound log, with a dispatcher that re-dispatches anything unprocessed (R-1);
  - idempotent processing on natural keys;
  - an outbox that sends **at most once** and surfaces unknown outcomes instead of retrying them;
  - one **deterministic messaging policy engine** in front of every send: window, templates, consent, opt-out,
    rates, quality, account state;
  - a second Filament panel, `/inbox`.
- **The ban problem is a usage problem, not an API problem.** Your restricted numbers sent bulk broadcasts from the
  Business app (Q4). §11 is a programme that starts now and needs no code: stop unsolicited broadcasts, then consent,
  templates, opt-out and quality guards in the platform.
- **Order** (master plan §13.2):
  1. CM-M0: Meta readiness, operator, now.
  2. CM-M1: messaging foundation, after PF-M1a and PF-M3 (and DE-M1a's timebox).
  3. CM-M2: WhatsApp adapter (text, templates, images, documents), after PF-M4a. CM-M3, the inbox MVP (three
     roles, no teams), runs alongside it.
     *2026-12-27:* PF-M4b comes between PF-M4a and CM-M2.
  4. CM-M4: the pilot, with fixed greeting and away messages. It needs PF-M0 and PF-M6a.
  5. CM-M6: Telegram direct messages, which need no App Review.
  6. CM-M5: Messenger and Instagram, after App Review.
  7. CM-M7: inbox operations: teams, supervisor and viewer roles, snooze, routing, SLAs, analytics.
  8. CM-M8a: notifications and campaigns, right after the pilot (2026-12-31; it was CM-M8, governed broadcasts, at the end). CM-M9: one-time passwords, later.
- **WhatsApp is the first delivery priority, and channel work never waits on AI** (PD-27).

---

## 1. Verified findings

### 1.1 What exists to reuse

| Asset | Status | Evidence | Reuse |
|---|---|---|---|
| Raw-update capture with a natural key and a pending index | **LIVE** (Telegram) | `telegram_updates`, unique `(bot_id, update_id)`: `apps/ai-api/alembic/versions/0003_moderation_ingest.py:38` | The pattern for `inbound_events`. The drain is fixed in PF-M1b (ISS-03). |
| At-most-once delivery, unknown outcomes never retried | **LIVE** (TG-M6 alerts) | `specs/013-tg-m6-alerts/contracts/alerting.md` (V1–V7); the `alerts` claim | The outbox pattern |
| Send calls confined to one module behind a runtime guard | **LIVE** | `apps/ai-api/app/application/moderation/alert_delivery.py`; `apps/ai-api/tests/moderation/ingest/test_no_outbound.py` | One sender module per channel family (R-4) |
| Arabic normaliser and redactor | **LIVE** | `apps/ai-api/app/application/moderation/text.py:63-75, 95-105` | Opt-out keyword matching; redaction before any model |
| Bilingual panel conventions and their tests | **LIVE** | `PanelTranslationCoverageTest`; `dir="auto"` per field | The inbox |
| The panel never calls HTTP | **LIVE**, tested | `PanelModerationGuardsTest`; `test_no_outbound.py` | Kept (R-3) |
| Webhook ingress, media store, vault | **NEW** | — | PF-M4a (ingress, media store; live 2026-12-27), PF-M4b (vault, Meta apps, Channels page) (master plan §14.4) |
| Contacts, conversations, outbox, policy engine, inbox | **NEW** | — | This plan |

### 1.2 External platform facts (official pages, checked 2026-12-06/07; Appendix)

**WhatsApp Cloud API**
- **Pricing:** billed per message since 2025-07-01. Since 2026-10-01, service messages are billed beyond 1,000 free
  per number per month, and a payment method on the account was required by 2026-09-30. Rates vary by country and
  change at quarter starts.
- **The window:** a free-form message is allowed only within **24 hours** of the customer's last message. Outside
  it, only an approved template.
- **Consent:** opt-in is required before business-initiated messages, and opt-outs must be honoured. Automated
  experiences need a clear path to a human. Enforcement can restrict the account or the whole business portfolio.
- **Business Solution Terms §4.7:** no general-purpose AI assistant as the core function, and no use of WhatsApp
  data to train models except fine-tuning for the business's exclusive use. ⚠ Read the exact text with counsel
  before DE-M6.
- **Limits:**
  - business-initiated messaging limits apply **per portfolio**, in tiers of 250 → 2K → 10K → 100K → unlimited
    unique recipients per 24 hours;
  - throughput is 80 messages/s by default, up to 1,000;
  - **pair rate: about 1 message every 6 s to the same user** (error 131056).
- **Access:** a direct developer uses a System User token with three permissions and needs no App Review. A Tech
  Provider needs business verification, App Review and Embedded Signup v4; v2 and v3 were deprecated 2026-10-15.
- **Coexistence** (the Business app and the API on one number) is available only through a Tech Provider or
  Solution Partner's Embedded Signup. It syncs 6 months of history once, disables some app features, and is fixed
  at 20 messages/s. ⚠ Country availability is unverified.
- **Webhooks:**
  - a `hub.*` verification handshake;
  - `X-Hub-Signature-256` = HMAC-SHA256 of the **raw body** with the app secret;
  - retries for up to 7 days, so duplicates happen and order is not guaranteed;
  - payloads up to 3 MB;
  - a valid CA certificate; mutual TLS optional; IP allowlisting discouraged.
- **Identity:** webhooks carry a **business-scoped user id (BSUID)**. The phone number may be absent for users who
  adopted a username. ⚠ The BSUID changes when the user changes their number.
- **Media:** a download URL lives 5 minutes; a media id lives 7 days; documents up to 100 MB. ⚠ Per-type limits are
  checked at CM-M2. `biz_opaque_callback_data` (≤ 512 characters) is echoed in status webhooks.
- **Read again on 2026-12-27** (sources and quotes: 022 `research.md` F91–F104):
  - The WhatsApp Business Account is now called a **Messaging account**: templates, bill and webhook subscription; the WABA ID and `waba_id` stay. Each
    number has a **WhatsApp account** of its own. A number may have several Messaging accounts. Further steps follow in the first halves of 2027 and 2028.
  - A webhook address can be set for the app, an account or a number, but **template and account news always go to the app's own.** One delivery can hold
    several accounts.
  - **Advanced Access (App Review) is needed for accounts of another business,** and not for one's own.
  - Embedded Signup is at version 5 since 2026-10-20.
  - Meta does not say what happens to deliveries signed with a former app secret, and it does not report that a token has become invalid.
- **Read again on 2026-12-28** (sources and quotes: 022 `research.md` F120–F127):
  - A Tech Provider needs Business Verification and App Review. **Access Verification is no longer required.** Embedded Signup version 5 is the latest; 4 still works.
  - Whoever runs another business's own app is most likely its **Service Provider,** and needs a written agreement with it.
  - Meta may suspend a provider's access because of what one of its clients did.
  - WhatsApp data may not train AI, even anonymised, except a model for that business alone. **Never mix the data of organisations** for training or evaluation.

**Messenger**
- A 24-hour window. The `HUMAN_AGENT` tag allows human replies for up to 7 days, after approval.
- Standard Access reaches only people with a role on the app. **App Review is required to reach the public.**
- The webhook must answer 200 quickly. **After about 1 hour of failures Meta disables it** and unsubscribes the app.
- The handover protocol is retired; **Conversation Routing** sets which app handles a Page's conversations.

**Instagram**
- Messaging through **Instagram Login** (`instagram_business_*`) or through **Facebook Login** with a linked Page
  (`instagram_manage_messages`).
- A 24-hour window plus the human-agent tag (7 days). Text up to 1,000 bytes. No groups.
- ⚠ The access level needed for our own account is re-checked at CM-M5.

**Telegram**
- Bot API 10.5 (2026-11-22). Webhooks and `getUpdates` are exclusive per bot. Undelivered updates are kept 24 hours.
- About 30 messages/s overall and 1/s per chat. Files: 20 MB download, 50 MB upload.
- **A bot can message only users who started it.**
- Business bots ("Secretary mode") can reply within 24 hours of the user's last message. ⚠ Premium requirements
  are re-checked at CM-M6.
- **The support bot needs its own token** (PD-05).

**Not verified, and marked where used:**
- the full Messenger tag list;
- the exact `HUMAN_AGENT` approval steps;
- Messenger send rate limits;
- the current WhatsApp error-code list;
- whether in-window utility templates are billed after 2026-10-01;
- interactive message limits;
- typing indicators.

### 1.3 How the restricted numbers are used today (Q4, operator, 2026-12-07)

The WhatsApp Business **app**, by hand, **plus bulk broadcasts**. Broadcasts to people who did not opt in, or who do
not expect them, cause blocks and reports. Blocks and reports are the main input to restrictions. Moving to the API
without changing that behaviour would put the new number at the same risk (ISS-49).

### 1.4 Reference products (feature checklist only, Q1)

| Product | What we take from it | Why not adopt |
|---|---|---|
| Chatwoot (MIT core plus a commercial `enterprise/`) | Inbox, assignment, labels, canned replies, contact panel, reports, Captain AI's suggest/answer split | 4–8 GB RAM against about 5.2 GB free; a second stack; a licensed `enterprise/` blocks resale; a shallower AI and provenance integration |
| Romanh (Arabic CXM, official WhatsApp partner) | An Arabic-first UX; education focus; flows; campaigns | Hosted; OpenAI-based; per-seat pricing; number migration deletes the app account |
| ibots | Shopify-centred multichannel bots | Thin evidence; not our domain |

---

## 2. Scope and non-goals

**In scope**
- The WhatsApp Cloud API, Messenger, Instagram, and Telegram direct messages through a dedicated support bot.
- Contacts and identities; conversations; the outbox; delivery statuses; consent; templates.
- The policy engine; the unified inbox; media; inbox analytics; governed broadcasts (CM-M8).

**The pilot MVP** (PD-23, your decision 6)

| In the pilot (CM-M1…CM-M4) | Deferred (CM-M7 unless noted) |
|---|---|
| Roles owner, admin, agent; every member sees all the tenant's conversations | Teams, team visibility, supervisor and viewer roles |
| Assign and Take; statuses open, pending, resolved | Snooze, routing rules, round-robin, SLAs |
| Sending text, templates, images and documents; internal unread tracking per user (OCD-21) | Interactive messages, audio and video sends, mark-read (read receipts to the customer) |
| Notes, quick replies, read-only templates; basic labels if simple (OCD-20) | Label rules and label analytics |
| Fixed greeting and away messages (OCD-19) | Per-team business hours |
| Phone numbers visible to the three roles (confirmed 2026-12-10) | Masking with an audited reveal |
| ~~Tokens in server secret files; the account's status in the panel~~ *2026-12-27:* everything of a channel in the panel (PF-M4b, before CM-M2) | Embedded Signup (PF-M9) |
| Pilot counts: FRT overall and per agent (CM-M4-A5) | The analytics pages (§8.4) |

**Non-goals**
- Unofficial WhatsApp automation of any kind.
- WhatsApp groups and calls.
- Email, SMS and web chat. They come later, through the same adapter contract.
- Coexistence and Embedded Signup for other businesses (PF-M9).
- Automatic merging of contacts across channels.
- A visual flow builder.
- AI replies. Those belong to the decision engine (DE-M5…DE-M8).

---

## 3. Decisions (OCD)

| ID | Decision | Rejected | Rationale |
|---|---|---|---|
| OCD-01 | Build the inbox in our stack (Q1) | Self-hosted Chatwoot; Chatwoot now, migrate later | Master PD-02 |
| OCD-02 | A **new dedicated number**, direct developer, System User token (Q2) | Migrating a restricted number; coexistence now | A clean reputation; no App Review; coexistence needs a Tech Provider |
| OCD-03 | **One append-only raw inbound log**, `inbound_events`, for every channel: Meta webhooks and the support bot's polls. Deduplicated on `(provider, body_sha256)`. The dispatcher **re-dispatches** from the pending index (R-1). | Processing inside the webhook request; Redis as the record | Commit, then 200; nothing lost when Redis or workers are down |
| OCD-04 | An adapter Protocol (§6): handshake, signature verification, pure parsing to normalised events, `send` returning Accepted, Rejected or Unknown, media fetch, capabilities | A per-channel pipeline | One pipeline; channels added by adapter |
| OCD-05 | `contacts` own `contact_identities` per channel scope: the WhatsApp BSUID (with `wa_id` and phone alongside), a Page-scoped id, an Instagram-scoped id, a Telegram user id per bot. Merging is manual and audited; there is **no automatic cross-channel merge** in v1. | Keying by phone number; automatic merge | Phones can be missing (BSUID) or shared; a wrong merge leaks one person's history to another |
| OCD-06 | A `channel_thread` (identity × account) carries the window facts. `conversations` are episodes: **at most one unresolved per thread** (partial unique index); a new inbound after resolution reopens within a reopen window, or else opens a new one. | One endless conversation per contact | Assignment, FRT and resolution need episodes |
| OCD-07 | Current-state columns plus append-only `conversation_events`. Every transition is an Alembic-owned **SQL function** (R-8), used by PHP and Python. | Logic duplicated in both languages | One definition; no state computed in PHP |
| OCD-08 | **The outbox:** a claim by `UPDATE … RETURNING` gives at-most-once sending. A send is retried only when it provably never left. **An unknown outcome is shown, never retried automatically**, and is correlated later through `biz_opaque_callback_data` or Messenger metadata. Statuses only move forward. | At-least-once with deduplication | WhatsApp has no client-side idempotency key ⚠, so a retry can double-send to a customer |
| OCD-09 | **A pure policy engine** (§7) with a facts loader. Every verdict is recorded in `policy_decisions`, with rule codes. | Checks scattered across features | Meta's rules are mechanical; one place to audit and test |
| OCD-10 | Templates are authored in WhatsApp Manager and **synced in read-only**. | Authoring templates in our panel | Meta's review happens there anyway; less surface |
| OCD-11 | Media is downloaded by a worker **at once**, into the media store (PF-M4a): type and size allowlist, SHA-256. The panel serves it only after an authorisation check, as an attachment. Antivirus scanning is deferred (memory) ❓. | Hot-linking Meta URLs; storing media in Postgres | URLs expire in 5 minutes; backup size |
| OCD-12 | The inbox is a second Filament panel at `/inbox`, refreshed by Livewire polling: 3 s on an open conversation, 10 s on lists, with a measured budget and its own nginx zone. Reverb only when measured necessary.<br>**Amended by PF-M3.1 (2026-12-20)**. The inbox is a group of screens inside `/admin/{organisation}`, not a second panel. `/inbox` in this plan means those screens. | WebSockets from day one | 4 FrankenPHP threads; a small team; measure first (ISS-19, ISS-20) |
| OCD-13 | Each outbound message records its author (user, AI, workflow, broadcast). The `HUMAN_AGENT` tag is used only for human-written replies, once approved. | Tagging every out-of-window reply | Meta policy |
| OCD-14 | Messenger and Instagram: our app is the Conversation Routing default; echoes are captured. Instagram goes through the Messenger Platform when the account is linked to a Page, otherwise through Instagram Login with token refresh (❓ G3).<br>**Amended 2026-12-29** (G3 decided). Instagram connects through **Unified Login**: no Page needed, and the Meta app's own ID and secret. CM-M5 first asks whether that works for an organisation's own account on its own app; if not, the way through a linked Page stays. | Leaving Meta's inbox as the default | One timeline; no conflicting automations |
| OCD-15 | Telegram direct support uses a **separate support bot** with the `/start` gate. A Business connection is ❓ (G4). | Reusing the moderation bot | PD-05; TG-M6's N rules; blast radius |
| OCD-16 | Inbox analytics use counts, medians and percentiles; **never averages or composite scores**. | Averages | Skewed distributions; the existing panel rule |
| OCD-17 | Governed broadcasts come only in CM-M8a (until 2026-12-31: CM-M8). **Bulk sending from the Business app stops now**, as an operator process. | Building campaigns early | ISS-49 |
| OCD-18 | Deterministic opt-out and opt-in keywords in Arabic and English (e.g. "STOP", "إلغاء", "إيقاف", "START"), matched on the normalised text and extendable per tenant. The match is exact or whole-message, never a substring of a sentence. | Model-detected opt-outs | Opt-out must be reliable and explainable<br>**Amended by CM-M1 (2026-12-26)**, `specs/020-cm-m1-messaging-core/` EC-1, EC-2, EC-4 (approved by the operator). "إلغاء" is not a stop word, because customers also write it to cancel a course. A stop blocks everything until the customer writes again; then a person may reply. A start gives back service and utility messages, never marketing. The lists are `keywords_v1`; an organisation's own words come with CM-M3's settings. |
| OCD-19 | **Fixed greeting and away messages, without AI** (your decision 8; added 2026-12-08). Per channel account, owner and admin write one greeting and one away text (`auto_messages`, off by default) and the weekly hours (`away_schedule`). Inbound processing enqueues, in the same transaction: the **greeting** on the first inbound of a new conversation; the **away** text on an inbound outside the hours, at most once per conversation per closed period. Each is an ordinary outbound row (`origin = auto_fixed`, `author_kind = system`) and passes the policy engine (R-4): never after an opt-out, within the pair rate, inside the window. A fixed message never answers a question, never claims to be a person, and is not a first response (FRT counts the first human reply). | AI-written greetings; no automatic messages; the Business app's own greeting and away messages, which the Cloud API does not offer ⚠ | Customers get an immediate acknowledgement and the hours; no model; deterministic and auditable (ISS-55)<br>**Amended by CM-M1 (2026-12-26)**, EC-3. The greeting carries one line that names InjazEdu, says that we may follow up on the request here, and how to stop. That is how a customer is told what Meta asks for, without a consent step. |
| OCD-20 | **Basic labels in the pilot, if simple** (your decision 6; added 2026-12-08): a tenant list (name, colour) edited by owner and admin; any role applies or removes a label on a conversation through `apply_label` / `remove_label`, each writing a `conversation_events` row; a label filter on the list. No label rules, automation or analytics before CM-M7. If CM-M3's estimate shows significant extra work, labels move to CM-M7 with no change elsewhere. | Labels with rules from the start; no labels | Agents mark topics (login, payment) from day one; two tables and two functions |
| OCD-21 | **Internal unread tracking in the pilot** (added 2026-12-10). `conversation_reads` keeps each user's last-read message per conversation, moved forward by `mark_conversation_read` when the user opens it. A conversation is unread for a user while it has an inbound message after that position. It is internal only: no read receipt goes to the provider, so customers see "delivered", not "read", until CM-M7's mark-read. | Provider read receipts in the pilot; one shared read flag per conversation | Your clarification of 2026-12-10; each agent needs their own view of what is new |
| OCD-22 | **Sensitive documents are marked by staff** (added 2026-12-10). An attachment can be marked as an identity document or a payment receipt (`message_attachments.sensitive_kind`) by any pilot role, through `mark_attachment_sensitive`, audited; an admin can clear the mark. Once marked, a document is shown and downloaded only by owners, admins (and supervisors from CM-M7) and the agent the conversation is assigned to; others see a placeholder, and every open is audited (multi-tenant §7.2). Marked files form their own retention class (multi-tenant §10.1 row 7a); its periods are deferred to the implementing milestone and the legal review (G21), and nothing is deleted automatically before your approval. No model classifies documents. | Detection by a model; one media class for everything | Your approval of 2026-12-10 asks for a separate policy. Marking from the pilot's first day means no document received in the pilot is left unmarked. |

---

## 4. Architecture and flows

```
            Meta (WhatsApp/Messenger/IG)                 Telegram (support bot)
                     │ signed POST                              │ getUpdates (own token, own lease)
                     ▼                                          ▼
   nginx hooks host ──► ai-ingress (Postgres only) ──► inbound_events ◄── support-bot poller
                                                          │ (append-only, dedupe, pending index)
                     ai-scheduler dispatcher (1 s) ───────┘ re-dispatch until processed or capped
                                                          ▼
            ai-worker [channel_inbound]  process_inbound_event(tenant?, event_id)
              route (resolve_channel_account) → adapter.parse → apply each normalised event:
                message → identity → thread → conversation → message (unique) → events → media job
                status  → status event (unique) → outbox delivery state (forward only) → usage fact
                template / quality / account → state + operator alert
                         │                                   │
                         ▼                                   ▼
            ai-worker [channel_media]                /inbox (Livewire poll) ── agent acts
            download → media store                    │ SQL functions (assign, note, enqueue reply…)
                                                      ▼
            ai-worker [channel_outbound]  send_outbound(tenant_id, outbound_id)
              claim → facts → policy engine → policy_decisions → adapter.send → Accepted | Rejected | Unknown
```

**Inbound**
1. The ingress commits the raw event and answers 200 (PF-M4a).
2. The dispatcher sends `process_inbound_event` for rows not processed and not dispatched within T. After N attempts
   a row is `failed` with `process_error`, listed, and never marked processed.
3. Routing resolves the tenant and channel account. An unknown account is marked `unroutable`, kept and alerted.
4. The adapter parses the event into normalised events. Each is applied idempotently in the tenant's transaction.
5. **Opt-out check:** a keyword match records the consent change in the same transaction (OCD-18).
6. **Fixed messages** (CM-M4, OCD-19): if the account's greeting or away text is enabled and due, `enqueue_outbound`
   is called in the same transaction, idempotent on `(conversation, kind, period)`. It is sent like any other row.
7. The event is marked processed only after everything applied. `parse_complete` records whether every part of the
   body was a known type that produced its rows; a body with an unknown part is kept by the raw-body purge
   (multi-tenant §10.3).
   **Amended by CM-M1 (2026-12-26)**, EC-6, EC-7. The dispatcher runs every 5 s, not every 1 s, and it finds the organisation (step 3)
   before it hands the work out.
8. From DE-M5, and only if the rollout mode allows, `assess_dm` is enqueued (decision plan §5). It never blocks this
   flow.

**Outbound**
1. The agent's composer calls `enqueue_outbound(...)`. It is idempotent on `client_request_id`, so a double click
   cannot send twice.
2. `send_outbound` claims the row, loads facts, asks the policy engine, records the decision, and calls the adapter
   only on **allow**.
3. A status webhook moves the delivery state forward only.
4. **Unknown** is shown in the timeline: "Delivery not confirmed. Check with the customer before resending." The
   agent may resend, which creates a **new** row. That choice is explicit, audited and never automatic.

**Windows.** The `channel_thread_window` view computes, per provider, whether free-form sending is open and when it
closes. Both PHP (the composer hint) and Python (the policy engine facts) read it. One definition.

**Queues.** `channel_inbound`, `channel_outbound` and `channel_media` run on `ai-worker`. None is model-bound.
Moderation's queues are unchanged.

---

## 5. Data model

**Amended by CM-M1 (2026-12-26)**: the tables as built are in `specs/020-cm-m1-messaging-core/``data-model.md`, and its §9 lists each difference from the table below.

Every table is tenant-owned with composite keys (multi-tenant plan §5), except `inbound_events` (platform-level,
PF-M4-E2, delivered with CM-M1 in the default order) and the global routing key on `channel_accounts`. **AO** marks
append-only by REVOKE (R-7). Trimmed for the pilot on 2026-12-08 (PD-23): what CM-M7 adds is marked, and arrives
expand-only.

| Table | Key columns | Keys and notes |
|---|---|---|
| `channel_accounts` | `provider` (`whatsapp_cloud`/`messenger`/`instagram`/`telegram_bot`), `external_id` (phone_number_id / Page id / IG id / bot id), `waba_id`, `display_name`, `status` (`active`/`paused`/`restricted`/`disconnected`), `sending_enabled` (default **false**), `quality_rating`, `messaging_tier`, `timezone` (default `Asia/Riyadh`) | **Global** unique `(provider, external_id)` (MTD-03). *2026-12-27:* `waba_id` as a text gives way to a link: a WhatsApp account is a row of its own, joined with a Meta app and an access token by a connection (PF-M4b) |
| `channel_credentials` (PF-M4b) | sealed-box rows (multi-tenant plan §9). Until PF-M4b the pilot's token, app secret and verify token are server secret files (master §14.4), and no credential is stored in the database.<br>**Amended 2026-12-27.** PF-M4b comes first, so there are no files. Its tables are designed in 022: Meta apps, WhatsApp accounts, connections, access tokens, webhook addresses, secrets. | AO; the value is erased once it is over |
| `contacts` | `display_name`, `locale`, `merged_into_id`, `archived_at`, `deleted_at`, `deleted_by_user_id`, `erased_at` | PII. Archived, soft-deleted or anonymised, never deleted as a row (multi-tenant §10.1) |
| `contact_identities` | `contact_id`, `channel_account_id` (scope), `kind` (`wa_bsuid`/`wa_id`/`phone`/`psid`/`igsid`/`tg_user_id`), `value`, `value_hash`, `first_seen_at`, `last_seen_at` | Unique `(tenant_id, channel_account_id, kind, value_hash)` |
| `contact_consents` | `contact_id`, `channel_account_id`, `purpose` (`service`/`utility`/`marketing`), `action` (`opt_in`/`opt_out`), `source` (`keyword`/`agent`/`form`/`template_button`/`import`), `evidence_ref`, `recorded_by_user_id`, `occurred_at` | AO. The current state is a view: `contact_consent_current`. |
| `channel_threads` | `channel_account_id`, `contact_identity_id`, `last_inbound_at`, `last_outbound_at` | Unique `(tenant_id, channel_account_id, contact_identity_id)` |
| `conversations` | `thread_id`, `status` (`open`/`pending`/`resolved`), `assignee_user_id`, `priority`, `opened_at`, `resolved_at`, `reopened_count`, `archived_at`. CM-M7 adds `snoozed` to the status set, `snoozed_until` and `team_id`. | Partial unique: one unresolved per thread. Changed only by SQL functions. |
| `conversation_events` | `conversation_id`, `kind`, `actor_kind`, `actor_user_id`, `payload jsonb` (ids, no text), `occurred_at` | AO. FRT and resolution times are **derived** from it, never stored. |
| `messages` | `conversation_id`, `channel_account_id`, `direction`, `provider_message_id`, `kind`, `text` (purgeable), `text_purged_at`, `reply_to_message_id`, `provider_ts`, `received_at`, `origin` (`customer`/`agent`/`auto_fixed`/`ai_auto`/`workflow`/`broadcast`/`external_echo`/`system`), `outbound_message_id` | Unique `(tenant_id, channel_account_id, provider_message_id)`. `auto_fixed` is OCD-19's greeting or away text. |
| `message_attachments` | `message_id`, `provider_media_id`, `mime_type`, `size_bytes`, `sha256`, `storage_key`, `download_state` (`pending`/`stored`/`failed`/`rejected`/`expired`/`purged`), `attempts`, `last_error`; from CM-M3, `sensitive_kind` (NULL, `identity_document`, `payment_receipt`), `sensitive_marked_by_user_id`, `sensitive_marked_at` (OCD-22) | Media store paths are `tenants/{id}/…` |
| `outbound_messages` | `conversation_id`, `channel_account_id`, `author_kind` (`user`/`system`/`ai`/`workflow`/`broadcast`), `author_user_id`, `kind` (`text`/`media`/`template`; CM-M7 or later adds `interactive` and `mark_read`), `media_storage_key` and `media_mime_type` (images and documents in the pilot), `body` (purgeable), `template_ref`, `client_request_id`, `send_state` (`queued`/`sending`/`accepted`/`rejected`/`blocked`/`unknown`/`cancelled`), `delivery_state` (`none`/`sent`/`delivered`/`read`/`failed`, forward only), `provider_message_id`, `policy_decision_id`, `error_code`, `attempts`, timestamps | Unique `(tenant_id, client_request_id)` |
| `message_status_events` | `outbound_message_id` (nullable until matched), `provider_message_id`, `status`, `provider_ts`, `error_code`, `pricing jsonb`, `received_at` | AO. Unique `(tenant_id, provider_message_id, status, provider_ts)`. |
| `policy_decisions` | `outbound_message_id`, `policy_version`, `verdict` (`allow`/`deny`/`template_required`/`defer`), `rule_codes text[]`, `facts jsonb` (no text), `decided_at` | AO |
| `message_templates` | `channel_account_id`, `name`, `language`, `category` (`utility`/`marketing`/`authentication`), `status`, `components jsonb`, `quality`, `synced_at` | Unique `(tenant_id, channel_account_id, name, language)` |
| `labels`, `conversation_labels` (OCD-20, basic), `quick_replies`, `conversation_notes` (`body` purgeable) | inbox tools | **Notes have no path to the outbox:** the sender reads only `outbound_messages`. |
| CM-M3: `conversation_reads` | `conversation_id`, `user_id`, `last_read_message_id`, `read_at` | Unique `(tenant_id, conversation_id, user_id)`. Internal only (OCD-21), written by `mark_conversation_read`. |
| CM-M4: `auto_messages` | `channel_account_id`, `kind` (`greeting`/`away`), `body`, `enabled` (default false), `updated_by_user_id`, `updated_at` | Unique `(tenant_id, channel_account_id, kind)`. Tenant configuration, not customer data: kept. Changes are audited. |
| CM-M4: `away_schedule` | `channel_account_id`, `weekday` (0–6), `opens_at`, `closes_at`, in the account's `timezone` | Unique `(tenant_id, channel_account_id, weekday, opens_at)`. No row for a day = closed all day. Dated closures come with CM-M7's hours ❓. |
| CM-M7: `teams`, `team_members` (moved from PF-M3), `business_hours`, `routing_rules`, `sla_policies` | per team | — |
| CM-M8a: `broadcasts`, `broadcast_recipients`, and the lists *(names are the spec's)* | audience snapshot, schedule, caps, results | AO recipients |

**Views:** `channel_thread_window`, `contact_consent_current`, `conversation_timing` (first response and resolution,
derived from events; a first response is the first human reply, never an `auto_fixed` row).

**SQL functions (R-8):**
- `ensure_open_conversation`
- `enqueue_outbound`
- `assign_conversation`, `take_conversation`
- `set_conversation_status` (open, pending, resolved; snooze arrives with CM-M7)
- `add_note`, `apply_label`, `remove_label`
- `record_consent`
- `apply_status`
- `mark_conversation_read` (CM-M3)
- `mark_attachment_sensitive`, `clear_attachment_sensitive` (CM-M3, OCD-22)
- `archive_conversation`, `unarchive_conversation`, `soft_delete_contact`, `restore_contact` (PF-M6a)

Each writes its `conversation_events` row in the same transaction, except `mark_conversation_read`, which only
moves the user's own position.

**Data classes (R-11).** The revision that creates a purgeable column registers it in `retention_classes`
(multi-tenant §10) with its rule (multi-tenant §10.1, approved 2026-12-10):

| Class | Columns | Registered in | Rule (approved 2026-12-10) |
|---|---|---|---|
| Raw webhook bodies | `inbound_events.body` | CM-M1 (PF-M4-E2) | 30 days, only once processed and preserved (`parse_complete`; multi-tenant §10.3); purged from PF-M6a once you approve its scope |
| Channel message text | `messages.text`, `outbound_messages.body`, `conversation_notes.body` | CM-M1 | Kept; archived with the conversation; removed only on an erasure request (G2) |
| Contact names and identities | `contacts.display_name`, `contact_identities.value` | CM-M1 | Kept; archived after 24 months without a message; soft delete by staff; anonymised on an erasure request (G2) |
| Media files | the media store, `message_attachments`, outbound media | CM-M2 | Kept with the conversation; removed only on an erasure request (G2) |
| Sensitive documents | marked files; `message_attachments` rows with `sensitive_kind` | CM-M3 | A separate class (OCD-22): access restricted; periods deferred (G21); no automatic deletion before your approval |

Nothing in these classes is purged unless you approve its exact scope (MTD-20, PD-28). Until then the rows are
registered and counted, and erasure on request (PF-M6a) still applies, after your confirmation of each request.

---

## 6. Channel adapter contract

```python
class ChannelAdapter(Protocol):
    provider: Provider
    def verify_handshake(self, query: Mapping[str, str], verify_token: str) -> str | None: ...
    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str], app_secret: bytes) -> bool: ...
    def parse(self, raw_body: bytes) -> list[NormalizedEvent]: ...          # pure, no I/O
    async def send(self, account: AccountRef, secret: Secret, req: OutboundRequest) -> SendOutcome: ...
    async def fetch_media(self, account: AccountRef, secret: Secret, ref: MediaRef) -> MediaStream: ...
    def capabilities(self) -> Capabilities: ...   # window rules, text limits, media types/sizes, templates, tags

SendOutcome = Accepted(provider_message_id) | Rejected(code, retryable, provably_not_sent) | Unknown(reason)
NormalizedEvent = InboundMessage | StatusUpdate | TemplateStatus | AccountUpdate | QualityUpdate
                | Echo | Reaction | Postback | Unsupported
```

**Outcome mapping**
- A connection error before the request was written → `Rejected(retryable=True, provably_not_sent=True)`.
- A timeout after the write → `Unknown`.
- A 429 or rate-limit code → `Rejected(retryable=True)`, deferred.
- A closed window (WhatsApp 131047, ⚠) → `Rejected(retryable=False)`, and the agent is offered a template.
- An invalid or expired token (190) → `Rejected`, and the account pauses (P14) with an alert.
- A policy block or restriction (368, 131031, ⚠) → `Rejected`; the account pauses and the restriction runbook
  starts.
- ⚠ The codes are verified against the current list at CM-M2.

**Amended by CM-M1 (2026-12-26)**: `parse` takes the decoded JSON, and the signature is checked on the bytes before that. `accounts(body)` names the
accounts of a delivery. The fake adapter is test code only (EC-15).

**The fake adapter** (CM-M1) implements the whole contract with scripted outcomes, as the gateway's fake provider
does. Every automated test uses it. No test touches a Meta or Telegram endpoint.

---

## 7. Messaging policy engine

**Amended by CM-M1 (2026-12-26)**. Built as `specs/020-cm-m1-messaging-core/``contracts/messaging-policy.md` says. The window is a fact from `channel_thread_window`, and not computed
again in Python. P1, P4, P5, P13 and P14 are `policy_v1`; the sentences an agent reads are in that spec.

`decide(facts: SendFacts, config: PolicyConfig) -> Verdict` is pure. Its versions are pinned (`policy_v1`, …).
**Every send passes it, whoever wrote the message** (R-4). The decision engine's *action policy* decides whether the
AI may act; this engine decides whether a message may be sent at all.

| Rule | Check | On failure |
|---|---|---|
| P1 `WINDOW` | A free-form message needs the provider's window open: WhatsApp, Messenger and Instagram 24 h; Telegram bot: the user started it and has not blocked it | `template_required` (WhatsApp) or deny |
| P2 `TEMPLATE_VALID` | The template is approved, not paused or disabled, exists in the language, and its parameters match | deny |
| P3 `TEMPLATE_PURPOSE` | The template category fits the purpose. Marketing templates only for marketing purposes. | deny |
| P4 `OPT_IN` | A business-initiated template needs a recorded opt-in for its purpose | deny<br>**Amended by CM-M1 (2026-12-26)**, EC-3, as the operator asked. After the 24 hours a follow-up of the customer's **own request** (purpose `service`) needs no recorded opt-in: their message is the permission. Any other notice (`utility`) needs one, and marketing always needs its own. |
| P5 `OPT_OUT` | An opt-out for the purpose blocks business-initiated messages. "Stop all" blocks everything except one confirmation reply inside the window ⚠ | deny<br>**Amended by CM-M1 (2026-12-26)**, EC-2. After a stop a person may reply once the customer writes again, inside the window. |
| P6 `PAIR_RATE` | WhatsApp: at most about 1 message per 6 s to one recipient (an ephemeral Redis token bucket; losing it is safe) | defer |
| P7 `THROUGHPUT` | Within the account's messages-per-second budget | defer |
| P8 `PORTFOLIO_LIMIT` | Unique business-initiated recipients in the rolling 24 h stay below the tier, keeping 20% headroom | deny (broadcasts), defer (single sends) |
| P9 `QUALITY` | A low quality rating or a quality-drop event pauses marketing templates and broadcasts | deny, plus an alert |
| P10 `HUMAN_AGENT` | Messenger/Instagram, outside 24 h: only a human-written reply, within 7 days, once the tag is approved | deny |
| P11 `TG_START` | The support bot messages only users who started it | deny |
| P12 `HOURS` | Automated messages from AI, workflows and broadcasts follow the hours: the account's `away_schedule`, and from CM-M7 the conversation's team hours. Human replies and OCD-19's fixed messages are not restricted. | defer |
| P13 `AI_MODE` | A send with `origin` `ai_auto` or `workflow` needs its decision's rollout mode to be `active` in this scope and the action to be permitted (decision engine plan DED-12, §6.5), with the disclosure text present. `auto_fixed` messages are not AI: they need their own `enabled` switch (OCD-19). | deny |
| P14 `ACCOUNT` | A paused, restricted or disconnected account, or `sending_enabled = false`, blocks everything | deny |

**Verdicts:** `allow`, `deny(codes)`, `template_required`, `defer(until)`. The agent sees the reason in plain
Arabic or English. The facts are loaded in one query from `channel_thread_window`, `contact_consent_current`,
`message_templates`, `channel_accounts` and the 24 h recipient count.

---

## 8. The unified inbox (`/inbox`)

### 8.1 Conversation list

```
┌ Inbox · InjazEdu ──────────────────────────────────────────── [العربية] [Sara ▾] ┐
│ [Mine | Unassigned | All] [Open ▾] [All channels ▾] [Label ▾] [Waiting > 15m]  🔍│
├───────────────────────────────────────────────────────────────────────────────────┤
│ ● WA  Contact A   "عندي مشكلة في الدخول…"          waiting 12m   window 23h ⏳    │
│ ○ IG  Contact B   "متى يبدأ الكورس؟"                 waiting 2h    window 21h       │
│ ● TG  Contact C   "Thanks!"                          replied        —               │
│ ⚠ WA  Contact D   delivery not confirmed                            window 3h       │
└───────────────────────────────────────────────────────────────────────────────────┘
```

- **Tabs:** Mine, Unassigned, All. In the pilot every role sees All, since there are no teams. The default tab is
  Mine for an agent and All for owner and admin. Team filters and team visibility come with CM-M7.
- **Status filter:** open (the default), pending, resolved.
- **Sort:** longest waiting first.
- **Unread** (OCD-21): ● marks a conversation with an inbound message you have not opened yet. It is your own
  position, not the customer's; opening the conversation clears it for you only.
- Message previews use `dir="auto"`.
- The pilot shows WhatsApp only. The other channels appear as they are added.

### 8.2 Conversation view

```
┌ ← Contact A · WhatsApp · +9665XXXXXXXX ── [Assign ▾] [Take] [Pending] [Resolve] ┐
│ 10:02 Customer  عندي مشكلة في الدخول                    │ Contact                │
│ 10:02 Greeting (fixed text, OCD-19)          ✓ sent     │ WA identity ✓          │
│ 10:03 • taken by Sara                                   │ Consent: service ✓     │
│ 10:05 Sara  أهلاً، ما البريد المسجّل؟        ✓✓ read     │          marketing ✗   │
│ 10:06 Customer 📎 screenshot.png (stored)               │ Labels: login          │
│ ── internal note · Sara: LMS account looks fine ──      │ Past: 3 conversations  │
├─────────────────────────────────────────────────────────┤ Knowledge (KB-M3)      │
│ Window closes in 23:41                                  │                        │
│ [ Type a reply…                        ] [📎] [⚡] [Send] │                        │
│ window closed → [Choose template ▾] replaces the box    │                        │
└─────────────────────────────────────────────────────────┴────────────────────────┘
```

- **Phone numbers are visible to the three pilot roles** (confirmed 2026-12-10): agents need them to recognise
  customers. Masking with an audited reveal comes with CM-M7's supervisor and viewer roles.
- **Notes** are visibly different and can never be sent.
- **The ⚡ picker** inserts a quick reply (CM-M3: tenant texts; per team from CM-M7) and, from KB-M1, an approved
  answer found by full-text search. The agent may edit it and sends it as their own message.
- **📎** sends an image or a document (your decision 7), within the type and size allowlist. Audio and video sends
  come later.
- **Mark as identity document / payment receipt** on any attachment (OCD-22), audited; an admin can clear it. Once
  marked, only owners, admins and the assignee can open it; others see a placeholder.
- The **template picker** shows only templates P2 and P3 would accept.
- **Fixed messages** (OCD-19) appear in the timeline as such, never as an agent's reply.

### 8.3 Behaviour

- **Assignment:** manual and Take in CM-M3; rules and round-robin in CM-M7. In the pilot an agent replies to a
  conversation assigned to them or unassigned (Take assigns it); owner and admin to any (multi-tenant §7.2).
- **Statuses:** open → pending (waiting on the customer) → resolved. Snooze (until a time or the next message)
  comes with CM-M7. A reopen comes from an inbound message within the reopen window.
- **Notifications:** in-panel badges and each user's own unread state (OCD-21). No read receipt goes to the
  customer in the pilot. Browser notifications come later; no email or SMS in v1.
- **Visibility and permissions:** multi-tenant plan §7.2.
- **Bilingual:** every string goes through `__()` with an `ar.json` entry, and content uses `dir="auto"` per field
  (the existing rules and tests).
- **Audit:** every act writes `conversation_events`. Sensitive acts (merge, export, consent edit, greeting and away
  changes, credential change; phone reveal from CM-M7) also write `audit_events`.

### 8.4 Analytics (CM-M7)

- First-response and resolution time, median and p90, per team, agent, channel and hour.
- Volumes and the backlog.
- SLA breaches.
- Unknown outcomes.
- Policy denials by rule.
- Opt-outs per template or broadcast.
- The quality-rating timeline.

**No averages and no composite scores** (OCD-16; the existing test is extended). Before CM-M7 the pilot reports FRT
overall and per agent from the same `conversation_timing` view (CM-M4-A5).

---

## 9. Channel specifics

| | WhatsApp Cloud API | Messenger | Instagram | Telegram support bot |
|---|---|---|---|---|
| Identity | BSUID (+ `wa_id`, phone if present) | Page-scoped id | Instagram-scoped id | Telegram user id (per bot) |
| Free-form window | 24 h; then templates | 24 h; `HUMAN_AGENT` 7 days (human only) | 24 h; human agent 7 days | Always, once started; Business: 24 h |
| Outside the window | Approved templates (utility/marketing/authentication) | Message tags ⚠ list | Human agent tag | n/a |
| Inbound transport | Webhook → ingress | Webhook → ingress | Webhook → ingress | Long poll, own token and lease |
| Webhook fields | `messages` (incl. statuses), `message_template_status_update`, `phone_number_quality_update`, `account_update` ⚠ | `messages`, `messaging_postbacks`, `message_echoes`, reads/deliveries | messages, echoes | n/a |
| Media | Download by id (URL 5 min), upload then send | Attachment URLs | Attachment URLs | `getFile` (≤ 20 MB) |
| Rate limits | 80 mps default; pair rate ~1/6 s; portfolio tiers | ⚠ unverified | ⚠ | ~30/s, 1/s per chat |
| Onboarding | Direct developer, System User token, entered in the panel (PF-M4b) | App Review (`pages_messaging`) to reach the public | Unified Login (G3, 2026-12-29). App Review for accounts of other businesses; for one's own: re-check at CM-M5 | BotFather token (a new kind in PF-M4b's vault) |
| Milestone | CM-M2 | CM-M5 | CM-M5 | CM-M6 |

---

## 10. Number strategy and transition

1. **Register the new dedicated number on the Cloud API** (CM-M0). It must not be active on the WhatsApp app, or
   must be removed from it first. The display name needs approval, and you keep the two-step PIN.
2. **Customers start the conversations.** The number is announced through channels you own: the website, the LMS,
   emails, and human-pinned posts in the Telegram groups. A `wa.me/<number>?text=…` link gives a prefilled first
   message. Customer-initiated conversations need no prior opt-in for replies inside the window.
3. **Warm up.** New portfolios start at the lowest business-initiated tier. Service conversations are not capped by
   tier. Keep business-initiated templates to utility messages for people who opted in during the pilot.
4. **The old, restricted numbers** stay on the Business app for one-to-one human use only. No broadcasts. An away
   message points to the new number. They are not migrated.
5. **Later:** coexistence through a Tech Provider (G12), if the team wants the app and the API on one number.

---

## 11. Ban-risk programme

**Starts now. No code is needed** (CM-M0 operator tasks):
- **Stop bulk broadcasts** from the Business-app numbers to anyone who did not opt in. ⚠ Broadcast lists reach only
  contacts who saved the number; mass forwarding and lists of unknown numbers are the high-risk pattern.
- Add opt-out wording to any message still sent ("Reply STOP / إيقاف to stop receiving messages").
- Collect consent where people sign up (forms, LMS checkbox), with wording that names WhatsApp and the purpose:
  service or marketing.
- Keep marketing off the support number until CM-M8, and then only to people who opted in to marketing.
- Answer quickly. Unanswered customers block and report more.

**Built into the platform**

| Control | Where |
|---|---|
| A consent ledger with source and evidence; current consent as a view | CM-M1 |
| Free-form only inside the window; templates outside it (P1, P2) | CM-M1/M2 |
| Templates need opt-in for their purpose (P3, P4); opt-out honoured at once (P5, OCD-18) | CM-M1/M2 |
| Pair-rate, throughput and tier guards (P6–P8) | CM-M2 |
| Quality and tier webhooks → automatic pause of marketing and broadcasts → operator alert (P9) | CM-M2 |
| Account restriction → everything paused (P14) → runbook | CM-M2 |
| An immediate fixed greeting, and an away message with the hours, so customers are not left unanswered (OCD-19) | CM-M4 |
| A human escape and AI disclosure on every automated message (P13) | DE-M6 |
| AI positioned as scoped InjazEdu support, never a general assistant (§4.7) | DE plan |
| Broadcasts only to marketing-consented recipients, with frequency caps and approval | CM-M8 |

**Restriction runbook (written in CM-M4)**
1. **Detect:** `account_update` or restriction events, error codes 368/131031 (⚠), or a quality drop.
2. **Pause** sending on the account (P14), automatically.
3. **Alert** you.
4. **Review** the last 7 days of `policy_decisions`, templates used and any broadcasts.
5. **Appeal** in WhatsApp Manager / Business Support.
6. **Tell customers** through the other channels.
7. **Resume gradually,** human replies first.

**Measures, reviewed weekly in the pilot**
- 100% of business-initiated sends have a recorded opt-in (query).
- 0 free-form sends outside the window.
- The opt-out rate per template.
- The quality-rating trend.
- Blocks and reports, inferred from quality signals.

---

## 12. Reliability and failure handling

The rules and the idempotency keys are in master plan §6.

| Failure | Effect | Behaviour | Recovery | Alert |
|---|---|---|---|---|
| Ingress down | Meta cannot deliver | Meta retries (WhatsApp up to 7 days). **Messenger disables the webhook after about 1 h.** | Restart; Messenger resubscribe runbook | ≤ 5 min |
| Postgres down | Nothing can be stored | The ingress answers 503 and Meta retries | Restart / restore | ≤ 5 min |
| Redis down | Dispatch and queues stop | Events persist; the ingress is unaffected (Postgres only) | The dispatcher re-dispatches after recovery | ≤ 5 min |
| Workers down | Backlog | The pending index grows | Resume | Oldest-pending age > 2 min |
| Send timeout after the write | Unknown outcome | `unknown`, never resent automatically | Status callback reconciles it; otherwise the agent decides | Count per day |
| Rate limited | — | `defer` with backoff | — | Metric |
| Window closed | Free-form refused | `template_required`; the agent picks a template | — | — |
| Token invalid or revoked | All sends fail | The account pauses (P14) | You replace the token in the panel (PF-M4b) | ≤ 1 min |
| Template paused or disabled | Its sends fail | Policy denies; the agent sees why | You fix the template in WhatsApp Manager | Alert |
| Quality drop or lower tier | Restriction risk | Marketing and broadcasts paused (P9) | Review | Alert |
| Account restricted | All sends fail | P14; runbook | Appeal | Alert |
| Duplicate or out-of-order webhooks | — | Unique keys; forward-only statuses; ordering by provider timestamp | — | — |
| Media URL expired | Download fails | Refetch the URL by id (valid 7 days) | Retry | Metric |
| Disallowed or oversized media | — | `rejected`; the agent sees a placeholder | Ask the customer | — |
| Unroutable event | Unknown account | Kept as `unroutable` | You map or remove the account | Alert |
| Poison event | Processing keeps failing | Capped, `failed`, listed | Engineering fix, then re-dispatch | Alert |
| Deploy restarts the ingress | Short gap | Meta retries (ISS-50) | — | Only if longer than 5 min |

**Daily reconciliation** (CM-M4):
- every `inbound_events` row is processed or listed as failed;
- every outbound row is terminal or `unknown`;
- unmatched status events are listed.

---

## 13. Security

- **Webhooks:**
  - HMAC over the raw bytes with a constant-time compare;
  - the app secret in the server's secret files;
  - a 4 MB limit and no body in any log (PF-M4a);
  - a verify token per app.
- **Tokens:** until PF-M4b, the pilot's System User token, the app secret and the verify token live in server
  secret files (mode 600, outside the repository, read only by the ingress and the sender; master §14.4). From
  PF-M4b, per-account credentials live in the vault (multi-tenant §9). Expiry and revocation pause sending and alert
  ≥ 7 days ahead where the expiry is known (ISS-38).
  **Amended 2026-12-27.** All three live in the vault from the start, managed in the panel. A webhook address belongs to one Meta app, and a delivery
  counts only for accounts that are connected to the app that signed it. The panel warns 14 days before a token ends.
- **Panel:**
  - roles and policies, MFA (PF-M3), RLS (PF-M5);
  - its own nginx zone;
  - CSRF through Filament;
  - no platform calls (R-3).
- **Attachments:**
  - type and size allowlist;
  - content-addressed storage outside any web root;
  - served after an authorisation check as `Content-Disposition: attachment` with `nosniff`;
  - SVG and HTML never inline (ISS-30).
- **PII:**
  - phone numbers visible only to the tenant's members (the three pilot roles ⚠); masking with an audited reveal
    from CM-M7;
  - no text in logs (check 4 extended);
  - redaction before any model (DE plan);
  - each data class registered with its purge (R-11, §5); retention by PF-M6b's engine; erasure and export from
    PF-M6a.
- **Contact merges** are restricted, audited, and undoable by a recorded unmerge ❓.

---

## 14. Testing and evaluation

| Level | What | Where |
|---|---|---|
| Unit (pure) | Every policy rule, pass and fail; window computation; state machines; keyword matching (Arabic and English, normalised); when a fixed greeting or away message is due (first inbound, closed periods, the account's time zone) | `apps/ai-api/tests/communication/domain` |
| Contract | Each adapter's parsing and error mapping over Meta's and Telegram's documented example payloads, kept as fixtures | `apps/ai-api/tests/communication/providers` |
| Idempotency | Replaying any event N times gives one result | integration, `injaz_ai_test` |
| Concurrency | Two workers on one outbound row make exactly one adapter call; claims under `SKIP LOCKED` | integration |
| Chaos | Redis flush mid-flow; worker killed mid-send; out-of-order statuses | integration |
| Panel | Feature tests (`DatabaseTransactions`, `injaz_ai_test`); translation coverage; no `Http::`; query-count guards | PHPUnit |
| Load | 10 simulated agents polling for 30 minutes | CM-M3 script |
| End to end | The operator-run checklist on the Meta test number | CM-M2 |
| Pilot | Acceptance queries in §15 CM-M4 | production, read-only |

No automated test calls a real platform. All of them use the fake adapter (constitution; master C-1).

---

## 15. Milestones

### CM-M0 — Meta and channel readiness (operator, starts now)

**Needs:** none.

**Operator tasks:** the checklist in §16.1.

**Engineering**
- **CM-M0-E1** Review your template drafts and consent wording against the policy rules (no code).

**Acceptance**
- **CM-M0-A1** The test number sends to and receives from its registered test recipients.
- **CM-M0-A2** The dedicated number is registered with its display name approved; the two-step PIN is set and kept
  by you.
- **CM-M0-A3** A System User token with the three permissions exists and is stored outside the repository.
- **CM-M0-A4** A payment method is on the account.
- **CM-M0-A5** At least 3 utility templates are approved, in Arabic and in English.
- **CM-M0-A6** The privacy-policy and data-deletion URLs are live.
- **CM-M0-A7** The Page and the Instagram professional account are linked, and the App Review package is drafted.
- **CM-M0-A8** You record the date bulk broadcasts stopped.

### CM-M1 — Messaging foundation, with the fake adapter

**Needs:** PF-M1a (the scheduler) and PF-M3 (tenancy). In the default order it follows DE-M1a's timebox (step 4)
and comes before PF-M4a (step 6), so it delivers PF-M4-E2's `inbound_events` revision and PF-M4-E4's dispatcher,
unchanged and keeping their IDs (master §14.4). PF-M4a then adds the public ingress, its role, the media store and
the nginx host.

**Engineering**
- **CM-M1-E1** An expand-only revision with the §5 tables (except those marked CM-M3, CM-M4, CM-M7 or CM-M8), `inbound_events`
  (PF-M4-E2), the views and the SQL functions. Each purgeable column is registered with its data class (R-11, §5).
- **CM-M1-E2** The pure domain: policy engine (P1, P4, P5, P13, P14 and window computation), state machines,
  normalised events.
- **CM-M1-E3** The adapter Protocol and the fake adapter.
- **CM-M1-E4** `process_inbound_event` (`channel_inbound`) and the inbound dispatcher job (PF-M4-E4), with an
  attempt cap.
- **CM-M1-E5** `send_outbound` (`channel_outbound`): claim, decision, send, outcome; plus the outbound dispatcher.
- **CM-M1-E6** The consent ledger and the keyword handling (OCD-18).
- **CM-M1-E7** `scripts/check.sh` rules for communication: forward allowlist, reverse rule, no SDK outside
  providers, check 4 extended.

**Operator**
- **CM-M1-O1** Approve the data model and the wording of P1–P14.
- **CM-M1-O2** Approve the opt-out and opt-in keyword lists.

**Acceptance**
- **CM-M1-A1** Replaying any inbound event 3 times gives exactly one message and one event.
- **CM-M1-A2** Two workers claiming one outbound row make exactly one adapter call.
- **CM-M1-A3** A timeout after the write gives `unknown` and no automatic resend. A later status with matching
  callback data reconciles it.
- **CM-M1-A4** Out-of-order statuses converge to the furthest state and never move back.
- **CM-M1-A5** Every policy rule has pass and fail table tests, and each denial records its code.
- **CM-M1-A6** The tenancy conformance test passes; check 4 covers communication; no message text appears in logs.
- **CM-M1-A7** A Redis flush in the middle of a flow converges from Postgres.
- **CM-M1-A8** "STOP" or "إيقاف" records an opt-out in the same processing step and blocks the next
  business-initiated send.
- **CM-M1-A9** Every purgeable column CM-M1 creates is registered with its data class (the conformance test's rule
  8).

**Rollback.** No external effect, since only the fake adapter exists. Downgrade the revision.

### CM-M2 — WhatsApp Cloud API adapter

**Needs:** CM-M1, PF-M4a, PF-M4b (since 2026-12-27), and CM-M0's test number.

**Engineering**
- **CM-M2-E1** `app/providers/whatsapp_cloud` parses every message type, statuses (with pricing and errors),
  template status, quality, account updates and BSUID fields.
  *Amended by CM-M2 (2026-12-30): it lives in `app/providers/channels/whatsapp_cloud`, where check 6 allows Meta's address (023 D-CM-44). A referral, a group's message and a forwarded mark are
  recognised, and not stored yet.*
- **CM-M2-E2** Sending: text, templates, images and documents (upload, then send by id; your decision 7).
  `biz_opaque_callback_data` = the outbound id. Interactive messages, audio and video sends, and mark-read are
  deferred to CM-M7 or later (PD-23).
- **CM-M2-E3** Media download on `channel_media`; media files registered as a data class (R-11).
  *Amended by CM-M2 (2026-12-30): a service of its own, `ai-media`, for files in both directions, so that a large file never holds up a reply (023 D-CM-31, D-CM-54).*
- **CM-M2-E4** Read-only sync of templates, quality and tier.
- **CM-M2-E5** The error map, ⚠ verified against Meta's current list.
- **CM-M2-E6** Rules P2, P3 and P6–P9.
  *Amended by CM-M2 (2026-12-30): as `policy_v2`. P6 is counted from our own rows and not in Redis (023 D-CM-56). P7 has no count: Meta's own answer says it (D-CM-35).*
- **CM-M2-E7** Account registration by an operator script, from the server secret files (master §14.4). The panel
  shows the account's status, never a token. *Amended 2026-12-08:* the credentials form moved to PF-M4b
  (PF-M4-E9).
  **Amended 2026-12-27.** No script: PF-M4b's Channels page registers accounts and numbers. What is left here is the part that calls Meta: E10 and E11.
- **CM-M2-E8** Contract tests from documented payloads.
- **CM-M2-E9** *Added 2026-12-27 by the operator, with PF-M4a (its EC-7 and EC-9).* A warning for a broken signature setup. PF-M4a only counts
  wrong signatures, because anyone can send one. Once a real channel is connected, an unusual number of them **together with** missing valid
  deliveries, on an account that normally receives, turns "Webhook address" to Needs attention and tells a super admin. Signed deliveries that
  cannot be read have a counter of their own, and are part of the same decision. The limits come from the pilot's real traffic.
- **CM-M2-E10** *Added 2026-12-27, like E11–E13.* "Test connection" on the Channels page: whether the token is valid, until when, for which app, rights and
  accounts. Meta's answer confirms an account instead of a super admin (022 EC-4). The panel asks through the worker, never itself (R-3).
  *2026-12-29:* it is then the **only** way. The super admin's button goes away, and what a super admin adds is not confirmed at once any more (022 D-PF-165).
- **CM-M2-E11** Subscribe the app to an account, and set or remove a dedicated webhook address for it. Before one is offered for use, prove with the test
  number which app secret signs its deliveries: Meta does not say (022 F104).
  *Amended by CM-M2 (2026-12-30): subscribing is done. The dedicated address moves to PF-M9, because only organisations on a shared app can use one, and there is none before it (023 D-CM-41).*
- **CM-M2-E12** Unlock receiving and sending per address and number, on the Channels page.
- **CM-M2-E13** Meta's account model of 2026: name the `messaging_account_id` in every send, read the limit from `whatsapp_business_manager_messaging_limit`,
  and re-read the page on conversation routing before a number gets a second app (022 F91, F92, F104).
- **CM-M2-E14** *Added 2026-12-29, like E15.* A number that Meta has confirmed belongs to one organisation, by a rule in the database (022 F127, D-PF-168).
- **CM-M2-E15** Act on Meta's news about an account: the app removed, the account unshared, deleted, disabled or restricted (`account_update`). Sending stops, the Channels page
  says so, and the organisation and a super admin are told.
- **CM-M2-E16** *Added 2026-12-29 by the operator.* **Renew access tokens that end** (022 F128, D-PF-169). The worker renews a 60-day token at Meta while it is still valid, early
  enough that the warning of 14 days is seen only when renewing failed. The end date then comes from Meta's answer, and not from a person. It needs a right that no Python
  service has: to store a sealed value, for an access token only, in the place of one that exists, for the same organisation and app. Each renewal is in the history. The
  first token is still entered by a person.

**What CM-M2 finds in PF-M4b** *(added 2026-12-28)*
- **The locks are rights, not buttons.** `ai_control` may write neither `webhook_addresses.receiving` nor `channel_accounts.sending_enabled`. E12 grants both in
  its revision, and then shows the switches (022 D-PF-142, `contracts/channels-panel.md` R4).
- **The adapter** implements `places(body)` instead of `accounts(body)`, and each event names its business account (022 `contracts/deliveries.md` P). The contract
  tests of CM-M1 cover both. The dispatcher starts to work when the adapter joins the list of channels.
- **The access token:** `access_token_for()` in `credentials.py` gives it for one message, from the view `channel_readiness`. Without one the reply is
  tried again after the usual pauses and then rejected with `no_secret`; nothing was sent.
- **Confirming an account** *(changed 2026-12-28; 022 D-PF-161)*. A confirmation is for ever, and the database refuses to change it, also its `confirmed_by`. So:
  - where E10 is the first to confirm, it writes `confirmed_by = 'meta'`; the column and its rule exist;
  - ~~where a super admin confirmed first, Meta's answer gets a column of its own;~~ *2026-12-29:* not needed. No real account is confirmed by hand before CM-M2;
  - **receiving opens for an account only after Meta has confirmed it,** asked with the access token of the organisation itself: the token must reach this account
    ID and the numbers under it. So a mistaken confirmation is found before the first message. The check is in the database's rule for unlocking, not only on the
    page;
  - a reply for a suspended account gets an error code of its own, not `no_secret` (022 deliveries L8);
  - if Meta's answer does not fit, nothing opens, and the way back is 022 `quickstart.md` §8.
- **A number that moves at Meta** to another account *(added 2026-12-28; 022 `research.md` §10)*: read Meta's page on migrating numbers again. Not said in 2026: which
  account a late receipt names, and whether the phone number's ID changes.
- **A dedicated address** exists in the data and in the service. Missing: the button, and the test of E11 (022 F104, D-PF-152).
- **The phone number itself** is not stored; the page shows the name and the ID. E13 reads it from Meta (022 panel L2).
- **The fifth step of a number,** "Connect to WhatsApp", says "comes with the next release" and waits for E10.
- **Before receiving is unlocked** *(added after the review of 2026-12-28; 022 `research.md` §8.4)*. Until then only Meta and the drill have signed a delivery;
  afterwards every organisation with an app of its own can, with any content:
  - a limit per app on the deliveries that are kept, by number and by size, with a warning for the super admin (022 deliveries L7);
  - a limit per app on the calls themselves: the service needs up to 0.4 seconds to read one hostile body of 4 MB, and meanwhile answers nobody. The four
    places for bodies over 256 KB are shared by all apps, so one app must not be able to hold them all;
  - a limit on an organisation's numbers, or only numbers that Meta has confirmed: until then nobody checks a number's ID, and each makes work;
  - the tests of `test_nobody_stops_the_others.py` again with the bodies of the real adapter: memory of the service and of the worker, places, turns;
  - `places()` must refuse what is not text (022 deliveries D2), and be done with 1,000 changes in well under a second.
- **Before Labbik's activation:** the checklist of 022 `quickstart.md` §7, and one question to Meta's support if Labbik is a different company (022 F119).

**Operator**
- **CM-M2-O1** Add the test recipients.
- **CM-M2-O2** Configure the webhook URL, verify token and fields in the Meta app.
  *2026-12-27:* the URL and the token are on the page Platform › Meta apps (PF-M4b).
- **CM-M2-O3** Put the System User token, the app secret and the verify token in the server's secret files
  (PF-M4-O3 (a)).
  **Amended 2026-12-27.** Enter the System User token and the app secret in the panel (PF-M4-O3 (b)). The panel makes the verify token.
- **CM-M2-O4** Run the end-to-end checklist.

**Acceptance**
- **CM-M2-A1** Contract tests pass for every parsed type and mapped error.
- **CM-M2-A2** End to end on the test number: inbound text, image, audio and document; an outbound image and an
  outbound document; a reply in the window; a template outside it; delivered and read statuses; a failure mapped
  and shown.
- **CM-M2-A3** Inbound media is stored within 60 s at p95 (n ≥ 30).
- **CM-M2-A4** A payload with a BSUID and no phone creates a valid identity and conversation.
- **CM-M2-A5** A free-form send outside the window is refused before any API call, with P1 shown.
- **CM-M2-A6** An invalid token pauses the account within 1 minute and alerts.
- **CM-M2-A7** An outbound file outside the type and size allowlist is refused in the composer and again by the
  sender, before any API call (⚠ Meta's per-type limits verified at CM-M2).
- **CM-M2-A8** *Added 2026-12-27.* With a wrong app secret on a connected account, the warning of E9 appears; with wrong signatures from
  strangers and normal deliveries, it does not.
- **CM-M2-A9** *Added 2026-12-27.* "Test connection" tells a valid token, one of another app, one without rights on the account, and a revoked one apart.
- **CM-M2-A10** *Added 2026-12-29, like A11.* Nobody can confirm an account by hand, a super admin included. A second organisation cannot get a number that Meta has confirmed for
  the first (tests).
- **CM-M2-A11** After the app is removed at Meta, the account no longer shows as connected, and a reply is refused before any call to Meta.
- **CM-M2-A12** *Added 2026-12-29.* A token near its end is renewed without a person, and no reply fails meanwhile. When Meta refuses, the former one stays in use until its end, and
  the warning appears. The worker cannot store an app secret, or a token for another organisation or app (tests).

**Rollback.** Set `sending_enabled = false`; unsubscribe the webhook fields; the data stays.

### CM-M3 — Unified inbox MVP (parallel with CM-M2)

**Needs:** CM-M1 (with PF-M3's three roles).

**Engineering**
- **CM-M3-E1** The §8 screens and settings, trimmed for the pilot (PD-23): accounts (status only), quick replies,
  templates (read-only), basic labels (OCD-20, if simple), the composer with 📎 for images and documents. No teams,
  snooze or phone masking (CM-M7).
- **CM-M3-E2** Every act goes through the SQL functions.
- **CM-M3-E3** The polling budget and query-count guards.
- **CM-M3-E4** Badges and internal unread state (OCD-21): `conversation_reads` (expand-only) and
  `mark_conversation_read`. No provider read receipt.
- **CM-M3-E5** Bilingual strings and `dir="auto"`.
- **CM-M3-E6** The nginx zone for `/inbox`.
- **CM-M3-E7** Feature tests; the no-`Http::` test extended.
- **CM-M3-E9** *(2026-12-31)* What a person stopped is shown with the conversation: "Offers stopped" or "Everything stopped", since when and how. An agent can record either (Policy K7). The list of conversations is made of what
  customers write: a message to many people (CM-M8a) opens none.
- **CM-M3-E8** Marking sensitive documents (OCD-22): `sensitive_kind` and its two columns on `message_attachments`
  (expand-only), `mark_attachment_sensitive` and `clear_attachment_sensitive`, the action on an attachment in the conversation
  view, and the restricted, audited open and download route. The class is registered with the retention engine, periods open (multi-tenant §10.1 row 7a).

**What CM-M3 finds in CM-M2** *(added 2026-12-30; `specs/023-cm-m2-whatsapp-channel/`)*
- **One way to write.** `enqueue_outbound()` takes a text, a file or a template; the sender, the rules and the file service do the rest. The pages add a row and look at it. Pressing twice sends
  once, if the form keeps its request ID (`client_request_id`). `TestMessageService` is the example.
- **What became of a reply** in words: `App\Support\ReplyResult`, with every rule and every code of Meta in both languages. "Not confirmed" is never sent again, so the page may not offer that.
- **A reply can wait** (`waiting_rule`, `waiting_since`) for minutes or hours, and holds the later ones of its conversation. The conversation has to show it, or an agent writes again. Cancelling one that
  waits is not built.
- **Whether a person has stopped** says `contact_consent_state(organisation, contact, number)`, and nothing else: a stop holds for the whole organisation. `contact_consent_current` is for one number only,
  and must not be asked for it.
- **Files of customers:** `message_attachments.download_state` is `pending`, `stored`, `failed`, `rejected` or `expired`, and `file_name` is what the customer called it. It is a stranger's text: it is shown
  isolated, and cleaned before it names a download (023 receiving F8). The download route of PF-M4a still refuses everybody until `MessageAttachmentPolicy::download` gets its permission.
- **Files of replies:** `App\Services\ReplyFiles` checks the kind and size, and lays the file into `/uploads`. nginx lets 100 MB through at Livewire's one address. The panel still cannot write in `/media`.
- **Words that are ready** and not shown yet: 023 `contracts/channels-panel.md` W6, for a message of an unknown kind (`messages.unsupported_type`), one that was edited, a file that is gone, and one that was rejected.
- **Two contacts can be one person** (a new WhatsApp ID, 023 EC-6). They are never merged by themselves. A page may show that they share an address.
- **Who may see a phone number** is for CM-M3 to decide. The pages of CM-M2 show none of a customer.
- **Queries:** the red number of the menu costs one on every page of who may manage channels. `PanelQueryBudgetTest` measures it.

**Operator**
- **CM-M3-O1** Provide two agents for the walkthrough.
- **CM-M3-O2** Review the screens in Arabic.

**Acceptance**
- **CM-M3-A1** Feature tests pass for every act and every visibility rule.
- **CM-M3-A2** Translation coverage passes.
- **CM-M3-A3** No `Http::`, platform or model call exists in the panel.
- **CM-M3-A4** 10 simulated agents polling for 30 minutes: p95 < 300 ms, 0 × 5xx, FrankenPHP threads < 70%, and
  0 × 429 from one IP (ISS-19, ISS-20).
- **CM-M3-A5** Two agents finish a scripted walkthrough on the fake adapter.
- **CM-M3-A6** Visibility and acts follow the matrix for the three pilot roles (tests per role; multi-tenant §7.2).
- **CM-M3-A7** Opening a conversation marks it read for that user only; other users' unread state is unchanged,
  and no outbound row or provider call results (tests).
- **CM-M3-A8** Marking and clearing a document each write their audited event and change no file; only an admin can
  clear a mark; an agent who is not the assignee cannot open a marked document, and every open is audited; a marked
  document is counted in its retention class (tests per role).

**Rollback.** Remove memberships or hide the panel.

### CM-M4 — WhatsApp pilot (about 4 weeks)

**Needs:** CM-M2, CM-M3, PF-M0 (off-host backups and monitoring), and PF-M6a (the pilot privacy minimum: erasure,
export, the ledger, the 30-day raw-body purge).

**Engineering**
- **CM-M4-E1** Pilot counts and a daily report command.
- **CM-M4-E2** The daily reconciliation job.
- **CM-M4-E3** Runbooks: restriction, quality drop, token rotation, ingress outage.
- **CM-M4-E4** Fixes during the pilot.
- **CM-M4-E6** (added 2027-01-01, operator) Watch how fast the inbox really is on this server: once a day in the first week, then weekly, from nginx's times, beside the processor and the model's minutes. What is read and when to act: `specs/024-cm-m3-unified-inbox/contracts/news-and-load.md`, S2 to S4. It replaces CM-M3's drill on the server.
- **CM-M4-E5** Fixed greeting and away messages (OCD-19): `auto_messages` and `away_schedule` (expand-only), the
  settings screen for owner and admin, the enqueue step in inbound processing, and their tests. Off by default.

**Operator**
- **CM-M4-O1** Choose the pilot team and hours, and set FRT targets (G15).
- **CM-M4-O2** Decide go-live and enable sending.
- **CM-M4-O3** Announce the number to a first cohort.
- **CM-M4-O4** A 10-minute daily review: unknowns, denials, quality, opt-outs.
- **CM-M4-O5** A tabletop drill of the restriction runbook.
- **CM-M4-O6** Sign off.
- **CM-M4-O7** Write and approve the greeting and away texts, in Arabic and English, and the weekly hours; decide
  whether to switch them on.
- **CM-M4-O8** With the first real number, try what the test number could not show (023 `research.md` §10.10, §10.15): a reply to a
  WhatsApp ID (F131), a template with a document (F162), and WhatsApp's own setting "Offers and announcements", off and on
  again. If that setting is still not there, it is tried in CM-M8a, after the first offer.

**Acceptance**
- **CM-M4-A1** The ingress is ≥ 99.9% available by external checks.
- **CM-M4-A2** 0 lost inbound messages: every event is processed or listed within 1 minute, and the daily
  reconciliation is clean.
- **CM-M4-A3** Every outbound row is terminal or `unknown`, with `unknown` ≤ 0.5% of sends.
- **CM-M4-A4** 0 free-form sends outside the window and 0 business-initiated sends to opted-out contacts (queries).
- **CM-M4-A5** FRT median and p90, overall and per agent, are reported weekly against the targets (G15). A fixed
  message never counts as a first response.
- **CM-M4-A6** The quality rating never reaches low, or the runbook ran within 1 hour.
- **CM-M4-A7** MemAvailable stays ≥ 2.0 GB; moderation is unaffected (figure snapshot; alerts still delivered).
- **CM-M4-A8** The agents sign off.
- **CM-M4-A9** Fixed messages: at most one greeting per conversation and one away message per conversation per
  closed period; none while switched off or after an opt-out; every one has a `policy_decisions` row (queries;
  ISS-55).

**Rollback.** Disable sending. Point customers back with an away message if needed. Switching the fixed messages off
stops them at once. The data stays.

### CM-M5 — Messenger and Instagram

**Needs:** CM-M4 and App Review approval (CM-M0). If G3 chooses Instagram Login, whose tokens are refreshed, it also
needs PF-M4b: a refreshed token cannot live in a static secret file. In the default order CM-M6 goes first (master
§13.2, step 12).
*2026-12-27:* PF-M4b is done by then. The refreshing process must be able to write a sealed token, which only the panel can do until CM-M2 (E16).
*2026-12-29:* G3 is decided: Unified Login. Two questions come first, because Meta's pages do not answer them (022 F124): whether an organisation can connect its own Instagram
account through its own app, and whether the human-agent permission exists there. App Review may not be needed for InjazEdu's own accounts; if so, CM-M5 does not wait for it.

**Engineering**
- **CM-M5-E1** Messenger and Instagram adapters (per OCD-14), with echoes captured.
- **CM-M5-E2** P10 (`HUMAN_AGENT`).
- **CM-M5-E3** The Page and Instagram token lifecycle, including refresh where Instagram Login is used.
  *2026-12-29:* the way to renew and store a token exists since CM-M2-E16.
- **CM-M5-E4** The 1-hour disable alert and the resubscribe runbook.
- **CM-M5-E5** *Added 2026-12-29.* Connections and sorting for Pages and Instagram accounts. PF-M4b built both for WhatsApp only (022 deliveries F8), and until then a Page's ID
  belongs to whoever types it first: Meta's login must confirm it, as with WhatsApp.

**Operator**
- **CM-M5-O1** Submit App Review.
- **CM-M5-O2** Set our app as the Conversation Routing default.
- **CM-M5-O3** Link the accounts.
- **CM-M5-O4** Run the outage drill.

**Acceptance**
- **CM-M5-A1** Contract tests pass.
- **CM-M5-A2** End to end with a test Page and Instagram account.
- **CM-M5-A3** A simulated 70-minute outage: an alert within 5 minutes, and delivery restored within 30 minutes of
  the resubscribe (ISS-09).
- **CM-M5-A4** `HUMAN_AGENT` is used only on human-written replies within 7 days (tests).
- **CM-M5-A5** Replies sent from Meta Business Suite appear in the timeline as external.

**Rollback.** Unsubscribe; set Conversation Routing back to Meta's inbox.

### CM-M6 — Telegram direct support

**Needs:** CM-M3 (and CM-M1). Scheduled after the pilot (PD-27).

**Engineering**
- **CM-M6-E1** A support-bot poller service, with its own token (a server secret file; the vault once PF-M4b lands)
  and its own lease (`ai:tg:poll:lease:{bot_id}`), writing to `inbound_events` (provider `telegram_bot`).
  *2026-12-27:* PF-M4b is done by then, so the token is entered in the panel, as a new kind of secret. The same holds for O1.
- **CM-M6-E2** The adapter: text, photos, documents, voice. P11. Handling of 403 (the user blocked the bot).
- **CM-M6-E3** Its sender module and guard. A dated amendment to TG-M6's N rules and to `test_no_outbound.py`.
- **CM-M6-E4** A Business connection, if G4 chooses it.

**Operator**
- **CM-M6-O1** Create the bot with BotFather and put its token in the server's secret file.
- **CM-M6-O2** Decide G4.
- **CM-M6-O3** Approve the TG-M6 amendment.

**Acceptance**
- **CM-M6-A1** The moderation bot's token, groups and alert group are untouched (runtime guard plus the extended
  tests).
- **CM-M6-A2** The support bot never sends to a group.
- **CM-M6-A3** The direct-message flow works end to end.
- **CM-M6-A4** A 409 conflict on the support bot does not affect moderation.
- **CM-M6-A5** A dead support poller alerts within 5 minutes.

**Rollback.** Stop the service; revoke the token in BotFather.

### CM-M7 — Inbox operations and analytics

**Needs:** CM-M4.

It also receives what the pilot MVP deferred (PD-23).

**Engineering**
- **CM-M7-E1** Routing rules (channel, account, label, keyword → team) and optional round-robin.
- **CM-M7-E2** Business hours per team (P12), dated closures, SLA policies, auto-snooze and auto-resolve.
- **CM-M7-E3** Search: by contact, identity and label in SQL; message text through Python request rows, using the
  same normaliser.
- **CM-M7-E4** The §8.4 analytics pages.
- **CM-M7-E5** Teams and team members (moved from PF-M3), team visibility, and the supervisor and viewer roles
  (multi-tenant §7.2), expand-only.
- **CM-M7-E6** Snooze: the `snoozed` status, `snoozed_until`, and the return on time or on the next inbound.
- **CM-M7-E7** Phone masking for supervisor and viewer, and an audited reveal.
- **CM-M7-E8** Deferred sends, each verified against Meta's limits when started: interactive messages, audio and
  video, mark-read (⚠).
- **CM-M7-E9** The Archived filter and the unarchive and restore buttons (multi-tenant PF-M6-E9; until then an
  operator script).

**Operator**
- **CM-M7-O1** Define teams' hours, SLAs and routing rules.
- **CM-M7-O2** Confirm the supervisor and viewer columns of the role matrix, and who sees unmasked numbers.

**Acceptance**
- **CM-M7-A1** Routing-rule tests pass.
- **CM-M7-A2** Business hours affect automated messages only.
- **CM-M7-A3** Analytics match fixture expectations exactly, and there are no averages (existing test extended).
- **CM-M7-A4** Search is tenant-scoped (leakage test).
- **CM-M7-A5** Team visibility for agents, supervisors and viewers follows the matrix (tests per role).
- **CM-M7-A6** A snoozed conversation returns at its time or on the next inbound, whichever comes first (test).
- **CM-M7-A7** Every phone reveal writes an `audit_events` row (test).

**Rollback.** Disable rules; the pages are read-only. The new columns and roles are additive.

### CM-M8a — Notifications and campaigns *(added 2026-12-31, decided by the operator)*

**When:** after the pilot (CM-M4), before PF-M5 and the second organisation (master §4.9). **Needs:** CM-M3, CM-M4, PF-M6b (its lists and recipients are data classes, R-11).

**For whom:** any organisation, whatever it sells: a school, a shop, a clinic, an office. Nothing in the code, the tables or the screens may be made for one company or one branch. "Tell those who asked that the
course has opened" is one ready-made example among others. Everything is used by people without technical knowledge.

| | Example: training | Example: shop | Example: clinic |
|---|---|---|---|
| **A list** | Waiting for the evening group | Wants to know when it is back in stock | Check-up due |
| **A notification** (they asked or bought) | What you bought is ready | Your order is on its way | Your appointment is tomorrow |
| **A campaign** (an offer) | A new course opens | Weekend sale | A new service |

**Engineering**
- **CM-M8a-E1 Lists.** An organisation makes its own lists, with its own names. A person joins by a form, a file, an agent or the organisation's own system. Each membership keeps what they agreed to, the proof and
  the date. A person can leave one list and stay on another.
- **CM-M8a-E2 People we write to first.** Until now a contact exists only after somebody wrote. A list may bring people who never did: the number is checked, and later joined with their WhatsApp ID (023 receiving I).
- **CM-M8a-E3 Two kinds, decided by Meta's category of the template.** Utility: something the person asked for or bought. Marketing: every offer and every announcement of something new, also when people asked to hear of it
  (Meta's rule). The screen says which one it is, and why, before it is sent.
- **CM-M8a-E4 Ready-made starting points.** "It is available now", "What you bought is ready", "Reminder", "Payment received", "Offer", "News". Each has a text in Arabic and English with named values, and the kind of
  list it needs. An organisation copies one and changes it. They are data, not code, so that new ones need no release.
- **CM-M8a-E5 Three steps on one page:** *Who* (a list), *What* (a starting point, with a preview as it looks on a phone), *When* (now or later). Before the last button: how many get it, how many do not and why, and a try
  to one's own phone. Everyday words only, no IDs, Arabic and English, on a phone too.
- **CM-M8a-E6 Sending.** Each recipient is one row of `outbound_messages` (origin `broadcast`) through the one sender, with every rule asked again right before it leaves. The same notice reaches a person once, however often it is
  started and on however many lists they are. Pace and Meta's daily number of people are kept; a cap per person (G13); a drop in quality pauses it. Pause and cancel work at once.
- **CM-M8a-E7 Results:** sent, delivered, read, answered, not sent with its reason, stopped the offers. Counts for each campaign, no scores.
- **CM-M8a-E8 The inbox stays quiet.** A message to many opens no conversation. An answer does, and shows which message it answers.
- **CM-M8a-E9 A connection to the organisation's own system:** signed calls such as "this person joined this list" and "this is available now", with a key per organisation in the vault. A file does the same without a
  developer. InjazEdu's website is the first user, and gets nothing that others do not.
- **CM-M8a-E10 Stops.** As since CM-M2 (023 EC-14). New: Meta's refusal 131050 is stored as a stop of offers; an organisation may add its own words and change the question's text. **No stop button is added to a template
  by itself;** whoever writes the template decides.
- **CM-M8a-E11 Controls (R-12):** a switch per organisation, separate permissions to prepare and to approve, history, and a status on System health.

**Operator**
- **CM-M8a-O1** Decide the caps (G13), and who approves.
- **CM-M8a-O2** A field on InjazEdu's own forms that asks for the agreement to WhatsApp messages. The requests there today have none, so the people on them cannot simply be written to with offers.
- **CM-M8a-O3** Verify InjazEdu's business at Meta. Without it, 250 people in 24 hours are the most.

**Acceptance**
- **CM-M8a-A1** Two organisations of different branches each make a list, a notification and a campaign, without a change in the code (test with two sets of names).
- **CM-M8a-A2** A person who never used it sends a first campaign in the test, from an empty page, without help.
- **CM-M8a-A3** 0 offers to people without an agreement; 0 to people who stopped them; notifications still reach the latter.
- **CM-M8a-A4** Starting the same notice twice, two lists with the same person, and a restart in the middle: one message for each person.
- **CM-M8a-A5** Never more than 80 % of what is left of Meta's daily number; answers of agents do not wait behind it.
- **CM-M8a-A6** A drop in quality pauses it within one batch of statuses.

**Rollback.** Switch it off; what waits is cancelled. Sending is per row, so it ends at once.

### CM-M8 — More for campaigns

*Changed on 2026-12-31: its first version is CM-M8a, with all that was planned here (audiences by consent, caps, pace, pause, approval, results). What stays here comes later, if it is wanted: series of messages by themselves, groups made
by behaviour, comparing two texts, and other channels than WhatsApp.*

### CM-M9 — One-time passwords (OTP) *(added 2026-12-31; later)*

**Needs:** CM-M8a's signed connection. A milestone of its own, because it has other rules than a message:
- **CM-M9-E1** Meta's category `authentication`, which every rule refuses today, with its fixed text and copy button.
- **CM-M9-E2** It is not touched by a stop of offers. After a stop of everything the organisation's system gets a clear "no" at once, and uses another way (SMS or email, its own).
- **CM-M9-E3** A fast lane: a code is worth nothing after a minute. It waits behind nothing, and is dropped when it is late.
- **CM-M9-E4** The code is in no log, table, history or screen. We send it; the organisation's own system makes and checks it.
- **CM-M9-E5** A permission of its own, limits per person and per organisation against misuse, and the price in the results.

### Constitution Check (answered again in each milestone's spec)

| Milestone | 1. High-risk behaviour tested · exempt | 2. Database tests | 3. `injazedu/` | 4. Git | 5. Traceable |
|---|---|---|---|---|---|
| CM-M0 | None (operator) · docs exempt | None | No | Operator | §15 CM-M0 |
| CM-M1 | Idempotency, claims, unknown outcomes, policy rules, opt-out, chaos, data-class registration | `injaz_ai_test` (existing guards; the PF-M1a PHP guard) | No | Operator | §15 CM-M1; its own spec |
| CM-M2 | Parsing, error map, inbound and outbound media, window refusal, token pause | `injaz_ai_test`; no network in tests | No | Operator | §15 CM-M2 |
| CM-M3 | Acts, visibility for the three roles, translation, no-HTTP, query counts | `injaz_ai_test` (`DatabaseTransactions`) | No | Operator | §15 CM-M3 |
| CM-M4 | Fixed-message conditions (once per conversation or period, never after an opt-out), reconciliation queries · runbooks exempt | `injaz_ai_test`; read-only production queries for acceptance | No | Operator | §15 CM-M4 |
| CM-M5 | Parsing, P10, echoes, resubscribe alert | `injaz_ai_test` | No | Operator | §15 CM-M5 |
| CM-M6 | Bot separation guard, group refusal, lease | `injaz_ai_test` | No | Operator | §15 CM-M6 |
| CM-M7 | Routing, hours, analytics SQL, search scope, team visibility per role, snooze, audited reveal | `injaz_ai_test` | No | Operator | §15 CM-M7 |
| CM-M8a, CM-M9 | Agreement and stops, once per person, caps, pauses; no code in a log | `injaz_ai_test` | No | Operator | §15 CM-M8 |

---

## 16. Operator actions

### 16.1 CM-M0 checklist (start now)

| # | Action | Notes |
|---|---|---|
| 1 | Verify InjazEdu's Meta business portfolio, and turn on 2FA for its admins | Verification documents; it can take days |
| 2 | Create a **Business** app owned by the portfolio and add the WhatsApp product | Keep the App ID and App Secret off the repo. ~~*2026-12-27:* PF-M4b registers it as a platform app, so a second organisation can use it.~~ *2026-12-29:* it is registered as InjazEdu's own app (022 D-PF-163). It must be in Live mode |
| 3 | Register the app's **test number** and up to the allowed test recipients | For CM-M2 |
| 4 | Get the **dedicated number**: it must receive an SMS or voice code and not be on WhatsApp | OCD-02 |
| 5 | Choose the display name and submit it for approval | Must match the brand |
| 6 | Add a **payment method** to the WhatsApp account | Required for billing |
| 7 | Create a System User; generate a permanent token with `whatsapp_business_messaging`, `whatsapp_business_management`, `business_management` | Password manager now; the panel ~~once PF-M4b is live~~ with CM-M2 (2026-12-27: no server file). *2026-12-29:* make the token when CM-M2 begins. One that ends after 60 days is fine: it is renewed (CM-M2-E16) |
| 8 | Set and keep the **two-step verification PIN** | Needed to re-register |
| 9 | Draft **utility templates** in Arabic and English (e.g. follow-up, ticket resolved, "we're back") | Engineering reviews the parameters (CM-M0-E1) |
| 10 | Publish **privacy-policy and data-deletion** URLs | Needed for app reviews |
| 11 | Link the Facebook Page and the Instagram professional account; ~~decide the Instagram path (G3)~~ (decided 2026-12-29: Unified Login) | CM-M5 |
| 12 | Prepare **App Review**: use cases and screencasts for `pages_messaging`, Instagram messaging, Human Agent | Submit at CM-M5 |
| 13 | Define **consent capture**: forms, LMS checkbox, wording per purpose | For templates and CM-M8 |
| 14 | **Stop bulk broadcasts** from the Business-app numbers; add opt-out wording; set the Business app's away message on the old numbers to point to the new number | §11; record the date. The new number's own greeting and away texts are item 16. |
| 15 | Choose the pilot team, hours and FRT targets (G15) | CM-M4 |
| 16 | Draft the new number's greeting and away texts, Arabic and English, and its weekly hours | OCD-19; approved at CM-M4-O7 |

### 16.2 Per milestone

| Milestone | You |
|---|---|
| CM-M1 | Approve the data model, the policy wording and the keyword lists |
| CM-M2 | Webhook configuration in the Meta app; the tokens in the panel (2026-12-27: PF-M4b); the end-to-end checklist |
| CM-M3 | Two agents for the walkthrough; an Arabic review |
| CM-M4 | Team, hours and targets; the greeting and away texts; go-live; announcement; daily review; drill; sign-off |
| CM-M5 | App Review; Conversation Routing; account linking; outage drill |
| CM-M6 | Create the bot; its token in the panel; decide G4; approve the TG-M6 amendment |
| CM-M7 | Teams, hours, SLAs, routing rules; the supervisor and viewer matrix and unmasked numbers |
| CM-M8a | Decide on caps and who approves; the agreement on InjazEdu's forms; verify the business at Meta |
| Every milestone | Git (branch, commit, PR, merge) and deploy |

---

## 17. Deployment, rollout and rollback

**Switches**
- `channel_accounts.sending_enabled`, default false: an account can **receive** before it can **send**.
- `auto_messages.enabled` per account and kind, default false (OCD-19).
- `/inbox` access by membership.
- Rollout modes for anything AI (DE plan).

**Pilot rollout**
1. Test number only.
2. Dedicated number registered with sending off: staff phones test receiving.
3. Sending on: staff test replies.
4. Announce to a small cohort.
5. Widen.

**Rollback levers**
- Disable sending (instant).
- Unsubscribe webhook fields in the Meta app.
- Hide the panel.
- Revisions downgrade only while their tables are unused. The data is kept, subject to PF-M6b's retention engine
  and PF-M6a's erasure.

**Compatibility.** Nothing here touches moderation's tables, bot, queues or screens (C-2, C-9, C-10). The one
exception is CM-M6's dated amendment, which is scoped by bot.

## 18. Risks, limitations and open decisions

| Risk | Control |
|---|---|
| Meta policy or pricing changes | Sources re-checked when each milestone starts; the policy engine is versioned |
| Business verification or App Review delays | Start CM-M0 now; swap CM-M5 and CM-M6 if needed |
| The new number is restricted anyway | §11; quality guards; the runbook |
| Service-message cost beyond 1,000/month | Usage facts (PF-M8); a weekly cost check during the pilot ⚠ country rates |
| Panel load from polling | Budgets; measurement; Reverb trigger |
| Duplicate contacts (number changes, BSUID) | Manual, audited merge |
| Messenger webhook disabled after 1 h | Alert ≤ 5 min; resubscribe drill |
| One VPS | PF-M0 backups and monitoring; a second-host trigger (G14) |
| Fixed messages annoy customers or read as a person | Off by default; once per conversation or closed period; never after an opt-out; wording you approve; never claims to be a person (OCD-19) |
| The trimmed MVP is missing something agents need | The pilot's daily review; CM-M4-E4 fixes; CM-M7 holds the deferred list |

**Limitations**
- No history import for the old numbers.
- No coexistence.
- No antivirus scanning (❓).
- Unknown send outcomes can stay unknown when no status arrives.
- In the pilot: no teams, snooze, interactive messages, audio or video sends, or read receipts to the customer
  (PD-23). Internal unread tracking is in (OCD-21).

**Open decisions**
- G1: the ingress hostname.
- ~~G3: the Instagram path.~~ *Decided 2026-12-29:* Unified Login, with two questions for the start of CM-M5.
- G4: Telegram Business connection.
- G12: when to take the Tech Provider path. *How* is decided (2026-12-29, master plan §4.8).
- G25: the company that owns the platform's Meta business.
- G13: broadcast caps.
- G15: pilot FRT targets.
- The greeting and away texts and hours (CM-M4-O7).
- Antivirus.
- The reopen window length.

---

## Appendix — Sources (checked 2026-12-06/07)

**WhatsApp (developers.facebook.com)**
- `/docs/whatsapp/pricing` and `/docs/whatsapp/pricing/updates-to-pricing`
- `/docs/whatsapp/messaging-limits`
- `/docs/whatsapp/access-tokens`
- `/docs/whatsapp/cloud-api/overview`, `/get-started`, `/guides/set-up-webhooks`, `/reference/messages`,
  `/reference/media`
- `/docs/whatsapp/embedded-signup` and `/docs/whatsapp/embedded-signup/onboarding-business-app-users`
- `/docs/whatsapp/solution-providers/get-started-for-tech-providers`
- `/docs/whatsapp/overview/policy-enforcement`
- `/documentation/business-messaging/whatsapp/business-scoped-user-ids/`, `/throughput`, `/changelog`,
  `/solution-providers/app-review`

**Policy and terms**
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

Items marked ⚠ were not confirmed on an official page and are re-checked when their milestone starts.
