# Data Model: CM-M3 — revision `0023`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-CM-83…D-CM-130 · **Contracts**: [the page](contracts/inbox-page.md), [working together](contracts/working-together.md),
[files](contracts/files.md), [news and load](contracts/news-and-load.md)

`0023_unified_inbox.py`, `down_revision = "0022"`. 1 new table, 7 tables changed, 3 new views, 7 new functions, 2 functions changed, 1 new trigger, 2 indexes, 1 feature, 6 permissions, 1 retention class and 1 changed.
No `SECURITY DEFINER` function but the replaced `retention_dry_run`, which is one already.

```text
conversations ──< conversation_reads            per person: the last message they were shown
      │   └── view conversation_holder          who has it now, or nobody
      │   └── view conversation_waiting         since when the customer waits
      └────── view conversation_timeline        messages, replies, notes and events in one order
message_attachments + sensitive_kind            the mark of a document
outbound_messages   + "waiting → cancelled"     by the panel, and nothing else
contact_consents    + action `cleared`          a mistaken stop, taken back
```

"Organisation table" means the usual shape: `id`, `tenant_id NOT NULL`, `UNIQUE (tenant_id, id)`, and foreign keys with `tenant_id` first.

## 1. New table

**`conversation_reads`** — organisation table. What one person was shown (FR-1607).

| Column | Rule |
|---|---|
| `conversation_id` → `conversations` | |
| `user_id` → `users` | |
| `last_message_id` → `messages` | goes up only |
| `seen_at timestamptz` | when it last changed |

`uq_conversation_read UNIQUE (tenant_id, conversation_id, user_id)`. No text, so no class of retention.

## 2. Changed tables

| Table | Change |
|---|---|
| `message_attachments` | `sensitive_kind text` (`identity_document`, `payment_receipt`), `marked_by_user_id` → `users`, `marked_at`: all three or none |
| `messages` | `stored_at timestamptz`, empty for every message of before, and the time of storing for each new one (D-CM-113, approved 2027-01-01; `clock_timestamp()`, D-CM-114) |
| `outbound_messages` | trigger `cancelled_is_the_end` (§5); index `ix_outbound_ended (tenant_id, finished_at) WHERE send_state IN ('rejected','blocked','unknown','cancelled')` |
| `message_status_events` | index `ix_status_failed (tenant_id, id) WHERE status = 'failed'` |
| `conversation_events` | three kinds more: `reply_cancelled`, `document_marked`, `mark_cleared` |
| `contact_consents` | the action `cleared` beside `opt_in` and `opt_out` |
| `labels`, `quick_replies` | `labels.color` is one of `gray`, `red`, `orange`, `yellow`, `green`, `blue`, `purple`, `pink`; `labels.name` 1 to 40 characters; `quick_replies.title` 1 to 80, `body` 1 to 4,096. Both tables are empty today |

## 3. Views

| View | Gives | Rule |
|---|---|---|
| `conversation_holder` | `tenant_id`, `conversation_id`, `holder_user_id` | the assignee, if the conversation is not resolved and this person has `inbox.reply` in the organisation now (`tenant_member_capabilities`); otherwise empty (FR-1620, D-CM-100) |
| `conversation_waiting` | `tenant_id`, `conversation_id`, `waits_since` | open conversations only. The time (Meta's) of the first customer's message, reactions left out, that **we received** after the last answer of a person was stored. An answer is a reply with origin `agent` that is `queued`, `sending`, `accepted` or `unknown` and whose delivery did not fail (EC-7). Empty: nobody waits |
| `conversation_timeline` | `tenant_id`, `conversation_id`, `at`, `item` (`message`, `reply`, `note`, `event`), `item_id` | messages without a reply of ours behind them, by `provider_ts`; replies by `created_at`; notes; events, but `message_received`, `message_sent`, `note_added`. Order: `at`, then `item`, then `item_id` |

"Received after", and not "written after": a message that Meta delivers late was not seen by whoever answered.

**Amended (2027-01-01, D-CM-113, F191):** "we received" is `messages.stored_at`, when the message was stored and could be seen, and no longer when its delivery arrived. A message of before `0023` has none, so its `received_at` counts.

## 4. Functions

All are `SECURITY INVOKER`, begin with `assert_tenant`, and check with `assert_member` who acts.

| Function | Does | Refuses with |
|---|---|---|
| `reply_to_conversation(tenant, conversation, actor, for_others, request, purpose, kind, body, template, params, media_key, media_type, reply_to, file_name, file_size) → bigint` | working-together T | `conversation_not_found`, `already_assigned`, `another_conversation_open`, `message_not_here`, `client_request_reused` |
| `cancel_outbound(tenant, reply, actor) → boolean` | "waiting" becomes "cancelled", with its event. False if somebody has begun to send it, or it has ended | `not_allowed`: neither who holds `inbox.assign` nor its author with `inbox.reply` (2027-01-02, D-CM-136) |
| `mark_document(tenant, attachment, kind, actor) → boolean` | sets, changes or clears (kind empty) the mark, with its event | `document_not_found` (also for a file that is not a customer's) |
| `mark_conversation_read(tenant, conversation, user, message)` | raises the person's position, never lowers it. A message of another conversation changes nothing | — |
| `take_stop_back(tenant, conversation, message, actor) → text` | working-together O4. Gives `asked` or `mistake` | `not_after_the_stop`, `no_stop`, `message_not_here` |
| `conversations_new_for(tenant, user) → table(conversation_id)` | conversations that are not resolved (FR-1607), with a customer's message after the person's position, reactions left out | — |
| `inbox_pulse(tenant, user, conversation) → (list_mark, conversation_mark, new_count)` | news Q | — |
| `contact_consent_history(tenant, contact, number) → table(id, purpose, action, occurred_at, source, evidence_ref, recorded_by_user_id)` *(added 2027-01-01, D-CM-115)* | every word that counts for this person and number, by the definition of `0022`. Only reads; like `contact_consent_state` it filters by the organisation that it is given | — |

**Changed:** `take_conversation` refuses only if somebody **has** the conversation (`conversation_holder`), not if the column is filled. `contact_consent_state` counts `cleared` for the person, like `opt_out`: with it the last word on
offers is "nothing was said" on every number. *As built (2027-01-01):* it is the last line of `contact_consent_history`.

## 5. The trigger `cancelled_is_the_end`

Before each change of `outbound_messages.send_state`:

| Who | May |
|---|---|
| everybody | "cancelled" only from "waiting to be sent" (`queued`), and nothing after "cancelled" |
| `ai_control` | only `queued` → `cancelled`, with `finished_at` set and the waiting rule emptied. Nothing else, also not a change of the waiting rule alone |

## 6. Permissions and the feature

- `features`: `inbox`, on for the system. `tenant_features`: on for organisation 1, off for all others.
- `capabilities`, group "Inbox", feature `inbox`, none of them governance: `inbox.view`, `inbox.reply`, `inbox.assign`, `inbox.agreements`, `inbox.marked_documents`, `inbox.manage`.
- `capability_roles`: `admin` all six; `agent` the first two; `telegram_moderator` none.
- `tenant_role_capabilities`: the same for the existing roles of every organisation that still come from these templates. A role that an organisation made itself gets none.

## 7. Retention

| Class | Row | What | Now |
|---|---|---|---|
| `channel_message_files` *(changed)* | 7 | as before, **without marked files** | its condition `message_conversation_closed` becomes version 2 |
| `channel_marked_files` *(new)* | 7a | `message_attachments`: `storage_key`, `file_name`, only with a mark | archive, 365 days; condition `marked_message_conversation_closed`, version 1. It counts and removes nothing |

The period says nothing about G21: a class that purges marked documents would be a new scope, and needs your approval. `conversation_note_text` and the other classes of `0019` cover notes. Labels and quick replies are the
organisation's own words, and are on the kept list since `0019`.

## 8. Rights

New or changed only. "Read, add" as elsewhere: `SELECT`, `INSERT`.

| | `ai_control` (panel) | `ai_app` (workers) | `ai_ingress` |
|---|---|---|---|
| `conversation_reads` | read, add, change `last_message_id`, `seen_at` | read | — |
| `message_attachments` | as before, and **change `sensitive_kind`, `marked_by_user_id`, `marked_at`** | as before, and **not** those three | — |
| `outbound_messages` | as before, and **change `send_state`, `finished_at`, `waiting_rule`, `waiting_since`**, held by §5 | as before | — |
| the three views | read | read | — |
| `labels`, `quick_replies`, `conversation_labels`, `conversation_notes`, `contact_consents` | as before | as before | — |

This is an exception of multi-tenant §5 rule 3, with explicit `REVOKE` and `GRANT`, as in `0014` to `0022`.

## 9. The conformance test

| List of `tests/support/conformance.py` | New |
|---|---|
| `KEPT_COLUMNS` | `message_attachments.sensitive_kind`: a code |

`conversation_reads` needs no entry. It joins `tests/communication/conftest.py::TABLES`.

## 10. Up and down

- **Up** touches no row that exists, but the class of §7 and the roles of §6. It changes no big table: four empty columns (the fourth is `messages.stored_at`; its default is set after the column, so that no row is written), two small indexes and two checks on empty tables. Under a second at production's size.
- **Down** gives back `0022` exactly, schema and rights. It is refused (`inbox_in_use`) once a document is marked, a reply was cancelled **by a person**, or a stop was `cleared`. A question that the system itself took back (020 K11)
  does not count: `0022` knows that one too. Reading positions, and the permissions of the six keys, go. *As built (2027-01-01): also once one of the three new events exists, because `0022` refuses the word itself. A mark that was taken away is such a case. And once a line of `purge_events` names the class `channel_marked_files`, which only a refused purge writes, as in `0022`.*

## 11. Services and settings

No new service, volume or setting. The panel's image has one stylesheet and one script more. nginx gets two zones and two locations (news X).
