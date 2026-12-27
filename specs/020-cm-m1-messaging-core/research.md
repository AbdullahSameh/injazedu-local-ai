# Research: CM-M1 — The messaging core, with a fake channel

**Date**: 2026-12-25 · **Spec**: [spec.md](spec.md) · **Decisions**: D-CM-01…D-CM-22 · **Findings**: F60…F74, continuing 019's
F51–F59.

Read in our code and on Meta's own pages on 2026-12-25. The draft of revision `0019` was run on `injaz_ai_test` in one transaction
and rolled back (F69). Production was not touched.

## 1. Findings

### Meta's rules, read again (omnichannel §18)

**F60 — The 24 hours.** "When a WhatsApp user messages you or calls you, a 24-hour timer called a customer service window starts.
If the user messages or calls you again before the timer expires, the timer resets to 24 hours." Outside it, only approved
templates ([service messages][m1], [messaging policy][m2], updated 2026-01-01). Not stated: which timestamp starts it, and whether
a reaction counts. A call also opens it; calls are not part of our plan. → D-CM-09

**F61 — Stop.** "You must respect all requests (either on or off WhatsApp) by a person to block, discontinue, or otherwise opt out
of communications from you via WhatsApp" ([policy][m2]). It is not limited to messages that we start. No page read says what holds
when that person writes again. A consent must name the business and say that the person agrees to receive messages ([opt-in][m3]).
→ EC-2, EC-3, EC-4

**F62 — Order and late reports.** "The order in which messages are delivered is not guaranteed to match the order of your API
requests." To keep an order, wait for the previous one ([service messages][m1]). A message can wait for the customer's phone for
up to 30 days, so a status can come weeks later. No page read says whether statuses can repeat or change their order. We assume
both. → EC-10

**F63 — WhatsApp's own id for a person (BSUID).** Up to 128 characters after a country prefix; one per person and business
portfolio; always present in message deliveries, while the phone number can be missing; it changes when the person changes their
number, which is announced by a system message ([business-scoped user IDs][m4], read in part). → FR-1207. **For CM-M2:** that
system message, and sending to a BSUID with `recipient` instead of `to`.

[m1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages
[m2]: https://whatsappbusiness.com/policy/
[m3]: https://developers.facebook.com/docs/whatsapp/overview/getting-opt-in
[m4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids
[m5]: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-categorization

### Our own code

**F64 — The scheduler cannot be the dispatcher.** It opens no database connection (014 S3), and no job may run more often than its
5-second round (V3). While a worker is down, a 5-second job would leave 17,280 tasks a day in Redis. Dramatiq's age limit is no
way out: it moves an expired task to the failed ones, and System health would show them for a week. → D-CM-03

**F65 — Every new task takes the organisation first** (check 5 rule c, 016 C4), and a delivery has none until its account is
found. → EC-7, D-CM-02

**F66 — The retention engine refuses what it does not know.** `retention_dry_run()` raises for an unknown class, and the daily job
would log an error every night. A class's clock must be a column of its own table, but the approved clocks of messages and
contacts (`resolved_at`, the last message) are on others. `purge_content()` is pinned by its hash and already refuses an unknown
precondition. → D-CM-14

**F67 — The conformance test has no exception for a global key.** Its rule 2 refuses `channel_accounts (provider, external_id)`,
which MTD-03 wants. → D-CM-15

**F68 — Communication may not import moderation** (check 2), where the Arabic normaliser lives until KB-M1 moves it. → D-CM-12

**F69 — The draft revision works as each real role.** Run twice on `injaz_ai_test` on 2026-12-25, the second time with the notes,
the labels, all privileges and the retention classes. Both runs were rolled back:
- a repeated request number gave the same reply; the second reply of a conversation could not be taken before the first; the first
  could be taken once;
- "unknown" with "read", "sent", "sent" again and "failed" ended as accepted and read, with three status rows and one sent event;
- a status that came before the send was recorded was applied when it was;
- an older stop that was stored after a newer start did not win;
- a conversation reopened after 71 hours, and a new one started after 73;
- refused: another organisation's context, a row that points to another organisation, a second account with the same number, a
  person who is not a member, a reply to a resolved conversation, a changed text, a deleted event, an unsigned delivery, resolving
  with an unseen message, and the panel reading a delivery or writing a decision or a message;
- the six classes count correctly, the Telegram classes still answer, and `purge_content` refuses the new purge class.

Not tried: two real sessions at once. That needs stored rows, so it belongs to the build's tests (T1219, T1225).

**F70 — The plan disagrees with itself, or leaves a gap, in seven places:**
- the status key (master §6.3 and omnichannel §5) → D-CM-08;
- the send states (master §5.4 says sent and failed; omnichannel §5 says accepted, rejected and blocked). The second is used;
- `author_kind` and `origin` say the same → D-CM-06;
- P4 and P5 speak of a purpose that no column holds → D-CM-06;
- the 24 hours are computed "in the pure domain" (E2) and "in one view for PHP and Python" (§4) → D-CM-09;
- `outbound_messages` and `policy_decisions` point to each other → D-CM-07;
- the contract reads raw bytes, and the table keeps JSON → D-CM-11.

**F71 — A provider's message number may hold a phone number.** ⚠ WhatsApp's are known to encode it; to be confirmed in CM-M2. They
are treated as personal: never in a log line, an event or a decision.

**F72 — Two traps of the database.** Its error text repeats the values of the refused row (seen in F69). And `jsonb` refuses the
character `\u0000`, which any sender can put into a message. → D-CM-13

**F73 — The words, tried with the real normaliser** (2026-12-25). Every word of the spec's table is found in each of its
spellings, no word is in two lists, and none of the words left out is found. Two things changed the draft list: "أبدًا" (never)
and "ابدأ" (start) become the same word, so "ابدأ" alone is out; and "الرسايل", a common spelling, was not found, so it is listed.
→ EC-1

**F74 — Can a customer's own inquiry be the permission for a follow-up?** Read on 2026-12-26, for the operator's question on EC-3.
**Meta neither confirms nor excludes it.** What its pages say:
- Permission is required: "You may only contact people on WhatsApp if: (a) they have given you their mobile phone number or
  username" and "(b) you have received opt-in permission from the recipient confirming that they wish to receive" subsequent
  messages or calls ([policy][m2], updated 2026-01-01). The page on service messages repeats it: "you can only send messages to
  WhatsApp users who have opted in to receiving messages from you" ([service messages][m1]).
- The method is ours: "You are solely responsible for determining the method of opt-in" ([policy][m2]). It "can be general". The
  person must be told that they opt in, and to which business ([opt-in][m3]). A first message alone does not show that; one line
  of notice does.
- Its examples of methods are SMS, website, phone and paper. A message from the customer is neither listed nor ruled out
  ([opt-in][m3]).
- Within the window: "You may reply to a user message without use of a Message Template as long as it's within the 24-hour
  customer service window" ([policy][m2]).
- After it: "you may only send messages via approved Message Templates" ([policy][m2]).
- Utility templates are made for this: they "Enable businesses to follow up on user actions or requests". They must be
  non-promotional, and "specific to or requested by the user" or essential to them. A template with mixed or unclear content
  becomes marketing ([categories][m5]). No example is exactly a support follow-up after the window, so the approval of our wording
  is the proof.
- An agreement per category is listed under best practices, not as a rule ([policy][m2]).

The law was not settled here. Commentary on Saudi Arabia's data protection law says that marketing needs consent, and that its
regulations were under consultation in October and November 2026. The legal review (G2) decides. → EC-3, D-CM-22

## 2. Decisions

| ID | Decision | Rejected | Why |
|---|---|---|---|
| D-CM-01 | **Postgres is the work list.** Tasks carry two ids; losing one costs a minute | Sending the content through Redis | R-1; A7 |
| D-CM-02 | **The dispatcher finds the organisation,** and hands out `process_inbound_event(tenant_id, event_id)`. It is the one task without an organisation, by name in check 5. The worker checks again that every account in the delivery belongs to the organisation it was given | Routing in the worker; organisation 1 as a constant | F65; a forged pair must fail (ISS-64) |
| D-CM-03 | **The scheduler only sends the dispatcher,** every 5 seconds, and not again within 60 seconds while one still waits (a Redis mark). A stopped worker finds one a minute, each a short pass | A second scheduler; a loop that holds a worker thread; Dramatiq's age limit | F64 |
| D-CM-04 | **Dramatiq never retries these tasks.** The dispatcher is the only way back | Both | One place to count tries |
| D-CM-05 | **A try is counted in a step of its own before the work.** | Counting when it is handed out, or in the same step as the work | A delivery that kills the process must stop too; waiting must not count |
| D-CM-06 | `outbound_messages` has `origin` and `purpose`, no `author_kind` | Three columns that can contradict each other | F70. A draft of the AI that a person sends is `agent`, with that person |
| D-CM-07 | Only `policy_decisions` points to the reply; the latest row is the current one | Both directions | F70; a retried reply has several decisions |
| D-CM-08 | Status key `(tenant_id, channel_account_id, provider_message_id, status, provider_ts)` | The outbound id in the key: unknown for an unmatched status | F70; the same scope as `messages` |
| D-CM-09 | **The view `channel_thread_window` is the only definition of the 24 hours,** from the provider's own time of the last message. The engine gets "open: yes or no" | A second one in Python | One definition. The provider's time is never later than ours, so we close first |
| D-CM-10 | **The state after a send is set by one database function,** whether the answer or a status came first | Two paths in Python | F69; the event and the message row exist exactly once |
| D-CM-11 | An adapter reads the decoded JSON. The signature is checked on the bytes, by PF-M4a | Storing the bytes as well | F70 |
| D-CM-12 | **The task passes the normaliser in,** as a parameter | Copying it; moving it now | F68; DE-M1a's pattern (D-DE-03); KB-M1 moves it |
| D-CM-13 | Only the kind of an error is logged or stored. `record_inbound()` removes `\u0000` before storing, and keeps the hash of the original bytes | The error's text | F72. PF-M4a uses the same function |
| D-CM-14 | **Six retention classes with a precondition that names the approved clock,** and `retention_dry_run` extended for them. `purge_content` is not touched | A clock from another table; leaving them out | F66; A9. A message is never older than its conversation's end, so its own time is a safe first test |
| D-CM-15 | The conformance test gets a list of global keys, each with its reason: one entry | Leaving the table out of the test | F67 |
| D-CM-16 | **Deliveries of one account take turns** in the step that finds the contact (a lock per account) | A unique index and a second try | A person with two addresses would otherwise become two contacts |
| D-CM-17 | `resolve_channel_account` is an ordinary function now. PF-M5 makes it a definer function, owned by `ai_routing` | The role now, with a superuser step in production | No row-level security exists yet. The name and the answer stay |
| D-CM-18 | **The fake channel is in `tests/support/`,** and the list of channels in the application is empty | In `app/`, as the fake model is | EC-15 |
| D-CM-19 | An unexpected error in an adapter means "unknown" | "Rejected" | Nobody can prove that nothing was sent |
| D-CM-20 | **Narrow column rights** on `inbound_events` and `outbound_messages`, by REVOKE and then a smaller GRANT, as `0014` did | A trigger; trust | FR-1221, FR-1232. It takes rights away and adds none |
| D-CM-21 | **Storing an outcome is tried again,** up to three times, when the database refuses it for a moment | Letting the reply become "unknown" | The outcome is known, and nothing is sent again. Two transactions can block each other (a status and an answer for one conversation) |
| D-CM-22 | **The permission for a follow-up is read from the conversation** (`customer_wrote`), and not written as a consent | A `contact_consents` row for each customer who writes | The message is the proof. A row would say "opted in" where nobody said so, and would need care when a stop follows |

## 3. Risks

| Risk | What limits it |
|---|---|
| Tables designed before WhatsApp is connected do not fit | The columns follow Meta's documented fields. CM-M2 comes next, and can add. Nothing real is stored before PF-M4a |
| The worker is shared with moderation: a slow channel holds its 8 threads | 30 seconds at most per send; the volume is small. CM-M2 measures, and a separate service is a change to one file |
| A stop word is missing, and a customer is written to again | An agent can record a stop by hand from CM-M3. The word list grows by one line. The pilot's daily review reads the opt-outs |
| Row-level security (PF-M5) will hide rows from the retention count, which runs without an organisation | Noted for PF-M5 in its plan: the count must go through each organisation |
| The milestone grows | US1 to US4 are the milestone. No screen, template or file is touched |

## 4. Implementation record

### 4.1 Baseline (T1201, 2026-12-26, revision `0018`)

- `make check`: green. Python 2494 passed (2651 in that run, with 157 new pure tests of CM-M1 already there), 9 skipped, 2 deselected. PHP
  853 tests, 15,358 assertions.
- Queries of a page: `PanelQueryBudgetTest` holds them, and no page was added.

### 4.2 The gate (T1243, 2026-12-26, revision `0019`)

- `make check`: green. Python 3046 passed, 9 skipped, 2 deselected. PHP 853 tests, 15,428 assertions. The Python suite takes about a minute
  longer than before.
- **Existing tests that changed,** each with a dated note (FR-1237): the retention classes (`test_migration_0014.py`, `test_operator.py`,
  `test_run.py`), the health parts, queues and jobs (five Python files, three PHP files), the scheduler's registry, check 5, the leakage
  suite, and `test_queue_isolation.py`, which pins the queues of `ai-worker` and was found by the run. No moderation test changed what
  it says about moderation.
- **Seven deliberate faults** were put into the code, one at a time, to see whether the tests notice. Six were caught. The seventh was
  not: an "unknown" answer that comes after a status already settled the reply. The code was right; its test was missing and is there now.
- **Secret scan.** It reads tracked files only, so its rules were also run over the new files. One constant had a name that looks like a
  credential and was renamed.

**What the build changed in the design:**
- **The order of a person's addresses is ours** (Core C2). `jsonb` does not keep the order of a body's keys, so an adapter that trusted
  it would have joined people by their phone number first. A test found it.
- **Resolving needs the last message the person saw** (`newer_message`), and a repeated message is skipped before anything else (C4).
  Both came out of the review of the contracts, before the code.
- **Codes are held by a CHECK,** so that no error text can be stored as one.
- No table description in Python: the code writes plain SQL.
- The panel's side of the shared functions is tested in Python with the panel's login (T1240).

### 4.3 Development (T1244, 2026-12-26)

Done by the agent:
- `0018 → 0019` with `make migrate`, then `make up`. 90 messages, 33 items, 18 incidents, 5 alerts, 37 predictions and 125 audit events
  before and after. `/health` is `ok`; `messaging` is `ok`, and the scheduler has 3 jobs.
- **Step 3.** The worker was stopped for three minutes: 3 dispatches waited, System health said Worker stopped and Messaging working.
  After the start: nothing waits, no new failed task.
- **Step 4.** One delivery by hand stayed `pending` without a try, and Messaging said "1 waiting" (attention). It was removed.
- No service logged a warning or an error.
- `queues` is `degraded` in development because of old failed tasks of the test suites (43 and 2171), as in 018 `research.md` §4.3.

**The operator (2026-12-26):** Messaging says Working in both languages (step 2). They asked about the failed test tasks under Queues,
which are now P6 in `docs/plan/side/test-issue.md`. Step 5 has no report of its own; they merged after it.

### 4.4 Production (T1246, 2026-12-26)

Deployed alone by the operator as `4140e59` (PR #34), `0018 → 0019`, at about 16:33 UTC, after the dump
`…T163248Z-before-75e8d1b4957a`. The agent then read production, read-only, from 16:33 to 16:36 UTC:

| Check | Result |
|---|---|
| Revision | `0019`, 18 new tables, all of them empty |
| `/health` | `ok`, every component `ok`, `messaging` included |
| System health | all nine parts `working` |
| Scheduler | 3 jobs; `channel_dispatch` goes out every 5 seconds |
| Worker | serves `default`, `channel_inbound` and `channel_outbound`; 88 MB of 768 MB |
| Queues | five, nothing waits, no failed task |
| Privileges | the panel cannot read a delivery or change a reply; the worker can change a reply's state and not its text |
| Retention | nine classes, none approved; the two purge classes are off; no purge; `purge_content` has its pinned hash |
| Logs | no warning or error in any of the six services |
| Live traffic | the first Telegram update after the deploy (16:35:11, a `chat_member`) was processed in 0.5 s. **No message had come yet, so a prediction after the deploy was not seen** |

**The next day (2026-12-27, 00:53–01:05 UTC, read-only): good (SC-1214).**
- `retention_daily` started at 00:00 UTC and counted all nine classes without an error. Nothing is approved, and nothing was purged.
- `inbound_events`, `channel_accounts`, `outbound_messages` and `contacts` are still empty. All nine parts of System health are `working`, `/health`
  is `ok`, no failed task waits, and no Telegram update is unprocessed.
- 20 Telegram messages came after the deploy, and 11 predictions were made for them.
- **Found on the way, not from CM-M1:** three moderation tasks ended in a database deadlock on 2026-12-26 (`sweep_unjudged_bursts` twice,
  `evaluate_attention` once). Dramatiq tried them again and they went through. Postgres's log has such deadlocks on every day since
  2026-11-11, between 1 and 36 a day. Recorded in `docs/plan/side/moderation-deadlocks.md`.

