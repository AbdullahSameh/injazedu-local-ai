# Data Model: CM-M2 — revision `0022`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-CM-23…D-CM-65 · **Contracts**: [asking Meta](contracts/asking-meta.md),
[receiving](contracts/receiving.md), [sending](contracts/sending.md), [the panel](contracts/channels-panel.md)

`0022_whatsapp_channel.py`, `down_revision = "0021"`. 4 new tables, 1 table made anew, 9 tables changed, 1 new function, 3 functions and 2 views changed, 3 new trigger functions and 2
changed, 2 retention classes. No `SECURITY DEFINER` function, no permission and no feature: `channels.manage` and "Channels" stay.

```text
whatsapp_connections ──1 meta_connection_state        what Meta last said, for this app and token
        │         └──< meta_questions                 what was asked, by whom, the answer's code
whatsapp_accounts ──< meta_numbers                    Meta's list of numbers, with quality and limit
        │      └───< message_templates                one row for each version of a template
        └──< channel_accounts (the numbers)           only from Meta's list
meta_apps ──1 meta_app_load                           deliveries and bytes of 24 hours
```

"Organisation table" means the usual shape: `id`, `tenant_id NOT NULL`, `UNIQUE (tenant_id, id)`, and foreign keys with `tenant_id` first.

## 1. New: questions and answers

**`meta_questions`** — organisation table. One question to Meta (D-CM-47).

| Column | Rule |
|---|---|
| `connection_id` → `whatsapp_connections` | every question goes through an app and its token |
| `channel_account_id` → `channel_accounts` | the number, for `register` only |
| `kind text` | `connection`, `subscribe`, `templates`, `register`, `renew` |
| `asked_by_user_id`, `asked_at` | without a person: a job, or news |
| `not_before`, `handed_out_at`, `taken_at`, `answered_at` | `taken_at` is set in a step of its own, before the call |
| `code text` | the answer: `ok` or a code (asking-meta A). Set together with `answered_at` |
| `details text[]` | default `{}`; codes only, for example the missing rights |
| `sealed_pin bytea`, `pin_key_id` → `vault_keys` | for `register` only, both or none, and only while `taken_at` is empty (D-CM-49) |

- `uq_meta_question_job UNIQUE (tenant_id, connection_id, kind) WHERE asked_by_user_id IS NULL`: a job uses its row again.
- `uq_meta_question_open UNIQUE NULLS NOT DISTINCT (tenant_id, connection_id, kind, channel_account_id) WHERE asked_by_user_id IS NOT NULL AND answered_at IS NULL`: two people who press at once
  ask once.
- `ix_meta_questions_open (tenant_id, id) WHERE answered_at IS NULL`.

**`meta_connection_state`** — organisation table, one row per connection: `UNIQUE (tenant_id, connection_id)`. Written by the worker alone.

| Column | Rule |
|---|---|
| `secret_id` → `vault_secrets`, `waba_id text` | the access token and the account ID that the answer is about |
| `code text`, `answered_at` | the last clear answer: `ok` or a reason |
| `tried_at`, `tried_code` | the last try, also one without an answer |
| `name`, `ownership_type`, `review_status`, `verification_status` | as Meta says them; the last three in the form of a code |
| `subscribed boolean`, `subscribed_at` | does Meta list our app now; and since when it first did |
| `blocked_reason text`, `blocked_since` | both or none (asking-meta B) |
| `payment_needed_since` | Meta wants a payment method |
| `templates_read_at` | |

**`meta_numbers`** — organisation table. Meta's list of an account's numbers: `UNIQUE (tenant_id, whatsapp_account_id, external_id)`.

| Column | Rule |
|---|---|
| `external_id text` | the phone number ID, digits |
| `display_phone`, `verified_name` | the organisation's own number and name, at most 40 and 200 characters |
| `status`, `host_platform`, `quality` | Meta's words, in the form of a code. `quality`: `GREEN`, `YELLOW`, `RED` or `UNKNOWN` |
| `people_limit integer`, `unlimited boolean` | how many people may be written to first in 24 hours. Both empty: not known |
| `registered boolean` | asking-meta G5 |
| `blocked_reason text`, `blocked_since` | both or none |
| `listed boolean`, `seen_at` | false once Meta's list no longer has it. The row stays |

**`meta_app_load`** — platform table: `app_id` (primary key), `deliveries_24h`, `bytes_24h bigint`, `over_since`, `checked_at` (D-CM-60).

## 2. Made anew: `message_templates`

Empty everywhere (F151). Organisation table; one row for each version of a template of a WhatsApp account, in one language.

| Column | Rule |
|---|---|
| `whatsapp_account_id` → `whatsapp_accounts` | no longer a number |
| `meta_template_id`, `name`, `language` | as Meta gives them |
| `category` | `utility`, `marketing`, `authentication`, `free_service`, `other` |
| `components jsonb`, `value_form` | `value_form`: `positional`, `named` or `none` |
| `content_hash text` | of category, form and components. Another hash is another version |
| `status`, `quality`, `synced_at` | change in place |
| `created_at`, `replaced_at` | empty: the current version |

- `uq_message_template_current UNIQUE (tenant_id, whatsapp_account_id, name, language) WHERE replaced_at IS NULL`.
- `outbound_messages.message_template_id` keeps its foreign key, so a sent message shows the words it was sent with (FR-1547).

## 3. Changed tables

**`channel_accounts`** (numbers)
- New: `confirmed_at timestamptz`. Gone: `quality_rating`, `messaging_tier`, `waba_id` (D-CM-48).
- `uq_channel_number_confirmed UNIQUE (external_id) WHERE provider = 'whatsapp_cloud' AND confirmed_at IS NOT NULL AND status <> 'disconnected'` — a global key (FR-1506). A number that its
  organisation disconnected can be connected by another one, as Meta does it.
- Trigger `channel_number_rules`, on insert and update, for WhatsApp:
  - a new row, or another ID or account: the number must be in `meta_numbers`, `listed`, for that account. Then `confirmed_at` is now. Otherwise `number_not_listed`;
  - *(review, T1601, D-CM-79)* a new row, or another account: the account is confirmed by Meta. Otherwise `account_not_connected`. So nobody holds a number with the ID of an account that is not proven to be theirs;
  - `confirmed_at` can be set only so, and is not taken back;
  - `sending_enabled` from off to on: the number is confirmed, and its account is in use and confirmed by Meta. Otherwise `number_not_connected`.

**`whatsapp_accounts`**
- Trigger `whatsapp_account_confirmed`, on insert and update, when `confirmed_at` gets a value (FR-1503): `confirmed_by` is `meta`, and an open connection of this account has a state with `code = 'ok'`, not
  older than 15 minutes, for its **current** token and **this** `waba_id`. Otherwise `not_confirmed_by_meta`. It holds for every login, the migrator's included.
- `super_admin` stays allowed for old rows. No message is routed to such an account (§5).

**`inbound_event_parts`** *(review, T1601)*
- New: `unreadable_messages integer NOT NULL DEFAULT 0`, which `ai_app` may write, and an index over the rows where it is not 0 (receiving P9).

**`webhook_addresses`** — trigger `webhook_address_receives`, when `receiving` goes on: the app is on, and it has a current app secret and the address a current verify token that the public service could
open (`vault_checks`). Otherwise `address_not_ready` (FR-1513).

**`channel_tokens`** — new: `checked_secret_id` → `vault_secrets`, `checked_at`, `expires_at`, `never_ends boolean`, `renewal_tried_at`, `renewal_code`. They count only while `checked_secret_id` is the current value.

**`vault_secrets`** — gone: `expires_on` and its check (D-CM-50). Trigger `vault_secret_rules`, new for the login `ai_app`: it may add only an `access_token`, without a person, in a place whose current value ended
**in the same step** with the reason `replaced`. Otherwise `worker_may_only_renew`.

**`vault_sealed`** — trigger `vault_sealed_fits`, new for `ai_app`: only for a secret that it added in the same step.

**`contact_identities`** — new: `retired_at`, `retired_reason` (`changed`, `taken`), both or none. The unique rule `uq_contact_identity` becomes a unique index `WHERE retired_at IS NULL` (D-CM-51).

**`messages`** — new: `unsupported_type text`, a code, only for the kind `unsupported`. `ix_messages_number_received (tenant_id, channel_account_id, received_at)`.

**`message_attachments`** — new: `file_name text` (at most 240 characters), `created_at`, `not_before` (default now), `claimed_at`. `ix_message_attachments_open (tenant_id, id) WHERE download_state = 'pending'`. Of a file that will not come any more, `not_before` says since when:
`ix_message_attachments_lost (tenant_id, not_before) WHERE download_state IN ('failed', 'expired', 'rejected')`.

**`outbound_messages`** — new:

| Column | What |
|---|---|
| `media_file_name`, `media_size_bytes` | of the content: they never change |
| `provider_media_id`, `upload_claimed_at` | the file at Meta, and since when somebody uploads it |
| `waiting_rule`, `waiting_since` | why it waits, and since when; both or none |
| `outside_window boolean` | set when it is taken: the 24 hours were over |

- `ck_outbound_content`: a template may have a file too, for its header.
- `ix_outbound_outside (tenant_id, claimed_at) WHERE outside_window`, for P8.
- `ix_outbound_number_created (tenant_id, channel_account_id, created_at)`, for the last 24 hours of a number (Panel R7).

**`inbound_events`** — new: `body_bytes integer`, written by the public service. `ix_inbound_events_load (app_id, received_at) INCLUDE (body_bytes)`.

## 4. The functions

| Function | |
|---|---|
| **`contact_consent_state(p_tenant_id, p_contact_id, p_channel_account_id)`** | New. One row for each purpose: `action`, `occurred_at`. The one definition of a stop for the organisation ([receiving](contracts/receiving.md) S). Its caller's rights |
| `resolve_delivery_part` | F1 asks for an account confirmed **by Meta** (FR-1513). Everything else as in 022 |
| `enqueue_outbound` | Two parameters more: `p_media_file_name`, `p_media_size_bytes` |
| `retention_dry_run` | One branch more (§6) |
| `accept_outbound`, `apply_status` | *(review, T1601, D-CM-78)* our reference settles a reply that was tried, also if it waits or was refused since (sending D7). A status `failed` does not |

The view `contact_consent_current` stays; it says what was recorded for one number.

`contact_consents.source` gets one more value, `channel_setting`: offers switched off or on in the provider's own app (receiving P10, 2026-12-31). The downgrade is refused while such a row exists.

## 5. The views

- **`open_webhook_addresses`** gets `over_limit`: the app is over its limit, and the count is not older than 5 minutes. If the worker stands still, nobody is locked out.
  *(Review, T1601)* And `party`: one number for all own apps of an organisation, and another for each platform app. Large deliveries are counted by it (receiving X3).
- **`channel_readiness`** gets, for the steps and for sending: `account_confirmed` (by Meta), `account_blocked`, `number_confirmed`, `registered`, `number_blocked`, `receiving` (an address of a connected app
  receives), `sending_enabled`, `app_secret_id`, `token_expires_at`.
- **`doubted_app_secrets`** (`app_id`), new: at least 10 wrong signatures and no valid delivery in the last hour, with a valid one in the 24 hours before it, at an address that receives, by a report of the last 5 minutes (FR-1551,
  D-CM-74). With the rights of its reader.

## 6. Retention (FR-1535)

| Class | Row of the plan | Table, columns | Action |
|---|---|---|---|
| `channel_message_files` | 7 | `message_attachments`: `storage_key`, `file_name`; clock `created_at` | archive, 365 days after the end of the conversation; the new branch `message_conversation_closed` |
| `channel_reply_files` | 7 | `outbound_messages`: `media_storage_key`, `media_file_name`; clock `created_at` | archive; the existing branch `conversation_closed` |

Both only count. Nothing is purged. The other new text columns hold codes, or the organisation's own names: they get their reason in the conformance test.

## 7. Rights

As in `0021`, every default right on the new tables is taken back, and exactly this is given:

| | `ai_control` (panel) | `ai_app` (API, workers) | `ai_ingress` |
|---|---|---|---|
| `meta_questions` | add `tenant_id`, `connection_id`, `channel_account_id`, `kind`, `asked_by_user_id`, `sealed_pin`, `pin_key_id`; read everything **but `sealed_pin`** | read, add, change the times (`asked_at` too), `code`, `details`, `sealed_pin`, `pin_key_id` | — |
| `meta_connection_state`, `meta_numbers` | read | read, add, change | — |
| `meta_app_load` | read | read, add, change | — |
| `message_templates` | read | read, add; change `status`, `quality`, `synced_at`, `replaced_at` | — |
| `channel_accounts` | as before, and **change `sending_enabled`** | read, change `confirmed_at` *(narrower than `0019`)* | — |
| `webhook_addresses` | as before, and **change `receiving`** | as before | — |
| `channel_tokens` | as before | read, change the six new columns | — |
| `vault_secrets` | as before | as before, and **add** `tenant_id`, `kind`, `token_id`, `fingerprint` | — |
| `vault_sealed` | as before | as before, and **add** | — |
| `outbound_messages` | as before | as before, and change `provider_media_id`, `upload_claimed_at`, `waiting_rule`, `waiting_since`, `outside_window` | — |
| `doubted_app_secrets` | read | read | — |
| `inbound_events` | — | as before | as before, and add `body_bytes` |

**Two dated exceptions** (multi-tenant §5 rule 3): `ai_app` may add a sealed value (D-PF-169), and `ai_ingress` one more column.

## 8. The conformance test, and what row-level security will need

| List of `tests/support/conformance.py` | New |
|---|---|
| `PLATFORM_TABLES` | `meta_app_load` |
| `GLOBAL_KEYS` | `uq_channel_number_confirmed` |
| `KEPT_COLUMNS` | Meta's codes, the organisation's own phone number and names, templates, `unsupported_type`; the three columns that go are taken out |

**For PF-M5:** the organisation tables get the ordinary policy. `whatsapp_account_confirmed`, `channel_number_rules` and `contact_consent_state` read one organisation only. The count of `meta_app_load` and the search for open
questions read across organisations, like the dispatcher.

## 9. Up and down

- **Up** needs nothing beforehand in production: no account and no token is there. In development, an account that a super admin confirmed stays, and gets no message any more; such invented rows are
  removed first (quickstart §1).
- **Down** takes the locks and refuses (`channel_in_use`) if Meta has confirmed an account, or a message or a reply exists (FR-1560). Otherwise `0021` is restored exactly: schema and rights are compared in a test.
- The files in `/media` and `/uploads` stay after a down. Nothing points at them.

## 10. Services, volumes and settings

| Name | What |
|---|---|
| **`ai-media`** (new service) | the Python image, `dramatiq app.workers.main --processes 1 --threads 6 --queues channel_media`, 384 MB. Mounts `media-data:/media`, `uploads-data:/uploads` and the worker's key folder |
| `ai-worker` | loses `media-data`. Its queues stay. It gets 100 seconds to end its work when it is stopped, and `ai-media` 3 minutes *(review, T1601)* |
| `ai-control` | mounts `uploads-data:/uploads`, writable, beside `media-data` read-only |
| `uploads-data` (new volume) | `{tenant_id}/{sha256}`: a file between the panel and the media store, for two days at most (sending U2, receiving F9) |

No new variable in `.env`. The Graph version, the limits per app, the pace and all times are constants in one place each (spec, Controls).
