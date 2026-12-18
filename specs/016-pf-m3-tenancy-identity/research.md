# Research: PF-M3 — Tenancy and identity foundation

**Date**: 2026-12-16 · **Spec**: [spec.md](spec.md) · **Decisions**: D-PF-41…D-PF-60. They continue 015's
D-PF-22…D-PF-40. **Findings**: F18–F27, continuing 015's F1–F17.

Every finding was read in the code or the vendored packages on 2026-12-16. No database, container or server was
probed.

## 1. Findings

### F18 — Filament 5.10.3 has app-based MFA with recovery codes (resolves MTD-11's ⚠)

- The provider is `Filament\Auth\MultiFactor\App\AppAuthentication`, with `recoverable()`,
  `recoveryCodeCount()` and `regenerableRecoveryCodes()` (`vendor/filament/filament/src/Auth/MultiFactor/App/AppAuthentication.php`).
- The user model implements `HasAppAuthentication` and `HasAppAuthenticationRecovery`. The provided concerns
  store `users.app_authentication_secret` (cast `encrypted`) and `users.app_authentication_recovery_codes` (cast
  `encrypted:array`), and hide both from serialisation (`…/App/Concerns/InteractsWithAppAuthentication.php:16-29`,
  `InteractsWithAppAuthenticationRecovery.php:17-30`).
- The challenge at sign-in is presented only to a user with an enabled provider (`Auth/Pages/Login.php:131-140`).
  It runs after the panel-access check, inside the same `Timebox`, so a password that is right for an account
  that cannot use the panel reveals nothing (`Login.php:97-106`).

### F19 — "MFA required" is decided when routes are registered, not per user

- `multiFactorAuthentication($providers, $setUpRequiredAction, $isRequired)` stores `$isRequired`
  (`Panel/Concerns/HasAuth.php:666-673`). Each page adds the required-MFA middleware to its route **when its routes
  are registered**, if the panel's condition is then true (`Pages/Concerns/HasRoutes.php:88-95`). A closure that
  reads the signed-in user is therefore evaluated with no user.
- The middleware is replaceable: `multiFactorAuthenticationRequiredMiddlewareName()` (`HasAuth.php:181-186`). The
  default, `EnsureMultiFactorAuthenticationIsEnabled`, only checks that the user has an enabled provider, and
  redirects to the set-up page otherwise.
- The set-up page route is registered only when the panel requires MFA (`Panel/Concerns/HasComponents.php:594`).
- So a requirement that depends on the person (decision 2) needs `isRequired: true` and a replacement middleware
  that lets a non-privileged user through.

### F20 — Sign-in throttling today is per IP

- Filament's login calls `rateLimit(5)` from `WithRateLimiting`, which keys on the component and the client IP
  (`Login.php:67-75`). The MFA challenge has its own per-user limiter (`Login.php:196-212`).
- The login fires Laravel's `Attempting` and `Failed` events (`Login.php:89, 96, 104`); a successful sign-in fires
  `Login` through the guard.
- Both the MFA code-reuse guard and the challenge limiter use the cache store (`Auth/MultiFactor/Concerns/HasCacheStore.php`).
  The containers use `CACHE_STORE=file` (`infra/docker-compose.yml:221`), and PHPUnit uses `array`
  (`apps/ai-control/phpunit.xml:25`).

### F21 — Filament tenancy re-checks the tenant on every Livewire update (resolves MTD-19's ⚠)

- `->tenant(Model::class, slugAttribute: 'slug')` puts the tenant in the address (`Panel/Concerns/HasTenancy.php:149`).
  The user implements `HasTenants`: `getTenants(Panel)` and `canAccessTenant(Model)`
  (`Models/Contracts/HasTenants.php`).
- `IdentifyTenant` resolves the tenant from the route, aborts 404 unless `canAccessTenant()` is true, then sets it
  (`Http/Middleware/IdentifyTenant.php:35-44`). Filament registers it as **Livewire persistent middleware**
  (`FilamentServiceProvider.php:147-157`), so a Livewire update naming another tenant gets 404.
- `tenantMiddleware($middleware, isPersistent: true)` adds our own middleware to the persistent list
  (`Panel/Concerns/HasMiddleware.php:67-76, 126`). The admin panel already relies on this mechanism for
  `SetPanelLocale` (`AdminPanelProvider.php`).

### F22 — `is_panel_operator` defaults to true, and the tests rely on it

- The column's server default is `true` (`alembic/versions/0001_baseline.py:38-40`). `UserFactory` does not set it
  (`database/factories/UserFactory.php:24-31`), so every `User::factory()->create()` without it is an operator.
- The `/admin` Users form defaults the toggle to on, disables it on your own account, and says "Off: this account
  can no longer sign in. Your own access cannot be switched off." (`Filament/Resources/Users/Schemas/UserForm.php:59-66`).
- Changing the server default to `false` (FR-805) therefore needs the factory to set the flag explicitly. The
  factory is test support, not a test.

### F23 — One existing test contradicts required MFA

- `UserResourceTest::test_a_created_account_stores_a_hash_and_can_sign_in` creates an operator through the form,
  signs in, and asserts `GET /admin` is 200 (`tests/Feature/UserResourceTest.php:49-77`). Under FR-820 that
  operator must enrol first, so the last assertion becomes a redirect to the set-up page.
- Every other panel test signs in with `actingAs()` and a factory user (47 factory uses in `tests/Feature`). Two
  tests call the login action: the one above, and `PanelAccessTest`'s wrong-password test, which is unaffected.

### F24 — The two panels will share one session and one guard

- `/admin` uses the default `web` guard and the file session driver. A second panel on the same guard shares the
  session: a person signed in at one panel is signed in at the other. Each panel's `canAccessPanel()` still decides
  entry, and MFA is a property of the person (F18), so one challenge covers both.

### F25 — New tables get full DML for both runtime roles unless revoked

- The migrator's default privileges grant SELECT, INSERT, UPDATE and DELETE on every new table to `ai_app` and
  `ai_control` (`infra/postgres/initdb/01-roles.sql:31-34`). Every narrower set in `0015` is a REVOKE. `0014` set
  the precedent: `retention_classes` is SELECT-only for both runtime roles.

### F26 — The definer test pins exactly one definer function

- `tests/retention/test_privileges.py::test_only_app_can_call_the_only_definer` asserts that `purge_content` is
  the only `SECURITY DEFINER` function in `public`. PF-M3 adds none, so the test stays as it is. FR-830 holds
  trivially.

### F27 — Nothing tenant-aware exists in Python yet

- `app/domain` holds `model_profile.py` and `moderation/`; `app/application` holds `gateway`, `moderation`,
  `probes`, `retention` and `scheduling`. No module mentions `tenant`. `tenant_id` is already in the log whitelist
  (PF-M1a FR-623).

## 2. Decisions

### D-PF-41 — The schema of revision `0015`

- **Decision:**
  - `tenants` (platform);
  - `tenant_memberships` (tenant-owned);
  - `audit_events` (tenant or platform, append-only);
  - `capabilities` and `capability_roles` (the platform catalogue);
  - `tenant_role_permissions` (tenant-owned);
  - the view `tenant_member_capabilities` (`security_invoker`);
  - the function `create_tenant()` (`SECURITY INVOKER`);
  - two MFA columns on `users`, and `users.is_panel_operator` defaulting to `false`.

  Details in `data-model.md`.
- **Rationale:** these are multi-tenant §5's PF-M3 tables plus what decision 4 needs. Nothing touches a
  moderation table.
- **Alternatives:** a JSON column of permissions on `tenants`, rejected: no foreign key to the catalogue, and no
  declarative ban on agents holding governance capabilities (D-PF-43).

### D-PF-42 — A role change keeps its history as rows

- **Decision:** changing a role ends the current membership (`status = 'ended'`, `ended_at`, `ended_by_user_id`)
  and inserts a new active one, in one transaction, with one audit event. A membership row's role never changes.
- **Rationale:** "who held which role, when" stays a query on one table, like TG-M2.1's assignment intervals. The
  partial unique index still allows one active row per user and tenant.
- **Alternatives:** updating `role` in place, rejected: the history would live only in audit metadata.

### D-PF-43 — "Agents never hold governance" is a foreign key, not a rule in code

- **Decision:** `capability_roles` lists each grantable pair (capability, role) with its §7.2 default. Each
  `tenant_role_permissions` row has a composite foreign key to it. The governance capabilities have an `admin` pair
  and no `agent` pair, so the database refuses an agent row for them. The owner has no rows at all: it holds every
  capability by definition (FR-815).
- **Rationale:** FR-815 and FR-818 then hold even against a defect in the panel. Spec User Story 4, scenarios 3 and
  5, say "the database refuses".
- **Alternatives:** a trigger, rejected: more code for the same guarantee. A PHP check only, rejected: it is not
  enforced by the database.

### D-PF-44 — One definition: the view `tenant_member_capabilities`

- **Decision:** one view lists `(tenant_id, user_id, capability_key)` for every active membership in an active
  tenant. An owner gets every capability in the catalogue; an admin or agent gets the capabilities granted to their
  role in that tenant. PHP loads the signed-in member's set once per request. Later SQL functions check
  `EXISTS (SELECT 1 FROM tenant_member_capabilities …)`. The view is `security_invoker` (§5 rule 4).
- **Rationale:** FR-819 asks for one definition. PHP's policies then read data and decide nothing about roles
  themselves, apart from the owner rules of FR-810 and FR-817.
- **Alternatives:** a function per check, rejected: one round trip per check, where a view gives the member's set
  in one query.

### D-PF-45 — Privileges in `0015`

- **Decision:**

  | Object | `ai_app` | `ai_control` |
  |---|---|---|
  | `tenants`, `capabilities`, `capability_roles` | SELECT | SELECT |
  | `tenant_memberships` | SELECT | SELECT, INSERT, UPDATE |
  | `tenant_role_permissions` | SELECT | SELECT, UPDATE |
  | `audit_events` | SELECT, INSERT | SELECT, INSERT |
  | `tenant_member_capabilities` | SELECT | SELECT |
  | `create_tenant()` | — | — |

  Everything else on these objects is revoked. `create_tenant()` is executable by its owner, the migrator, alone
  (`REVOKE ALL … FROM PUBLIC`).
- **Rationale:**
  - only the operator creates or suspends a tenant (FR-829);
  - only revisions change the catalogue (FR-813);
  - the panel updates permissions but never adds or removes their rows (they are created with the tenant and with
    each capability);
  - memberships are never deleted (D-PF-42);
  - audit is append-only (R-7).
- **Convention:** every narrowing is a REVOKE. `0015` contains no GRANT, so the CLAUDE.md convention, as amended by
  PF-M6b, holds without a new exception.

### D-PF-46 — `create_tenant()` and the revision's tenant 1

- **Decision:**
  - `create_tenant(p_slug, p_name, p_locale, p_timezone, p_synthetic)` is a `SECURITY INVOKER` SQL function, run by
    the migrator through the operator CLI (`make tenant-create`).
  - It refuses a non-synthetic tenant while any table with a `tenant_id` column, outside the platform list, has
    row-level security disabled or no policy. It names those tables.
  - It inserts the tenant, gives it every `capability_roles` default, and writes one `tenant.created` audit event.
  - Tenant suspension and reactivation use the same CLI (`make tenant-status`).
  - Revision `0015` inserts tenant 1 directly, because the gate would refuse it.
- **Rationale:** MTD-18 makes R-6's "RLS before tenant #2" mechanical. No runtime role can insert a tenant
  (D-PF-45), so the function cannot be called from the panel even by mistake.
- **Alternatives:** a definer function callable by `ai_control`, rejected: tenant creation is an operator act, and
  F26 pins the definer set.

### D-PF-47 — Identity commands are artisan commands; tenant commands are Python

- **Decision:**
  - **Artisan, in `ai-control`, running as `ai_control`:**
    - `app:tenant-owner {tenant} {email} {--transfer}`;
    - `app:tenant-member {tenant} {email} {role}` (break-glass, when no owner or admin can sign in);
    - `app:mfa-reset {email}`;
    - `app:sign-in-unlock {email}`.

    Each prints what it did and writes one audit event with `actor_kind = 'system'`.
  - **Python, through the migrate container as the migrator** (`app/scripts/tenancy.py`):
    - `create-tenant`;
    - `set-status`.
- **Rationale:** password hashing, the encrypted MFA columns (`APP_KEY`) and the sign-in rate limiter (cache) are
  Laravel's. Tenants are platform rows that only the migrator may write (D-PF-45), as PF-M6b's retention commands
  are.
- **Limitation (contract L3):** `ai_control` can technically insert an owner membership. The panel's policies
  refuse it, and tests prove it (FR-810). The database guarantees at most one active owner per tenant.

### D-PF-48 — MFA: required for every panel route, waived for non-privileged members by our middleware

- **Decision:**
  - Both panels configure `AppAuthentication::make()->recoverable()` with `isRequired: true`, and replace the
    required-MFA middleware with `App\Http\Middleware\RequireMultiFactorForPrivileged` (F19).
  - The middleware lets a request through when the user has an enabled provider, or when the user is
    **non-privileged**: not `is_panel_operator`, and with no active owner or admin membership in an active tenant.
    Otherwise a page request is redirected to the set-up page.
  - It is also registered as persistent middleware. A Livewire update from such a user gets 403, so a member
    promoted while a page is open cannot keep working without MFA.
- **Rationale:** decision 2 and FR-820. A non-privileged agent who enrols is challenged at every sign-in, because
  the challenge depends only on enrolment (F18).
- **Alternatives:** `isRequired` as a closure, rejected because it is evaluated without a user (F19). A per-panel
  requirement, rejected because the requirement belongs to the person, and the panels share a session (F24).

### D-PF-49 — Per-account throttling in one login page shared by both panels

- **Decision:**
  - `App\Filament\Auth\Login` extends Filament's login, and both panels use it.
  - Before checking credentials, it consults a Laravel rate limiter keyed on `sign-in:account:` plus the SHA-256
    of the lower-cased email. Five failures within 900 s lock the key for 900 s.
  - The first refusal of a lock writes one `sign_in.locked` audit event. A success clears the key.
  - Filament's per-IP limit stays in place.
  - The limiter uses the panel's cache store (file in the containers, F20). `app:sign-in-unlock` clears the key.
- **Rationale:** FR-822 and SC-810. Keying on a hash of the email also throttles unknown emails, so the lock's
  behaviour reveals nothing about which emails have accounts.
- **Limitations:**
  - restarting `ai-control` clears locks, because the file cache lives in the container (contract L4);
  - hashed keys never put an email into a cache file name.

### D-PF-50 — One audit writer in PHP, one in SQL

- **Decision:**
  - PHP writes through `App\Support\Audit::record()` alone. It listens to Laravel's `Login` and `Failed` events,
    and the throttling login records `sign_in.locked`.
  - A `User` model observer records `mfa.enrolled` and `mfa.disabled` when `app_authentication_secret` becomes set
    or null. `app:mfa-reset` records `mfa.reset`.
  - The membership and role-permission services record their own acts in the same transaction as the change.
  - SQL writes only `tenant.created` and `tenant.status_changed`, inside `create_tenant()` and the CLI's
    status change.
  - `action` matches `^[a-z_]+\.[a-z_]+$` (a CHECK constraint). The vocabulary is pinned in
    `contracts/tenancy.md` §U, and a test pins PF-M3's actions.
- **Rationale:** FR-806 and SC-811. The observer catches enrolment whichever Filament action caused it, without
  depending on events Filament does not fire.
- **Content rules:**
  - `metadata` holds ids, role names and capability keys only;
  - a failed sign-in for an unknown email has no subject and no metadata;
  - no IP address is stored anywhere.

### D-PF-51 — The PHP tenant context: set per request, asserted empty first, reset at the end

- **Decision:**
  - `App\Http\Middleware\SetTenantDatabaseContext` is persistent tenant middleware on `/inbox`. It first reads
    `current_setting('app.tenant_id', true)` and fails the request (500, logged with the tenant id only) unless the
    value is NULL or empty.
  - It then runs `set_config('app.tenant_id', :id, false)`, and `RESET app.tenant_id` when the request terminates.
  - `/admin` gains `AssertNoTenantDatabaseContext`, which is persistent and runs the same assertion (MTD-19:
    platform pages run with the context empty).
  - The string `app.tenant_id` may appear in PHP only in these two files (`scripts/check.sh`, check 5).
- **Rationale:** multi-tenant §6.2 and MTD-15. FrankenPHP's classic mode opens a fresh connection per request
  today, so the assertion guards a future worker mode or persistent connections.
- **Note:** RLS arrives in PF-M5. Until then the context is set and tested, but no policy reads it yet.

### D-PF-52 — Python: a pure domain module, one application helper, and two mechanical rules

- **Decision:**
  - `app/domain/platform/tenancy.py` (pure, no I/O):
    - `TenantId`;
    - `tenant_key(tenant_id, *parts)`, which gives `t:{tenant_id}:…`;
    - `tenant_path(tenant_id, *parts)`, which gives `tenants/{tenant_id}/…`.

    Both refuse empty, `..`, `/` and `:` in a part.
  - `app/application/platform/tenancy.py`:
    - `tenant_transaction(conn, tenant_id)`: asserts the context is empty, then runs
      `set_config('app.tenant_id', :t, true)` as the transaction's first statement;
    - `load_tenant_subject(conn, table, tenant_id, subject_id)`: selects by `tenant_id = :t AND id = :id` and
      raises `TenantSubjectMismatch` (logged with ids only) when the row exists under another tenant or not at all.
  - **`scripts/check.sh` check 5:**
    - `set_config('app.tenant_id'` appears only in `app/application/platform/tenancy.py`, and `app.tenant_id` only
      in the two PHP middleware files;
    - every Dramatiq actor under `app/workers/tasks/` outside the legacy allowlist takes `tenant_id` as its first
      parameter. The allowlist is today's packages: `moderation`, `retention` and `scheduling`, and anything else
      that exists at `0015`.
- **Rationale:** FR-824…FR-826 and MTD-08/MTD-19, built before the first tenant-scoped actor (CM-M1) needs them.
- **Alternatives:** a module-level "current tenant", rejected by MTD-08.

### D-PF-53 — The conformance test reads the catalogue

- **Decision:**
  - `tests/platform/test_conformance.py` runs `conformance_violations(conn)` after migrating to head and asserts
    an empty list.
  - The checker skips the **platform list** (`tenants`, `users`, `model_profiles`, `model_runs`,
    `retention_classes`, `purge_events`, `capabilities`, `capability_roles`, `alembic_version`) and the frozen
    **legacy allowlist** (every table of `0001`–`0014` not on the platform list).
  - For every other table it checks:
    - rule 1: `tenant_id bigint NOT NULL` referencing `tenants`, `UNIQUE (tenant_id, id)`, and every foreign key to
      a tenant-owned parent composite with `tenant_id` first;
    - rule 2: every index other than the primary key leads with `tenant_id`;
    - rule 3: the declared append-only tables (`audit_events`) refuse UPDATE, DELETE and TRUNCATE for both runtime
      roles;
    - rule 8: every `text`, `varchar` or `jsonb` column is registered in `retention_classes` or on the **kept list**,
      with a reason.
  - `audit_events` is the one declared **tenant-or-platform** table: `tenant_id` is nullable but must reference
    `tenants`.
  - Planting tests create a violating table inside a rolled-back transaction, one per rule (SC-802).
- **Rationale:** multi-tenant §5 rule 7. The kept list makes each exception visible and reviewed, in the way the
  retention registry does for purges.

### D-PF-54 — The `/inbox` panel

- **Decision:**
  - `App\Providers\Filament\InboxPanelProvider`: id `inbox`, path `inbox`, `->tenant(Tenant::class, slugAttribute: 'slug')`;
  - the shared login (D-PF-49) and MFA (D-PF-48), `SetPanelLocale` (persistent), and the tenant middleware (D-PF-51);
  - pages: an empty home page, **Members** (D-PF-55) and **Role permissions** (D-PF-56).
  - `User::canAccessPanel()` becomes: `admin` → `is_panel_operator`; `inbox` → at least one active membership in an
    active tenant.
  - `getTenants()` and `canAccessTenant()` read `tenant_memberships` and `tenants` on each request, with no cache
    beyond the request.
- **Rationale:** MTD-10 and C-10. `/admin` is unchanged apart from MFA (D-PF-48), the login page (D-PF-49) and the context
  assertion (D-PF-51).

### D-PF-55 — Members: a tenant-scoped resource backed by one service

- **Decision:**
  - A Filament resource over `tenant_memberships`, scoped by the tenant relationship. It lists active memberships
    by default, with a filter for ended ones.
  - **Actions:**
    - **Add member**: name, email, password and confirmation (Laravel's default password rule), and role (admin
      or agent);
    - **Change role** (admin or agent);
    - **End membership**;
    - **Make owner**: the owner only, on another active member.
  - All writes go through `App\Services\MembershipService`, which wraps each in a transaction with its audit
    event. It enforces FR-810's owner rules and the partial unique indexes.
  - The resource's policy requires `members.manage`.
- **Rationale:** FR-810…FR-812. One service means the artisan commands (D-PF-47) and the panel share the rules.

### D-PF-56 — Role permissions: one page, two columns, every switch through one service

- **Decision:**
  - A page lists each registered capability with its label, the admin and agent switches, and the default of
    each.
  - The **owner** can change both columns.
  - An **admin** whose role holds `role_permissions.manage` can change the agent column only.
  - A governance capability shows no agent switch (D-PF-43).
  - "Back to defaults" is offered per role, under the same rules.
  - All writes go through `App\Services\RolePermissionService`, which re-checks these rules, writes in a
    transaction and records `role_permission.changed` or `role_permission.reset`.
- **Rationale:** decision 4 and FR-815…FR-818, as clarified 2026-12-16.

### D-PF-57 — PF-M3's capabilities and their labels

- **Decision:**
  - Two capabilities, both governance (no agent pair), with default admin = granted:
    - `members.manage` ("Manage members and roles");
    - `role_permissions.manage` ("Manage role permissions").
  - The catalogue stores the English label. The panel shows `__($label)`, and `lang/ar.json` holds the Arabic.
  - A PHP test asserts every catalogue label has an Arabic entry, and `PanelTranslationCoverageTest` already scans
    `app/`.
- **Rationale:** FR-813's "label in English and Arabic", within the panel's bilingual convention (English is the
  key).

### D-PF-58 — `is_panel_operator`: default false, factory explicit, wording corrected

- **Decision:**
  - `0015` sets the column default to `false`.
  - `UserFactory` sets `is_panel_operator => true` and an enrolled MFA secret by default, with states
    `withoutMultiFactor()` and `nonOperator()`.
  - The Users form keeps its explicit default (on), and its help text becomes "Off: this account cannot open the
    admin panel. Your own access cannot be switched off.", with its Arabic entry.
- **Rationale:** FR-805. Existing tests keep their meaning: every factory user was an operator and is still one
  (F22), and is MFA-enrolled, as every operator will be in production.

### D-PF-59 — C-1's one dated test amendment

- **Decision:** `UserResourceTest::test_a_created_account_stores_a_hash_and_can_sign_in` gets a dated "Amended by
  PF-M3" note. Its final assertion becomes "redirected to MFA set-up", which is FR-820's rule for an operator
  without MFA. A new test then enrols that account and reaches `/admin`. No other existing test changes (F23).
- **Rationale:** C-1 allows a test to change only through a dated amendment named in the spec. FR-832 names this
  one (the spec is updated to say so).

### D-PF-60 — Testing approach

- **Decision:**
  - **Python** (`apps/ai-api/tests/platform/`, against `injaz_ai_test`):
    - the revision: upgrade, downgrade and upgrade again, with the downgrade refusing while another tenant exists;
    - privileges, by acting as each real role;
    - the view's definition, the `create_tenant()` gate, and the conformance test with its planted tables;
    - the tenancy helpers and check 5;
    - the figure snapshot before and after `0015` (the existing helper).
  - **The drop-to-empty helper:** `tests/support/schema.py` gains `drop_tenancy_objects()`, and every migration
    test's drop-to-empty helper calls it beside `drop_retention_objects()`.
  - **PHP** (`tests/Feature/`, `DatabaseTransactions`):
    - panel access, tenancy and forged ids (pages and Livewire);
    - memberships and the owner rules;
    - role permissions per role and capability;
    - MFA required and optional, per role and per panel;
    - per-account throttling, and the audit content;
    - the context middleware;
    - `/admin` unchanged.
  - **The synthetic tenant 2:** the Python tests create it inside their transaction, as the migrator, with
    `create_tenant(…, p_synthetic => true)`. PHP's tests run as `ai_control`, which cannot insert a tenant
    (D-PF-45), so `scripts/check.sh` adds one step after it migrates `injaz_ai_test` back to head: as the migrator,
    it creates the synthetic tenant `leakage-two` once, on the test database only. The PHP tests then add their own
    memberships and permissions inside their transactions.
- **Rationale:** the Constitution Check's question 1 (plan). Everything that guards isolation, authorisation or
  sign-in is tested.

## 3. Risks

| Risk | Control |
|---|---|
| Operators are surprised by MFA at the next request after the deploy | The quickstart tells the team beforehand. Enrolment takes about a minute, and recovery codes are shown once. |
| The operator loses their MFA device and is the only owner | `app:mfa-reset` runs on the server, and recovery codes are kept offline (quickstart). |
| A Livewire update without MFA after a promotion | The persistent middleware refuses it with 403 (D-PF-48), and a test covers it. |
| A downgrade discards MFA enrolments | The quickstart says so. Rollback is normally "deploy the previous image", with no downgrade (§5 of the quickstart). |
| `ai_control` can insert an owner row directly | Policies and service tests (D-PF-47, L3). The partial unique index keeps it to one active owner. |

## 4. Implementation evidence

### 2026-12-17 — T801–T814 verification (Codex)

Two consecutive `make check` runs passed on `injaz_ai_test`. Each had 2,121 Python passes (24 platform),
9 skips and 2 deselections, plus 304 PHP Feature passes (3,997 assertions). Ruff, mypy, architecture and
secret checks passed. A temporary read-only helper supplied the project root and tracked paths from the
index without running Git. Five additional transactional PHP checks passed (24 assertions).
Both runs began with `leakage-two` present. The final schema was at `0015` with one such tenant, one creation
event and both default permissions. T815 remains with the reviewer.

A rolled-back probe confirmed that views inherit write privileges too. Revision `0015` therefore also revokes
INSERT, UPDATE and DELETE on `tenant_member_capabilities` to enforce D-PF-45.

### 2026-12-17 — review of T801–T814, and T815 (Claude)

- **Review:** revision `0015` matches data-model §1–§10. There is one deliberate addition: the view also has its
  write privileges revoked, which D-PF-45 needs because default privileges reach views. The tests cover T803–T808,
  the CLI, the twelve drop-to-empty helpers and `without_php_tenant`. The factory and `User` follow Filament's MFA
  traits: the casts `encrypted` and `encrypted:array` come from the traits.
- **`make check`, run independently with real Git:** green. 2,121 Python tests passed (all 24 in
  `tests/platform/`, none skipped), with 9 skips and 2 deselections. 304 PHP Feature tests passed with 3,997
  assertions. The secret scan covered 914 tracked files. The run began with `leakage-two` already present, making
  it the third consecutive green run.
- **T815 (development):** the `migrate` image was rebuilt and `make migrate` ran `0014 → 0015`. Afterwards:
  - tenant 1 is `injazedu`, active and not synthetic;
  - 2 users, both operators, and each now an active admin of tenant 1;
  - no owner (named after the deploy, D-PF-46);
  - both `admin` role permissions are granted;
  - `users.is_panel_operator` defaults to `false`.

### 2026-12-17 — T816–T824 offline verification (Codex)

- Ruff lint, mypy (124 files), 18 pure key/path cases and `bash -n scripts/check.sh` passed.
  Ruff format passed on all six changed Python files. The full check flagged 125 untouched files.
- PHP lint and Pint passed on all 12 changed PHP files. Translation coverage passed (7 tests).
  A temporary offline harness with scripted connection results passed 15 access and context cases.
  Livewire 4 replays persistent middleware before hydration, so the outer update request runs the
  final reset. The forged memo is re-signed in the test to reach Filament's tenant check.
- Still pending on `injaz_ai_test` via `make check` are the PostgreSQL transaction and subject tests,
  CLI audit idempotency, seeding and cleanup of both synthetic tenants, and the real PHP Feature suite.
  T816–T824 remain unchecked for review.

### 2026-12-17 — review of T816–T824 (Claude)

- **Built by Codex without database access** (its sandbox has no network). Codex ran the static checks; the
  reviewer ran the database tests.
- **`make check`: green twice in a row.**
  - Python: 2,145 passed, all 24 tests in `test_tenancy_helpers.py` among them.
  - PHP Feature: 319 tests passed, with 4,092 assertions.
  - Both runs seeded `leakage-two` and `leakage-suspended`. pytest's drop-to-empty restarts the identity
    sequences, so each run re-creates them as ids 2 and 3. The no-op `set-status` path is covered by
    `test_tenancy_cli.py`.
- **Deviations accepted:**
  - **The suspension case uses a seeded tenant.** T818's suspension case uses the seeded synthetic tenant
    `leakage-suspended`, because `0015` revokes UPDATE on `tenants` from `ai_control`. A suspension in the middle
    of a session cannot be produced from PHP. The same per-request check is proved by the case where a membership
    ends mid-session.
  - **`set-status` is a no-op when nothing changes.** It writes no audit event when the tenant already has the
    requested status.
  - **`SetTenantDatabaseContext` is also a `:cleanup` web middleware.** It wraps `livewire.update`, because
    Livewire 4 replays persistent middleware on a duplicate request before hydration. Livewire skips the replay
    for consecutive snapshots of the same route, so one `/inbox` update sets the context once.
  - **`AuthenticateInbox` returns 404, not 403, on tenant addresses.** Filament checks panel access before it
    identifies the tenant, and without this change a user who lost their last membership would get 403 there.
  - **`load_tenant_subject` logs with `tenant_id` and `item_id`.** Both keys are already allowed in log records,
    so the allowlist needed no change.

### 2026-12-17 — T825–T831 offline verification (Codex)

- PHP lint and Pint passed on 13 PHP files. Translation coverage passed (7 tests, 1,587 assertions).
  Both Make recipes passed `make -n` and `bash -n` with and without the production override and transfer flag.
- A temporary scripted connection with PDO disabled exercised the 19 new tests (380 assertions). Filament
  scopes the membership model globally, so only the signed-in user's tenant lookup removes that scope to
  keep the tenant switcher working. Add uses U3's `membership.created`. Command output follows T831's
  two ids, omitting the tenant mentioned in O.
- Pending reviewer `make check` on `injaz_ai_test` as `ai_control` for real grants, tenant scoping, history,
  constraints, rollback and audit writes. The unique conflict was simulated. Concurrent locking remains
  unverified. T825–T831 remain unchecked.

### 2026-12-17 — review of T825–T831 (Claude)

- **Built by Codex without database access.** The first `make check` failed on one PHP test:
  `TenantContextMiddlewareTest::test_home_and_livewire_render_inside_the_context_and_leave_it_empty` hit
  `uq_membership_one_active` on tenant 1.
- **Cause:** registering the Members resource switches on Filament's tenancy creation observer
  (`BelongsToTenant::observeTenancyModelCreation`). While the inbox panel and a tenant are current, it attaches every
  new `TenantMembership` to that tenant. A test leaves both set after its requests, so the fixture's membership for
  `leakage-two` was written to tenant 1.
- **Fixes:**
  - `UsesTenancyFixtures::addMember` saves inside `TenantMembership::withoutEvents()`;
  - `MembershipService::insert()` throws `LogicException` and rolls back if the saved row's tenant differs from the
    one requested, so the observer can never re-point a membership silently.
- **`make check`:** green twice in a row after the fix. Python had 2,145 passed. The PHP Feature suite had 338 tests
  with 4,582 assertions, among them `MembershipServiceTest`, `MembersResourceTest` and `TenancyCommandsTest`.
- **Deviations accepted:**
  - the audit action is `membership.created`, as in contract §U3;
  - the commands print only the membership and audit ids, as T831 says;
  - `User::activeTenants()` bypasses the membership global scope that the resource registers, so the tenant switcher
    lists every tenant the user belongs to.

### 2026-12-17 — T832–T841 offline verification (Codex)

- Filament 5.10.3 supports both F19 methods as planned. Persistent replay follows the protected page routes,
  leaving setup, logout and the login challenge outside the MFA gate. S6 still denies non-operators at `/admin`.
- Filament fires `Failed` for rejected credentials. An invalid TOTP or recovery code instead fails challenge
  validation, so the shared login fires `Failed` with empty credentials and counts it under S4. Showing the
  challenge does not count. Unknown emails keep only the panel in metadata per U3, overriding D-PF-50's
  no-metadata sentence. Both commands print user and audit ids, omitting O's tenant because these acts are global.
- `SignInThrottle` shares the hashed key with unlock. A rolling 900-second window starts a full 900-second lock
  at failure five. The first refusal adds a cache marker for the remaining lock lifetime. Success and unlock
  clear the counter, timestamps and marker. T834 repeats the T825, T833 and T840 actions before rollback.
- PHP lint and Pint passed on 17 files, translation coverage passed (7 tests, 1,587 assertions), and both
  Make recipes passed `make -n` and `bash -n` with each Compose configuration. A temporary scripted connection
  with PDO disabled passed 37 focused cases (498 assertions). A separate file-cache probe passed 13 assertions.
- Pending reviewer `make check` on `injaz_ai_test` as `ai_control` for PostgreSQL grants, membership scoping,
  constraints, audit writes, rollback and the full regression suite. Concurrent requests were not exercised.
  T832–T841 remain unchecked.

### 2026-12-17 — review of T832–T841 (Claude)

- **Built by Codex without database access.** `make check` was green on the first run and again on a second run.
  - Python: 2,145 passed.
  - PHP Feature: 363 tests with 5,034 assertions, among them `MultiFactorRequirementTest`, `SignInThrottleTest`,
    `SignInAuditTest`, `MfaResetCommandTest` and the amended `UserResourceTest` (D-PF-59).
- **Review notes:**
  - `RequireMultiFactorForPrivileged` reads privilege person-wide, calling `withoutGlobalScopes()` to bypass the
    Members resource's tenant scope.
  - It is replayed on Livewire updates through `->persistentMiddleware()` only, so login, set-up and logout stay
    reachable.
  - `app:mfa-reset` saves quietly, so a reset writes `mfa.reset` alone and not `mfa.disabled` as well.
- **Decisions accepted:**
  - **A wrong TOTP or recovery code counts as a failed sign-in.** It fires `Failed` and adds to the account's
    throttle.
  - **The account limiter keeps a rolling 900 s window of failures.** The fifth failure starts a full 900 s lock.
    A cache marker, lasting as long as the lock, makes the first refusal record `sign_in.locked` once.
  - **Unknown-email failures keep the `{"panel"}` metadata**, as U3's table says, which takes precedence over
    D-PF-50's sentence "no metadata".
  - **`app:mfa-reset` and `app:sign-in-unlock` print the user id and the audit id**, with no tenant, because both
    act platform-wide.
  - **Sign-in events use actor kind `user`**, including failures, where the actor is NULL.
- **For the operator:** locks live in the panel's cache (file store in the containers, contract L4), so restarting
  `ai-control` clears them.

### 2026-12-17 — T842–T846 offline verification (Codex)

- **D-PF-60 deviation.** PF-M3 has no grantable agent pair and `ai_control` cannot insert one. After seeding
  both synthetic tenants, the migrator seeds `test_probe.use` on the guarded test database only, with admin
  granted and agent denied for every tenant. `without_php_tenant` removes the probe before catalogue comparisons
  and downgrades. T844 skips `test-seed` labels. The offline translation gate recognises the two labels from 0015.
- T842 checks INSERT denial as `ai_control` and uses UPDATE to reach the pair foreign key. The page accepts
  capability keys only, so T843 submits the foreign id in place of a key. P5 resets audit once with the changed
  count, including zero. Repeating a switch value writes nothing.
- PHP lint, Pint, translation coverage (7 tests, 1,620 assertions), Ruff, mypy and shell syntax passed.
  A temporary scripted connection with PDO disabled passed 15 focused tests (282 assertions). Reviewer
  `make check` on `injaz_ai_test` is pending for the seed and cleanup, real grants, locks, constraints, rollback
  and audit writes. T842–T846 remain unchecked.

### 2026-12-17 — review of T842–T846 (Claude)

- **Built by Codex without database access.** `make check` was green on the first run and again on a second run.
  - Python: 2,145 passed.
  - PHP Feature: 377 tests with 5,365 assertions.
  - Between the two runs, `pytest tests/platform` ran on its own against the seeded test database (48 passed), so
    a partial run after `make check` also passes.
- **The synthetic capability (D-PF-60), a deviation made by the reviewer's brief:**
  - The catalogue has only governance capabilities, so no agent pair exists and the admin-edits-agent path (P4)
    could not be exercised.
  - `make check` therefore seeds `test_probe.use` on the test database only: non-governance, admin default
    granted, agent default not, registered by `test-seed`. It is seeded through `tests/support/php_seed.py`, which
    refuses any URL that is not a `_test` database.
  - `without_php_tenant` removes it, and the Python tests that read the catalogue take that fixture.
  - `CapabilityLabelsTest` skips `test-seed` rows.
- **`Audit` accepts any key in `capabilities`** as a `capability` value, looked up once per request. Previously it
  allowed only the two hard-coded PF-M3 keys. A later milestone's capability needs no change there, and a name
  still cannot pass.
- **Review notes:**
  - `RolePermissionService` re-reads every row by tenant under `FOR UPDATE OF tenant_role_permissions`, joined to
    `capability_roles`, so no row exists for a governance agent pair or for the owner.
  - The page accepts capability keys, never row ids.
  - "Back to defaults" records one `role_permission.reset` even when nothing changed (P5: one event). A repeated
    switch to the same value records nothing.

### 2026-12-17 — T847–T851 (Claude, implemented directly)

- **Conformance (T847, T848):**
  - `tests/support/conformance.py` reads `pg_catalog`. Every table in `public` is checked unless it is on the platform list (D-PF-53's nine tables) or the legacy allowlist.
  - The legacy allowlist names 17 tables. `test_the_legacy_allowlist_is_0014s_tables` downgrades to `0014` and asserts that the tables there, less the platform list, are exactly those 17 (G2).
  - Choices the decision left open:
    - a foreign key to any table off the platform list must be composite with `tenant_id` first on both sides. Legacy tables count as tenant-owned, so a new table cannot use a single-column key to `moderation_incidents` (a planted case);
    - rule 3 counts a column-level UPDATE grant as UPDATE (`has_any_column_privilege`);
    - rule 8 covers string-category types, `json`, `jsonb` and `bytea`, and arrays of them; enums are excluded;
    - a stale entry fails: an allowlisted table that is missing, a kept column that is missing, or an append-only table that is missing.
  - The kept list holds PF-M3's eight text or JSON columns, each with its reason.
  - The planted cases, each asserting the whole list:
    - no `tenant_id`; a nullable one; one that does not reference `tenants`;
    - no `UNIQUE (tenant_id, id)`;
    - a single-column foreign key to `tenant_memberships`, and one to a legacy table;
    - an index that leads with another column;
    - an append-only table with UPDATE left to `ai_app`, at table level and at column level;
    - an unregistered `text` column and an unregistered `jsonb` column.
  - Controls: a conforming table passes, as do a kept column and a column registered by a real `retention_classes` row.
- **Check 5 (T849):**
  - It lives in `scripts/check_tenant_context.sh`, which `check.sh` runs after check 4.
  - It is stricter than the task's wording: outside the helper (Python) or the two middleware files (PHP), it refuses any `set_config(` as well as the name `app.tenant_id`. This closes the route of passing the setting as a parameter. Neither app calls `set_config` anywhere else today.
  - The actor rule reads the AST. Legacy modules: `moderation/`, `retention.py` and `diagnostics.py`, which are what exist at `0015`. There is no `scheduling` package under `workers/tasks/`.
  - `tests/platform/test_check5.py` runs the script on scratch trees: 6 allowed and 9 refused cases, plus the real repository and the wiring into `check.sh`.
  - Planting a real actor without `tenant_id` made `check.sh` stop at check 5 with exit 1, before mypy. The plant was removed.
- **Leakage, application layer (T850, T851):**
  - Python covers items 2, 4, 6, 7 and 8 against a synthetic tenant created inside the transaction. Item 4 runs in both directions on all three subject tables. Item 8 asserts the exact payload of the log line.
  - PHP sends real HTTP requests against `leakage-two`:
    - every `/inbox` address returns 404;
    - an update to every component, with the address forged, returns 404;
    - Members actions with a foreign record key mount nothing. The same update on the tenant's own record does mount, as a positive control;
    - Role permissions refuses a foreign row id, and a valid change leaves `leakage-two`'s row untouched;
    - the tenant menu lists only active memberships. A suspended tenant is hidden, and a second membership appears.
- `make check` green twice: 2,204 Python tests passed (59 new), and PHP Feature ran 382 tests with 5,434 assertions.


### 2026-12-17 — T852–T857 (Claude, implemented directly)

- **Figure snapshot across `0015` (T852):**
  - `tests/platform/test_figure_snapshot_0015.py` reuses PF-M6b's C-2 fixture (`figure_chat`) and helper unchanged
    (C-1). It overrides `migrator_engine` so that every dependent fixture runs at `0014`. The moderation rows
    therefore exist before `0015` runs.
  - Both snapshots are read through `ai_app`, the login `0015`'s REVOKEs could have touched.
  - The test asserts:
    - `0014` and no `tenants` table before, and head with `tenants` after;
    - every public figure function is in the snapshot;
    - the fixtures make the figures non-trivial (an answered item, a flagged incident, two classifications);
    - the snapshots are equal.
- **`/admin` unchanged (T853):** `tests/Feature/AdminPanelUnchangedTest.php` checks four things:
  - the panel's resources (6), pages (5) and widgets (2) are main's classes, and none is under `Inbox`;
  - the named `filament.admin.*` routes are main's 24 plus `auth.multi-factor-authentication.set-up-required`, and
    nothing else;
  - an enrolled operator sees main's 11 navigation entries in order, and each one and each resource index returns
    200 over real HTTP. `/admin` holds no `/inbox` link;
  - a linked operator's dismissal, sent as real Livewire requests (`mountAction`, then `callMountedAction`), records
    `closed_by_user_id`, `closed_by_moderator_id` and the assignee view's moderator, as TG-M2.1 C1 did.
- **Amendments (T854):**
  - multi-tenant plan: MTD-07, MTD-11, §7.2's header, §7.4's IP question (not stored), §16's G6, the PF-M3 status
    line and the header status;
  - master plan: C-10, G6 (twice) and the status line.

  Each carries "**Amended by PF-M3 (2026-12-16)**". The spec's other two amendments are in the code: `0015` sets
  the `is_panel_operator` default, and T841 changed the Users form's wording.
- **`make check` (T855):**
  - green: 2,205 Python tests passed, 9 skipped, 2 deselected. PHP Feature ran 386 tests with 5,481 assertions;
  - the `-rs` summary lists 9 skips, none under `tests/platform/`. All are the long-standing moderation and gateway
    skips;
  - `--list-tests` shows 386 Feature tests, the number that ran. Among them are `InboxAccessTest` (7),
    `Members*` and `Membership*` (8 and 9), `RolePermission*` (7 and 5), `MultiFactorRequirementTest` (14),
    `SignIn*` (1 and 7), `LeakageApplicationTest` (5) and `AdminPanelUnchangedTest` (4).
- **Development smoke (T856), quickstart §0–§1, on 2026-12-17.** The agent ran every step that needs no operator
  credentials. Steps 1 and 3–7 need the operator's password and authenticator in a browser. Real-HTTP Feature tests
  stand for them (listed below); the operator can click through them at any time.
  - §0: the `migrate` image was rebuilt (it predated `app/scripts/tenancy.py`). `make migrate` found development
    already at `0015` and applied nothing.
  - Step 2: `make tenant-owner TENANT=injazedu EMAIL=<the development seed operator, ADMIN_EMAIL>` printed
    `membership_id=3 audit_event_id=3`. Tenant 1 now has owner 1 and admin 1 active (the operator's earlier admin
    row is ended), as SC-812 expects.
  - Step 8, over real HTTP against `http://localhost:8080/admin/login` with the synthetic, unknown
    `pf-m3-smoke@example.test`:
    - five wrong passwords each returned the ordinary form error;
    - the sixth was refused with the same error and recorded `sign_in.locked`;
    - `make sign-in-unlock` printed `user_id=NULL audit_event_id=10`;
    - after Filament's one-minute per-IP limit, a seventh attempt was judged on its credentials again
      (`sign_in.failed`), so the lock had lifted.

    A right password could not be shown for an unknown email. `SignInThrottleTest` covers it.
  - Step 9: `make tenant-create SLUG=second NAME=Second` was refused with exit 1:
    `tenant_rls_missing: audit_events, tenant_memberships, tenant_role_permissions`. `tenants` still holds one row,
    and no audit event was written.
  - Step 10, the audit (actions only), oldest first:
    - before the smoke: `sign_in.succeeded` and `mfa.enrolled`, from the operator's earlier sign-in;
    - the smoke: `ownership.named`, `sign_in.failed` ×5, `sign_in.locked`, `sign_in.unlocked`, `sign_in.failed`.

    Their metadata holds only `panel`, `user_id` or nothing. No row matches an `@`, a dotted address, `password`,
    `secret` or `code`.
  - The development panel: `/admin`, `/inbox` and `/inbox/injazedu` redirect to their login pages when signed out.
    `/health` is `ok`.
  - Step 11: the `make check` above.
- **Acceptance evidence (T857):**

| Criterion | Proof |
|---|---|
| SC-801 / PF-M3-A1 | `make check` green (T855). The one dated amendment is D-PF-59's (T838). `tests/platform/test_figure_snapshot_0015.py` (snapshot identical across `0015`). `AdminPanelUnchangedTest` (C-10). |
| SC-802 / PF-M3-A2 | `tests/platform/test_conformance.py`: a planted case for each of rules 1–3 and 8 (missing, nullable or unreferenced `tenant_id`; no `UNIQUE (tenant_id, id)`; single-column foreign keys; a non-leading index; UPDATE left on an append-only table; unregistered text and jsonb), plus the frozen legacy allowlist. |
| SC-803 / PF-M3-A3 | `tests/platform/test_privileges_0015.py::test_runtime_rights[app_conn, control_conn]`: UPDATE, DELETE and TRUNCATE on `audit_events` refused for each runtime role; conformance rule 3 at head. |
| SC-804 / PF-M3-A4 | `InboxAccessTest::test_both_kinds_of_account_need_a_membership`, `::test_member_lands_at_home_and_cannot_open_another_tenant_or_admin`, `::test_an_update_naming_another_tenant_is_not_found`; `LeakageApplicationTest` (every address and forged update returns 404). |
| SC-805 / PF-M3-A5 | `MultiFactorRequirementTest::test_each_panel_checks_entry_then_requires_enrolment_for_privileged_people` (per role and panel), `::test_an_unenrolled_agent_can_sign_in_and_open_optional_setup`, `::test_promotion_blocks_the_open_component_and_the_next_page`, `::test_only_active_privileges_count_even_in_a_different_tenant`. |
| SC-806 / PF-M3-A6 | `InboxAccessTest::test_capabilities_follow_the_view_per_tenant_and_request`; `RolePermissionServiceTest` (7: owner, admin and governance boundaries, direct calls, the database's refusals, reset); `RolePermissionsPageTest` (5); `tests/platform/test_member_capabilities_view.py`; `MembersResourceTest::test_agent_cannot_open_page_or_mount_any_action_on_an_open_list`. |
| SC-807 / PF-M3-A7 | `tests/platform/test_leakage_application.py` (items 2, 4, 6, 7, 8, including the forged `(tenant_id, id)` pair and its log line); `LeakageApplicationTest` (item 3, including forged Livewire record ids); `tests/platform/test_tenancy_helpers.py::test_subject_pair_and_ids_only_log`. |
| SC-808 / PF-M3-A8 | `tests/platform/test_create_tenant.py::test_real_tenant_needs_rls`, `::test_synthetic_tenant`; smoke step 9 (the refusal names the three tables). |
| SC-809 | `InboxAccessTest::test_ending_membership_blocks_the_open_component_and_the_page`, `::test_a_suspended_tenant_is_hidden_and_grants_no_panel_access`; `RolePermissionServiceTest::test_revocation_blocks_the_next_members_action_and_page_request`; `MembersResourceTest::test_removing_members_manage_blocks_an_admin_on_the_next_request`. |
| SC-810 | `SignInThrottleTest` (7: across addresses and panels, unknown emails, 900 seconds, rolling window, TOTP failures); smoke step 8. |
| SC-811 | `SignInAuditTest::test_audit_subjects_changes_and_sensitive_values_across_identity_actions`; `MembershipServiceTest::test_audit_refuses_personal_data_and_non_scalar_values`; `TenantContextMiddlewareTest::test_inherited_context_fails_closed_and_logs_only_the_id`; `tests/platform/test_tenancy_helpers.py::test_subject_pair_and_ids_only_log`; smoke step 10. |
| SC-812 | Development half: smoke steps 2 and 10 (owner 1, admin = operators − 1). **Production half pending: T861** (quickstart §3). |
| SC-813 | `tests/platform/test_migration_0015.py::test_upgrade_refusal_and_round_trip` (up, refused down, down, `users` equal to `0014`'s, no `0015` object left), and the full suite's restore to head. |
