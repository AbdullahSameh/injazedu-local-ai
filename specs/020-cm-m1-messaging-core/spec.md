# Feature Specification: CM-M1 — The messaging core, with a fake channel

**Feature Branch**: `cm-m1/messaging-core` (suggested; the operator creates it)
**Created**: 2026-12-25
**Status**: Approved by the operator on 2026-12-26 (CM-M1-O1, CM-M1-O2, EC-1…EC-15), with EC-3 changed as they asked: no consent
steps beyond what Meta and the law require. Live in production since 2026-12-26 (`4140e59`, PR #34); closed
2026-12-27, after the check of the first night.
**Input**: "Start the milestone" (operator, 2026-12-25). The sources are:
- the plan of record, `docs/plan/communication/omnichannel-communication-plan.md` §15 (CM-M1), with §3–§7 and §12–§14;
- the master plan's §5.5 (R-1…R-12), §6 (reliability) and §14.4 (PF-M4-E2 and E4, delivered here);
- `docs/plan/platform/multi-tenant-architecture.md` §5, §6.3, §8 and §10;
- Meta's published rules, read again on 2026-12-25 (`research.md` F60–F62), and again on 2026-12-26 for EC-3 (F74).

## Overview

InjazEdu's team will answer customers on WhatsApp from the panel. Before any real number is connected, the part that must never go
wrong is built and tested on its own:
- **every message a customer sends is kept once,** in the right conversation, whatever fails on the way;
- **every reply leaves at most once,** and only if the rules allow it at that moment;
- **a customer who says stop is not written to again** until they want it.

It is tested with a **fake channel**: test code that behaves like WhatsApp, including its failures. Nothing is sent to anyone, no
number is connected and no screen for agents exists yet. Those come with PF-M4a (the public address), CM-M2 (WhatsApp) and CM-M3
(the inbox).

## For your approval

| | What | Where |
|---|---|---|
| **1** | The data model: 18 tables | [Below](#1-the-data-model-cm-m1-o1), in detail in [data-model.md](data-model.md) |
| **2** | The wording of the 14 sending rules, in English and Arabic | [Below](#2-the-sending-rules-cm-m1-o1) |
| **3** | The stop and start words | [Below](#3-the-stop-and-start-words-cm-m1-o2) |
| **4** | The engineering calls EC-1…EC-15 | [Clarifications](#engineering-calls-made-while-writing-this-spec) |

**Four of the calls change what customers or agents experience:** EC-1 ("إلغاء" is not a stop word), EC-2 (what stop blocks), EC-3
(a customer who writes may be followed up) and EC-5 (72 hours to reopen).

### 1. The data model (CM-M1-O1)

| Table | One row is | Personal data |
|---|---|---|
| `inbound_events` | one signed delivery from a provider, as it arrived | yes, the whole body |
| `channel_accounts` | one number, Page or bot. **Sending is off until someone switches it on** | no |
| `contacts` | one person | name |
| `contact_identities` | one address of that person on one account (WhatsApp id, phone, …) | yes |
| `contact_consents` | one "yes" or "stop", with its proof. Never changed or deleted | no |
| `channel_threads` | one person on one account, with the time of their last message | no |
| `conversations` | one episode: open, pending or resolved. At most one unresolved per thread | no |
| `conversation_events` | one thing that happened in it. Never changed or deleted | no |
| `messages` | one message received, or accepted by the provider | text |
| `message_attachments` | one file of a message (downloaded from CM-M2) | no |
| `outbound_messages` | one message to send, and what became of it | text |
| `message_status_events` | one "sent", "delivered", "read" or "failed" from the provider. Never changed or deleted | no |
| `policy_decisions` | one answer of the sending rules, with its reasons. Never changed or deleted | no |
| `message_templates` | one approved WhatsApp template (filled from CM-M2) | no |
| `labels`, `conversation_labels` | the organisation's labels, and where they are applied | no |
| `quick_replies` | one saved answer | no |
| `conversation_notes` | one internal note. It has no way to a customer | text |

All of them belong to one organisation, except `inbound_events`, which is stored before the organisation is known. Nothing in them
is deleted automatically (EC-9).

### 2. The sending rules (CM-M1-O1)

Every message passes them just before it leaves, whoever wrote it. "Built" says when the rule starts to work. Its wording is
approved now. The sentences appear in the panel from CM-M3.

| Rule | A message is stopped or delayed when | What the agent reads (English) | What the agent reads (Arabic) | Built |
|---|---|---|---|---|
| P1 `WINDOW` | It is not a template, and more than 24 hours have passed since the customer's last message. On Telegram: the customer never started the bot | WhatsApp: The 24-hour window is closed. Choose an approved template, or wait until the customer writes.<br>Others: The 24-hour window is closed. You can reply when the customer writes again. | واتساب: انتهت مهلة الـ24 ساعة منذ آخر رسالة من العميل. اختر قالبًا معتمدًا، أو انتظر حتى يكتب العميل.<br>غيره: انتهت مهلة الـ24 ساعة منذ آخر رسالة من العميل. يمكنك الرد عندما يكتب مرة أخرى. | **CM-M1** |
| P2 `TEMPLATE_VALID` | The template is not approved, is paused, or lacks a value or the language | This template cannot be used now: it is not approved, is paused, or a value is missing. | لا يمكن استخدام هذا القالب الآن: غير معتمد، أو موقوف، أو تنقصه قيمة. | CM-M2 |
| P3 `TEMPLATE_PURPOSE` | The template's category does not fit the purpose | This template is for another purpose. Marketing templates are for marketing only. | هذا القالب مخصص لغرض آخر. قوالب التسويق للتسويق فقط. | CM-M2 |
| P4 `OPT_IN` | It is a marketing template, and the customer has not agreed to marketing. Or it is another template after the 24 hours, and it neither follows up on the customer's own request nor is something they agreed to | The customer has not agreed to receive this kind of message. | لم يوافق العميل على استلام هذا النوع من الرسائل. | **CM-M1** |
| P5 `OPT_OUT` | The customer said stop (EC-2), or refused this purpose | After stop: The customer asked us to stop. You can reply only after they write again.<br>One purpose: The customer asked not to receive this kind of message. | بعد الإيقاف: طلب العميل إيقاف الرسائل. يمكنك الرد فقط بعد أن يكتب مرة أخرى.<br>لغرض واحد: طلب العميل عدم استلام هذا النوع من الرسائل. | **CM-M1** |
| P6 `PAIR_RATE` | Messages to one customer follow each other too fast. It waits | Sending a little later: messages to this customer are too close together. | سيتأخر الإرسال قليلًا: الرسائل إلى هذا العميل متقاربة جدًا. | CM-M2 |
| P7 `THROUGHPUT` | The number is sending at its limit. It waits | Sending a little later: the number is busy. | سيتأخر الإرسال قليلًا: الرقم مشغول الآن. | CM-M2 |
| P8 `PORTFOLIO_LIMIT` | The day's limit of new customers we may write to first is almost reached. A single message waits; a broadcast is refused | Today's limit for starting new conversations is almost reached. The message will be sent when there is room. | اقتربنا من حد بدء المحادثات الجديدة لهذا اليوم. ستُرسل الرسالة عندما يسمح الحد. | CM-M2 |
| P9 `QUALITY` | It is marketing, and WhatsApp lowered the number's quality rating | Marketing messages are paused, because WhatsApp lowered this number's quality rating. | رسائل التسويق موقوفة مؤقتًا، لأن واتساب خفّض تقييم جودة هذا الرقم. | CM-M2 |
| P10 `HUMAN_AGENT` | Messenger and Instagram, after 24 hours: it was not written by a person, or 7 days have passed | More than 24 hours have passed. Only a reply written by a person, within 7 days, can be sent here. | مرّ أكثر من 24 ساعة. لا يُرسل هنا إلا رد يكتبه شخص، وخلال 7 أيام. | CM-M5 |
| P11 `TG_START` | Telegram: the customer has not started the bot, or blocked it | The customer has not started the bot yet, or has blocked it. | لم يبدأ العميل محادثة البوت بعد، أو حظره. | CM-M6 |
| P12 `HOURS` | It is automatic (AI, workflow, broadcast), outside working hours. It waits. People's replies are never held | Automatic message: it will be sent when working hours start. | رسالة تلقائية: ستُرسل عند بدء ساعات العمل. | CM-M7 |
| P13 `AI_MODE` | It is automatic, and automatic messages are not switched on here | Automatic messages are not switched on here. | الرسائل التلقائية غير مفعّلة هنا. | **CM-M1** |
| P14 `ACCOUNT` | The number is paused, restricted or disconnected, or sending is switched off | Sending from this number is switched off or paused. | الإرسال من هذا الرقم متوقف. | **CM-M1** |

If several rules stop a message, all are recorded, and the agent reads the first in this order: P14, P5, P13, P4, P1.

Not a rule, but shown in the same place, when the provider's answer never came: *Delivery not confirmed. Check with the customer
before resending.* · *لم يتأكد التسليم. تحقق من العميل قبل إعادة الإرسال.*

### 3. The stop and start words (CM-M1-O2)

A word counts only when it is **the whole message**. Capital letters, spaces, punctuation and emoji around it, vowel marks and the
forms of alef do not matter: "Stop!", "STOP" and "ايقاف" all count; "stop sending me the wrong link" does not.

| | English | Arabic |
|---|---|---|
| **Stop** | stop · stop all · unsubscribe · opt out | إيقاف · إيقاف الرسائل · أوقف الرسائل · أوقفوا الرسائل · وقف الرسائل · إلغاء الرسائل |
| **Start** (works only after a stop) | start · unstop | استئناف · استئناف الرسائل · ابدأ الرسائل |
| **Left out on purpose** (EC-1) | cancel · subscribe | إلغاء · إلغاء الاشتراك · اشتراك · توقف · ابدأ |

The spelling "الرسايل" counts as "الرسائل".

*Amended by CM-M2 (2026-12-31), decided by the operator: "stop", "unsubscribe", "opt out" and «إيقاف» alone stop the offers only, and the customer is asked once. "Stop all", «إيقاف الكل» and «إيقاف الرسائل» stop everything.
"Stop offers" and «إيقاف العروض» are new. 023 FR-1563…FR-1566, `contracts/messaging-policy.md` K8…K12.*

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - revision `0019`: the 18 tables, three views, the shared transition functions and six retention entries;
  - the rules engine `policy_v1`, the channel contract and the fake channel;
  - two queues, `channel_inbound` and `channel_outbound`, on the existing worker, and one scheduled job, `channel_dispatch`;
  - a "Messaging" line in Platform › System health.
- **Delivered here for PF-M4a,** as master §14.4 says: PF-M4-E2 (`inbound_events`) and PF-M4-E4 (the dispatcher).
- **Amended, each with a dated "Amended by CM-M1" note beside the clause:** omnichannel plan §3 (OCD-18), §5, §6, §7 (P4, P5) and
  §15; master plan §5.4, §6.3 and §14.4; multi-tenant plan §6.3 and §10.1; 014's `contracts/scheduler.md` S2 and
  `contracts/health.md`; 015's registry; 016's contract C4; 018's `contracts/system-health.md` H1, H3 and H4.
- **Kept exactly:**
  - every moderation behaviour, screen and figure, the bot and the alerts;
  - labelling, roles, permissions, sign-in and the panel's menu;
  - the overall answer of `/health`: the new part never changes it;
  - retention: nothing is purged, and no purge is approved.

## Clarifications

### Decided by the operator earlier

- WhatsApp first, on a new dedicated number, with our own inbox (Q1, Q2; confirmed 2026-12-25: "WhatsApp first, labelling
  postponed").
- Conversations and contacts are kept and archived, never purged by time. Raw bodies are purged after 30 days, only once processed
  and preserved, and only after a separate approval (2026-12-10).
- Fixed greeting and away messages come with CM-M4, off by default (OCD-19).
- Every feature ships with its controls in the panel (R-12, 2026-12-20).

### Engineering calls made while writing this spec

Each fills a gap in the plan, or settles two places that disagree. **The operator approved them on 2026-12-26.** EC-3 is their
amended version.

- **EC-1: "إلغاء" is not a stop word.** The plan gives it as an example (OCD-18). For a school it is also how a customer cancels a
  course, often as a one-word answer to an agent's question. Taking it as "stop" would silence the agent in the middle of a
  conversation. The same holds for "إلغاء الاشتراك", "اشتراك", "cancel" and "subscribe". "توقف" alone often means that a video
  stopped. "ابدأ" alone cannot be told from "أبدًا" (never), once the forms of alef and the vowel marks are ignored: a customer
  who said stop, and then "never", would be started again. Adding a word later is one line and one test.
- **EC-2: stop blocks everything, and a person may answer again once the customer writes again.** After a stop:
  - no template and no automatic message, for any purpose, until a start;
  - no agent's reply either, until the customer sends another message. Then a person may reply, within the 24 hours;
  - one fixed confirmation is allowed. No milestone before CM-M4 sends one, and its text is approved there.

  **Meta requires** every stop to be respected. **Ours** is what follows a new message, because Meta does not say (F61): a person
  may answer, and templates wait for a start.
- **EC-3 (amended by the operator, 2026-12-26): a customer who writes to us may be followed up, with no consent step.**
  - Within 24 hours an agent replies freely. Nothing is asked, recorded or approved.
  - After 24 hours a utility template about **that customer's own request** may be sent (purpose `service`). Their message in the
    conversation is the permission. The system finds it by itself.
  - A notice that is not about their request (`utility`, such as a payment reminder) needs an agreement, which a registration form
    can give.
  - Marketing always needs its own agreement.

  What Meta requires, and what we chose (quotes and links in `research.md` F74):

  | | Meta requires | Our choice |
  |---|---|---|
  | Reply within 24 hours | No template needed | Nothing added |
  | After 24 hours | An approved template only | Nothing added |
  | Permission before messaging someone | Yes. The method is ours to choose | The customer's own request counts, for a follow-up of that request. **Meta neither confirms nor excludes this** |
  | The person is told that they agree, and to which business | Yes | One line in the greeting (CM-M4) and beside the number on the website. Nobody has to do anything |
  | A utility template | No promotion, and specific to the person's request or account | P2 and P3 check it (CM-M2) |
  | Separate agreement per category | Only recommended | Kept for marketing, by the operator's decision |

  The legal review (G2) confirms the same reading for the law, before the pilot.
- **EC-4: start restores service and utility messages, never marketing,** and does nothing for someone who never said stop. Meta
  wants a person to know what they agree to; one word does not name marketing.
- **EC-5: a resolved conversation reopens for 72 hours.** A message within 72 hours after resolving reopens it, with the same
  agent if they are still a member. Later, a new conversation starts. The plan left the length open (§18). It is a setting of each
  account, and 72 hours covers a weekend.
- **EC-6: work is handed out every 5 seconds, not every second.** The scheduler's own round is 5 seconds (014 V3). A message is
  therefore stored in its conversation, and a reply leaves, usually within 5 seconds and at most 15. CM-M2 measures it on the test
  number, before the pilot.
- **EC-7: the organisation is found before the work is handed out.** The plan let the worker find it. The project's rule is that
  every task names its organisation first (016 C4). Only the dispatcher runs without one, as the one listed exception. A delivery
  that names accounts of two organisations is kept and listed, and not processed. That cannot happen while InjazEdu is the only
  one.
- **EC-8: differences from the plan's tables** (`data-model.md` §9 has the full list):
  - a sent text is stored once, on `outbound_messages`, and not copied to `messages`;
  - `origin` alone says who wrote a message (`author_kind` said the same twice), and `purpose` is new, because P4 and P5 need it;
  - the status key gains the account, and settles master §6.3 against omnichannel §5;
  - `inbound_events` gains `state`, so "failed" and "unknown account" are facts and not guesses.
- **EC-9: retention is registered and counts only.** Raw bodies are a purge class that is neither approved nor switched on. Texts,
  names and addresses are archive classes. The daily job counts them and removes nothing (R-11, CM-M1-A9).
- **EC-10: replies in one conversation leave one after another.** The second waits until the first has an outcome, so that they do
  not arrive in the wrong order. Meta does not promise the order of two messages sent at once (F62).
- **EC-11: a resolved conversation must be opened again before a reply.** Otherwise the reply would belong to a closed episode. In
  CM-M3 the Reply button does both in one press, so an agent notices nothing.
- **EC-12: no screen for agents now.** The Controls table below says what ships and what waits, with the reason. Approving this
  spec approves the rows left out (R-12).
- **EC-13: undoing `0019` is refused once a customer's message or consent is stored.** Until PF-M4a, nothing can be stored in
  production, so it can be undone freely.
- **EC-14: three kinds of delivery are processed now: a message, a status, a reaction.** The others (template, quality and account
  changes, echoes, button presses) are recognised, and their delivery is marked "not fully read", so it is never purged. CM-M2 and
  CM-M5 process them. A reaction is stored on its message. It opens no conversation and does not extend the 24 hours, because Meta
  does not say that it would.
- **EC-15: the fake channel lives in the test code only,** so production cannot reach it. In production no channel exists yet: a
  delivery for one would wait, and a message to one would be refused.

### Waiting for the operator (none blocks the build, once this spec is approved)

- The Meta steps of CM-M0 (`omnichannel-communication-plan.md` §16.1): they block CM-M2 and the pilot.
- The legal review (G2) and the backup and monitoring vendors (G5): they block the pilot.

## User Scenarios & Testing *(mandatory)*

### User Story 1: a customer's message is kept once, in the right conversation (P1)

A customer writes "عندي مشكلة في الدخول". The provider delivers it, and delivers it again because our answer was slow. One message
is stored, for one contact, in one open conversation.

**Why this priority**: A lost or doubled customer message is the failure that no later screen can repair.

**Independent Test**: Give the system deliveries of the fake channel, repeated and out of order, and compare what is stored with
what was written.

**Acceptance Scenarios**:

1. **Given** a delivery with one message, **When** it arrives three times, **Then** there is one message and one event (A1).
2. **Given** a person who never wrote, **When** their first message arrives, **Then** a contact, an address, a thread and an open
   conversation exist, and the 24 hours start.
3. **Given** a person known by phone, **When** they write with both a phone and WhatsApp's new kind of id, **Then** it is the same
   contact, and both addresses are kept.
4. **Given** a resolved conversation, **When** the customer writes within 72 hours, **Then** it reopens. **When** they write
   later, **Then** a new one starts.
5. **Given** two messages of a new person processed at the same moment, **When** both finish, **Then** there is one contact and
   one conversation.
6. **Given** a delivery for a number that is not registered, **When** it is handled, **Then** it is kept, marked, and shown in
   System health.
7. **Given** a kind of content we do not know, **When** it arrives, **Then** the message is stored as "unsupported", and the
   delivery is marked as not fully read.

---

### User Story 2: a reply leaves at most once, and its outcome is known (P1)

An agent presses Send twice. One message leaves. The connection breaks while it is being sent: the system says "not confirmed" and
does not try again by itself. A minute later the provider reports "delivered", and the message shows it.

**Why this priority**: A customer who gets the same message three times blocks the number. A reply believed sent, and lost, is as
bad.

**Independent Test**: Let the fake channel accept, refuse, time out and answer late, and count its calls.

**Acceptance Scenarios**:

1. **Given** one reply, **When** it is requested twice with the same request number, **Then** one is stored.
2. **Given** two workers that take the same reply at once, **When** both run, **Then** the channel is called exactly once (A2).
3. **Given** a timeout after the message was handed over, **When** the worker ends, **Then** the outcome is "unknown", and nothing
   is sent again (A3).
4. **Given** an unknown outcome, **When** a status with our own reference arrives, **Then** the message becomes accepted, with the
   right delivery state (A3).
5. **Given** "read", then "sent", then "delivered", **When** all are applied, **Then** the state is "read" (A4).
6. **Given** a refusal that proves nothing was sent, and that may be tried again, **When** it happens, **Then** it is retried
   later, at most five times.
7. **Given** a worker that dies while sending, **When** two minutes pass, **Then** the outcome is "unknown".
8. **Given** two replies in one conversation, **When** both wait, **Then** they leave in the order they were written.

---

### User Story 3: the rules decide every message, and say why (P1)

**Why this priority**: One message outside Meta's rules can cost the number. There must be one place that decides, and it must
leave a record.

**Independent Test**: A table of facts and expected answers for each rule, and a check that the channel is never called without an
"allow".

**Acceptance Scenarios**:

1. **Given** each rule built now (P1, P4, P5, P13, P14), **When** its condition holds and when it does not, **Then** the answer is
   right both times, and a refusal records its code (A5).
2. **Given** a customer who wrote 23 hours and 59 minutes ago, **When** an agent's reply is about to leave, **Then** it is
   allowed. After 24 hours it is refused, and a template is offered.
3. **Given** a customer who wrote two days ago and was never asked for anything, **When** a follow-up template about their request
   is sent, **Then** it is allowed. **When** a marketing template is sent, **Then** it is refused.
4. **Given** an account whose sending is off, **When** anything is sent, **Then** it is refused before the channel is called.
5. **Given** a refused message, **When** its record is read, **Then** it holds the rules and the facts, and no message text.

---

### User Story 4: stop means stop (P1)

A customer writes "إيقاف". From that moment nothing leaves for them. A week later they ask a question, and an agent can answer it.
No automatic message and no template reaches them, until they write "استئناف".

**Why this priority**: Meta requires it, the law may, and people who are not heard block the number.

**Independent Test**: Send each word, and words that look like them, through the fake channel, and then try each kind of message.

**Acceptance Scenarios**:

1. **Given** "STOP" or "إيقاف", **When** it is processed, **Then** the stop is stored in the same step as the message, and the
   next message we would start is refused (A8).
2. **Given** "أريد إيقاف الاشتراك في الدورة", **When** it is processed, **Then** nothing is recorded as stop. **Given** a stop,
   **When** the customer writes "أبدًا", **Then** it is not a start.
3. **Given** a stop, **When** the customer writes again, **Then** an agent may reply within 24 hours, and an automatic message is
   still refused.
4. **Given** a stop, **When** the customer writes "استئناف", **Then** service and utility are allowed again, and marketing is not.
5. **Given** a start that is older than the stop and arrives after it, **When** both are stored, **Then** the stop holds.

---

### User Story 5: nothing is lost when a part fails, and the super admin sees it (P2)

**Why this priority**: The queues hold no truth. Redis and the workers will restart, often in the middle of something.

**Independent Test**: Empty Redis, or stop the worker, in the middle of a flow, and wait.

**Acceptance Scenarios**:

1. **Given** waiting deliveries and replies, **When** Redis is emptied, **Then** all are processed once it runs again, each once
   (A7).
2. **Given** a delivery that always fails, **When** it was tried five times, **Then** it is marked failed, kept, never marked
   processed, and shown in System health.
3. **Given** the worker is stopped for an hour, **When** it runs again, **Then** no delivery was marked failed for waiting.
4. **Given** System health, **When** messages wait, fail, belong to no account or were not confirmed, **Then** the Messaging line
   says how many, in both languages.

---

### User Story 6: nothing else changes, and the release can be undone (P2)

**Why this priority**: Moderation is live.

**Independent Test**: Run the existing tests, compare the moderation figures across `0019`, and apply, undo and apply it again.

**Acceptance Scenarios**:

1. **Given** revision `0019` on production's data, **When** the figures are compared, **Then** they are the same.
2. **Given** an empty messaging core, **When** `0019` is undone, **Then** the database is as `0018` left it.
3. **Given** one customer message or consent, **When** someone tries to undo it, **Then** it is refused with a clear message.
4. **Given** the release in production, **When** nothing is connected, **Then** the new tables stay empty, and nothing is sent.

### Edge Cases

- **A message arrives hours late:** its own time counts for the 24 hours, for the conversation and for the order, not the time of
  arrival. A time in the future counts as the time of arrival.
- **A status arrives before our own record of the send is finished:** it is matched by our reference. Without one it is kept, and
  applied when the send is recorded.
- **A status for a message we do not know:** kept, unmatched.
- **"Failed" and "delivered" for the same message:** delivered wins, whatever the order.
- **Two addresses that belong to two different contacts arrive together:** contacts are never merged automatically. The message
  goes to the contact of the strongest address.
- **A customer writes while an agent resolves the conversation:** if the agent has not seen the message, resolving is refused. If
  the conversation is already resolved, the message reopens it. Either way the message is in an open conversation at the end.
- **A message arrives again after its conversation was resolved:** nothing happens. It does not reopen it.
- **The assignee has left the organisation:** a reopened conversation has no assignee, so it is not hidden under a name.
- **A delivery with several messages, one of which fails:** nothing of it is stored, and all of it is tried again.
- **A delivery that is partly for an unknown number:** the known part is processed, and the delivery stays marked, so that it can
  be processed again once the number is registered. That doubles nothing.
- **A stop as the first message of a new person:** the contact and the conversation exist, and the stop holds.
- **A stop arrives while a reply is being sent:** that one reply may still arrive.
- **An empty or removed text, or a name of another script:** stored as it is. Only the comparison with the stop words is
  normalised.
- **Sending is switched off while replies wait:** they are refused with P14, not kept for later.
- **An organisation is suspended:** its replies wait, and its incoming messages are stored.

## Requirements *(mandatory)*

### Functional Requirements

**Receiving (E1, E4, PF-M4-E2, PF-M4-E4; EC-6, EC-7, EC-14)**
- **FR-1201** A delivery is stored as it arrived, once per provider and content, only with a valid signature, before anything else
  happens with it.
- **FR-1202** Every 5 seconds waiting deliveries are handed out, if they were not handed out in the last 60 seconds. The
  organisation is found first, by provider and account.
- **FR-1203** A delivery is processed as a whole or not at all, in the organisation's own context. Processing it again changes
  nothing.
- **FR-1204** A delivery is **processed**, **failed** (five tries, or unreadable), **unroutable** (an account we do not know, or
  two organisations) or **pending**. A failed or unroutable one is never marked processed.
- **FR-1205** A delivery is marked "fully read" only if each of its parts was a known kind and was applied.
- **FR-1206** A try counts when it starts, not when it is handed out, so waiting never uses up the tries.

**Contacts and conversations (E1, E4; EC-5, EC-11)**
- **FR-1207** A person is found by any of their addresses on that account, the strongest first (WhatsApp's own id, then the
  WhatsApp number, then the phone). New addresses are added to them. Contacts are never merged automatically.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/receiving.md` I: on WhatsApp a phone number never joins two WhatsApp IDs. If it comes with another ID,
  it belongs to somebody else from then on, unless WhatsApp announced the change.*
- **FR-1208** One person on one account has one thread. A thread has at most one unresolved conversation; the database refuses a
  second.
- **FR-1209** A customer's message reopens a conversation resolved within the account's reopening time (72 hours unless changed),
  turns a pending one to open, or starts a new one.
- **FR-1210** Assigning, taking, changing the status, adding a note, applying and removing a label, recording a consent and
  requesting a reply each exist once, in the database, for the panel and the workers. Each checks the organisation and that the
  person is a member, and leaves an event.
- **FR-1211** Taking a conversation that someone else holds is refused, and so is resolving one with a customer's message that the
  person has not seen. Only an active member, or a super admin, can be the assignee.
- **FR-1212** The first response is the first reply by a person after the customer's first message. An automatic message never
  counts. It is worked out from the events and never stored.

**Sending (E5; EC-8, EC-10)**
- **FR-1213** A reply is stored once per request number. A repeated request returns the same one, and a number reused in another
  conversation is refused.
- **FR-1214** Taking a reply for sending, asking the rules and recording their answer happen in one step. The channel is called
  only after "allow", at most once per take.
- **FR-1215** Outcomes: **accepted**, **rejected** (with a code), **blocked** (by the rules) or **unknown**. An unknown one is
  never sent again by the system.
- **FR-1216** It is tried again only after an answer that proves that nothing was sent and allows another try: at most five times,
  with growing pauses.
- **FR-1217** A reply that is "being sent" for more than two minutes becomes unknown.
- **FR-1218** In one conversation, a reply leaves only when no earlier one is waiting or being sent, and then at once.
- **FR-1219** A provider's status is stored once and never changed. The delivery state only moves forward: sent, failed,
  delivered, read.
- **FR-1220** A status with our reference settles an unknown or unfinished send as accepted.
- **FR-1221** The text of a reply cannot change after it was requested.

**Rules (E2; EC-2, EC-3)**
- **FR-1222** P1, P4, P5, P13 and P14 are built exactly as worded above, as `policy_v1`: the same facts always give the same
  answer. A changed rule is a new version. An agent's reply within the 24 hours never needs a consent (EC-3).
  *Amended by CM-M2 (2026-12-30), 023 `contracts/sending.md` R: `policy_v2` decides now, with P2, P3, P6, P8 and P9 as well. `policy_v1` stays as it is,
  for the decisions that name it.*
- **FR-1223** Every answer is recorded with its version, all its codes and the facts, without text.
- **FR-1224** The end of the 24 hours is worked out in one place, for the panel and the rules.
- **FR-1225** Until their milestones, AI, workflow, broadcast, greeting and away messages are refused by P13. The one confirmation
  of EC-2 is allowed by the rules, and nothing sends it before CM-M4.

**Stop and start (E6; EC-1, EC-2, EC-4)**
- **FR-1226** The words above are recognised as whole messages only, without a model. The list has a version and is the same for
  every organisation. Each organisation's own additions come with the channel settings screen (CM-M3).
- **FR-1227** A stop is stored with the message, in the same step, for service, utility and marketing, with that message as its
  proof. A start is stored for service and utility, only if service is stopped.
- **FR-1228** Consents are only added. The latest by the customer's own time holds, for each contact, account and purpose.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/receiving.md` S: the latest holds for the person in the whole organisation, and no longer for one
  number.*

**The channel contract (E3; EC-15)**
- **FR-1229** One contract covers every channel: signature and handshake, reading a delivery without side effects, sending with
  one of three outcomes, fetching a file, and its limits.
- **FR-1230** The fake channel fulfils the whole contract, with scripted outcomes, and is reachable from tests only. No test calls
  a real provider.

**Data, access and compatibility (E1, E7; EC-9, EC-12, EC-13)**
- **FR-1231** Every table carries the organisation, except `inbound_events`. The database refuses a row that points to another
  organisation's row. One provider account belongs to one organisation in the whole system.
- **FR-1232** Consents, events, statuses, decisions and messages can be added and not changed or deleted by either login of the
  application. The panel's login cannot read a raw delivery.
- **FR-1233** Every column with text or personal data is registered with its retention rule. The daily job counts each class.
  Nothing is purged.
- **FR-1234** No text, name, address, provider's message number or error text appears in a log line. A new check in `make check`
  covers the communication code, and keeps it apart from moderation in both directions.
- **FR-1235** Platform › System health has a Messaging line: working, or needs attention with how many wait more than two minutes,
  failed, belong to no account or were not confirmed in the last 24 hours. The two queues and the job appear in the lines that
  exist.
- **FR-1236** Revision `0019` only adds. Undoing it is refused while a customer's message or consent exists, and otherwise removes
  exactly what it added.
- **FR-1237** Moderation, figures, the bot, alerts, labelling, roles and the menu do not change. An existing test changes only
  where it lists or counts tables, queues, jobs, health parts, retention classes or exceptions. Each such change carries a dated
  note.
- **FR-1238** Every new text in the panel is in English and Arabic.

### Controls (R-12)

| | The messaging core | Why it is not complete now |
|---|---|---|
| **Switch** | Each account starts with sending **off**, and P14 refuses everything | No account exists. The switch comes with the account's screen (CM-M2 and CM-M3) |
| **Settings** | Stored per account: time zone, reopening time | As above. There is nothing to edit yet |
| **Status** | **Now:** Platform › System health › Messaging, the queues and the job | — |
| **Test** | The fake channel in `make check` | A test button needs a number: CM-M2, on Meta's test number |
| **Access** | **Now:** System health is for super admins | The permissions for the inbox and the channels come with their screens (017 rule: a permission is registered with its feature) |
| **History** | **Now:** every act leaves an event in its conversation, every decision a record | They are shown from CM-M3. Changes to an account are audited from CM-M2 |

### Key Entities

- **Delivery** (`inbound_events`): what a provider sent, once, and what became of it.
- **Account, contact, address, thread:** who wrote, and to which of our numbers.
- **Conversation and its events:** one episode, and everything that happened in it.
- **Message, reply, status:** what was said, what we want to say, and what the provider reports about it.
- **Consent:** one "yes" or "stop", with its proof.
- **Decision:** one answer of the rules.

## Success Criteria *(mandatory)*

- **SC-1201** Each kind of delivery, given three times in any order, leaves exactly one message and one event (A1).
- **SC-1202** In 50 rounds of two workers on one reply, the channel is called exactly 50 times (A2).
- **SC-1203** After a timeout the channel is not called again, however long the system runs, and a late status settles the message
  (A3).
- **SC-1204** All orders of the four statuses, with repetitions, end in the same state (A4).
- **SC-1205** Every rule built now has cases that pass and cases that fail, at the exact limits too, and every refusal has its
  code (A5).
- **SC-1206** The organisation tests pass for every new table, view and task. Planted texts, names and addresses are found in no
  log line (A6).
- **SC-1207** After Redis is emptied in the middle of 100 deliveries and 100 replies, all are finished within three minutes, each
  once (A7).
- **SC-1208** Every stop and start word works in every spelling of its row, and 40 sentences that contain one change nothing (A8,
  O2).
- **SC-1209** Every column with text or personal data has a rule or a written reason (A9).
- **SC-1210** With everything running, a delivery is processed within 15 seconds, and an allowed reply leaves within 15 seconds.
- **SC-1211** No organisation can read, change or point to another one's rows, by any new route.
- **SC-1212** `0019` can be applied, undone and applied again. With one customer message it cannot be undone.
- **SC-1213** The moderation figures and every existing page's number of queries are the same before and after.
- **SC-1214** One day after the deploy the new tables in production are empty, the job runs, and `/health` is `ok`.

## Assumptions

- One worker service is enough: volumes before the pilot are zero, and in the pilot a few hundred messages a day.
- InjazEdu stays the only real organisation until PF-M5 (MTD-18).
- The provider's own time of a message is right to within seconds.

## Dependencies

- PF-M1a (scheduler, health), PF-M3 and PF-M3.1 (organisations, members), PF-M6b (the retention registry), PF-M3.2 (System
  health). All are live.
- After it: PF-M4a, CM-M2, CM-M3, PF-M6a, CM-M4.

## Out of Scope

- The public address and its login (PF-M4a), WhatsApp itself (CM-M2), every screen for agents and settings (CM-M3).
- Rules P2, P3 and P6–P12, file downloads, templates' content (CM-M2 and later).
- Greeting, away and confirmation messages (CM-M4), and all AI.
- Archiving, deleting, exporting or erasing a contact, and any purge (PF-M6a). Merging contacts.
- A list of failed deliveries with a "try again" button: with the reconciliation of CM-M4, before the pilot.
- One stop for two numbers of the same organisation: before a second number is connected (`contracts/messaging-policy.md` L2).
