# Data Model: PF-M4b — revision `0021`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-PF-118…D-PF-162 · **Contracts**: [vault](contracts/vault.md),
[webhook addresses](contracts/webhook-addresses.md), [deliveries](contracts/deliveries.md), [the panel](contracts/channels-panel.md)

`0021_channels_and_secrets.py`, `down_revision = "0020"`. 12 tables, 2 views, 2 functions, 4 trigger functions, 1 permission, 1 feature. No
`SECURITY DEFINER` function and no retention class.

```text
meta_apps ──< meta_app_access >── tenants            who may use which app
    │              │
    │              ├──< channel_tokens               an access token of one organisation for one app
    │              └──< whatsapp_connections >── whatsapp_accounts ──< channel_accounts (the numbers)
    │                        └── token
    └──< webhook_addresses ── webhook_address_status

vault_secrets ── one app, one address or one token
    ├──< vault_sealed >── vault_keys                 the encrypted value, one per reader
    └──< vault_checks                                can its reader open it?

inbound_events (+ app, address) ──< inbound_event_parts      one place of it, for one organisation
```

"Organisation table" below means the usual shape: `id`, `tenant_id NOT NULL`, `UNIQUE (tenant_id, id)`, and foreign keys with `tenant_id` first
(multi-tenant §5). "Platform table" means none of that, as `users` and `inbound_events`.

## 1. Apps, accounts, connections

**`meta_apps`** — platform table. A Meta app.

| Column | Rule |
|---|---|
| `id` | |
| `meta_app_id text` | `^[0-9]{5,25}$`; once among the apps that are on and those of the platform: `uq_meta_app`, a unique index `WHERE enabled OR owner_tenant_id IS NULL` (D-PF-159) |
| `name text` | 1–80 characters |
| `owner_tenant_id` → `tenants` | empty: a platform app. Never changes: trigger `meta_app_owner_fixed` (D-PF-162) |
| `enabled boolean` | default true |
| `created_by_user_id`, `created_at` | |

**`meta_app_access`** — organisation table. This organisation may use this app; its own app included (D-PF-133).

| Column | Rule |
|---|---|
| `app_id` → `meta_apps` | `uq_meta_app_access UNIQUE (tenant_id, app_id)`: one row for ever |
| `given_by_user_id`, `given_at` | |
| `ended_at`, `ended_by_user_id` | empty: in force. Giving it again empties both |

- Trigger `meta_app_access_fits`: an organisation's own app is given to that organisation only (D-PF-162). `meta_app_access_fixed`: the organisation and the app
  of a row never change.
- The three trigger functions that read a table (`meta_app_access_fits`, `vault_sealed_fits`, `vault_secret_rules`) have a fixed `search_path` with `pg_temp` last.
  Otherwise a login could put a temporary table in front of the real one (review S4).

**`whatsapp_accounts`** — organisation table. Meta's Messaging account (WABA).

| Column | Rule |
|---|---|
| `waba_id text` | `^[0-9]{5,25}$` |
| `name text` | 1–80 characters |
| `confirmed_at`, `confirmed_by`, `confirmed_by_user_id` | `confirmed_by` is `super_admin` (then with the person) or `meta` (then without). All empty or none |
| `suspended_at` | empty, or since when. Only a confirmed account can be suspended (`ck_whatsapp_account_suspended`) |
| `in_use boolean` | generated: confirmed and not suspended |
| `created_by_user_id`, `created_at` | |

- `uq_whatsapp_account_confirmed UNIQUE (waba_id) WHERE confirmed_at IS NOT NULL` — a global key: among the confirmed, suspended ones included, an ID
  exists once.
- `uq_whatsapp_account_own UNIQUE (tenant_id, waba_id)` — one organisation adds an ID once, confirmed or not.
- `uq_whatsapp_account_state UNIQUE (tenant_id, id, in_use)` — what the numbers refer to.
- Triggers `whatsapp_account_fixed` and `whatsapp_account_kept`: of a confirmed account the organisation, the ID and `confirmed_*` never change, and it is
  never deleted, whatever the login (D-PF-161). The recovery after a mistake switches the first one off for one step (quickstart §8).

**`channel_tokens`** — organisation table. The place of one access token. Replacing its value keeps the place, so connections stay.

| Column | Rule |
|---|---|
| `app_id` | `(tenant_id, app_id)` → `meta_app_access`; `UNIQUE (tenant_id, app_id, id)` |
| `created_by_user_id`, `created_at` | |

**`whatsapp_connections`** — organisation table. An account through an app.

| Column | Rule |
|---|---|
| `whatsapp_account_id` | `(tenant_id, …)` → `whatsapp_accounts` |
| `app_id` | `(tenant_id, app_id)` → `meta_app_access` |
| `token_id` | `(tenant_id, app_id, token_id)` → `channel_tokens`: a token of the same organisation and app. May be empty: the account receives, and cannot send |
| `for_sending boolean` | |
| `created_by_user_id`, `created_at`, `ended_at`, `ended_by_user_id` | ended for good. A new connection is a new row |

- `uq_whatsapp_connection UNIQUE (tenant_id, whatsapp_account_id, app_id) WHERE ended_at IS NULL`.
- `uq_whatsapp_connection_sending UNIQUE (tenant_id, whatsapp_account_id) WHERE for_sending AND ended_at IS NULL`.

**`channel_accounts`** (from `0019`) — the numbers. Two columns more:

| Column | Rule |
|---|---|
| `whatsapp_account_id` | the account it sends through. Empty for other channels |
| `account_in_use boolean` | default false. `(tenant_id, whatsapp_account_id, account_in_use)` → `whatsapp_accounts (tenant_id, id, in_use) ON UPDATE CASCADE` (F114). Without an account it must be false |

- `uq_channel_account_route` changes from a rule over all rows to `UNIQUE (provider, external_id) WHERE provider <> 'whatsapp_cloud'` (FR-1406; amends
  MTD-03). The other channels have no account to confirm, so for them it stays as it is. On WhatsApp the confirmed account is unique instead
  (`uq_whatsapp_account_confirmed`), and a number says nothing about its owner (D-PF-159; until the review it was unique among the confirmed ones).
- `uq_channel_account_own UNIQUE (tenant_id, provider, external_id)` — one organisation adds a number once.
- `waba_id` stays, and nothing writes it any more. CM-M2 may drop it.

## 2. Addresses

**`webhook_addresses`** — platform table, because a stranger's call names no organisation.

| Column | Rule |
|---|---|
| `app_id` → `meta_apps` | |
| `tenant_id` | empty: the app's main address. Otherwise dedicated: `(tenant_id, app_id)` → `meta_app_access` |
| `path_key text` | `^[A-Za-z0-9]{32}$`, unique |
| `enabled boolean` | default true |
| `receiving boolean` | default false. No login of ours may change it before CM-M2 (D-PF-142) |
| `recheck_requested_at timestamptz` | empty, or when another look for the owners was last asked for: by a super admin (deliveries U6), or by an act that lets an organisation receive (U3) |
| `created_by_user_id`, `created_at` | |

`uq_webhook_address_main UNIQUE (app_id) WHERE tenant_id IS NULL`.

**`webhook_address_status`** — platform table, written by the recorder of `ai-api`, read by the panel (FR-1434).

`address_id` (primary key), `verified_at`, `last_delivery_at`, `signatures_refused_1h`, `unreadable_1h`, `unknown_account_7d`, `unknown_number_7d`,
`not_connected_7d`, `unowned_kept` (all of them, of any age), `checked_at`.

## 3. The vault

**`vault_keys`** — platform table. Only the key script writes it (D-PF-148).

| Column | Rule |
|---|---|
| `reader text` | `ingress` or `worker` |
| `name text` | the first 16 hex digits of the SHA-256 of the public half; unique; the name of the key file |
| `public_key bytea` | 32 bytes |
| `created_at`, `retired_at` | `uq_vault_key_current UNIQUE (reader) WHERE retired_at IS NULL` |

**`vault_secrets`** — like `audit_events`: `tenant_id` may be empty, for a secret of the platform. One row for each value that was ever set. It
holds no value.

| Column | Rule |
|---|---|
| `tenant_id` | the owner: the app's, the dedicated address's or the token's organisation |
| `kind text` | `app_secret`, `verify_token` or `access_token` |
| `app_id` → `meta_apps`; `address_id` → `webhook_addresses`; `(tenant_id, token_id)` → `channel_tokens` | exactly one is set, the one that fits the kind. An access token has a `tenant_id` |
| `fingerprint text` | 8 hex digits |
| `expires_on date` | access tokens only |
| `set_by_user_id`, `set_at` | |
| `valid_until timestamptz` | app secrets only. Set: this is the former one, for receiving, until then |
| `ended_at`, `end_reason`, `ended_by_user_id` | the reason is `replaced`, `leaked`, `revoked` or `expired` (the 7 days are over) |

- `uq_vault_secret_current UNIQUE NULLS NOT DISTINCT (tenant_id, kind, app_id, address_id, token_id) WHERE ended_at IS NULL AND valid_until IS
  NULL`: one current value.
- `uq_vault_secret_former`, the same `WHERE ended_at IS NULL AND valid_until IS NOT NULL`: at most one former value (FR-1418).
- Trigger `vault_secret_rules`: a new secret starts as the current one (`vault_secret_starts_current`); its organisation is the one that owns the app
  (`vault_secret_owner`); what has ended stays ended (`vault_secret_is_over`); `valid_until` is at most 7 days ahead and can only become earlier,
  and nothing else changes (`vault_secret_only_ends`).
- **A secret is over** when `ended_at` is set or `valid_until` has passed.

**`vault_sealed`** — platform table. `secret_id`, `key_id`, `sealed bytea` (at most 8 KB), `sealed_at`; primary key `(secret_id, key_id)`.

- Trigger `vault_sealed_fits`, on insert: the key is not retired, and its reader may have this kind (D-PF-137):

  | | `ingress` | `worker` |
  |---|---|---|
  | `app_secret` | ✓ | ✓ |
  | `verify_token` | ✓ | — |
  | `access_token` | — | ✓ |
- A row is never changed. It is deleted when its secret is over, or replaced by one for the new key in a rotation.

**`vault_checks`** — platform table. `(secret_id, reader)` primary key, `opens boolean`, `checked_at`. Written by the recorder for `ingress`, by the worker's
job for `worker`.

## 4. Deliveries

**`inbound_events`** (from `0019`) gets four columns:

| Column | Rule |
|---|---|
| `app_id` → `meta_apps`, `address_id` → `webhook_addresses` | written by the public service. Empty for a channel without a Meta app |
| `parts_expected integer` | how many of its places have an owner, set when it is split |
| `unowned_reasons text[]` | default `{}`; only `unknown_account`, `unknown_number`, `not_connected` |

- `uq_inbound_event_body` becomes `UNIQUE NULLS NOT DISTINCT (provider, app_id, body_sha256)` (FR-1429).
- `process_error` also allows `unknown_number` and `not_connected`. `several_organisations` stays allowed, and is not written any more.
- `ix_inbound_events_address (address_id, id)`, for the last delivery of an address.
- `ix_inbound_events_app_open (app_id, id) WHERE state <> 'processed'`, for the turns of the apps.
- `attempts` counts the tries to sort it (deliveries D9), and is 0 after one that ended well. Each part counts its own.

**`inbound_event_parts`** — organisation table. One place of a delivery, for the organisation that owns it.

| Column | Rule |
|---|---|
| `event_id` → `inbound_events` | |
| `business_account text`, `account text` | the place, as the delivery names it; at least one of the two. `uq_inbound_event_part UNIQUE NULLS NOT DISTINCT (event_id, business_account, account) WHERE state <> 'released'` — a global key: a place of a delivery goes to one organisation only (D-PF-154) |
| `state text` | `pending`, `processed`, `failed` or `released` (given back: the account was suspended, or its app or number disconnected, before the part was processed) |
| `dispatched_at`, `attempts`, `processed_at` | as they were on the delivery |
| `process_error text` | `bad_body` or `error` |
| `parse_complete boolean` | set when processed |

`ix_inbound_event_parts_open (tenant_id, id) WHERE state = 'pending'`.

## 5. Views and functions

| | What | Rights |
|---|---|---|
| **`open_webhook_addresses`** | Per open address: `address_id`, `app_id`, `path_key`, `receiving`, and each usable app secret and verify token with `secret_id`, `kind`, key name and sealed value. Contract V1 of [webhook addresses](contracts/webhook-addresses.md) | its owner's rights, `security_barrier`. `ai_ingress` alone may read it |
| **`channel_readiness`** | One row per number: `tenant_id`, `channel_account_id`, `account_in_use`, `connection_id`, `app_id` (of the connection that sends), `app_in_use`, `app_secret_set`, `address_verified`, `token_secret_id` | `security_invoker`. The panel's list of steps and the worker's choice of token read the same row |
| **`resolve_delivery_part(p_provider, p_app_id, p_waba_id, p_external_id)`** | `tenant_id`, `channel_account_id`, `reason`: always one row. Contract F of [deliveries](contracts/deliveries.md). Replaces `resolve_channel_account`, which is dropped (D-PF-144) | its caller's |
| **`settle_inbound_event(p_event_id)`** | Works out a delivery's state from its parts. Contract T of [deliveries](contracts/deliveries.md) | its caller's |

## 6. Rights

The default privileges give `ai_app` and `ai_control` everything on a new table, so the revision takes all of it back and gives exactly this:

| | `ai_control` (panel) | `ai_app` (API, workers) | `ai_ingress` |
|---|---|---|---|
| `meta_apps` | read, add, change `name`, `enabled` | read | — |
| `meta_app_access` | read, add, change `given_*`, `ended_*` | read | — |
| `whatsapp_accounts` | read, add, change `name`, `waba_id`, `confirmed_*`, `suspended_at` (what is confirmed only as the triggers allow) | read | — |
| `channel_tokens` | read, add | read | — |
| `whatsapp_connections` | read, add, change `token_id`, `for_sending`, `ended_*` | read | — |
| `channel_accounts` | read; add and change everything **but `sending_enabled`** and the two provider ratings | as before | — |
| `webhook_addresses` | read; add **without `receiving`**; change `enabled`, `recheck_requested_at` | read | — |
| `webhook_address_status` | read | read, add, change | — |
| `vault_keys` | read | read | — |
| `vault_secrets` | read, add, change `valid_until`, `ended_*`, `end_reason` | read, change `ended_at`, `end_reason` | — |
| `vault_sealed` | **add only** | read, delete | — |
| `vault_checks` | read | read, add, change | — |
| `inbound_events` | — | as before, and change `parts_expected`, `unowned_reasons` | add, with `app_id` and `address_id` too |
| `inbound_event_parts` | — | read, add, change the state columns | — |
| `open_webhook_addresses` | — | — | **read** |
| `channel_readiness` | read | read | — |

Nobody but the migrator deletes anything, except `vault_sealed` rows (by `ai_app`). This narrows `ai_control` on `channel_accounts`, a right of
`0019` that nothing uses yet.

*Amended by CM-M2 (2026-12-30) (`0022`; 023 `data-model.md` §7): `ai_control` may also change `channel_accounts.sending_enabled` and
`webhook_addresses.receiving`, and no longer `whatsapp_accounts.confirmed_*` without Meta's answer. `ai_app` may add an access token and its sealed
value in the place of one that is in use, and may change only `confirmed_at` of `channel_accounts`. `ai_ingress` may add `body_bytes`.
`vault_secrets.expires_on` is gone.*

**A dated exception** for multi-tenant §5 rule 3: `ai_ingress` may read one view, and add two more columns.

## 7. Catalogue

- **Permission** `channels.manage`, "Manage channels", group "Management", a management permission, feature `channels`. Default for Admin; the Owner
  has everything. Existing Admin roles get it in the revision.
- **Feature** `channels`, "Channels", on for the system and for organisation 1. Without a row it is off, so it is off for every other one.
- **Audit:** 29 actions (contract H of [the panel](contracts/channels-panel.md)). They are code, not rows.

## 8. The conformance test, and what row-level security will need

`tests/support/conformance.py`, each change with its reason:

| List | New |
|---|---|
| `PLATFORM_TABLES` | `meta_apps`, `webhook_addresses`, `webhook_address_status`, `vault_keys`, `vault_sealed`, `vault_checks` |
| `TENANT_OR_PLATFORM_TABLES` | `vault_secrets` |
| `GLOBAL_KEYS` | `uq_whatsapp_account_confirmed`; `uq_inbound_event_part` (one organisation per place of a delivery). The reason of `uq_channel_account_route` changes: on WhatsApp it is the confirmed account |
| `KEPT_COLUMNS` | names, IDs of Meta, closed words, fingerprints: configuration without a person's words |

**For PF-M5:**
- Organisation tables get the ordinary policy.
- `vault_secrets`: own rows, and those without an organisation. A platform secret's row holds no value, and the panel shows it to super admins only.
- `meta_apps` and `webhook_addresses`: visible through `meta_app_access`, or without an organisation open (Platform screens). `vault_sealed` and
  `vault_checks`: visible if their secret is.
- `resolve_delivery_part` and `settle_inbound_event` read across organisations. They become definer functions of `ai_routing`, as MTD-17 says for the first.
- The dispatcher reads which places of a delivery have a part already, in every organisation (contract D3 of deliveries), and
  whether another organisation received something for the same account (F9). That needs a function too.
- The panel's question "is this ID taken by somebody else?" (contract A6 of the panel) reads across organisations too, and needs a function then.
- `open_webhook_addresses` keeps working: its owner is not bound by a policy.

## 9. Up and down

- **Up** needs nothing beforehand: production has no number and no delivery. In a database that has some, old rows stay valid: the new columns may be empty.
- **Down** takes the locks, and refuses (`channels_in_use`) if a Meta app, a WhatsApp account or a delivery exists (FR-1441). Otherwise it restores
  `0020` exactly: the schema and all rights are compared in a test.
- **The key files stay on the server** after a down. They open nothing then, and the script takes a new pair after the next up.

## 10. Settings and files

| Name | Where | Value |
|---|---|---|
| `WEBHOOK_BASE_URL` | `ai-control` | the base of every address that the panel shows; production's default is `https://hooks.injazedu.co` |
| `VAULT_DIR` | not set | the folder of the keys. Only the drill sets it, for its own run |

```
/var/www/injazedu-ai/secrets/vault/        700     in development: .secrets/vault/
  ingress/<name>.key                       600     mounted in ai-ingress only
  worker/<name>.key                        600     mounted in ai-worker only
```

`secrets/ingress`, `secrets/sender` and `INGRESS_SECRETS_DIR` of PF-M4a go away; the folders are empty.
