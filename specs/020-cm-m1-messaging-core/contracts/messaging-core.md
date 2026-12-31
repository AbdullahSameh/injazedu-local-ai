# Contract: the messaging core (CM-M1)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **The rules**:
[messaging-policy.md](messaging-policy.md)

The labels (A, I, D, P, C, O, S, B, H, N, L) are local to this contract.

## A — The channel adapter

```python
class ChannelAdapter(Protocol):
    provider: Provider
    def verify_handshake(self, query: Mapping[str, str], verify_token: str) -> str | None: ...
    def verify_signature(self, raw_body: bytes, headers: Mapping[str, str], app_secret: bytes) -> bool: ...
    def accounts(self, body: JsonObject) -> frozenset[str]: ...     # the external ids a delivery names
    def parse(self, body: JsonObject) -> ParsedBody: ...
    async def send(self, account: AccountRef, secret: Secret, request: SendRequest) -> SendOutcome: ...
    async def fetch_media(self, account: AccountRef, secret: Secret, ref: MediaRef) -> MediaStream: ...
    def capabilities(self) -> Capabilities: ...
```

- **A1** `accounts` and `parse` are pure. They raise `UnreadableBody` for a body that is not the provider's, and nothing else.
- **A2** `ParsedBody(events, complete)`. `complete` is false if any part was of an unknown kind. Each event names its account.
- **A3** The events: `InboundMessage`, `StatusUpdate`, `Reaction`, and `OtherEvent` with one of the kinds `template_status`,
  `account_update`, `quality_update`, `echo`, `postback` and `unsupported`. CM-M1 applies the first three. An `OtherEvent` makes
  the delivery "not fully read" (EC-14).
- **A4** `InboundMessage` has: the account, the provider's message number, the time, the person's addresses, their
  profile name, the kind, the text, the files, and the number of the message it replies to. A message of an unknown
  type is `kind = unsupported`, and the body is not complete.
- **A5** A provider's message number is unique inside its account. Where the provider's is not (Telegram's is per chat), the
  adapter builds one that is.
- **A6** `SendOutcome` is `Accepted(provider_message_id)`, `Rejected(code, retryable, provably_not_sent, retry_after_s)` or
  `Unknown(reason)`. `SendRequest` carries our reference, the id of the reply, which the provider returns with its statuses.
- **A7** A connection that failed before the request was written is `Rejected(retryable, provably_not_sent)`. Anything after that
  without an answer is `Unknown`.
- **A8** `Secret` never shows its value in `repr`, `str` or an error.
- **A9** The application's list of adapters is empty in CM-M1. `FakeChannel` is in `tests/support/fake_channel.py`. Its `provider`
  is one of the real four, because the database accepts no other.

## I — Storing a delivery

- **I1** `record_inbound(conn, provider, raw_body)` is the one way in. It takes the SHA-256 of the bytes, decodes the JSON,
  removes `\u0000`, inserts, and ignores a repeated one. It returns whether the row is new.
  *Amended by PF-M4a (2026-12-27): the statement is `INSERT … ON CONFLICT DO NOTHING`, without a conflict target and without
  `RETURNING`, because `ai_ingress` may not read (021 F75). "New" is the number of rows inserted. The behaviour is the same.*
  *Amended by PF-M4b (2026-12-28): it also takes the app and the address, and a repeat is recognised within one app (022 `contracts/webhook-addresses.md` D2).*
- **I2** It is called only after the signature was found valid. PF-M4a's ingress calls it; in CM-M1 only tests do.

## D — The dispatcher

- **D1** `JobSpec("channel_dispatch", 5)` sends `dispatch_channel_work()` to `channel_inbound`, unless the Redis mark
  `ai:channel:dispatch:waiting` (60 s) says that one is waiting. The task removes the mark when it starts. While the worker is
  stopped, one is added each minute; each is a short pass afterwards.
- **D2** **Deliveries.** It locks up to 100 rows that are `pending`, belong to a provider with an adapter, and were not handed out
  in the last 60 s (`FOR UPDATE SKIP LOCKED`), the oldest first. For each, it finds the accounts:

  | The delivery names | Then |
  |---|---|
  | no readable account (`UnreadableBody`) | `failed`, `bad_body` |
  | no known account | `unroutable`, `unknown_account` |
  | accounts of more than one organisation | `unroutable`, `several_organisations` |
  | at least one known account, of one organisation | `dispatched_at = now()`, and after the commit `process_inbound_event(tenant_id, id)` |

  *Amended by PF-M4b (2026-12-28): replaced by 022 `contracts/deliveries.md` F and D. A delivery is split into places, each with its own organisation, so several organisations in
  one delivery are normal; an unowned place is looked at again.*

- **D3** **Replies.** For each active organisation, in its own context: up to 100 replies that are `queued`, due (`not_before`),
  the first open one of their conversation, and not handed out in the last 60 s. After the commit: `send_outbound(tenant_id, id)`.
- **D4** In the same pass, a reply that is `sending` for more than two minutes becomes `unknown`.
- **D5** It is the only task without an organisation. Check 5 lists it by file and name.
- **D6** A pass that fails is logged with the kind of error. The next one comes 5 seconds later.

## P — Processing a delivery

- **P1** `process_inbound_event(tenant_id, event_id)` first counts the try and commits. A row that is not `pending` ends it there.
  A sixth try makes it `failed`, `error`, without any work.
- **P2** Then one transaction, in the organisation's context, with the row locked: read, check, apply every event in its order,
  and set the state. All of it or nothing.
- **P3** It finds the accounts again. One that belongs to another organisation raises `TenantSubjectMismatch`: nothing is applied,
  and only the ids are logged.
  *Amended by PF-M4b (2026-12-28): replaced by 022 `contracts/deliveries.md` C. The task is `process_inbound_part(tenant_id, part_id)`.*
- **P4** With an account that is unknown beside known ones, the known parts are applied, and the row becomes `unroutable`. Set
  back to `pending` after the account exists, it is processed again, and nothing doubles.
  *Amended by PF-M4b (2026-12-28): nobody sets a row back any more; the dispatcher looks again by itself for 7 days, and on request at any age (022 `contracts/deliveries.md` D1, U).*
- **P5** On an error everything is rolled back, and `process_error = 'error'` is stored in a transaction of its own. After the
  fifth try the state is `failed`.
- **P6** `parse_complete` is `ParsedBody.complete` and "every event was one that this version applies, and found what it needed".

## C — Contacts, conversations, messages

- **C1** The step that finds the person holds a lock on the account until the end of the transaction (D-CM-16). A delivery for
  several accounts locks them in the order of their ids.
- **C2** The person is the contact of the first of their addresses that is known, strongest first: `wa_bsuid`, `wa_id`,
  `phone` (we sort them ourselves, because `jsonb` keeps no order);
  the other channels have one kind each. Unknown addresses are added to that contact. One that belongs to another contact stays
  there.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/receiving.md` I: replaced for WhatsApp. A phone number that another contact has is taken from them,
  and a new WhatsApp ID gets a contact of its own. A former address is kept as `changed` or `taken`.*
- **C3** The thread is the contact's newest one on that account, or a new one on their strongest address.
- **C4** Under that lock, a message whose number is already stored is skipped **before anything else**, so a repeated one never
  reopens a conversation or moves a time. The unique key is the second guard.
- **C5** The time of a message is the provider's, or the time of arrival if that is earlier. `last_inbound_at` only moves forward.
- **C6** In this order: the conversation (`ensure_open_conversation`), the message, its files as `pending`, `message_received`,
  the thread's time, then stop and start (policy K).
- **C7** A reaction is stored with `kind = reaction` in the conversation of the message it is on. It opens nothing and moves no
  time. If that message is unknown, it is not stored, and the delivery is "not fully read".
- **C8** Every change of a conversation goes through the functions of data-model §5. No Python or PHP code writes `conversations`
  or `conversation_events` otherwise. Exception: C6's `message_received`.

## O — Sending a reply

- **O1** `send_outbound(tenant_id, outbound_id)` loads the reply by the pair (016 C2).
  *Amended by CM-M2 (2026-12-30), 023 `contracts/sending.md` O: a reply with a file goes to `upload_reply_file` in the file service first. At most two
  of an organisation are on their way at a time.*
- **O2** **Step 1, one transaction:** lock the row if it is `queued`, due, and no earlier reply of its conversation is `queued` or
  `sending`; load the facts; `decide`; insert the decision. `allow` → `sending`, `claimed_at`, one more attempt. Otherwise
  `blocked` with the first code. If the row is not free, the task ends.
- **O3** **Step 2, no transaction:** `adapter.send`, 30 seconds at most. A longer wait, or an error the adapter did not foresee,
  is `Unknown`.
- **O4** **Step 3, one transaction:**

  | Outcome | Then |
  |---|---|
  | `Accepted` | `accept_outbound` |
  | `Rejected`, retryable **and** provably not sent, fewer than 5 attempts | `queued`, `not_before` = the provider's pause, or 10, 30, 60, 120 s |
  | any other `Rejected` | `rejected` with the code |
  | `Unknown` | `unknown`, only if the row is still `sending` |

  A database error here is tried again up to three times, because the outcome is known (D-CM-21). After that, D4 makes it
  `unknown`.
- **O5** Each retry goes through O2 again: a new decision with fresh facts.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/sending.md` D: a reply can also wait, for a rule or because Meta says so. That is no try. After 24
  hours it is `blocked`.*
- **O6** A provider without an adapter: `rejected`, `no_adapter`, without a call.
- **O7** Only `app/application/communication/sending.py` calls `send`. A test reads the source for it, as TG-M6's does.
- **O8** Once a reply has an outcome, or was blocked, the task hands out the next due one of that conversation at once, as D3
  would.

## S — Statuses

- **S1** `apply_status` stores a status once, and then looks for the reply: by the provider's number in that account, then by our
  reference, if that reply is `sending` or `unknown` and has no number yet.
- **S2** The delivery state moves only up in the order `none`, `sent`, `failed`, `delivered`, `read`. So every order of arrival
  ends in the same state, and "delivered" beats "failed".
- **S3** A status that comes before step 3 settles the reply. Step 3 then changes nothing.
- **S4** An unmatched status stays. `accept_outbound` reads those of its number.
- **S5** A reference that belongs to another account or organisation matches nothing.
  *Amended by CM-M2 (2026-12-31): our reference also settles a reply that was tried and waits again, or was refused since (S3 and S4 included). A status `failed` does not. 023 `contracts/sending.md` D7.*

## B — Boundaries (check 6, `scripts/check_communication.sh`)

- **B1** The communication code is `app/domain/communication`, `app/application/communication`, `app/providers/channels` and
  `app/workers/tasks/channels.py`. The first three may import from `app` only themselves, `app.domain.platform`,
  `app.application.platform` and `app.infrastructure`. The task joins it with moderation's normaliser.
- **B2** Nothing else under `app/domain`, `app/application`, `app/providers` or `app/api` imports it. `app/main.py`,
  `app/workers/` and `app/scheduler_main.py` may.
- **B3** No name of a provider's server (`graph.facebook.com`, `graph.instagram.com`) and no provider library outside
  `app/providers/channels`.
- **B4** Its log calls, over however many lines, name no `body`, `text`, `display_name`, `value`, `provider_message_id`,
  `external_id` or the like, and of an error only its class. New log keys: `event_id`, `conversation_id`, `outbound_id`, `channel_account_id`.
- **B5** `app/domain/communication` has no clock, no database and no network.
- **B6** No exception leaves the three tasks: Dramatiq would log its text, and the database's text repeats stored values (F72).
  They log the kind of the error and the ids.

*Amended by PF-M4a (2026-12-27): two more rules, B7 and B8, for the public webhook service (021 `contracts/ingress.md` B).*

## H — Health

- **H1** The two queues join `DECLARED_QUEUES`, the worker's `--queues` and System health. The Worker part needs a live process
  for all three of its queues. `channel_dispatch` joins the jobs.
- **H2** A new optional part `messaging`, last in the list, wired from `app/main.py` like Telegram's. In `/health` it never
  changes the overall answer.

  | Condition, first match wins | Word | Notes |
  |---|---|---|
  | the count could not be read | unknown | `check_failed` |
  | a delivery is `failed` or `unroutable`; a reply became `unknown` in the last 24 hours; or a delivery or due reply waits more than 2 minutes | attention | the notes below that are not zero |
  | otherwise | working | `events_waiting` if any |

  *Amended by PF-M4b (2026-12-28): an unowned delivery counts for 7 days only (022 `contracts/deliveries.md` U4), and two notes more: `secrets_unreadable` and `tokens_ending`
  (022 `contracts/webhook-addresses.md` H3).*
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` S: replies that wait for a rule are counted apart and are no fault. Four notes
  more, and a new part `files`.*

- **H3** Replies are counted per organisation, in its context, so that PF-M5 changes nothing here.

| Code | English | Arabic |
|---|---|---|
| part `messaging` | Messaging | المراسلة |
| `events_waiting {count, oldest_s}` | Channel messages waiting to be processed: :count, oldest :duration | رسائل قنوات تنتظر المعالجة: :count، أقدمها :duration |
| `events_failed {count}` | Channel messages that could not be processed: :count | رسائل قنوات تعذّرت معالجتها: :count |
| `events_unroutable {count}` | Channel messages for a number that is not registered here: :count | رسائل قنوات لرقم غير مسجّل هنا: :count |
| `sends_waiting {count, oldest_s}` | Replies waiting to be sent: :count, oldest :duration | ردود تنتظر الإرسال: :count، أقدمها :duration |
| `sends_unconfirmed {count}` | Replies not confirmed in the last 24 hours: :count | ردود لم يتأكد إرسالها خلال آخر 24 ساعة: :count |
| queue `channel_inbound` | Incoming messages | الرسائل الواردة |
| queue `channel_outbound` | Outgoing messages | الرسائل الصادرة |
| job `channel_dispatch` | Message dispatch | توزيع الرسائل |

## N — Never

- **N1** No second call for one take of a reply, and no automatic call after `unknown`.
- **N2** No text, name, address, provider's number or error text in a log line, an event, a decision or a health note.
- **N3** No delivery marked processed without its work.
- **N4** No import of the fake channel under `app/`.
- **N5** No read or write of a moderation table, and none of a messaging table by moderation.
- **N6** No automatic merge of contacts.

## L — Limitations

- **L1** An unknown send stays unknown if no status ever comes.
- **L2** A stuck reply holds up the later ones of its conversation for up to two minutes, or until its last retry.
- **L3** A failed or unroutable delivery can be tried again only by the operator's database access until CM-M4's list. Nothing
  real can arrive before PF-M4a.
- **L4** A delivery for two organisations is not processed. To be solved before two real organisations share one Meta app.
  *Amended by PF-M4b (2026-12-28): solved (022 `contracts/deliveries.md`).*
- **L5** Edited and deleted messages of a customer are not handled; their delivery is "not fully read". CM-M2 decides.
