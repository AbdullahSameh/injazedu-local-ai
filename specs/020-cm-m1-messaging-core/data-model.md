# Data Model: CM-M1 — revision `0019`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-CM-01…D-CM-22

`0019_messaging_core.py`, `down_revision = "0018"`. It only adds: 18 tables, 3 views, 16 functions, 6 rows in `retention_classes`,
and a wider `retention_dry_run`. No definer function, no trigger, no feature and no permission. The DDL was tried on
`injaz_ai_test` and rolled back (F69).

Every table except `inbound_events` has `id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY`, `tenant_id bigint NOT NULL
REFERENCES tenants(id)` and `UNIQUE (tenant_id, id)`. Every foreign key between them is `(tenant_id, x_id) → x (tenant_id, id)`.
The keys to `users` and `inbound_events` are plain, because those belong to no organisation.

Every `error_code` and `last_error` is held by a CHECK to 64 letters, digits and `_ . : -`, so a sentence cannot be stored. The code
turns anything else into `other`.

**AO** = append-only: neither login may update, delete or truncate. **®** = registered in `retention_classes` (§6).

## 1. Receiving

### `inbound_events` (platform-level; PF-M4-E2)

| Column | Type | Rule |
|---|---|---|
| `provider` | `text NOT NULL` | `whatsapp_cloud`, `messenger`, `instagram`, `telegram_bot` |
| `received_at` | `timestamptz NOT NULL DEFAULT now()` | |
| `body_sha256` | `text NOT NULL` | 64 hex digits, of the bytes as received; `uq_inbound_event_body (provider, body_sha256)` |
| `body` ® | `jsonb` | NULL only when `body_purged_at` is set |
| `signature_ok` | `boolean NOT NULL` | `CHECK (signature_ok)`: only true can be stored |
| `state` | `text NOT NULL DEFAULT 'pending'` | `pending`, `processed`, `failed`, `unroutable` |
| `dispatched_at`, `processed_at` | `timestamptz` | `processed_at` set exactly when `processed` |
| `attempts` | `integer NOT NULL DEFAULT 0` | counted when a try starts |
| `process_error` | `text` | `unknown_account`, `several_organisations`, `bad_body`, `error`. Set when `failed` or `unroutable`, empty when `processed` |
| `parse_complete` | `boolean` | set exactly when `processed` |
| `body_purged_at` | `timestamptz` | |

*Amended by PF-M4b (2026-12-28): two columns more, `app_id` and `address_id`; the unique rule is `(provider, app_id, body_sha256)`, and the parts of a delivery
are in `inbound_event_parts` (022 `data-model.md` §4).*

`ix_inbound_events_open (state, id) WHERE state <> 'processed'`: the work list, and the list of problems.

## 2. Accounts and people

### `channel_accounts`

| Column | Type | Rule |
|---|---|---|
| `provider` | `text NOT NULL` | as above |
| `external_id` | `text NOT NULL` | **global** `uq_channel_account_route (provider, external_id)` (MTD-03) |
| `waba_id` | `text` | |
| `display_name` | `text NOT NULL` | |
| `status` | `text NOT NULL DEFAULT 'active'` | `active`, `paused`, `restricted`, `disconnected` |
| `sending_enabled` | `boolean NOT NULL DEFAULT false` | P14 |
| `quality_rating`, `messaging_tier` | `text` | filled from CM-M2, which adds their vocabularies |
| `timezone` | `text NOT NULL DEFAULT 'Asia/Riyadh'` | |
| `reopen_window_hours` | `integer NOT NULL DEFAULT 72` | 0–720 (EC-5) |
| `created_at` | `timestamptz NOT NULL DEFAULT now()` | |

*Amended by CM-M2 (2026-12-30) (`0022`; 023 `data-model.md` §3): `waba_id`, `quality_rating` and `messaging_tier` are gone. A WhatsApp number that Meta has confirmed is unique
by `uq_channel_number_confirmed`.*

*Amended by PF-M4b (2026-12-28): the global rule holds among confirmed numbers only, and a number belongs to a WhatsApp account (022 `data-model.md` §1).*

### `contacts`

`display_name text` ®, `locale text` ®, `merged_into_id → contacts` (never itself), `archived_at`, `deleted_at`,
`deleted_by_user_id → users`, `erased_at`, `created_at`. The last-known name of the provider's profile is kept.

### `contact_identities`

| Column | Type | Rule |
|---|---|---|
| `contact_id`, `channel_account_id` | `bigint NOT NULL` | → |
| `kind` | `text NOT NULL` | `wa_bsuid`, `wa_id`, `phone`, `psid`, `igsid`, `tg_user_id` |
| `value` ® | `text` | |
| `value_hash` | `text`, generated | SHA-256 of `kind:value`, empty when the value is |
| `first_seen_at`, `last_seen_at` | `timestamptz NOT NULL` | |

`uq_contact_identity (tenant_id, channel_account_id, kind, value_hash)`; `ix_contact_identities_contact`.

### `contact_consents` (AO)

`contact_id →`, `channel_account_id →`, `purpose` (`service`, `utility`, `marketing`), `action` (`opt_in`, `opt_out`), `source`
(`keyword`, `agent`, `form`, `template_button`, `import`), `evidence_ref text NOT NULL` (an id, such as `message:812`; a CHECK refuses a text), `recorded_by_user_id → users` (required for `agent`), `occurred_at` (the customer's time), `recorded_at`.

*Amended by CM-M2 (2026-12-31): `source` may also be `channel_setting` (023 `data-model.md`).*

## 3. Conversations

| Table | Columns | Keys and rules |
|---|---|---|
| `channel_threads` | `channel_account_id →`, `contact_identity_id →`, `last_inbound_at`, `last_outbound_at` | `uq_channel_thread (tenant_id, channel_account_id, contact_identity_id)` |
| `conversations` | `thread_id →`, `status` (`open`, `pending`, `resolved`), `assignee_user_id → users`, `priority` (`normal`, `high`), `opened_at`, `resolved_at`, `reopened_count`, `archived_at` | `uq_conversation_unresolved (tenant_id, thread_id) WHERE status <> 'resolved'`; `resolved_at` set exactly when resolved |
| `conversation_events` (AO) | `conversation_id →`, `kind`, `actor_kind` (`customer`, `user`, `system`), `actor_user_id → users` (exactly for `user`), `payload jsonb`, `occurred_at` | `ix_conversation_events (tenant_id, conversation_id, occurred_at, id)` |
| `conversation_notes` | `conversation_id →`, `body` ®, `body_purged_at`, `author_user_id → users`, `created_at` | nothing that sends reads this table |
| `labels` | `name`, `color`, `archived_at` | `uq_label_name (tenant_id, name)` |
| `conversation_labels` | `conversation_id →`, `label_id →`, `applied_by_user_id → users`, `applied_at` | `uq_conversation_label` |
| `quick_replies` | `title`, `body`, `created_by_user_id → users`, `archived_at` | configuration, kept |

**Event kinds and their payload** (ids and fixed words only):

| Kind | Payload |
|---|---|
| `opened`, `reopened` | `{}` |
| `message_received` | `{"message_id"}` |
| `message_sent` | `{"outbound_id", "origin"}` |
| `assigned` | `{"from", "to"}`, user ids or null |
| `status_changed` | `{"from", "to"}` |
| `note_added` | `{"note_id"}` |
| `label_applied`, `label_removed` | `{"label_id"}` |
| `consent_recorded` | `{"consent_id", "purpose", "action"}` |

## 4. Messages

### `messages`

| Column | Type | Rule |
|---|---|---|
| `conversation_id`, `channel_account_id` | `bigint NOT NULL` | → |
| `direction` | `text NOT NULL` | `in`, `out`; `in` exactly when `origin = 'customer'` |
| `provider_message_id` | `text NOT NULL` | `uq_channel_message (tenant_id, channel_account_id, provider_message_id)` |
| `kind` | `text NOT NULL` | `text`, `image`, `audio`, `video`, `document`, `sticker`, `location`, `contacts`, `button`, `reaction`, `template`, `unsupported` |
| `text` ® | `text` | a caption or a reaction's emoji too. **Empty for our own replies:** `ck_message_one_copy` |
| `text_purged_at` | `timestamptz` | |
| `reply_to_message_id` | `bigint` | → `messages` |
| `provider_ts`, `received_at` | `timestamptz NOT NULL` | the customer's time, never later than `received_at` |
| `origin` | `text NOT NULL` | `customer`, `agent`, `auto_fixed`, `ai_auto`, `workflow`, `broadcast`, `external_echo`, `system` |
| `outbound_message_id` | `bigint` | → `outbound_messages`, for a reply of ours |
| `inbound_event_id` | `bigint` | → `inbound_events` (plain): the delivery it came with |

### `message_attachments`

`message_id →`, `provider_media_id`, `mime_type`, `size_bytes`, `sha256`, `storage_key`, `download_state` (`pending`, `stored`,
`failed`, `rejected`, `expired`, `purged`), `attempts`, `last_error` (a code). CM-M1 writes `pending` rows; CM-M2 downloads.

### `outbound_messages`

| Column | Type | Rule |
|---|---|---|
| `conversation_id`, `channel_account_id` | `bigint NOT NULL` | → |
| `client_request_id` | `uuid NOT NULL` | `uq_outbound_request (tenant_id, client_request_id)` |
| `origin` | `text NOT NULL` | `agent`, `auto_fixed`, `ai_auto`, `workflow`, `broadcast`, `system` |
| `author_user_id` | `bigint` | → users, exactly for `agent` |
| `purpose` | `text NOT NULL` | `service`, `utility`, `marketing` |
| `kind` | `text NOT NULL` | `text`, `media`, `template`; `ck_outbound_content` says what each must and must not have |
| `body` ®, `template_params` ® | `text` (1–4,096 characters), `jsonb` | `body` is empty for a template |
| `message_template_id`, `media_storage_key`, `media_mime_type`, `reply_to_message_id` | | |
| `body_purged_at` | `timestamptz` | |
| `send_state` | `text NOT NULL DEFAULT 'queued'` | `queued`, `sending`, `accepted`, `rejected`, `blocked`, `unknown`, `cancelled` |
| `delivery_state` | `text NOT NULL DEFAULT 'none'` | `none`, `sent`, `failed`, `delivered`, `read`, in this order |
| `provider_message_id` | `text` | unique per account; required when `accepted` |
| `error_code`, `attempts` | | a code, never the provider's text |
| `not_before`, `dispatched_at`, `created_at`, `claimed_at`, `finished_at` | `timestamptz` | |

`ix_outbound_open (tenant_id, conversation_id, id) WHERE send_state IN ('queued', 'sending')`.

**States:** `queued → sending → accepted | rejected | unknown`; `queued → blocked`; `sending → queued` (a proven failure that may
be tried again); `unknown → accepted` (a status). `blocked`, `rejected` and `accepted` are final. `cancelled` has no way in yet.

### `message_status_events` (AO)

`channel_account_id →`, `outbound_message_id →` (empty while unmatched), `provider_message_id`, `status` (`sent`, `delivered`,
`read`, `failed`), `provider_ts`, `error_code`, `pricing jsonb`, `received_at`. `uq_message_status (tenant_id, channel_account_id,
provider_message_id, status, provider_ts)`.

### `policy_decisions` (AO)

`outbound_message_id →`, `policy_version`, `verdict` (`allow`, `deny`, `template_required`, `defer`), `rule_codes text[]` (empty
exactly for `allow`), `facts jsonb` (the fields of [contracts/messaging-policy.md](contracts/messaging-policy.md) F1),
`decided_at`.

### `message_templates`

`channel_account_id →`, `name`, `language`, `category` (`utility`, `marketing`, `authentication`), `status`, `components jsonb`,
`quality`, `synced_at`. `uq_message_template (tenant_id, channel_account_id, name, language)`. Filled from CM-M2.

*Amended by CM-M2 (2026-12-30) (`0022`; 023 `data-model.md` §2): made anew, for an account and not for a number, with one row for each version. The
table was empty everywhere.*

## 5. Views and functions

All views are `security_invoker`. All functions are `SECURITY INVOKER`, and those that write begin with
`assert_tenant(p_tenant_id)`.

| View | Gives |
|---|---|
| `channel_thread_window` | per thread: `is_open`, `closes_at`. 24 hours after `last_inbound_at`; for `telegram_bot`, open once they wrote, without an end |
| `contact_consent_current` | per contact, account and purpose: the row with the latest `occurred_at`, then `id` |
| `conversation_timing` | per conversation: `opened_at`, `first_inbound_at`, `first_response_at` (the first `message_sent` by a user after it), `resolved_at` |

| Function | Does | Refuses with |
|---|---|---|
| `assert_tenant(t)` | the given organisation is the context's | `tenant_context_mismatch` |
| `assert_member(t, user)` | an active member, or a super admin | `not_a_member` |
| `contact_identity_hash(kind, value)`, `delivery_rank(state)` | pure helpers | — |
| `resolve_channel_account(provider, external_id)` | organisation and account, or no row | — |
| `ensure_open_conversation(t, thread, at)` | locks the thread; returns the conversation and `existing`, `reopened` or `opened`; pending → open; clears an assignee who left | `thread_not_found` |
| `enqueue_outbound(t, conversation, request, origin, author, purpose, kind, …)` | the reply's id, the same for a repeated request | `conversation_not_found`, `conversation_resolved`, `client_request_reused`, `not_a_member` |
| `accept_outbound(t, outbound, provider_message_id, at)` | `sending` or `unknown` → `accepted`, the `messages` row, one `message_sent` event, the thread's time, and the furthest status already stored | returns false when already settled |
| `apply_status(t, account, provider_message_id, status, at, reference, error, pricing)` | stores the status once; matches by number, then by our reference; moves forward only | returns `unmatched`, `reconciled` or `applied` |
| `assign_conversation(t, conversation, assignee, actor)` | assigns, or clears with NULL | `not_a_member`, `conversation_not_found` |
| `take_conversation(t, conversation, actor)` | assigns to oneself, if free | `already_assigned` |
| `set_conversation_status(t, conversation, status, actor, seen_message)` | open, pending, resolved. `seen_message` is the last message the person's screen showed | `another_conversation_open`; `newer_message`, when resolving with a later message of the customer |
| `add_note`, `apply_label`, `remove_label` | one change, one event | `not_a_member`, `conversation_not_found`, `label_not_found` |
| `record_consent(t, contact, account, purpose, action, source, evidence, at, by, conversation)` | one row, and an event when a conversation is given | `not_a_member` |

`apply_status` writes no `conversation_events` row for a delivery state: `message_status_events` is that record.

## 6. Retention (R-11, CM-M1-A9)

| `key` | Row of §10.1 | Action | Table, columns | Clock, days | Precondition v1 | Enabled |
|---|---|---|---|---|---|---|
| `inbound_event_bodies` | 5 | **purge** | `inbound_events`: `body` | `received_at`, 30 | `inbound_event_preserved`: processed, no error, `parse_complete` | **no, and not approved** |
| `channel_message_text` | 3 | archive | `messages`: `text` | `received_at`, 365 | `conversation_closed`: its conversation was resolved at least 365 days ago | counts |
| `channel_reply_text` | 3 | archive | `outbound_messages`: `body`, `template_params` | `created_at`, 365 | the same | counts |
| `conversation_note_text` | 3 | archive | `conversation_notes`: `body` | `created_at`, 365 | the same | counts |
| `contact_profiles` | 1 | archive | `contacts`: `display_name`, `locale` | `created_at`, 730 | `contact_inactive`: no message in either direction for 730 days | counts |
| `contact_addresses` | 1 | archive | `contact_identities`: `value` | `first_seen_at`, 730 | the same | counts |

- `retention_dry_run()` is replaced: the three Telegram branches stay byte for byte, and six are added. The verdicts are `purged`,
  `within_period`, `unprocessed`, `failed`, `unroutable`, `not_fully_read` and `due` for the bodies, and `archived` and
  `within_period` for the others.
- `purge_content()` is not touched, and its pinned hash stays. It refuses `inbound_event_bodies` (`not_enabled`).
- No revision approves, confirms or enables a purge class (015 R6).

## 7. Privileges

The migrator's default ACL gives both logins everything. `0019` takes back:

| | `ai_app` keeps | `ai_control` keeps |
|---|---|---|
| `inbound_events` | SELECT, INSERT, UPDATE of `state`, `dispatched_at`, `processed_at`, `attempts`, `process_error`, `parse_complete` | **nothing** |
| `conversation_events`, `contact_consents` | SELECT, INSERT | SELECT, INSERT |
| `messages`, `message_status_events`, `policy_decisions` | SELECT, INSERT | SELECT |
| `outbound_messages` | SELECT, INSERT, UPDATE of the state columns, never of the content or the author | SELECT, INSERT |
| `message_attachments`, `message_templates` | SELECT, INSERT, UPDATE | SELECT |
| `channel_accounts`, `contacts`, `conversations` | SELECT, INSERT, UPDATE | SELECT, INSERT, UPDATE |
| `contact_identities`, `channel_threads` | SELECT, INSERT, UPDATE | SELECT |
| `conversation_notes` | SELECT | SELECT, INSERT |
| `labels`, `quick_replies` | SELECT | SELECT, INSERT, UPDATE |
| `conversation_labels` | SELECT | SELECT, INSERT, DELETE |

The two column-level grants are narrower than what they replace (D-CM-20). TRUNCATE goes everywhere.

## 8. Conformance (016 G1)

- `inbound_events` joins `PLATFORM_TABLES` (MTD-04 names it already).
- `conversation_events`, `contact_consents`, `message_status_events`, `policy_decisions` and `messages` join `APPEND_ONLY_TABLES`.
  PF-M6a's erasure will change `messages.text` through a definer function, as R-7 says.
- **New:** `GLOBAL_KEYS = {"uq_channel_account_route": "MTD-03: one account belongs to one organisation"}`, the only exception to
  rule 2.
- `KEPT_COLUMNS` gains every text and JSON column above without ®, each with its reason: a closed vocabulary, an id or code,
  tenant configuration, or ids and fixed words only.
- `tests/support/schema.py::drop_tenancy_objects` drops the views, functions and tables of `0019` first.

## 9. Differences from the plan's tables (dated notes in omnichannel §5)

| Plan | Here | Why |
|---|---|---|
| `outbound_messages.author_kind` | not stored; `origin` says it | D-CM-06 |
| — | `outbound_messages.purpose`, `not_before`, `dispatched_at`, `claimed_at`, `finished_at` | P4, P5, FR-1216…FR-1218 |
| `outbound_messages.template_ref` | `message_template_id` and `template_params` | the parameters can hold a name, so they are registered |
| `outbound_messages.policy_decision_id` | read from `policy_decisions` | D-CM-07 |
| a sent text on `messages` too | once, on `outbound_messages` | one copy to protect and to erase |
| `message_status_events` unique on four columns | plus the account | D-CM-08 |
| `inbound_events`: `processed_at` and `process_error` say it all | `state` | EC-8 |
| — | `channel_accounts.reopen_window_hours`, `messages.inbound_event_id`, `body_purged_at` on replies and notes | EC-5; PF-M6a needs the last two |

## 10. Downgrade to `0018`

1. Raise `customer_data_exist` if `messages`, `contact_consents` or `inbound_events` holds a row (EC-13). So does a row of
   `purge_events` that names one of the six classes: a try by hand leaves one, even when it is refused.
2. Restore `0014`'s `retention_dry_run`, and delete the six classes.
3. Drop the views, then the functions, then the tables, from the children up.
