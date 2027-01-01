# Multi-tenant architecture

**Date**: 2026-12-07 · **Revised**: 2026-12-10, with your decisions of 2026-12-08, and your clarifications, retention approval and
final decisions of 2026-12-10 (master plan §4.2–§4.5) · **Status**:
planning only, except PF-M6b, which has been live since 2026-12-15, and PF-M3, implemented in development on
2026-12-17 and awaiting the deploy (their sections below). · **Part of**: the planning package led by
[`intelligence-platform-master-plan.md`](intelligence-platform-master-plan.md). Labels, IDs, the cross-cutting rules
R-1…R-12, the compatibility guarantees C-1…C-12 and the issue register ISS-NN are defined there. · **Owns**: PF-M3,
PF-M5, PF-M6a, PF-M6b, PF-M7, PF-M8, PF-M9 and decisions MTD-01…MTD-20.

**What changed on 2026-12-08**
- **Three roles in the pilot** (owner, admin, agent). Teams, supervisor and viewer move to CM-M7.
- **PF-M6 is split.** PF-M6b, the automated retention engine with the Telegram class, comes second in the whole
  order: D-TG-11's 90 days run out on 2027-01-15. PF-M6a, the pilot privacy minimum, lands before CM-M4 and includes
  the 30-day raw-body purge you approved.
- **Purges no longer contradict append-only.** Purgeable columns change only through definer functions owned by a
  NOLOGIN role (MTD-16, MTD-17).
- **The tenant context is checked harder:** on every request, Livewire included; actors verify the subject's tenant;
  a real second tenant cannot be created before RLS (MTD-18, MTD-19). The application layer of the leakage suite
  starts in PF-M3.

**What changed on 2026-12-10** (your clarifications, master plan §4.3)
- **Retention is a proposal until you approve each class's exact scope** (§10.1). No purge runs and no irreversible
  rule is final before that, and the engine enforces it (MTD-20).
- **Keep first.** Customer records and conversation history are kept, archived when inactive and soft-deleted
  rather than removed, where the law allows. Permanent removal is limited to redundant copies (raw payloads), a
  person's verified erasure request, and the Telegram class you decided (D-TG-11).
- **The data categories are separate** (§10.1): customer data, conversation history, raw payloads, media, technical
  logs and analytics.
- **D-TG-11's 90 days run from capture** (G19). The Telegram purge is built before 2027-01-15 and runs only after
  you approve its scope. *Reconsidered with your retention approval, below.*

**What your retention approval of 2026-12-10 changed** (master plan §4.4)
- **§10.1 is approved class by class.** Two classes stay open: Telegram group messages (row 4) and sensitive
  documents (row 7a). Rows 2, 10 and 11 are subject to the legal review. MTD-20 stays: every purge class is
  switched on only by your explicit approval of its registered scope.
- **Telegram's 90-day purge is reconsidered** (§10.2): three options, archiving recommended. Nothing is purged
  until you approve the revised scope.
- **Raw payloads go only once processed and preserved** (§10.3). For Telegram that is not met today: `processed_at`
  does not prove derivation, and the classifier reads its input only from the payload. Those payloads are kept
  unless you approve PF-M6-E10.
- **Sensitive documents** (identity documents, payment receipts) are a separate class, marked by staff; their
  periods stay open (row 7a, G21).

**Final decisions of 2026-12-10; planning closed** (master plan §4.5, PD-29)
- **Telegram group messages: option C.** Archived with no automatic permanent deletion, subject to the legal review,
  reviewed by 2027-12-10 or at the legal review, whichever comes first. No automatic name removal (§10.2).
- **PF-M6-E10 is approved** as a planned improvement, delivered after the pilot starts, off its critical path.
- **Sensitive documents:** periods deferred to their implementing milestone and the legal review; access restricted;
  no automatic permanent deletion before your approval (row 7a, §7.2).

---

## 0. Executive summary

- **The system is single-tenant by construction today:**
  - no tenant concept anywhere;
  - global unique constraints, one bot token, global Redis keys and a global incidents lock;
  - both runtime database roles hold full DML on every table;
  - panel access is a single boolean.
- **Recommendation:**
  - a shared schema with `tenant_id` and composite foreign keys, from the first new table (PF-M3);
  - Postgres row-level security before a second tenant exists (PF-M5), enforced by `create_tenant()` itself;
  - global users with per-tenant memberships: three roles in the pilot (owner, admin, agent), supervisor and viewer
    with CM-M7; MFA for owners and admins;
  - a write-only credentials vault (built in PF-M4b, which comes before the first real token since 2026-12-27);
  - the tenant carried explicitly through every layer: SQL, PHP, workers, Redis, files, logs, caches, retrieval;
  - retention by a registry of data classes and definer functions, with every class's purge shipped by the
    milestone that creates it (R-11).
- **InjazEdu is tenant 1.** The existing moderation tables join tenancy last (PF-M7), expand-only, and only when a
  second tenant needs moderation (C-7). Until then live moderation is untouched, apart from the Telegram retention
  (§10.2); option C, chosen on 2026-12-10, changes nothing in it.
- **Deliberately not built:** signup, billing, quotas, Embedded Signup for other businesses, white-label (PF-M9).
- **First milestones here: PF-M6b** (step 2 of the master order, ready before 2027-01-15), **then PF-M3.**

---

## 1. Verified findings

### 1.1 What this plan builds on

| Capability | Status | Evidence |
|---|---|---|
| Panel sign-in (`users.is_panel_operator`) | **LIVE** | `apps/ai-api/alembic/versions/0001_baseline.py:31-39`; `apps/ai-control/app/Models/User.php` (`canAccessPanel`) |
| Roles, policies, MFA, tenancy in the panel | **NEW**: none exist | panel code; one panel, `admin` |
| Database roles `ai_migrator` (DDL), `ai_app`, `ai_control` | **LIVE** | `infra/postgres/initdb/01-roles.sql:8-10` |
| Default privileges: SELECT, INSERT, UPDATE, DELETE on every new table for both runtime roles | **LIVE**, the root of ISS-27 | `infra/postgres/initdb/01-roles.sql:20-23` |
| Append-only rows | Enforced by Eloquent hooks and CHECK constraints only | `apps/ai-control/app/Models/ModerationAction.php`, `Alert.php` |
| RLS, SQL functions, triggers | None in revisions `0001`–`0013` | `apps/ai-api/alembic/versions/` |
| Moderator ↔ panel account link | **LIVE**: `moderators.user_id`, no FK | `0009_moderator_panel_user.py:29-30` |
| Test-database safety | Python: hard guard. PHP: configuration only (ISS-35, fixed in PF-M1a). | `apps/ai-api/app/infrastructure/test_safety.py`; `apps/ai-control/phpunit.xml` |

### 1.2 Single-deployment assumptions

| # | Assumption | Where (✅ verified 2026-12-07) | With a second tenant | Resolved in |
|---|---|---|---|---|
| S1 | One active model profile per role | `uq_model_profiles_one_active_per_role`, `0002_model_gateway.py:66` | Intended: the model catalogue is platform-global (MTD-04) | kept |
| S2 | One alert destination chat | `uq_chat_one_alert_destination`, `0013_moderation_alerts.py:258` | A second tenant cannot have its own alert group | PF-M7 |
| S3 | One alert rule per trigger, globally | `uq_alert_rule_global`, `0013_moderation_alerts.py:330` | Same | PF-M7 |
| S4 | Global `users.email` | `0001_baseline.py:35` | Intended: users are global (MTD-06) | kept |
| S5 | Global Telegram chat id | `uq_telegram_chats_chat_id`, `0003_moderation_ingest.py:142` | A group belongs to one tenant: acceptable, but the key must carry the tenant | PF-M7 |
| S6 | Global Telegram user id | `uq_telegram_users_tg_user_id`, `0004_moderation_actors.py:43` | One person in two tenants' groups would share one row, a cross-tenant join | PF-M7 |
| S7 | Global moderator identities | `uq_moderators_telegram_user_id` (`0004:71`), `uq_moderators_user_id` (`0009:30`) | Same | PF-M7 |
| S8 | One ingestion state per bot | `ingestion_state.bot_id` unique, `0003_moderation_ingest.py:60` | One moderation bot per tenant is fine; the row needs a tenant | PF-M7 |
| S9 | One global incidents lock | `moderation:incidents`: `app/application/moderation/locks.py:45-62`, `app/Models/ModerationIncident.php:213` | Tenants would contend (ISS-23) | PF-M7 |
| S10 | One bot token and all moderation settings in `.env` | `TELEGRAM_BOT_TOKEN`, `MODERATION_*` | No per-tenant token or settings | PF-M7 |
| S11 | Un-namespaced Redis keys | `ai:tg:tick:lease`, `ai:mod:classify:msg:*`, `ai:gw:lane:*` | Collisions | New code from PF-M3; legacy keys in PF-M7. Machine-wide lanes stay global. |
| S12 | Views run with their owner's rights | the 5 views in `0006`, `0011`, `0013` | The owner is the table owner, so these views would **bypass RLS** | PF-M5 (new views), PF-M7 (these five) |
| S13 | One boolean, one panel | `users.is_panel_operator` | No per-tenant access | PF-M3 |

### 1.3 Kept as they are

- Collaborators are passed explicitly (no dependency-injection framework). The tenant is passed the same way.
- One SQL definition shared by PHP and Python (views). Kept, now created with `security_invoker`.
- Advisory locks use identical literals in both languages. Per-tenant keys keep that rule.
- Alembic is the only owner of DDL, running as `ai_migrator`.

---

## 2. Scope and non-goals

**In scope**
- Tenants, memberships, roles, MFA and audit. Platform teams are specified here but built in CM-M7.
- Tenant-context propagation.
- Isolation: composite keys and RLS.
- The credentials vault design.
- Retention (the engine, the classes, the definer functions) and subject requests.
- The legacy moderation migration.
- Usage events.
- The SaaS deferral list.

**Non-goals**
- A database or schema per tenant (§3).
- Sharing contacts or knowledge across tenants.
- Self-signup, billing, SSO/SAML (❓ later).
- Per-tenant model endpoints. The model catalogue is platform-level.
- Data residency by region inside one deployment: that is MTD-14's dedicated deployment.

---

## 3. Tenancy models compared

| Criterion | Database per tenant | Schema per tenant | Shared schema, filtered in the application only | **Shared schema + composite FKs + RLS** (chosen) |
|---|---|---|---|---|
| Isolation | Strongest | Strong | Weakest: one missed `WHERE` leaks | Strong: the database refuses cross-tenant references and rows |
| Alembic | N upgrades per deploy | N schema runs; `search_path` juggling | One | One |
| pgvector / HNSW | An index per database | An index per schema | Shared, filtered | Shared, filtered (pgvector ≥ 0.8 iterative scans) |
| Filament | Multiple connections | `search_path` per request | Native tenancy | Native tenancy, with RLS as the backstop |
| One VPS (11 GiB) | Heavy: connections and memory | Moderate | Light | Light |
| One SQL definition for PHP and Python | Duplicated per tenant | Per schema | One | One (`security_invoker` views) |
| Platform reports | Hard | Moderate | Easy | A loop over tenants (no RLS-bypassing role) |
| A customer that needs hard isolation | Native | — | — | A dedicated deployment of the same code (MTD-14) |

---

## 4. Decisions (MTD)

| ID | Decision | Rejected | Rationale |
|---|---|---|---|
| MTD-01 | Shared schema. Every tenant-owned table carries `tenant_id bigint NOT NULL REFERENCES tenants(id)`. Tenant 1, InjazEdu, is seeded by the PF-M3 revision. | Per-database, per-schema | §3 |
| MTD-02 | `UNIQUE (tenant_id, id)` on every tenant-owned table. Every FK to a tenant-owned parent is composite: `(tenant_id, parent_id) REFERENCES parent (tenant_id, id)`. | Single-column FKs | The database itself refuses a child pointing at another tenant's parent |
| MTD-03 | Natural keys and indexes lead with `tenant_id`. The exception is a routing key unique by nature: `channel_accounts (provider, external_id)` is global, because one number or Page belongs to one tenant.<br>**Amended 2026-12-27** (master §4.7; 022 D-PF-123). Only a **confirmed** WhatsApp account holds its global key, so nobody can block or receive another's by typing its ID first. A WhatsApp number has no global key: the account decides (022 D-PF-159, 2026-12-28). A confirmed account keeps its organisation for ever, and can only be suspended (022 D-PF-161). From CM-M2 on a number that Meta has confirmed belongs to one organisation (022 D-PF-168, 2026-12-29). | Global natural keys | Per-tenant uniqueness and tenant-first plans |
| MTD-04 | Platform-global tables: `tenants`, `users`, `model_profiles`, `model_runs` (gains a nullable attribution `tenant_id` in PF-M8), `inbound_events` (captured before routing), and the retention registry `retention_classes` and `purge_events` (PF-M6b, built before `tenants` exists; a nullable attribution `tenant_id` arrives with PF-M6a). Everything else is tenant-owned.<br>**Amended by PF-M3.1 (2026-12-20)**. Two more: `features` and `platform_security_settings` (017, `data-model.md` §2 and §9).<br>**Amended by PF-M3.2 (2026-12-24)**. One more: `system_health` (018, `data-model.md` §1).<br>**Amended 2026-12-27.** PF-M4b adds the vault's public keys and the Meta apps. An app belongs to the platform or to one organisation, so PF-M5 needs a policy of its own for it. | Everything tenant-owned | These tables describe the platform or exist before a tenant is known |
| MTD-05 | **RLS.** `ENABLE ROW LEVEL SECURITY` with one policy per table (§6). An unset context gives no rows and refuses inserts. **No `FORCE`:** tables are owned by `ai_migrator`, whose migrations backfill across tenants. Runtime roles are never owners and never `BYPASSRLS` (tested). **No RLS-bypassing role exists**; platform reports loop over tenants. | App-only filtering; FORCE plus BYPASSRLS on the migrator (changing a role attribute needs a superuser step on the server) | Defence in depth with the fewest moving parts |
| MTD-06 | Users are global. `tenant_memberships` gives a role per tenant. `is_panel_operator` keeps its meaning: access to `/admin`, the platform operator.<br>**Amended by PF-M3.1 (2026-12-20)**. `is_panel_operator` is no longer read. `/admin` access is an active membership, or the super admin mark (`specs/017-pf-m3-1-one-panel-roles/`, D7). | Users per tenant | One person can belong to several tenants; C-6 |
| MTD-07 | Roles, with the matrix in §7.2. **The pilot has three: `owner`, `admin`, `agent`** (decided 2026-12-08). `supervisor` and `viewer` arrive with CM-M7's teams, which they depend on. Laravel policies and Filament `can*` methods enforce the matrix; SQL functions re-check membership for the writes they perform.<br>**Amended by PF-M3 (2026-12-16)**. §7.2 is each capability's **default**. Owners and admins adjust the admin and agent roles per tenant on `/inbox`'s Role permissions page; only the owner changes the admin role; the owner role always holds every capability; the agent role can never hold a governance capability (`members.manage`, `role_permissions.manage`). `tenant_member_capabilities` is the one definition of "may do" (operator decision 4; `specs/016-pf-m3-tenancy-identity/`).<br>**Amended by PF-M3.1 (2026-12-20)**. Each organisation creates its own roles, starting from Owner, Admin, Agent and Telegram moderator. Only the owner or a super admin grants a management permission, to any role (017, FR-923…FR-929). | Five roles from the start; ad-hoc flags; a permissions package | Small, auditable, testable; the two later roles mean little without teams |
| MTD-08 | The tenant is explicit everywhere (§8): actors take `tenant_id` first; Redis `t:{tenant_id}:…`; files `tenants/{tenant_id}/…`; `tenant_id` in logs; prefixed caches; mandatory in retrieval scopes. Machine-wide lanes and breakers stay global. | An ambient "current tenant" global | Explicit is testable, and a missing tenant is a visible failure |
| MTD-09 | **Credentials vault:** libsodium sealed boxes. The panel encrypts with a public key; only the Python sender containers hold the private key; a `key_id` allows rotation (§9).<br>**Amended 2026-12-27** (master §4.7; 022 D-PF-118, D-PF-119). It also holds app secrets and verify tokens. **Two keys:** the webhook service holds one, which opens only app secrets and verify tokens; the worker holds the other, for access tokens and app secrets. | Plaintext env per tenant; a symmetric key in the panel; an external KMS or Vault | A panel compromise reveals no secret; no extra service on a full VPS |
| MTD-10 | Filament tenancy on a new `inbox` panel. `admin` stays platform-level and serves tenant 1's moderation until PF-M7.<br>**Amended by PF-M3.1 (2026-12-20)**. One panel: tenancy moves to `admin` (`/admin/{organisation}`), and `inbox` goes away. Moderation screens stay InjazEdu-only until PF-M7, by a guard in code (017, D1, FR-909). | Tenancy retrofitted into `admin` | C-10: the existing screens stay as they are |
| MTD-11 | MFA (TOTP plus recovery codes) is required for owners, admins and `/admin` operators. For agents it is ❓ (G6). ⚠ Verify Filament 5's built-in MFA API at PF-M3.<br>**Amended by PF-M3 (2026-12-16)**. G6 decided: MFA is **optional for agents**. It is required of a person who is an `/admin` operator or an owner or admin in any active membership, at both panels. Filament 5's built-in app MFA with recovery codes is used (research F19).<br>**Amended by PF-M3.1 (2026-12-20)**. A minimum per organisation replaces this rule and applies to every role: password only, password and email code, or password and authenticator. InjazEdu starts at password only, and others at email code. A super admin can switch either method off (017, FR-933…FR-941). | Optional MFA | The panel is public and was probed (ISS-25) |
| MTD-12 | Legacy tables migrate expand-only in PF-M7 (§11). | A big-bang rewrite | C-3, C-7 |
| MTD-13 | Usage is recorded from facts only: WhatsApp pricing objects, `model_runs`, storage bytes and message counts. No prices or invoices. | Billing now | SaaS-ready, not SaaS-complete |
| MTD-14 | A tenant needing hard isolation or residency gets a **dedicated deployment** of the same code. | A per-tenant database in one deployment | §3 |
| MTD-15 | PHP sets the tenant context per request and resets it when the request ends. FrankenPHP runs in classic mode today. If worker mode (Octane) is ever enabled, the leakage suite must pass in that mode first. | Relying on connection teardown | A reused connection must never carry another tenant's context |
| MTD-16 | **Retention through definer functions.** `purge_content()` (PF-M6b) and `erase_contact()` (PF-M6a) are `SECURITY DEFINER`, owned by the NOLOGIN role `ai_retention`, which holds column-level UPDATE on the registered purgeable columns and nothing else. Runtime roles get EXECUTE only. Every call writes a `purge_events` row with no values. Other fact columns stay immutable (R-7 as amended). | UPDATE for the runtime roles; deleting rows; a superuser cron | Append-only stays true; every purge is auditable; figures keep their rows (C-2) |
| MTD-17 | **Definer functions are owned by NOLOGIN least-privilege roles** (`ai_retention`, `ai_routing`), never `ai_migrator`. Each sets `search_path`, revokes `PUBLIC`, and grants EXECUTE explicitly. | Migrator-owned definers | A definer runs with its owner's rights; the migrator holds DDL (ISS-53) |
| MTD-18 | **`create_tenant()` refuses a real tenant while any tenant-owned table lacks RLS and its policy.** A tenant flagged `synthetic` (tests, the leakage suite) is allowed. It is an operator script under the platform role, the only way to add a tenant. | Relying on the milestone order | R-6's "RLS before tenant #2" becomes a mechanical check |
| MTD-19 | **The context is set, and checked, on every request and job.** Livewire update requests included (persistent tenant middleware; ⚠ verify the Filament 5 API at PF-M3). Platform pages run with it empty. Each request and actor first asserts that nothing was inherited. One `set_config` helper per language; a `scripts/check.sh` rule forbids any other `set_config('app.tenant_id', …)`. Actors load their subject with `tenant_id = :t AND id = :id` and refuse a mismatch. | Middleware on page routes only; trusting a queued `tenant_id` | Livewire requests bypass page middleware (ISS-52); a forged pair in a message must fail (ISS-64) |
| MTD-20 | **A purge needs your approval of its exact scope** (added 2026-12-10). `retention_classes` records, per class, the action (`archive` or `purge`), table, columns, clock column, period and precondition (§10.3, added 2026-12-10), and a SHA-256 of those fields. A purge class runs only while `scope_approved_by` and `scope_approved_at` are set for its current hash; any change to its scope clears the approval. An erasure (anonymisation) runs only on your confirmation of that request. Archive and soft delete remove nothing and are reversible. *Kept at your instruction with the retention approval of 2026-12-10.* | Confirming only the first run of a class | Your instruction of 2026-12-10: no purge and no irreversible policy before you approve the exact scope |

---

## 5. Schema conventions

```sql
-- Example shape for every tenant-owned table (illustrative)
CREATE TABLE conversations (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id  bigint NOT NULL REFERENCES tenants (id),
  thread_id  bigint NOT NULL,
  status     text   NOT NULL CHECK (status IN ('open','pending','resolved')),   -- 'snoozed' arrives with CM-M7
  opened_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, thread_id) REFERENCES channel_threads (tenant_id, id)
);
CREATE INDEX ix_conversations_tenant_status ON conversations (tenant_id, status, opened_at DESC);
```

**Rules**
1. Every tenant-owned table has a `tenant_id` NOT NULL FK, `UNIQUE (tenant_id, id)` and composite FKs (MTD-01, MTD-02).
2. Indexes lead with `tenant_id`.
3. An append-only table gets `REVOKE UPDATE, DELETE, TRUNCATE ON <table> FROM ai_app, ai_control` in the revision
   that creates it (R-7). This amends the "no GRANT in a migration" convention. The only GRANTs a migration may
   contain are the ones rule 5 names: EXECUTE on the definer functions, and `ai_retention`'s column-level UPDATE on
   registered purgeable columns.
   **Amended by PF-M3.1 (2026-12-20)**. One more: `ai_control` may insert into `tenants`, and update its name, status, language
   and time zone. A trigger refuses a real organisation until row-level security exists.
   **Amended by CM-M1 (2026-12-26)**. Narrowing counts as a REVOKE: `0019` takes UPDATE on `inbound_events` and `outbound_messages`
   from `ai_app` and gives back a few columns of it, as `0014` did for `telegram_updates`. No login gains a right.
   **Amended by PF-M4a (2026-12-27)**. One more: `ai_ingress`, the login of the public webhook service, may insert four columns of
   `inbound_events`, and nothing else (`0020`).
   **Amended by PF-M4b (2026-12-28)**. Two more for `ai_ingress`: the columns `app_id` and `address_id`, and SELECT on one view, `open_webhook_addresses`, which runs
   with its owner's rights and is the only such view (`0021`, 022 D-PF-140). For `ai_control`, UPDATE on `channel_accounts` became narrower.
   **Amended by CM-M2 (2026-12-30)**. Two more, in `0022`: `ai_app`, the worker's login, may add an access token and its sealed value, only in the place of one that is in use
   (022 D-PF-169; triggers of the vault check it); and `ai_ingress` one more column of `inbound_events`, `body_bytes`. `ai_control` gets the two switches that `0021` had kept
   from it: receiving and sending.
   **Amended by CM-M3 (2027-01-01)**. One more, in `0023`: `ai_control` may change four columns of a reply, and a trigger lets it do one thing with them, "waiting" → "cancelled"
   (024 data-model §5); and three columns of a file, the mark, which `ai_app` can no longer write.
4. Every view over tenant tables is created `WITH (security_invoker = true)` (finding S12).
5. Shared transitions are SQL functions (R-8), `SECURITY INVOKER` so RLS applies. Each takes `p_tenant_id` and
   asserts it equals the context. *Amended 2026-12-08:* the only `SECURITY DEFINER` functions are routing (§6.3)
   and retention (`purge_content`, `erase_contact`, §10), each owned by a NOLOGIN least-privilege role (MTD-16,
   MTD-17). A test lists every definer function and its owner from `pg_proc`.
6. Tenant configuration lives in typed tables owned by each domain (business hours, retention policies, rollout
   eras). There is no generic key-value settings table.
7. **The conformance test** (PF-M3-E2) reads `pg_catalog` and fails when a non-allowlisted table lacks any rule
   above. After PF-M5 it also requires RLS and the policy. Its *legacy allowlist* (the existing moderation tables)
   is emptied by PF-M7.
8. **A column with a retention period is registered** in `retention_classes` by the revision that creates it, with
   its purge (R-11). The conformance test fails on a text or personal-data column that is neither registered nor on
   its "kept" list.

**Tables introduced by PF-M3**

| Table | Key columns | Notes |
|---|---|---|
| `tenants` | `id`, `slug` (unique), `name`, `status` (`active`/`suspended`), `default_locale`, `timezone`, `created_at` | Platform-global. Row 1 = InjazEdu. |
| `tenant_memberships` | `tenant_id`, `id`, `user_id` → `users`, `role` (`owner`/`admin`/`agent` in the pilot), `status`, `created_by_user_id`, `created_at`, `ended_at` | Partial unique `(tenant_id, user_id) WHERE status = 'active'`. The role CHECK widens in CM-M7. |
| `audit_events` | `id`, `tenant_id` (NULL for platform acts), `actor_user_id`, `actor_kind` (`user`/`system`/`ai`), `action`, `subject_type`, `subject_id`, `metadata jsonb` (ids only, no text or PII), `occurred_at` | Append-only by REVOKE |

**Tables introduced by CM-M7** (moved from PF-M3 on 2026-12-08; specified here so the conventions stay in one place)

| Table | Key columns | Notes |
|---|---|---|
| `teams` | `tenant_id`, `id`, `name`, `archived_at` | Unique `(tenant_id, name)` |
| `team_members` | `tenant_id`, `id`, `team_id`, `user_id`, `created_at`, `ended_at` | One current membership per (team, user) |

> **Two different "teams".** Platform `teams` group *users* for inbox routing. Moderation's group teams
> (TG-M2.1, `moderation_team_intervals`) are *moderators per Telegram group*. They stay separate. A moderator may
> already link to a user (`moderators.user_id`); no merge is planned.

---

## 6. Row-level security (PF-M5)

### 6.1 The policy

```sql
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON conversations
  USING      (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint)
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::bigint);
```

`NULLIF(…, '')` matters. After a transaction-local `set_config` ends, the setting reads as an empty string, not
NULL, and `''::bigint` would raise an error instead of returning no rows.

### 6.2 Setting the context

| Runtime | How | Why safe |
|---|---|---|
| Python (API, workers, scheduler) | `tenant_transaction(session, tenant_id)` runs `SELECT set_config('app.tenant_id', :t, true)` first, in the same transaction | Transaction-local: a pooled connection never carries it over |
| PHP (`/inbox`, `/admin`) | **Persistent** tenant middleware, so it also runs on Livewire update requests (⚠ verify Filament 5's API at PF-M3), sets `set_config('app.tenant_id', ?, false)` on **every** request after resolving the tenant from the URL (Filament tenancy) or, in `/admin`, the tenant being viewed. Platform pages run with it empty. The request first asserts that nothing was inherited; a terminating middleware runs `RESET app.tenant_id`. | MTD-15, MTD-19. PHP runs no background jobs (sync queue; R-3). |
| Dispatchers (platform-level) | Read `inbound_events` (no RLS), resolve the tenant through §6.3, then hand work off with `tenant_id` | Routing is the only cross-tenant read |

### 6.3 Routing without bypassing RLS

`resolve_channel_account(p_provider text, p_external_id text) RETURNS TABLE (tenant_id bigint, channel_account_id bigint)`:
- `SECURITY DEFINER`, owned by the NOLOGIN role `ai_routing`, which may SELECT only `channel_accounts` (MTD-17;
  amended 2026-12-08 from `ai_migrator`);
- `SET search_path = pg_catalog, public`;
- `REVOKE ALL … FROM PUBLIC` and `GRANT EXECUTE` to `ai_app` only.

It returns two ids and nothing else.

**Amended by CM-M1 (2026-12-26)**, `specs/020-cm-m1-messaging-core/` D-CM-17. Built in `0019` as an ordinary function (`SECURITY INVOKER`), because no row-level security
exists yet. **PF-M5 makes it the definer function above.** The name and the answer stay.

### 6.4 Views, performance, limits

- **Views:** recreated with `security_invoker = true`. Without it, a view owned by the table owner bypasses RLS.
- **Performance:** `current_setting` is STABLE, so it is evaluated once per query. Tenant-leading indexes keep
  plans unchanged. PF-M5-A4 checks key list queries with `EXPLAIN` on fixture data.
- **Not covered by RLS:** Redis, files, logs, caches and the model runtime. MTD-08 and the leakage suite (§13)
  cover those.
- **Fail closed:** missing context gives empty screens, not leaks. A tenant-scoped log line without `tenant_id`
  is a test failure.

---

## 7. Identity and access

### 7.1 Model

- `users` is global and existing: email unique, password, `is_panel_operator`.
- A membership gives one role in one tenant. The InjazEdu operator holds both `is_panel_operator` and the owner
  membership of tenant 1.
- Panels:
  - `/admin` keeps `canAccessPanel` = `is_panel_operator`, unchanged (C-10).
  - `/inbox/{tenant}` requires an active membership in that tenant.

  **Amended by PF-M3.1 (2026-12-20)**. One panel, `/admin/{organisation}`, for members of that organisation and super admins
  (MTD-06, MTD-10).

### 7.2 Permission matrix (you confirm it in PF-M3; G6 decided the pilot roles on 2026-12-08)

**Amended by PF-M3 (2026-12-16)**. Confirmed as written for owner, admin and agent (PF-M3-O1). The table is each capability's **default**: owners and admins adjust the admin and agent columns per tenant, only the owner changes the admin column, the owner column is fixed, and agents never hold the governance capabilities (members and roles, role permissions). A capability enters the catalogue with the milestone that builds it, with its default from this table (MTD-07).

**In the pilot only owner, admin and agent exist**, and there are no teams. Until CM-M7:
- an agent sees every conversation of the tenant and replies to one assigned to them or unassigned (Take assigns
  it to them);
- the supervisor and viewer columns, and every "team" row, take effect with CM-M7;
- knowledge is edited and approved by owner and admin; agents suggest;
- all three roles see contact phone numbers; masking with an audited reveal comes with CM-M7 (omnichannel §8).

| Capability | owner | admin | supervisor (CM-M7) | agent | viewer (CM-M7) |
|---|---|---|---|---|---|
| Tenant profile and settings | ✓ | ✓ | — | — | — |
| Members and roles | ✓ | ✓ (cannot change the owner) | — | — | — |
| Channel accounts; write credentials; enable or pause sending (`channels.manage`, PF-M4b; a shared Meta app only by a super admin) | ✓ | ✓ | — | — | — |
| Teams and team membership (CM-M7) | ✓ | ✓ | own teams | — | — |
| See conversations | all | all | all | pilot: all · CM-M7: own teams' and assigned | own teams' (read-only) |
| Reply, notes, labels | ✓ | ✓ | ✓ | pilot: assigned or unassigned · CM-M7: assigned or own teams' | — |
| Mark a document as sensitive (omnichannel OCD-22) | ✓ | ✓ | ✓ | ✓ | — |
| Open a marked sensitive document (audited) | ✓ | ✓ | ✓ | assigned conversations only | — |
| Clear a sensitive mark | ✓ | ✓ | — | — | — |
| Assign to others | ✓ | ✓ | ✓ | Take only | — |
| Merge contacts | ✓ | ✓ | ✓ | — | — |
| Record an opt-out | ✓ | ✓ | ✓ | ✓ | — |
| Record an opt-in, with evidence | ✓ | ✓ | ✓ | — | — |
| Knowledge: edit | ✓ | ✓ | ✓ | suggest | — |
| Knowledge: approve | ✓ | ✓ | per tenant setting | — | — |
| AI rollout modes and thresholds | ✓ | ✓ | — | — | — |
| Approve workflows and approved answers | ✓ | ✓ | — | — | — |
| Notifications and campaigns (CM-M8a) | ✓ | ✓ | draft only | — | — |
| Exports and subject requests (PF-M6a: operator-run scripts at first) | ✓ | ✓ | — | — | — |
| Audit log, usage | ✓ | ✓ | — | — | — |

### 7.3 Authentication hardening

- MFA per MTD-11.
- Login throttling per account, in addition to nginx's per-IP limits (ISS-25).
- Ending a membership takes effect on the next request (policies check every request).
- ⚠ The panel sends no mail today. In v1, password resets and invitations are operator-run scripts; email comes
  later.

### 7.4 Audit

Recorded in `audit_events`:
- sign-ins (success and failure, never the password);
- MFA enrolment and resets;
- membership and role changes;
- credential writes and rotations;
- sending toggles;
- contact merges and consent edits;
- exports and subject requests;
- rollout-mode changes;
- approvals of knowledge, workflows and answers.

IP addresses are either not stored or stored truncated (❓).

**Amended by PF-M3 (2026-12-16)**. Not stored. Audit records hold no IP address, no password and no MFA code or secret, and a failed sign-in for an unknown email records no email. A later milestone may add a truncated address through its own decision.

---

## 8. Tenant-context propagation

| Layer | Rule | Enforced by |
|---|---|---|
| Python application and actors | `tenant_id` is the first parameter of every tenant-scoped function and actor; units of work run in `tenant_transaction`; no module-level "current tenant". An actor loads its subject with `tenant_id = :t AND id = :id` and refuses a mismatch (MTD-19). | A new `scripts/check.sh` AST rule for the new contexts; one `set_config` helper (check.sh); unit tests; a forged-pair test (ISS-64) |
| Dramatiq messages | Carry `tenant_id` explicitly, never trusted alone: the subject's own row decides | Actor-signature check |
| PHP | Tenant from the URL → persistent middleware context on every request, Livewire included → policies | Feature tests (`DatabaseTransactions` on `injaz_ai_test`), including a Livewire update with a forged id (ISS-52) |
| SQL functions | `SECURITY INVOKER`; `p_tenant_id` asserted to equal the context | Function tests |
| Redis | `t:{tenant_id}:…` for tenant data. Documented global keys: `ai:gw:lane:*`, breakers, scheduler and poll leases. | Key-name test |
| Files | `tenants/{tenant_id}/…`, content-addressed, served only through an authorised route | Leakage test |
| Logs | `tenant_id` in the whitelist (PF-M1-E7) | Log tests |
| Laravel caches | Keys prefixed `t:{id}:`. The profile registry cache is global, since profiles are platform data. | Tests |
| Retrieval | `RetrievalScope.tenant_id` is mandatory, plus RLS | KB tests |
| Model calls | No tenant identifiers in prompts; attribution in `model_runs` (PF-M8); lanes global | Gateway tests |

---

## 9. Credentials vault (designed here, built in PF-M4b)

**Amended 2026-12-27** (master §4.7; `specs/022-pf-m4b-channels-and-secrets/`). You want every channel secret managed in the panel, for shared and own Meta
apps. Where the text below differs, this holds:
- **Also in the vault:** the Meta app secret and the webhook verify token. Only the vault's private keys and the database passwords stay platform secrets on
  the server. PF-M4b comes before the first real secret, so none is ever kept in a server file.
- **What a secret belongs to:** the app secret to a Meta app, the verify token to a webhook address, the access token to an organisation and an app. An
  access token can serve several WhatsApp accounts of its organisation. It does not belong to a number (`channel_account_id`).
- **Two key pairs, one per reader.** A value is sealed once for each service that needs it:

  | Secret | `ai-ingress` | `ai-worker` |
  |---|---|---|
  | App secret | ✓ checks signatures | ✓ checks tokens (CM-M2); Embedded Signup later |
  | Verify token | ✓ | — |
  | Access token | — | ✓ sends, media |

  So `ai-ingress` does hold a private key, but never one that opens an access token. The panel, `ai-api`, the scheduler and `ai-classifier` hold none.
- **Not append-only for ever:** the sealed value of a replaced or revoked secret is erased. Its row stays, with kind, fingerprint, author and time.
- **An app secret has a former one** that is accepted for receiving for 7 more days, or not at all if it leaked.
- **Administration:** a platform app's secrets by a super admin; an organisation's own by whoever holds `channels.manage` there.

**Amended by PF-M4b (2026-12-28)**, as built (`0021`; 022 `data-model.md` §3). `channel_credentials` became `vault_secrets` (one row per secret, without the value) and
`vault_sealed` (the encrypted value, one per reader). The worker opens an access token for each message and keeps nothing; the 5 minutes below are not used
(D-PF-150). The public service keeps its opened secrets for 10 seconds, 30 at most. Keys are made and rotated by `scripts/vault_keys.sh`.

Until PF-M4b, the pilot's WhatsApp token, the Meta app secret and the verify token live in server secret files
(master §14.4). The vault and the panel credentials form come before any credential is entered in the panel.

- **Table `channel_credentials`**, append-only by REVOKE:
  - `tenant_id`, `id`, `channel_account_id`;
  - `kind`: `wa_system_user_token`, `page_token`, `ig_token` or `tg_bot_token`;
  - `key_id`, `ciphertext bytea` (NULL on a revocation row), `revoked bool`;
  - `fingerprint`: 8 hex characters of SHA-256 of the plaintext, so a token can be identified without being
    revealed;
  - `created_by_user_id`, `created_at`.
- **The current credential** is the latest row per (account, kind). A rotation inserts a new row; a revocation
  inserts a tombstone.
- **Panel:**
  - writes with `sodium_crypto_box_seal($plaintext, $publicKey)` (ext-sodium ships with PHP);
  - shows only fingerprint, author and date;
  - never decrypts, because it has no private key.
- **Python:**
  - decrypts in memory with PyNaCl's `SealedBox` (a new dependency), at most once per 5 minutes per process;
  - never logs the result;
  - on an invalid or expired token, pauses the account (policy rule P14) and alerts.
- **The private key file is mounted only into:** `ai-worker` (senders, media) and the support-bot poller, which
  needs the token to poll. Never into `ai-api`, `ai-ingress`, `ai-control` or `ai-classifier`.
- **Platform secrets are not in the vault:** the Meta app secret (webhook HMAC), the webhook verify token, the vault
  private key and the database passwords stay in the server's mode-600 `.env` and secret files.
- **Rotation drill** (PF-M4-A6):
  1. Create key 2. The panel writes with key 2.
  2. A Python job re-seals the current credentials under key 2.
  3. Remove key 1.
  4. Sends still succeed.

---

## 10. Retention and privacy (PF-M6b, PF-M6a)

**Status (2026-12-10): decided** (your retention approval and final decisions, master §4.4, §4.5). Telegram group
messages follow option C (§10.2). The periods for sensitive documents (row 7a) are deferred to their implementing
milestone and the legal review.
Approving a class's rule does not switch on its purge. Each purge class runs only after your explicit approval of
its exact registered scope and your confirmation of its first dry-run count (MTD-20, kept at your instruction).

**Principles** (your clarifications of 2026-12-10)
- **Keep first.** Customer records and conversation history are kept. When inactive they are **archived**: hidden
  from default lists and search, nothing removed, restored with one act. A staff deletion is a **soft delete**:
  hidden, restorable by an admin.
- **Permanent removal only for a stated reason:** a redundant copy whose information was processed and preserved
  (raw payloads, §10.3; working copies), or a person's verified erasure request, confirmed by you per request and
  subject to the legal review. Each purge class needs your explicit approval before it is switched on. Telegram
  group text is archived with no automatic permanent deletion (§10.2, option C).
- **Anonymise rather than delete rows.** An erasure removes identifying values and text and keeps rows, times and
  counts, so history and figures stay intact (C-2).
- **Where the law allows.** Whether keeping, archiving or keeping hashes is allowed is a legal question (G2,
  ISS-45). Your approval of rows 2, 10 and 11 is subject to that review. No removal below is a verified legal
  requirement yet; the reason column says which reasons are legal candidates and which are architectural.

**Actions.**
- *Keep*: no limit.
- *Archive*: sets `archived_at`; reversible.
- *Soft delete*: sets `deleted_at`; reversible.
- *Anonymise*: removes identifying values and text, keeps the row; irreversible in the database.
- *Purge*: nulls the named columns (D-TG-11's "hard delete of columns") or deletes a file; irreversible in the
  database.

**Backups** hold everything for as long as a copy is kept (proposed: 30 daily and 12 monthly, PF-M0). Purged or
anonymised data therefore stays in older encrypted backups for up to 12 months. After any restore, erasures are
re-applied from the ledger and purges re-run.

**Deadlines** (your note N4, 2026-12-08). PF-M6b, the engine, stays second in the whole order and is ready before
**2027-01-15**, the day D-TG-11's 90 days would run out for text captured at go-live (2026-10-17). With option C
chosen it is no longer a purge date. PF-M6b keeps its place because PF-M6a, which the pilot needs, builds on it. The
Telegram text is kept, as today (ISS-43). Every class created later ships with its registration and its code, switched off
until approved (R-11).

### 10.1 Retention scope (decided 2026-12-10; row 7a's periods deferred)

| # | Category · class | Tables and columns | Period, and when it starts | Action | Recoverable | Reason for permanent removal · legal or architectural | Your decision (2026-12-10) |
|---|---|---|---|---|---|---|---|
| 1 | Customer data · profile and identities | `contacts` (`display_name`, `locale`); `contact_identities.value` (phone, `wa_id`, BSUID, PSID, IGSID, Telegram id) | Kept while active; archived after 24 months without a message, from the later of `channel_threads.last_inbound_at` and `last_outbound_at` | Archive. A staff deletion is a soft delete. A person's verified erasure request is anonymised, after you confirm that request. | Archive and soft delete: yes. Anonymised: no (backups only). | Only an erasure request. ⚠ Legal candidate: a right to erasure under PDPL, if it applies (G2, ISS-45). | **Approved:** keep, archive, soft delete. Erasure keeps its per-request confirmation and the legal review.<br>**Amended by CM-M1 (2026-12-26)**: registered in `0019` as `contact_profiles` and `contact_addresses`. |
| 2 | Customer data · consent and opt-out | `contact_consents` (all columns); the suppression record (a keyed hash) | Kept | Keep. After an erasure, an opt-out survives only as the keyed hash. | — | None. They are the evidence of opt-in and opt-out (Meta's opt-in rule, omnichannel §1.2). ⚠ Keeping the hash after an erasure needs the legal view. | **Approved, subject to the legal review** (G2) |
| 3 | Conversation history · inbox | `conversations`; `conversation_events` (ids only); `messages.text`; `outbound_messages.body`; `conversation_notes.body`; `conversation_labels` | Kept; archived 12 months after `resolved_at` with no new message | Archive. No time-based purge. An erasure request removes that person's text and the notes about them; rows, times and counts stay. | Archive: yes. Erasure: no (backups only). | Only an erasure request (⚠ legal candidate, as row 1). | **Approved**<br>**Amended by CM-M1 (2026-12-26)**: registered in `0019` as `channel_message_text`, `channel_reply_text` and `conversation_note_text`. |
| 4 | Conversation history · Telegram groups | `telegram_messages.original_text`, `normalized_text` (`text_purged_at` exists for a purge); non-moderator `telegram_users.username`, `display_name` (`identity_purged_at`) | Option C: kept with no automatic deletion; archived 90 days after capture (`telegram_messages.created_at`); subject to the legal review; reviewed by 2027-12-10 or at the legal review, whichever comes first | Archive. No automatic permanent deletion and no name removal; D-TG-11's 90-day purge is replaced. | Yes: nothing is removed | None. D-TG-11's privacy reason is weighed in §10.2; the legal review can still require a limit (⚠ G2). | **Option C, decided** (§10.2) |
| 4a | Conversation history · alert excerpts | The excerpt in alerts posted to the moderators' Telegram group (TG-M6 U4) | 90 days from capture (`MODERATION_TEXT_RETENTION_DAYS`), whatever row 4 becomes | Edited out of the alert, as today | The words stay in row 4 | Architectural: a copy on Telegram's servers, outside our database; forwards outlive the edit (L4) | **Unchanged** (TG-M6, live since 2026-11-23) |
| 5 | Raw payloads · Meta webhooks | `inbound_events.body` (sets `body_purged_at`); provider, hash, times and processing state stay | 30 days from `received_at` (your decision 9), only once processed and preserved (§10.3) | Purge | No (backups only). The content lives on in `messages`, statuses and identities. | Architectural: a second copy of the same text and phone numbers, needed only to re-derive after a defect. Not legal. | **Approved, on your condition** (§10.3); bodies that fail it are kept and listed<br>**Amended by CM-M1 (2026-12-26)**: registered in `0019` as `inbound_event_bodies`, not approved and not enabled. |
| 6 | Raw payloads · Telegram updates | `telegram_updates.payload` (sets `payload_purged_at`); `update_id`, type and times stay | 90 days from `received_at` (D-TG-11), only once processed and preserved (§10.3) | Purge. The column is `NOT NULL` today (`apps/ai-api/alembic/versions/0003_moderation_ingest.py:28`); PF-M6b relaxes it, expand-only. | No (backups only). A purged update can no longer be re-derived. | Architectural, as row 5. | **Approved, on your condition.** Not met today for message updates (§10.3): kept until PF-M6-E10 is built and verified |
| 7 | Media | Media-store files `tenants/{id}/…`; `message_attachments` (`storage_key`, `sha256`); `outbound_messages.media_storage_key` | Kept with its conversation; archived with it | Archive; the files stay. Disk pressure moves files to S3-compatible storage (PD-14), not to deletion. An erasure request deletes the files and marks the rows `purged`. | Archive: yes. Erasure: no (backups only). | Only an erasure request (⚠ legal candidate). Sensitive documents are row 7a. | **Approved** |
| 7a | Media · sensitive documents | Attachments marked as an identity document or a payment receipt: `message_attachments.sensitive_kind` (CM-M3, omnichannel OCD-22) and their files | Deferred to the implementing milestone (CM-M3, PF-M6a) and the legal review, separately for each kind (G21). Until then kept as row 7. | As row 7, with restricted access (§7.2); no automatic permanent deletion before your approval | Yes, until a period you approve | Your decision; ⚠ the legal review may set limits, for identity documents in particular | **Separate policy; periods deferred; access restricted** |
| 8 | Technical logs · container logs | Docker JSON logs: whitelisted keys, no text or personal data (R-5) | 10 MB × 5 files per service (`infra/docker-compose.prod.yml:18-22`) | Rotated | No | Architectural (disk). They hold nothing personal. | **Approved** |
| 9 | Technical logs · working copies | `retrieval_requests.query` and the redacted query on `retrieval_runs` (KB-M1); workflow slot values (DE-M7) | 90 days from creation | Purge; results, ids and counts stay | No (backups only). What the customer wrote stays in row 3. | Architectural: copies that can hold customer details typed by agents; their value is in the counts and results. | **Approved**; switched on by its scope approval (MTD-20) |
| 10 | Technical logs · records | `model_runs` (payload capture off), `decision_runs`, `policy_decisions`, `message_status_events`, `audit_events`, `purge_events`, the erasure ledger, alerts, `ingestion_gaps` | Kept | Keep: ids, codes and times, no text | — | None | **Approved, subject to the legal review** |
| 11 | Analytics | Views and figures over the kept rows; PF-M8's `usage_events` and monthly rollups | Kept | Keep. A purge or erasure never deletes a row a figure counts (C-2). | — | None | **Approved, subject to the legal review** |
| 12 | Staff accounts | `users`; `moderators.display_name` | Kept while employed | Deactivate, never delete, so acts stay attributed | Yes | None | **Approved** |
| 13 | Evaluation sets | Redacted JSONL files outside the repository, pinned by SHA-256 | Kept like the text they come from (option C; G19) | Keep | — | None | **Decided** with option C |
| 14 | Backups | Encrypted `pg_dump` and media (PF-M0) | 30 daily + 12 monthly | Copies age out | Yes, until they age out | Architectural (recovery). ⚠ The legal view on erased data that remains in backups. | **Approved** |

**Registered by CM-M2 (2026-12-30), row 7:** `channel_message_files` (a customer's file and its name) and `channel_reply_files` (the file of a reply and its name). Both are
archive classes: they count and remove nothing.

**What is decided.** Every row is decided (2026-12-10) except row 7a's periods, deferred to their milestone and the
legal review. Rows 5 and 6 carry your condition (§10.3). Rows 2, 4, 10 and 11 are subject to the legal review (G2).
Switching on any purge class (rows 5, 6 and 9) stays a separate, explicit approval of its registered scope and first
dry run (MTD-20). ⚠ PF-M6b verifies that a re-derivation never
resets `telegram_messages.created_at` and that `telegram_users.last_seen_at` moves with each message.

### 10.2 Telegram group messages: the 90-day purge reconsidered

**Decided 2026-12-10: option C.** The messages are kept and archived with no automatic permanent deletion, subject
to the legal review, and the policy is reviewed by 2027-12-10 or at the legal review, whichever comes first. No
automatic member-name removal at this stage. The analysis below is the record of that choice.

You asked whether archiving or a longer period would serve better than D-TG-11's 90-day purge, given these
messages' value for AI evaluation, labelling, historical analysis and the decision engine. Nothing is purged until
you approve a revised scope.

**What D-TG-11 decided** (`docs/plan/telegram/telegram-moderation-intelligence.md:1278-1294`): text, payloads and
non-moderator names nulled after 90 days; ids, times, items, incidents, classifications and figures kept forever.
Its reason was "the accepted cost of not keeping a permanent archive of students' payment problems", and it accepted
that older messages could never be reclassified. It was never enforced: no purge exists, so everything since go-live
(2026-10-17) is still held (ISS-43).

**What the text is needed for**
- **Evaluation:** the replacement gates (decision plan §7.3) are re-run after each instruction or model change, and
  eras are compared (DED-12). The redacted evaluation sets keep only what qualified a cell. A new context spec, such
  as a longer reply chain or more thread messages, needs the surrounding messages, which only the database holds.
- **Labelling:** a second labeller, an adjudication or a re-label after the guide changes all need the text. Under
  a 90-day purge every round races the window (ISS-65).
- **History:** the same weeks of different academic years (enrolment, exams) can be compared only if both years are
  kept. Figures survive a purge; questions asked later of the words do not.
- **The decision engine:** rule and lexicon revisions are checked by replaying stored history (decision plan §9).
- **Not training:** no plan trains or fine-tunes a model on these messages.

**Options**

| | Option | Kept | Lost | Privacy exposure | Reversible |
|---|---|---|---|---|---|
| A | D-TG-11 as decided: purge 90 days from capture | Ids, times, items, incidents, classifications, figures | Labelling, replay and re-evaluation of anything older than 90 days; comparison across years | Lowest: at most 90 days of words | No |
| B | A longer period, then purge (for example 24 months from capture) | The words for two academic years | Everything older than the period | Bounded by the period | No, once the period ends |
| **C** | **Archive: no time-based purge; archived 90 days after capture; reviewed on a fixed date** | Everything | Nothing | Highest: a growing record of students' messages, payment problems included, which is the risk D-TG-11 named | **Yes:** a purge can still be chosen at any review |
| + | Add-on to B or C: remove non-moderator names (`username`, `display_name`) 90 days after the member was last seen | The words; `tg_user_id`, the pseudonym D-TG-11 already keeps | Names, which no figure, label or model input uses (R-10) | Lower than B or C alone | No, for names |

**Recommendation: C, reviewed by 2027-12-10 or at the legal review if sooner. The name add-on is yours to choose.**
- Keep first (PD-28): a purge can be chosen at any review, but a purged archive cannot be rebuilt.
- The evaluation programme runs for months (DE-M1b to DE-M4), and its value lies in comparing periods.
- Nothing in the running system changes: the text is kept today, so C needs no migration and no moderation change.
- If the legal review requires a limit, B is the fallback, with the period it sets.

**What "archived" means for Telegram text**
- The words stay where they are, so labelling, evaluation and history keep working. No new copy is made, except the
  redacted evaluation sets (row 13).
- They are used for moderation records, labelling, evaluation and history only.
- The alert excerpt in the moderators' Telegram group is still edited out at 90 days (row 4a): it is a copy outside
  our database. `MODERATION_TEXT_RETENTION_DAYS` keeps only that meaning; the Telegram classes have their own
  registered rules.
- The registry records the class as `archive` with no purge, so a period can be added later through the same
  approval (MTD-20).
- The panel shows Telegram messages as it does today. Archived text leaves default lists only when moderation joins
  the platform's data model (PF-M7).

**What follows from the decision.** PF-M6b registers row 4 as an archive class with no purge and writes D-TG-11's
dated amendment note in the Telegram plan. 2027-01-15 is not a purge date. A period or a name removal can be added
later only through MTD-20, at the review or if the legal review requires it.

### 10.3 Raw payloads: purged only once processed and preserved

You approved rows 5 and 6 for payloads whose information was processed and preserved. The purge selects a payload
only when every condition below holds. Anything else is kept, listed by reason in the dry run and the daily counts,
and checked again the next day.

| Condition | Meta webhooks (row 5) | Telegram updates (row 6) |
|---|---|---|
| Processed without error | `processed_at` set, `process_error` NULL, not `unroutable` | `processed_at` set and `process_error` NULL. **Not enough on its own:** `drain_pending_updates` marks rows processed without deriving them (`apps/ai-api/app/workers/tasks/moderation/drain_pending_updates.py:27-55`, D-TG-64) |
| Derivation proven | `parse_complete` true: every entry and change in the body was a known type and produced its rows (master PF-M4-E2) | A row cites the update: `telegram_messages.source_update_id` (revision `0004`) or `moderation_actions.source_update_id` (revision `0006`). Types that no row cites are kept until PF-M6b defines a proof for each. |
| Nothing exists only in the payload | An unknown field or part leaves `parse_complete` false, so the body is kept. Media ids expire after 7 days in any case. | **Not met today for message updates** (below), so they are kept until PF-M6-E10 is built and verified |

An unprocessed or failed Meta body is never purged at 30 days: it alerts at 25 days and is kept until it is
processed or you decide (ISS-54).

**Telegram: what exists only in the payload today** (✅ verified in the code, 2026-12-10)
- **The first-posted text of an edited message.** An edit overwrites `original_text` and `normalized_text`
  (`apps/ai-api/app/application/moderation/messages.py:425-470`). Intermediate edits are not stored anywhere else
  either, so their `edited_message` payloads are kept.
- **The automatic-forward flag** that classification eligibility E7 reads
  (`apps/ai-api/app/application/moderation/classification.py:197`).
- **The classifier's input.** P1 re-extracts the first-posted text from the payload, and E1 treats a purged payload
  as "text removed" (`apps/ai-api/app/application/moderation/classification.py:180-198`;
  `specs/008-tg-m5-ai-classification/contracts/classification-pipeline.md`
  E1, E7, P1). Once a payload goes, that message can no longer be reclassified, even if row 4 keeps its text.

PF-M6-E10 (approved 2026-12-10; after the pilot starts, off its critical path) preserves these: `telegram_messages` gains the first-posted text and the
forward flag (expand-only, backfilled from the payloads), and the classifier reads them once a payload is purged.
It amends TG-M5's P1 and E1 (master §11). Until it is built and verified, Telegram message payloads are kept.

**After a purge** a payload can no longer be re-derived (ISS-54); the conditions above make sure nothing depends on
it any more.

### 10.4 The engine and the pilot minimum

**The engine (PF-M6b)**
- **The registry** `retention_classes` (platform-level, MTD-04): class key, category, action (`archive` or
  `purge`), table, columns, the clock column, the period, the precondition (§10.3), a SHA-256 of those fields, the scope approval for that hash
  (MTD-20), `enabled_at`, and who confirmed the first run and when. Platform defaults; tenant overrides
  within allowed bounds come with PF-M6a, once `tenants` exists.
- **One daily job on `ai-scheduler`** (PF-M1a) runs each enabled class in bounded batches and logs counts only.
- **`purge_content(class, batch_limit)`**, a definer function owned by `ai_retention` (MTD-16, MTD-17), nulls only the
  registered columns and sets the class's `*_purged_at`. It runs only for a class whose current scope you
  approved (MTD-20). **A purge is a hard delete of columns, not a soft flag** (D-TG-11); archiving and soft deletion
  only set a timestamp.
- **`purge_events`** (append-only, R-7): class, table, column, count, id range, time. No values.
- **Approval, then a dry run.** A purge class runs only after you approve its exact scope (§10.1) and, for its
  first run, see its dry-run count, with the rows its precondition keeps counted by reason, and confirm it.
- **Telegram's classes** follow your decision on §10.2. Row 6 (payloads) is a purge class with the §10.3
  precondition. Row 4 (text and names) is an archive class with no purge (option C), its clock counted from capture
  (G19, decided 2026-12-10). `MODERATION_TEXT_RETENTION_DAYS` keeps only TG-M6's U4 meaning, the alert
  excerpt's 90 days (row 4a; `specs/013-tg-m6-alerts/contracts/alerting.md` U4). Legacy tables keep their
  privileges until PF-M7; a purge still goes through `purge_content()`, so it is audited the same way.
  **Amended by PF-M6b (2026-12-13)**. The only exception for legacy tables is UPDATE on
  `telegram_updates.payload` and `telegram_updates.payload_purged_at` (FR-716). Revision `0014` removes
  that permission from `ai_app` and `ai_control` and grants it to `ai_retention`. Both runtime roles
  keep UPDATE on every other column and retain their SELECT, INSERT and DELETE privileges.

**The pilot minimum (PF-M6a)**
- **A person's erasure request has two steps.** At intake the contact is soft-deleted at once: hidden, sending
  blocked, restorable. Then **`erase_contact(tenant, contact, dry_run)`**, a definer function owned by
  `ai_retention`, anonymises it: it removes text, media and identifiers, and keeps rows, counts and non-personal
  facts. It runs only after you confirm that request, with its dry-run list in front of you.
- **Archive and soft delete** remove nothing (PF-M6-E9): `archive_conversation` and `unarchive_conversation`,
  `soft_delete_contact` and `restore_contact` (R-8, audited), and the archive classes of §10.1 in the daily job. An
  archived conversation leaves the default lists and search, and returns on its next inbound message. The panel's
  Archived filter and restore buttons come with CM-M7; until then a restore is an operator script.
- **The erasure ledger** (append-only): tenant, contact id, keyed hashes of the identities, request reference,
  times. After each erasure it is also appended to an off-host file kept with the backups, because a restore of an
  older dump would otherwise bring the person back. `reapply_erasures()` runs after any restore, and the PF-M0 drill
  tests it (ISS-56).
- **A suppression record**: a keyed hash (HMAC with a platform secret) of an opted-out identity, so an opt-out
  survives an erasure and the person is not messaged again ⚠ (legal review).
- **An export script** per contact, run by the operator: JSON plus an attachments archive.
- **The 30-day `inbound_events.body` class**, switched on once you approve its scope (MTD-20), for bodies processed
  and preserved only (§10.3). Its first run also clears CM-M2's processed test traffic (ISS-54).
- **The PII inventory**: every table and column with personal data, the media store, backups, logs (none), the
  moderators' alert group (TG-M6 alerts, a copy outside our database; forwards outlive the edit, L4), Meta's own
  copies, and the evaluation sets.
- **The intake runbook**: how a request arrives, how the requester is verified, and the deadline to answer it
  (⚠ legal review).

A purge nulls text and never deletes the rows that figures count, so figures stay identical (C-2).

⚠ Saudi PDPL obligations and timelines, and whether an EU-hosted VPS is acceptable, are a legal question for you
(ISS-45). The same review should say which removals in §10.1 the law requires, and whether archived records, an
opt-out hash and erased data in backups may be kept. This plan is not legal advice.

---

## 11. Legacy migration of moderation (PF-M7)

**Trigger:** only when a second tenant needs moderation (❓ G7). Until then every moderation table stays exactly as
it is (C-7).

| Object | PF-M7 change |
|---|---|
| `users`, `model_profiles` | Stay global (MTD-04, MTD-06) |
| `model_runs` | Nullable attribution `tenant_id`, from PF-M8 |
| `telegram_updates`, `ingestion_state`, `ingestion_gaps` | Gain `tenant_id`. Bot ids are global by nature, so `(bot_id, update_id)` stays unique. |
| `telegram_chats` | Gains `tenant_id`; unique `(tenant_id, chat_id)`; the alert destination becomes unique per tenant (S2, S5) |
| `telegram_users` | Gains `tenant_id`; unique `(tenant_id, tg_user_id)`, one row per tenant (S6) |
| `moderators`, `moderator_group_assignments` | Gain `tenant_id`; uniques per tenant (S7) |
| `telegram_messages`, `attention_items` | Gain `tenant_id`; composite FKs |
| `moderation_incidents` | Gains `tenant_id`; the lock becomes `moderation:incidents:{tenant_id}`, the same literal in Python and PHP, in one deploy (S9) |
| `moderation_actions`, `message_classifications`, `message_classification_attempts`, `message_attention_judgements`, `message_attention_attempts` | Gain `tenant_id`. REVOKE UPDATE/DELETE where the table's contract says "never updated", verified per table; a table with a guarded update keeps UPDATE (ISS-27). |
| `alert_rules`, `alerts` | Gain `tenant_id`; the rule and the dedupe key become unique per tenant (S3) |
| Views `moderation_incident_evidence`, `moderation_incident_state`, `moderation_team_intervals`, `attention_item_assignee`, `moderation_incident_assignee` | Recreated with `security_invoker = true` (S12), definitions otherwise identical |
| Redis keys (`ai:tg:tick:lease`, `ai:mod:classify:msg:*`, the poll lease) | Renamed to `t:{tenant}:…` in one deploy, after a queue drain (C-8) |
| `TELEGRAM_BOT_TOKEN`, `MODERATION_*` | Tenant 1 keeps `.env`; tenants 2+ use the vault and typed tenant settings |

**Steps.** Each step is a separate revision with a downgrade, and a pre-migration dump is taken by `deploy.sh`.
1. `ADD COLUMN tenant_id bigint NOT NULL DEFAULT 1`. In Postgres ≥ 11 this is metadata-only, with no table rewrite.
   The FK is added `NOT VALID`, then `VALIDATE`d.
2. Composite unique indexes are built `CONCURRENTLY` (Alembic `autocommit_block`), then composite FKs, also
   `NOT VALID` then `VALIDATE`.
3. The code deploy: tenant-aware queries, the per-tenant lock literal and the Redis rename. It needs a maintenance
   window of about 10 minutes: stop the poller and workers, drain, deploy, start.
4. Swap the uniques S2, S3, S5–S7 to their per-tenant forms.
5. Recreate the views, enable RLS, and drop `DEFAULT 1`, so new rows must state their tenant.

**Rollback.** Revisions downgrade in reverse order. Step 3 rolls back by redeploying the previous image: the schema
stays compatible until step 5.

---

## 12. Usage accounting (PF-M8) and SaaS deferrals (PF-M9)

**`usage_events`**
- Columns: `tenant_id`, `id`, `kind`, `quantity`, `unit`, `source_table`, `source_id`, `occurred_at`.
- Unique `(kind, source_table, source_id)`, so re-derivation is idempotent.
- Kinds:
  - `wa_billable_message`, `wa_free_message` (from the pricing object in status webhooks; ⚠ field names checked at
    CM-M2);
  - `message_in`, `message_out`;
  - `model_tokens_in`, `model_tokens_out`, `model_seconds`;
  - `embedding_chunks`;
  - `storage_bytes`.
- A monthly rollup view and an admin page with counts only, no prices.

**Deferred to PF-M9**, triggered only by your decision to sell (❓ G7, G12):
- Self-service signup and onboarding.
- Plans, billing and invoices.
- Per-tenant quotas, including fair shares of the model lane.
- The Meta Tech Provider path: business verification, App Review, Embedded Signup (version 5 since 2026-10-20), coexistence for customers. PF-M4b's
  data is laid out for it (022, "Ready for Embedded Signup").
  *Amended 2026-12-29* (master §4.8; 022 `research.md` §11). It needs, in this order:
  - a Meta business for the platform, separate from InjazEdu's (G25), with an app of its own; Business Verification; App Review for each permission;
  - what Meta's terms ask of a Tech Provider: each client's data kept separate (PF-M5), used only for that client, a list of the clients, and deletion when asked (PF-M6a);
  - the exchange of a signup's code for a token. The right for a Python service to store one comes with CM-M2 (omnichannel CM-M2-E16; §9: only the panel can today);
  - **Release:** an organisation gives a WhatsApp account up. Its history stays, and nobody can connect the account for 8 days, longer than Meta's 7 days of repeats
    (022 D-PF-166). Never a transfer;
  - turns between the organisations of one app when deliveries are sorted (022 F127). The pilot measures how much there is.
- White-label domains and branding.
- A tenant console.
- A DPA and terms; offboarding export.
- Per-tenant encryption keys; SSO; a status page.

---

## 13. Security, failure handling and testing

| Threat | Control |
|---|---|
| A missed tenant filter | RLS + composite FKs + the leakage suite |
| Forged ids in Livewire actions | Records resolved through tenant-scoped queries and policies, with RLS behind them |
| A Livewire request without the tenant context | Persistent middleware on every request; an empty-context assertion (MTD-19, ISS-52) |
| A forged `tenant_id` in a queue message | The actor loads its subject by `(tenant_id, id)` and refuses a mismatch (MTD-19, ISS-64) |
| A definer function with too much power | NOLOGIN least-privilege owners; `search_path` set; EXECUTE granted explicitly (MTD-17, ISS-53) |
| A second real tenant before RLS | `create_tenant()` refuses it (MTD-18) |
| An erasure undone by a restore | The off-host ledger and `reapply_erasures()` (§10, ISS-56) |
| A stolen password | MFA, per-account throttling |
| Panel compromise | The vault is write-only from the panel; no private key; no platform calls from the panel (R-3). What is typed after a break-in can still be read by the intruder (022 `research.md` §3.1) |
| An organisation that signs deliveries for another's number with its own Meta app | A delivery counts only for accounts connected to the app that signed it (PF-M4b, 022 EC-5) |
| An organisation that registers another's number | Only a confirmed account counts (PF-M4b, 022 EC-4) |
| An agent overreaching | The role matrix; audit; exports limited to owner and admin |
| Context reused across requests | MTD-15; a test |
| A SQL function misused | `SECURITY INVOKER`; tenant parameter asserted |
| Backups holding all tenants | Encryption and key custody (PF-M0); a dedicated deployment for residency (MTD-14) |

**Failure handling**
- A missing context gives 0 rows (fail closed), a counter and a failing test.
- A missing vault key pauses the account's sending and alerts. There is never a plaintext fallback.

**Tests**
- The conformance test (catalogue-based).
- Privilege tests: REVOKE holds for both runtime roles.
- Policy tests: every capability × role.
- RLS tests per table: context set, unset, and another tenant; WITH CHECK refusals.
- Function tests.
- Migration upgrade and downgrade on `injaz_ai_test`.
- `EXPLAIN` checks on key queries.
- The figure snapshot (C-2).

**The leakage suite.** A synthetic tenant 2 (allowed by MTD-18) mirrors tenant 1's fixtures. The suite checks that
tenant 1 never sees tenant 2 through:
1. the database (each table, both runtime roles);
2. composite FKs;
3. panel URLs and Livewire actions with forged ids;
4. actors invoked with a mismatched id;
5. retrieval, even for identical text;
6. Redis key names;
7. file downloads;
8. log lines;
9. views (`security_invoker` present).

**Two layers, two milestones** (amended 2026-12-08): the **application layer** (items 2, 3, 4, 6, 7, 8) starts in
PF-M3 and grows with every milestone that adds a screen, actor, key or path. The **database layer** (items 1, 5, 9)
comes with RLS in PF-M5.

---

## 14. Milestones

### PF-M3 — Tenancy and identity foundation

> **Status (2026-12-23): live in production.** PF-M3 and PF-M3.1 (`specs/017-pf-m3-1-one-panel-roles/`) were deployed
> together (`93f0f5f`, revision `0016`). Where this section differs, a dated
> "Amended by PF-M3.1" note says how.

*2026-12-16: specified and planned (`specs/016-pf-m3-tenancy-identity/`). 2026-12-17: implemented in development (revision `0015`), awaiting the operator's approval (PF-M3-O4) and the deploy (PF-M3-O5).*

**Needs:** none. In the default sequence it follows PF-M1a and PF-M6b (master §13.2, step 3). **Unlocks:** DE-M1a,
CM-M1, KB-M1, PF-M4a.

**Engineering**
- **PF-M3-E1** An expand-only revision: `tenants` (seed tenant 1), `tenant_memberships` (three roles),
  `audit_events` (REVOKE, R-7). `teams` and `team_members` move to CM-M7 (2026-12-08).
- **PF-M3-E2** The conformance test, with the legacy allowlist and rule 8 (registered retention columns).
- **PF-M3-E3** Python: the `TenantId` type, `tenant_transaction` as the one `set_config` helper, the key and path
  helpers, the subject-tenant check for actors, and the AST rules in `scripts/check.sh` (MTD-19).
- **PF-M3-E4** PHP: the `Tenant` model; `User` implements Filament's `HasTenants`; policies per §7.2 for the three
  roles; the persistent context middleware with its empty-context assertion; an empty `/inbox` panel with tenancy;
  a Members page (members and roles; no teams).
- **PF-M3-E5** MFA for owners, admins and `/admin` operators; per-account login throttling.
- **PF-M3-E6** A data step mapping existing `is_panel_operator` users to `admin` memberships in tenant 1, and the
  designated owner to `owner`.
- **PF-M3-E7** Operator scripts: create a user, a membership, a reset, and `create_tenant()` with its RLS gate
  (MTD-18).
- **PF-M3-E8** The application layer of the leakage suite (§13): forged Livewire ids, a mismatched actor tenant,
  Redis key names, file paths, log lines (ISS-52, ISS-64).

**Operator**
- **PF-M3-O1** Confirm the matrix for the three pilot roles, and whether agents need MFA (G6).
- **PF-M3-O2** Name the owner of tenant 1.
- **PF-M3-O3** Enrol MFA on your accounts.
- **PF-M3-O4** Approve the context rules (MTD-19) and the definer-function ownership (MTD-17).
- **PF-M3-O5** Deploy.

**Acceptance**
- **PF-M3-A1** `make check` is green. The moderation suites are unchanged and the figure snapshot is identical.
- **PF-M3-A2** A planted table without `tenant_id` fails the conformance test.
- **PF-M3-A3** UPDATE and DELETE on `audit_events` are refused for `ai_app` and `ai_control`.
- **PF-M3-A4** A user without a membership is refused at `/inbox`. A tenant-1 member cannot open a synthetic
  tenant-2 URL.
- **PF-M3-A5** An owner or admin cannot finish signing in without MFA.
- **PF-M3-A6** Every capability in §7.2 is tested for each of the three pilot roles.
- **PF-M3-A7** The application-layer leakage tests pass, including a Livewire update with a forged id and an actor
  given a forged `(tenant_id, id)` pair.
- **PF-M3-A8** `create_tenant()` refuses a real second tenant while any tenant table lacks RLS, and accepts a
  synthetic one (test).

**Rollback.** Hide the `inbox` panel; downgrade the revision. Moderation is unaffected.

### PF-M5 — Isolation hardening: RLS and the leakage suite

**Needs:** CM-M1, so the communication tables exist. **Timing:** before tenant #2 (master §13.2, step 16). KB and
DE tables created before it are born with `tenant_id` and composite keys; PF-M5 enables RLS on them with the rest,
and `create_tenant()` refuses a real second tenant until it has (MTD-18).
**Amended 2026-12-27** (master §4.7): right after the pilot (step 9a), because Labbik, the second organisation, follows it. The KB and DE
tables then come later and are born with RLS.

**Engineering**
- **PF-M5-E1** RLS and the policy on every tenant-owned table outside the legacy allowlist.
- **PF-M5-E2** `security_invoker` on every view over tenant tables.
- **PF-M5-E3** `resolve_channel_account`, owned by `ai_routing` (MTD-17).
  **Amended by CM-M1 (2026-12-26)**: it exists since `0019`; this task changes its owner and its rights.
  **Amended 2026-12-27**: PF-M4b adds a second lookup without an organisation, by WhatsApp account, and the one read right of `ai_ingress` (the open webhook
  addresses). Both need the same care. `meta_apps` has rows without an organisation: a member may see their own and the shared ones they were given.
- **PF-M5-E4** PHP set and reset of the context (MTD-15). Python `tenant_transaction` everywhere.
- **PF-M5-E5** The conformance test also requires RLS and the policy.
  **Amended by CM-M1 (2026-12-26)**: the daily retention count (`retention_dry_run`) reads tenant tables without an organisation, and must then go
  through each one.
- **PF-M5-E6** The database layer of the leakage suite (§13), alongside the application layer from PF-M3.
- **PF-M5-E7** A test that no runtime role owns a table or has `BYPASSRLS`.

**Operator**
- **PF-M5-O1** Approve.
- **PF-M5-O2** Deploy in a quiet hour.
- **PF-M5-O3** Click through `/inbox` and `/admin` afterwards.

**Acceptance**
- **PF-M5-A1** The leakage suite is green.
- **PF-M5-A2** With the context unset, every tenant table returns 0 rows and refuses inserts.
- **PF-M5-A3** Migrations still backfill as the owner.
- **PF-M5-A4** Key list queries have p95 within +10% of pre-RLS on fixture data, and their plans still use the
  tenant-leading indexes.

**Rollback.** A downgrade disables the policies; the data is untouched.

### PF-M6b and PF-M6a — Retention and privacy services

> **Status (2026-12-16): PF-M6b is live in production and closed.** Spec: `specs/015-pf-m6b-retention-engine/`,
> T701–T741 all done.
> - Deployed 2026-12-15 (`ab9df3b`, revision `0014`), after `ai_retention` was created in production (T739).
> - The first midnight run counted only: 0 purges, 0 purge markers and 0 stale alert excerpts (A6, SC-701, SC-710;
>   `research.md` §3). That is well before the 2027-01-15 target.
> - **Nothing is approved.** Text and names are archive classes that count only (option C). The payload class
>   (row 6) stays off until PF-M6-E10 is verified and you approve its scope and confirm its dry run (MTD-20,
>   PF-M6-O4).
> - Payload preservation (PF-M6-E10) and PF-M6a have not started.

Split on 2026-12-08. Task and acceptance IDs are kept, each labelled with its part. **The letters follow the
review's naming, not the order: PF-M6b lands first.**

| Part | When | Needs | Tasks | Acceptance |
|---|---|---|---|---|
| **PF-M6b** automated retention | Step 2 of the master order; ready **before 2027-01-15**; Telegram text archived (option C, §10.2) | PF-M1a (the scheduler) | E1, E2, E5, E6 | A1, A2, A5, A6, A10, A12 |
| **Payload preservation** (PF-M6-E10) | After the pilot starts, with PF-M1b (step 11); off the pilot's critical path | PF-M6b | E10 | A13 |
| **PF-M6a** pilot privacy minimum | Step 8, before CM-M4 | PF-M6b, PF-M4a, CM-M1 (and so PF-M3) | E3, E4, E7, E8, E9 | A1, A2, A3, A4, A7, A8, A9, A11, A12 |

**Operator**
- **PF-M6-O1 (a)** Review §10.1 and approve each class (G2). *Done on 2026-12-10* for every class except rows 4, 7a
  and 13. Still to do: the legal review, on which rows 2, 10 and 11 depend; and, before each purge class is switched
  on, the explicit approval of its registered scope (MTD-20).
- **PF-M6-O2 (a)** Obtain the legal view on PDPL and residency (ISS-45).
- **PF-M6-O3 (a)** Approve how subject requests are handled (the intake runbook).
- **PF-M6-O4 (b)** *Done 2026-12-10:* option C, no name removal, review by 2027-12-10 or at the legal review; E10
  approved, after the pilot (G20). The Telegram payload purge (row 6) runs only after E10 is verified and you
  approve its scope and confirm its dry-run count (MTD-20).
- **PF-M6-O5 (a)** When CM-M3 and PF-M6a begin, and after the legal review, set the periods for sensitive
  documents (§10.1 row 7a), separately for identity documents and payment receipts (G21, deferred). No automatic
  permanent deletion before that approval (MTD-20).

**Engineering**
- **PF-M6-E1 (b)** `retention_classes`: the registry with platform defaults (§10), each class's action, scope hash
  and scope approval (MTD-20). Tenant overrides within allowed bounds are added in part a, once `tenants` exists.
- **PF-M6-E2 (b)** The daily retention job on `ai-scheduler` (archive and purge classes), in bounded batches with
  counts only, and the Telegram classes: row 4 archived (option C, §10.2), row 6 built and left off until E10 and
  its scope approval. Later classes register with their own milestones (R-11).
- **PF-M6-E3 (a)** The two-step erasure: a soft delete at intake, then `erase_contact()` (anonymisation) with a dry
  run, only after you confirm the request; audited. An operator-run export script per contact.
- **PF-M6-E4 (a)** The PII inventory (including the alert group and backups) and the intake runbook.
- **PF-M6-E5 (b)** `purge_content()`, the NOLOGIN `ai_retention` role with its column-level UPDATE, `purge_events`
  (REVOKE, R-7): the first REVOKE and GRANTs in a migration (MTD-16, MTD-17; master §11).
- **PF-M6-E6 (b)** The dry-run count per class, with the rows kept by its precondition counted by reason (§10.3); no
  purge without the scope approval (MTD-20) and, before its first run, your recorded confirmation.
- **PF-M6-E7 (a)** The erasure ledger, its off-host copy and `reapply_erasures()`; the suppression record.
- **PF-M6-E8 (a)** The 30-day `inbound_events.body` class (your decision 9) with the §10.3 precondition, switched on
  once you approve its scope; tenant overrides.
- **PF-M6-E9 (a)** Archive and soft delete (§10): `archive_conversation`, `unarchive_conversation`,
  `soft_delete_contact` and `restore_contact` on CM-M1's `archived_at` (conversations, contacts), `deleted_at` and
  `deleted_by_user_id` (contacts) columns, and the archive classes in the daily job.
- **PF-M6-E10 (b)** *Approved 2026-12-10 as a planned improvement; delivered after the pilot starts, with PF-M1b,
  off the pilot's critical path.* Telegram payload preservation (§10.3):
  `telegram_messages` gains the first-posted text and the automatic-forward flag (expand-only, backfilled from the
  payloads), and the classifier reads them once a payload is purged. It amends TG-M5's P1 and E1. It lets the row 6
  payload purge run while the text stays archived.

**Acceptance**
- **PF-M6-A1 (a, b)** For every class you have approved, no row past its period still holds its purgeable values
  after the daily run (query).
- **PF-M6-A2 (a, b)** The figure snapshot is unchanged.
- **PF-M6-A3 (a)** Export of a test contact is complete. Erase removes text, media and identifiers and keeps the
  counts.
- **PF-M6-A4 (a)** The runbook states how long purged data survives in backups.
- **PF-M6-A5 (b)** Runtime roles cannot UPDATE a purgeable column directly; `purge_content()` touches only
  registered columns; every call writes `purge_events` with no values (tests; ISS-51, ISS-53).
- **PF-M6-A6 (b)** The Telegram classes are ready before 2027-01-15. Row 4 is an archive class: the daily job nulls
  no Telegram text or name (query; ISS-43). No sent alert shows an excerpt older than 90 days or of purged text
  (ISS-57).
- **PF-M6-A7 (a)** After a drill restore, re-applying the ledger leaves 0 rows with an erased contact's personal
  data (ISS-56).
- **PF-M6-A8 (a)** An erased contact who had opted out is still suppressed when they write again (test; ⚠ legal
  review).
- **PF-M6-A9 (a)** Once its scope is approved, no processed-and-preserved raw webhook body older than 30 days
  remains, test traffic included; every body its precondition keeps is listed with its reason, and an unprocessed
  one alerts at 25 days (query; ISS-54).
- **PF-M6-A10 (b)** A purge class without an approval for its current scope hash does not run, and changing its
  columns, clock or period clears the approval (tests; MTD-20).
- **PF-M6-A11 (a)** Archive and soft delete remove nothing: unarchive and restore return the rows unchanged, and an
  archived conversation returns on its next inbound message (tests).
- **PF-M6-A12 (a, b)** A payload that is unprocessed, failed, unroutable, cited by no derived row, not fully parsed,
  or the only copy of any information (§10.3) is never purged (tests per condition, on both raw-payload classes).
- **PF-M6-A13 (b)** *With E10.* Reclassifying a message whose payload was purged gives the same classifier input as
  before the purge, for unedited, edited and automatically forwarded messages (test).

**Rollback.** Pause a class by setting it off; unarchive and restore undo archiving and soft deletion. Purged or
anonymised values cannot be restored from the database, only from an older backup, so a purge runs only after you
approve its scope and confirm its first run.

### PF-M7 — Legacy moderation tenancy

**Needs:** PF-M5. **Trigger:** a second tenant needs moderation (G7).

**Engineering**
- **PF-M7-E1** Steps 1–5 of §11, one revision each.
- **PF-M7-E2** Tenant-aware moderation code: the lock literal, the Redis keys, the vault for tenants 2+.
- **PF-M7-E3** Moderation added to the leakage suite.
- **PF-M7-E4** A contention test across two tenants (ISS-23).

**Operator**
- **PF-M7-O1** Approve.
- **PF-M7-O2** Book a maintenance window of about 10 minutes and announce it to the moderators.
- **PF-M7-O3** Deploy.

**Acceptance**
- **PF-M7-A1** The conformance test's legacy allowlist is empty.
- **PF-M7-A2** The figure snapshot for tenant 1 is identical.
- **PF-M7-A3** Two tenants' incident acts do not contend.
- **PF-M7-A4** Each step's downgrade is rehearsed in development.
- **PF-M7-A5** Moderation's screens, URLs and bot behaviour are unchanged (C-2).

**Rollback.** Per step, as in §11.

### PF-M8 — Usage accounting

**Needs:** CM-M4.

**Engineering**
- **PF-M8-E1** `usage_events` derived idempotently from source tables.
- **PF-M8-E2** The `model_runs.tenant_id` attribution.
- **PF-M8-E3** The monthly rollup and an admin page (counts only).

**Operator**
- **PF-M8-O1** Say which counts you want to see.

**Acceptance**
- **PF-M8-A1** Monthly totals reconcile exactly with the source tables (query).
- **PF-M8-A2** Re-running the derivation creates no duplicates.
- **PF-M8-A3** No price is computed anywhere.

**Rollback.** The tables are additive; hide the page.

### PF-M9 — SaaS productization (deferred)

**Needs:** PF-M4b, PF-M5, PF-M7, PF-M8, and your decision. The scope is §12's list, each item to be specified when
chosen.

### Constitution Check (each milestone's spec answers these five; the answers below are the plan's)

| Milestone | 1. High-risk behaviour tested · exempt | 2. Database tests | 3. `injazedu/` | 4. Git | 5. Traceable |
|---|---|---|---|---|---|
| PF-M3 | Conformance, REVOKE, policies per role, MFA, membership gating, the context assertions, the application-layer leakage tests, the `create_tenant()` gate · docs exempt | `injaz_ai_test` via the existing Python guard and the PF-M1a PHP guard | No | Operator | §14 PF-M3; its own spec |
| PF-M5 | RLS per table, the database layer of the leakage suite, functions, plans | `injaz_ai_test`, synthetic tenant 2 | No | Operator | §14 PF-M5 |
| PF-M6b | Purge selection per class, the definer function and its privileges, dry run and confirmation, figure snapshot, the TG-M6 U4 clock | `injaz_ai_test`; the first production purge only after your confirmation | No | Operator | §14 PF-M6b; its own spec |
| PF-M6a | Erase and its dry run, export completeness, ledger re-application, suppression, the raw-body class | `injaz_ai_test`; the restore drill on a scratch database (PF-M0) | No | Operator | §14 PF-M6a; its own spec |
| PF-M7 | Each step's upgrade and downgrade, lock contention, the leakage suite with moderation, figure snapshot | `injaz_ai_test` | No | Operator | §14 PF-M7 |
| PF-M8 | Idempotent derivation, reconciliation | `injaz_ai_test` | No | Operator | §14 PF-M8 |
| PF-M9 | Defined when specified | — | No | Operator | — |

---

## 15. Deployment, migration and rollback

- Every revision is expand-only, with a downgrade. `scripts/prod/deploy.sh` dumps before migrating (C-3).
- **PF-M6b** changes no moderation behaviour or figure. Under option C (§10.2) it purges no Telegram text
  or name. Any purge runs only after you approve its scope and
  confirm its dry-run count, and it is irreversible in the database. E10, after the pilot, changes where the classifier
  reads a purged message's input, not what it reads.
- **PF-M3** changes no moderation behaviour. `/inbox` is reachable only by members.
- **PF-M5** affects only new tables. It is rehearsed in development on synthetic data; production data never
  leaves production.
- **PF-M7** is the only step that needs a maintenance window. It drains queues first.
- Each milestone's rollback is in §14 (C-12).

## 16. Risks, limitations and open decisions

| Risk | Control |
|---|---|
| RLS misconfigured on a new table | The conformance test fails the build |
| RLS slows key screens | Tenant-leading indexes; PF-M5-A4 |
| PHP context leaks across requests | MTD-15; the leakage suite |
| The legacy migration disturbs live moderation | It is deferred until needed; expand-only steps; figure snapshots; a maintenance window |
| Shared model lane between tenants | Quotas later (PF-M9); priorities (DE plan) |
| One VPS means shared fate | Dedicated deployments (MTD-14); a second host trigger (G14) |
| A purge removes something still needed | Keep first (§10); purges only for the classes in §10.1, only for payloads processed and preserved (§10.3), and only with your scope approval (MTD-20); a dry run per class; the Telegram text kept (option C, §10.2; ISS-65) |
| Telegram text kept with no end date exposes students' messages, payment problems included (D-TG-11's concern) | Use limited to records, labelling, evaluation and history; no new copies but the redacted sets; the alert excerpt still removed at 90 days; the legal review; a fixed review date; option B as the fallback (§10.2) |
| Archived or soft-deleted data is kept longer than the law allows | The legal review of §10.1 (G2, ISS-45); a period can be added to any class later, through the same approval |

**Limitations**
- A database superuser bypasses everything.
- RLS does not protect Redis, files or logs; conventions and tests do.
- Serving other businesses' WhatsApp numbers needs the Tech Provider path (PF-M9).

**Open decisions**
- G2: the legal review of §10.1, and residency. The scope was approved class by class on 2026-12-10, except rows 4,
  7a and 13; rows 2, 10 and 11 depend on this review.
- G6: MFA for agents (the three pilot roles decided 2026-12-08). **Amended by PF-M3 (2026-12-16)**. Decided 2026-12-16: optional for agents (MTD-11). **Amended by PF-M3.1 (2026-12-20)**. Set per organisation, for every role (MTD-11).
- G7: whether moderation becomes a product, and therefore when PF-M7 happens.
- G12: when to take the Tech Provider path. *How* is decided (2026-12-29, master §4.8). G25: the company of the platform's Meta business.
- G19 and G20: decided 2026-12-10 (option C; E10 approved, after the pilot).
- G21: the periods for sensitive documents, deferred to CM-M3 and PF-M6a and the legal review (§10.1 row 7a).
- How long suppression records are kept (⚠ legal review).
- Storing IPs in audit (none, or truncated).
- When to add email for invites and resets.

## 17. Operator actions in this plan

| When | Action | Ref |
|---|---|---|
| PF-M6b | For each purge class you switch on: approve its registered scope, review its dry-run count, confirm its first run | PF-M6-O4, MTD-20 |
| When CM-M3 and PF-M6a begin | Set the periods for sensitive documents, after the legal review (§10.1 row 7a) | PF-M6-O5, G21 |
| Before PF-M3 | Confirm the matrix for the three pilot roles and MFA for agents; name the owner of tenant 1 | PF-M3-O1, O2 |
| PF-M3 | Enrol MFA; approve the context rules and definer ownership; deploy | PF-M3-O3…O5 |
| Before CM-M4 (PF-M6a) | The legal view on §10.1, PDPL and residency; subject-request handling; approve the raw-body class's scope | PF-M6-O1…O3 |
| PF-M5 | Approve; deploy in a quiet hour; click through | PF-M5-O1…O3 |
| Every later class | Approve its scope; confirm its first purge after its dry run | R-11, MTD-20 |
| When a second tenant needs moderation | Decide; book the window; deploy PF-M7 | PF-M7-O1…O3 |
| PF-M8 | Choose the counts you want | PF-M8-O1 |
| Later | Decide on SaaS and the Tech Provider path | PF-M9 |

---

## Appendix — Sources

**Repository** (✅ checked 2026-12-07)
- `apps/ai-api/alembic/versions/0001`–`0013`
- `infra/postgres/initdb/01-roles.sql`
- `apps/ai-api/app/application/moderation/locks.py`
- `apps/ai-control/app/Models/`
- `docs/plan/telegram/telegram-moderation-intelligence.md` §19

**External references.** These are standard documentation; ⚠ re-check the exact APIs when each milestone starts.
- PostgreSQL 16 row security (`postgresql.org/docs/16/ddl-rowsecurity.html`), `CREATE VIEW … security_invoker`
  (PostgreSQL ≥ 15), `set_config`.
- Filament panel tenancy and multi-factor authentication (`filamentphp.com/docs`).
- libsodium sealed boxes (`doc.libsodium.org/public-key_cryptography/sealed_boxes`) and PyNaCl (`pynacl.readthedocs.io`).
