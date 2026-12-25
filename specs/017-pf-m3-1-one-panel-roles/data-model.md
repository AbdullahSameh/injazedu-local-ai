# Data model: PF-M3.1 — revision `0016`

**Spec**: [spec.md](spec.md) · **Decisions**: [research.md](research.md) D-PF-61…D-PF-82

Revision `0016_roles_and_security` follows `0015_tenancy_identity`. It only adds. No moderation table, view, function or
privilege changes. The old columns and tables stay: `users.is_panel_operator`, `tenant_memberships.role` and
`tenant_role_permissions` (FR-952).

## 1. `users` (legacy; one column)

| Column | Type | Rule |
|---|---|---|
| `is_super_admin` | `boolean` NOT NULL DEFAULT `false` | Never mass-assignable. Written by `SuperAdminService` only (D-PF-74). |

## 2. `features` (platform-level)

| Column | Type | Rule |
|---|---|---|
| `key` | `text` PK | `^[a-z_]+$` |
| `label` | `text` NOT NULL | English; translated through `lang/ar.json` |
| `enabled` | `boolean` NOT NULL DEFAULT `true` | The system switch |
| `registered_by` | `text` NOT NULL | The milestone |
| `sort_order` | `integer` NOT NULL | |
| `updated_by_user_id` | `bigint` NULL → `users(id)` | |
| `updated_at` | `timestamptz` NOT NULL DEFAULT `now()` | |

**Seed:** `telegram_moderation`, "Telegram moderation screens", enabled, `PF-M3.1`.

## 3. `tenant_features` (tenant-owned)

`id`, `tenant_id` → `tenants(id)`, `feature_key` → `features(key)`, `enabled boolean NOT NULL`, `updated_by_user_id`,
`updated_at`. `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id, feature_key)`.

- **No row means off.** **Seed:** (`1`, `telegram_moderation`, on).
- On = `features.enabled` **and** the organisation's row is enabled. Off for the system wins (FR-931).

## 4. The catalogue (`capabilities`, `capability_roles`)

- `capabilities` gains `group_label text NOT NULL DEFAULT 'Other'` and `feature_key text NULL → features(key)`.
- `capability_roles`'s CHECK on `role` becomes `IN ('admin','agent','telegram_moderator')`. A row with
  `default_granted = true` is a starting permission. Nothing else reads this table.
- The labels of PF-M3's two permissions become "Manage members" and "Manage roles".

**Seed:** 19 new rows, `registered_by = 'PF-M3.1'`, giving FR-920's 21 permissions in its order.

| Group | Keys | Feature | Admin | Telegram moderator |
|---|---|---|---|---|
| Attention | `attention.view`, `attention.manage` | `telegram_moderation` | ✓ | ✓ |
| Incidents | `incidents.view`, `.open`, `.acknowledge`, `.resolve`, `.close_false_positive` | same | ✓ | ✓ |
| Classification | `possible_violations.view` | same | ✓ | ✓ |
| | `classification_accuracy.view` | same | ✓ | — |
| Alerts | `alerts.view` | same | ✓ | ✓ |
| | `alert_rules.view`, `alert_rules.manage`, `alert_destination.manage` | same | ✓ | — |
| Groups | `telegram_groups.view`, `telegram_groups.manage`, `group_teams.manage` | same | ✓ | — |
| Moderators | `moderators.view`, `moderators.manage` | same | ✓ | — |
| Management | `members.manage`, `role_permissions.manage`, `security.manage` | none | ✓ | — |

- `is_governance` is true for the three Management permissions, and means "only the owner or a super admin may put it in a
  role or take it out" (FR-926). It no longer means "never for agents".
- **A later milestone that adds a permission** inserts its `capabilities` row, its `capability_roles` defaults, and a
  `tenant_role_capabilities` row for each organisation's starting role that holds it by default. It writes nothing to
  `tenant_role_permissions`.

## 5. `tenant_roles` (tenant-owned)

| Column | Type | Rule |
|---|---|---|
| `id` | `bigint` identity, PK | |
| `tenant_id` | `bigint` NOT NULL → `tenants(id)` | |
| `template` | `text` NULL | CHECK `IN ('owner','admin','agent','telegram_moderator')`. NULL for a custom role. |
| `name` | `text` NOT NULL | Trimmed, 1–60 characters. Starting roles hold the English name; the panel translates it. |
| `created_by_user_id` | `bigint` NULL → `users(id)` | NULL for a starting role |
| `created_at` | `timestamptz` NOT NULL DEFAULT `now()` | |
| `archived_at` | `timestamptz` NULL | |

- `UNIQUE (tenant_id, id)`.
- `uq_role_template`: UNIQUE `(tenant_id, template)`. NULLs are distinct, so custom roles do not collide.
- `uq_role_name`: UNIQUE `(tenant_id, lower(name)) WHERE archived_at IS NULL` (FR-924).
- `ck_starting_role_kept`: `template IS NULL OR archived_at IS NULL` (EC-5).
- The service also refuses a custom name equal to a starting role's English or Arabic name.
- Never deleted.

## 6. `tenant_role_capabilities` (tenant-owned)

`id`, `tenant_id` → `tenants(id)`, `role_id`, `capability_key` → `capabilities(key)`, `granted_by_user_id` →
`users(id)` (NULL for a default), `granted_at`.

- `UNIQUE (tenant_id, id)`, `uq_role_capability`: UNIQUE `(tenant_id, role_id, capability_key)`.
- FK `(tenant_id, role_id)` → `tenant_roles (tenant_id, id)`.
- **A row means granted; no row means not granted.** Taking a permission out deletes the row. The audit event keeps the
  history.
- The owner role has no rows (D-PF-65). The service refuses to add one.

## 7. `tenant_memberships` (one column and one trigger)

| Column | Type | Rule |
|---|---|---|
| `role_id` | `bigint` NOT NULL | FK `(tenant_id, role_id)` → `tenant_roles (tenant_id, id)` |

- `ix_memberships_role`: `(tenant_id, role_id, status)`, for the members per role.
- **Trigger `tenant_membership_stored_role`**, BEFORE INSERT OR UPDATE OF `role, role_id`: sets `role` to `owner` or
  `admin` for those starting roles, and to `agent` for any other (D-PF-66). `0015`'s two unique indexes stay and keep one
  active membership per person and one active owner.
- A membership still never changes its role: a change ends the row and inserts a new one (016 M2).

## 8. `tenants` (one CHECK and two triggers)

- **`ck_tenant_slug_reserved`** refuses these names (D-PF-63):
  - used by the panel outside an organisation: `alert-rules`, `alerts`, `classification-accuracy`, `incidents`,
    `live-attention-queue`, `locale`, `login`, `logout`, `model-profiles`, `moderators`, `multi-factor-authentication`,
    `my-sign-in-security`, `possible-violations`, `telegram-chats`, `users`;
  - kept for later: `admin`, `api`, `audit`, `channels`, `features`, `health`, `home`, `inbox`, `knowledge`, `labelling`,
    `livewire`, `members`, `organisations`, `permissions`, `platform`, `roles`, `security`, `settings`,
    `system-security`, `teams`.
- **Trigger `tenant_checked`**, BEFORE INSERT OR UPDATE OF `is_synthetic, timezone`:
  - unless `is_synthetic`, and only on insert or when `is_synthetic` changes: raise `tenant_rls_missing: <names>` while any
    table with a `tenant_id` column, off the platform list, has row-level security disabled or no policy. This is
    `create_tenant()`'s check, moved (MTD-18, FR-915);
  - evaluate `now() AT TIME ZONE NEW.timezone`, which raises for an unknown name.
- **Trigger `tenant_started`**, AFTER INSERT: insert the four starting roles, their `default_granted` permissions, and the
  `tenant_security_settings` row with `platform_min_level = 2` (FR-914).
- `create_tenant()` keeps its signature. It inserts the organisation and its `tenant.created` event, and no longer checks
  row-level security or writes `tenant_role_permissions`.

All trigger functions are `SECURITY INVOKER` with `SET search_path = pg_catalog, public`.

## 9. `platform_security_settings` (platform-level, one row)

| Column | Type | Rule |
|---|---|---|
| `id` | `smallint` PK | CHECK `id = 1` |
| `app_enabled` | `boolean` NOT NULL DEFAULT `true` | The authenticator method |
| `email_code_enabled` | `boolean` NOT NULL DEFAULT `false` | |
| `super_admin_min_level` | `smallint` NOT NULL DEFAULT `1` | CHECK `BETWEEN 1 AND 3` |
| `mail_confirmed_at` | `timestamptz` NULL | When a test code was last typed in |
| `mail_settings_hmac` | `text` NULL | HMAC of the mail settings it confirmed. Reveals none of them. |
| `updated_by_user_id` | `bigint` NULL → `users(id)` | |
| `updated_at` | `timestamptz` NOT NULL DEFAULT `now()` | |

- `ck_mail_confirmed`: `(mail_confirmed_at IS NULL) = (mail_settings_hmac IS NULL)`.
- `ck_email_code_tested`: `NOT email_code_enabled OR mail_confirmed_at IS NOT NULL`. The database refuses email codes that
  were never tested. The service also requires the HMAC to match the current settings (FR-940).

## 10. `tenant_security_settings` (tenant-owned)

`id`, `tenant_id` → `tenants(id)`, `platform_min_level smallint NOT NULL DEFAULT 2`, `own_min_level smallint NULL`,
`updated_by_user_id`, `updated_at`. `UNIQUE (tenant_id, id)`, `UNIQUE (tenant_id)`. Both levels CHECK `BETWEEN 1 AND 3`.

- `own_min_level` NULL means "no choice of our own". The organisation's minimum is
  `GREATEST(platform_min_level, own_min_level)`. The service refuses an own choice below the platform's (FR-934).
- **Seed:** InjazEdu at `platform_min_level = 1`. Every other existing organisation at 2.

## 11. `tenant_member_capabilities` (view, replaced)

```sql
CREATE OR REPLACE VIEW tenant_member_capabilities WITH (security_invoker = true) AS
SELECT m.tenant_id, m.user_id, c.key AS capability_key
FROM tenant_memberships m
JOIN tenants t      ON t.id = m.tenant_id AND t.status = 'active'
JOIN tenant_roles r ON r.tenant_id = m.tenant_id AND r.id = m.role_id
JOIN capabilities c ON r.template = 'owner'
                    OR EXISTS (SELECT FROM tenant_role_capabilities g
                               WHERE g.tenant_id = m.tenant_id AND g.role_id = m.role_id
                                 AND g.capability_key = c.key)
WHERE m.status = 'active'
UNION
SELECT t.id, u.id, c.key
FROM users u CROSS JOIN tenants t CROSS JOIN capabilities c
WHERE u.is_super_admin;
```

It keeps its name and columns, so Python's readers are unchanged. It stays the one definition of "may do" (FR-921). Feature
switches and the InjazEdu-only guard are separate questions (D-PF-70). The pin test moves to this text.

## 12. Data step

In order, inside the revision:
1. Create the four starting roles for every existing organisation.
2. Give each starting role its permissions:
   - for Admin and Agent, PF-M3's two permissions exactly as `tenant_role_permissions` grants them now, so a permission
     switched off stays off;
   - for all, the defaults of the 19 new permissions.
3. Link every membership, ended ones included, to the starting role of the same name.
4. Give an Admin membership in InjazEdu to each `is_panel_operator` account with no membership row there, active or ended.
5. Insert the security rows of §9 and §10.

No super admin is named. `app:super-admin` does that after the deploy (FR-911).

## 13. Privileges (D-PF-68)

```sql
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON tenant_roles, tenant_role_capabilities, features, tenant_features,
  platform_security_settings, tenant_security_settings FROM ai_app;
REVOKE DELETE, TRUNCATE         ON tenant_roles, tenant_features, tenant_security_settings FROM ai_control;
REVOKE UPDATE, TRUNCATE         ON tenant_role_capabilities                                FROM ai_control;
REVOKE INSERT, DELETE, TRUNCATE ON features, platform_security_settings                    FROM ai_control;

-- The one GRANT, approved by the operator (multi-tenant §5 rule 3 as amended):
GRANT INSERT (slug, name, default_locale, timezone, is_synthetic),
      UPDATE (name, status, default_locale, timezone) ON tenants TO ai_control;
```

`CREATE OR REPLACE VIEW` keeps the view's privileges.

## 14. Conformance (016 G1)

- **Platform list:** adds `features` and `platform_security_settings` (MTD-04 carries a dated note).
- **Checked:** `tenant_roles`, `tenant_role_capabilities`, `tenant_features`, `tenant_security_settings`.
- **Kept list:**
  - `tenant_roles.template`: closed vocabulary (CHECK);
  - `tenant_roles.name`: a role's name, written by its organisation; kept so that old memberships still show it;
  - `tenant_role_capabilities.capability_key` and `tenant_features.feature_key`: catalogue keys, by foreign key.
- No new table is append-only.

## 15. Audit vocabulary (amends 016 U3)

`T` is the organisation. Metadata holds ids, keys, counts, booleans, levels and statuses only (D-PF-80). `sign_in.*`,
`mfa.enrolled` and `mfa.disabled` are unchanged, with `"panel": "admin"`.

| Action | Tenant | Actor | Subject | Metadata |
|---|---|---|---|---|
| `tenant.created` | T | user or system | tenant | `{"synthetic"}` |
| `tenant.updated` | T | user | tenant | `{"name", "default_locale", "timezone"}`: which ones changed, as booleans |
| `tenant.status_changed` | T | user or system | tenant | `{"from", "to"}` |
| `tenant.opened` | T | the super admin | tenant | `{}` |
| `super_admin.given` / `super_admin.removed` | NULL | user or system | user | `{}` |
| `role.created` | T | user | role | `{"added": [keys]}` |
| `role.changed` | T | user | role | `{"added": [keys], "removed": [keys], "renamed"}` |
| `role.reset` | T | user | role | `{"added": [keys], "removed": [keys]}` |
| `role.archived` | T | user | role | `{}` |
| `membership.created` / `membership.ended` | T | user or system | membership | `{"user_id", "role_id"}` |
| `membership.role_changed` | T | user | membership (new) | `{"user_id", "from_role_id", "to_role_id", "ended_membership_id"}` |
| `ownership.named` | T | user or system | membership | `{"user_id"}` |
| `ownership.transferred` | T | user or system | membership (new owner) | `{"from_user_id", "to_user_id"}` |
| `feature.switched` | T, or NULL for the system | user | NULL | `{"feature", "enabled"}` |
| `sign_in_method.switched` | NULL | user or system | NULL | `{"method", "enabled"}` |
| `sign_in_minimum.changed` | T, or NULL for super admins | user | tenant, or NULL | `{"scope": "platform"\|"own"\|"super_admins", "from", "to"}`; 0 means none |
| `mail_test.sent` / `mail_test.confirmed` | NULL | user | NULL | `{}` |
| `mfa.reset` | NULL | user or system | user | `{}` |
| `sign_in.unlocked` | NULL | user or system | user, or NULL | `{}` |
| `password.changed` | NULL | user | user | `{}` |

`role_permission.changed` and `role_permission.reset` are no longer written. Old rows stay.

**Amended by PF-M3.2 (2026-12-24).** Two more, `user.created` and `user.updated` (018 `data-model.md` §4). `app:seed-admin` also writes
`password.changed`.

**Amended by DE-M1a (2026-12-25).** Two more, `label_round.started` and `label_round.closed` (019 `data-model.md`).

## 16. Downgrade to `0015` (D-PF-82)

1. Write the Admin and Agent roles' state of `members.manage` and `role_permissions.manage` back to
   `tenant_role_permissions`, where `0015` allows the pair. Insert the rows that newer organisations lack, with their defaults.
2. Restore `0015`'s view and `create_tenant()`.
3. Drop the triggers and their functions, `role_id`, the new tables, the two `capabilities` columns,
   `ck_tenant_slug_reserved` and `users.is_super_admin`.
4. Delete the 19 permissions and the `telegram_moderator` defaults. Restore the CHECK and the two labels.
5. Revoke the grants on `tenants` from `ai_control`.

The schema then equals `0015` exactly, and `tenant_memberships.role` already holds the lowest role for custom-role members.
`tests/support/schema.py::drop_tenancy_objects` gains the new objects.

## 17. Settings, cache and session

- **`.env`, passed to `ai-control` by both compose files:** `MAIL_MAILER`, `MAIL_SCHEME`, `MAIL_HOST`, `MAIL_PORT`,
  `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_FROM_ADDRESS`, `MAIL_FROM_NAME`. Unset, the mailer is `log`, and sending is refused
  (D-PF-79). `MAILPIT_HOST_PORT` is for development only.
- **Cache (the panel's file cache):** hashed email codes (10 minutes), the hashed test code (10 minutes). A container restart
  forgets them.
- **Session:** the method passed, the "must set up" mark, and the organisations already recorded as opened.
- **Cookie `panel_sign_in`:** encrypted, HttpOnly, as long-lived as "Remember me".
- **Redis and files:** nothing.
