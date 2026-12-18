# Data model: PF-M3 — revision `0015`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-PF-41…D-PF-60

Revision `0015_tenancy_identity` follows `0014_retention_engine`. It is expand-only: no moderation table, view,
function or privilege changes. Its only change to a legacy table is on `users` (§7).

## 1. `tenants` (platform-level, MTD-04)

| Column | Type | Rule |
|---|---|---|
| `id` | `bigint` identity, PK | |
| `slug` | `text` NOT NULL, UNIQUE | `^[a-z0-9]+(-[a-z0-9]+)*$`, 3–40 characters; used in `/inbox/{slug}` |
| `name` | `text` NOT NULL | 1–120 characters after trim |
| `status` | `text` NOT NULL DEFAULT `'active'` | CHECK `IN ('active','suspended')` |
| `default_locale` | `text` NOT NULL DEFAULT `'ar'` | CHECK `IN ('ar','en')` |
| `timezone` | `text` NOT NULL DEFAULT `'Asia/Riyadh'` | CHECK: a name in `pg_timezone_names` is not checkable in a CHECK, so the revision and `create_tenant()` validate it with `now() AT TIME ZONE timezone` |
| `is_synthetic` | `boolean` NOT NULL DEFAULT `false` | Tests and the leakage suite only |
| `created_at` | `timestamptz` NOT NULL DEFAULT `now()` | |

**Seed:** `(1, 'injazedu', 'InjazEdu', 'active', 'ar', 'Asia/Riyadh', false)`, inserted with `OVERRIDING SYSTEM
VALUE`, followed by a sequence reset.

## 2. `tenant_memberships` (tenant-owned)

| Column | Type | Rule |
|---|---|---|
| `id` | `bigint` identity, PK | |
| `tenant_id` | `bigint` NOT NULL → `tenants(id)` | |
| `user_id` | `bigint` NOT NULL → `users(id)` | Users are global (MTD-06): a single-column foreign key |
| `role` | `text` NOT NULL | CHECK `IN ('owner','admin','agent')`; CM-M7 widens it |
| `status` | `text` NOT NULL DEFAULT `'active'` | CHECK `IN ('active','ended')` |
| `created_by_user_id` | `bigint` NULL → `users(id)` | NULL for the revision's mapping and for system commands |
| `created_at` | `timestamptz` NOT NULL DEFAULT `now()` | |
| `ended_by_user_id` | `bigint` NULL → `users(id)` | |
| `ended_at` | `timestamptz` NULL | |

**Constraints and indexes**
- `UNIQUE (tenant_id, id)` (MTD-02).
- `ck_membership_end`: `(status = 'ended') = (ended_at IS NOT NULL)`.
- `uq_membership_one_active`: UNIQUE `(tenant_id, user_id) WHERE status = 'active'`.
- `uq_membership_one_owner`: UNIQUE `(tenant_id) WHERE status = 'active' AND role = 'owner'`.
- `ix_memberships_tenant_status`: `(tenant_id, status, role)`.
- No index leads with `user_id`, because conformance rule 2 requires `tenant_id` first. A person's tenants
  (`getTenants()`) are found by a scan, which at pilot scale covers tens of rows. A later milestone may add a
  `user_id` index as a recorded exception to rule 2 if the table grows.

**The data step (PF-M3-E6, FR-803):** `INSERT INTO tenant_memberships (tenant_id, user_id, role) SELECT 1, id,
'admin' FROM users WHERE is_panel_operator`. It names no owner (D-PF-46; quickstart §3).

**Lifecycle (D-PF-42):** a row is created active. It ends once, and its role never changes. A role change or an
ownership transfer ends the current row and inserts a new one, in the same transaction.

## 3. The capability catalogue (platform-level, revision-owned)

### `capabilities`

| Column | Type | Rule |
|---|---|---|
| `key` | `text` PK | `^[a-z_]+\.[a-z_]+$` |
| `label` | `text` NOT NULL | English. The panel translates it through `lang/ar.json` (D-PF-57). |
| `is_governance` | `boolean` NOT NULL | True: the agent role can never hold it (FR-818) |
| `registered_by` | `text` NOT NULL | The milestone, such as `PF-M3` |
| `sort_order` | `integer` NOT NULL | Display order |

### `capability_roles`

| Column | Type | Rule |
|---|---|---|
| `capability_key` | `text` NOT NULL → `capabilities(key)` | |
| `role` | `text` NOT NULL | CHECK `IN ('admin','agent')`. The owner holds everything and has no row (FR-815). |
| `default_granted` | `boolean` NOT NULL | §7.2's default |

- PK `(capability_key, role)`.
- `ck_capability_roles_governance`: enforced by the revision's data, not a CHECK (one table cannot see the other).
  A governance capability has **no** `agent` row. A test asserts that no `agent` row exists for any capability
  whose `is_governance` is true.

**Seed (FR-813):**

| key | label | governance | admin default | agent row |
|---|---|---|---|---|
| `members.manage` | Manage members and roles | yes | granted | none |
| `role_permissions.manage` | Manage role permissions | yes | granted | none |

## 4. `tenant_role_permissions` (tenant-owned)

| Column | Type | Rule |
|---|---|---|
| `id` | `bigint` identity, PK | |
| `tenant_id` | `bigint` NOT NULL → `tenants(id)` | |
| `capability_key` | `text` NOT NULL | |
| `role` | `text` NOT NULL | |
| `granted` | `boolean` NOT NULL | |
| `updated_by_user_id` | `bigint` NULL → `users(id)` | NULL while it holds the default it was created with |
| `updated_at` | `timestamptz` NOT NULL DEFAULT `now()` | |

- `UNIQUE (tenant_id, id)`.
- `uq_role_permission`: UNIQUE `(tenant_id, capability_key, role)`.
- FK `(capability_key, role)` → `capability_roles (capability_key, role)` (D-PF-43): no row can give the agent role
  a governance capability, and no row can exist for the owner.
- **Rows exist for every (tenant, grantable pair).** They are created by:
  - `0015` for tenant 1;
  - `create_tenant()` for each new tenant;
  - every later revision that registers a capability, for every existing tenant, with its default (FR-814).

  The panel only updates `granted`.

## 5. `tenant_member_capabilities` (view, `security_invoker = true`)

```sql
CREATE VIEW tenant_member_capabilities WITH (security_invoker = true) AS
SELECT m.tenant_id, m.user_id, c.key AS capability_key
FROM tenant_memberships m
JOIN tenants t      ON t.id = m.tenant_id AND t.status = 'active'
JOIN capabilities c ON m.role = 'owner'
WHERE m.status = 'active'
UNION ALL
SELECT m.tenant_id, m.user_id, p.capability_key
FROM tenant_memberships m
JOIN tenants t                  ON t.id = m.tenant_id AND t.status = 'active'
JOIN tenant_role_permissions p  ON p.tenant_id = m.tenant_id AND p.role = m.role AND p.granted
WHERE m.status = 'active' AND m.role IN ('admin','agent');
```

It is the one definition of "this member may do this" (FR-819, D-PF-44). A test pins its definition text, as
PF-M6b pins its verdict view.

## 6. `audit_events` (tenant-or-platform, append-only)

| Column | Type | Rule |
|---|---|---|
| `id` | `bigint` identity, PK | |
| `tenant_id` | `bigint` NULL → `tenants(id)` | NULL for platform acts (sign-ins, MFA, `/admin`) |
| `actor_user_id` | `bigint` NULL → `users(id)` | NULL for system acts and for failed sign-ins |
| `actor_kind` | `text` NOT NULL | CHECK `IN ('user','system','ai')` |
| `action` | `text` NOT NULL | CHECK `~ '^[a-z_]+\.[a-z_]+$'`; vocabulary in `contracts/tenancy.md` §U |
| `subject_type` | `text` NULL | e.g. `user`, `membership`, `tenant`, `role_permission` |
| `subject_id` | `bigint` NULL | |
| `metadata` | `jsonb` NOT NULL DEFAULT `'{}'` | CHECK `jsonb_typeof(metadata) = 'object'`; ids, role names and capability keys only |
| `occurred_at` | `timestamptz` NOT NULL DEFAULT `now()` | |

- `UNIQUE (tenant_id, id)`. NULLs are distinct, so platform rows do not collide.
- `ix_audit_tenant_time`: `(tenant_id, occurred_at DESC)`.
- `ix_audit_subject`: `(tenant_id, subject_type, subject_id)`.
- **Privileges (R-7):** REVOKE UPDATE, DELETE, TRUNCATE from `ai_app` and `ai_control`.

## 7. `users` (legacy; two columns added, one default changed)

| Change | Detail |
|---|---|
| `app_authentication_secret text NULL` | Encrypted by Laravel (`APP_KEY`). Never read by Python. |
| `app_authentication_recovery_codes text NULL` | Encrypted JSON array (Laravel `encrypted:array`) |
| `is_panel_operator` default | `true` → `false` (FR-805). Existing rows are unchanged. |

Conformance rule 8 does not apply to `users`, which is on the legacy allowlist. The two columns are secrets kept
while the account exists, and are listed in the PII inventory when PF-M6a writes it.

## 8. `create_tenant()` (`SECURITY INVOKER`, migrator only)

```
create_tenant(p_slug text, p_name text, p_locale text DEFAULT 'ar',
              p_timezone text DEFAULT 'Asia/Riyadh', p_synthetic boolean DEFAULT false) RETURNS bigint
```

1. **Unless `p_synthetic`:** collect every table in `public` with a `tenant_id` column that is not on the platform
   list and either has `relrowsecurity = false` or no row in `pg_policy`. If any exist, raise
   `tenant_rls_missing: <comma-separated names>` (MTD-18, FR-829). In PF-M3 this always refuses, because no table
   has RLS until PF-M5.
2. Insert the tenant, validating its timezone.
3. Insert one `tenant_role_permissions` row per `capability_roles` row, with its default.
4. Insert one `audit_events` row: `tenant.created`, `actor_kind = 'system'`, `subject_type = 'tenant'`, metadata
   `{"synthetic": <bool>}`.
5. Return the id.

`REVOKE ALL ON FUNCTION create_tenant(…) FROM PUBLIC`. Only its owner, the migrator, executes it.

## 9. Privileges (D-PF-45; every line is a REVOKE)

```sql
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenants, capabilities, capability_roles FROM ai_app, ai_control;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenant_memberships       FROM ai_app;
REVOKE DELETE, TRUNCATE                 ON tenant_memberships       FROM ai_control;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenant_role_permissions  FROM ai_app;
REVOKE INSERT, DELETE, TRUNCATE         ON tenant_role_permissions  FROM ai_control;
REVOKE UPDATE, DELETE, TRUNCATE         ON audit_events             FROM ai_app, ai_control;
REVOKE ALL ON FUNCTION create_tenant(text, text, text, text, boolean) FROM PUBLIC;
```

The view `tenant_member_capabilities` inherits default SELECT for both roles. Because it is `security_invoker`, the
underlying tables' privileges apply.

## 10. Downgrade

1. Refuse with `tenancy_downgrade_refused: <n> tenants besides tenant 1` while `count(*) FROM tenants WHERE id <> 1`
   is above 0.
2. Drop, in order: `create_tenant`, the view, `audit_events`, `tenant_role_permissions`, `capability_roles`,
   `capabilities`, `tenant_memberships`, `tenants`.
3. On `users`: drop the two MFA columns (this discards enrolments; quickstart §5), and restore the default `true`.

The result equals `0014` exactly (SC-813). The tests' drop-to-empty helper gains `drop_tenancy_objects()`. It drops
every `0015` object in the order above, because a CASCADE from the legacy tables reaches neither the function, nor
the view, nor `tenants`, the catalogue or `audit_events` (D-PF-60). It also clears the synthetic test tenant that
`make check` seeds for the PHP suite, so the downgrade test always starts from an empty schema.

## 11. Settings, Redis and files

- **No new setting.** The throttle numbers (5 failures, 900 s) are constants in the login page, pinned by a test.
- **Redis:** no key is added. `tenant_key()` exists for later milestones.
- **Files:** no path is added. `tenant_path()` exists for later milestones (PF-M4a's media store).
