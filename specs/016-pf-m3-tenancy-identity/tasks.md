# Tasks: PF-M3 — Tenancy and identity foundation

**Input**: `specs/016-pf-m3-tenancy-identity/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-801…SC-813). Tests come before implementation within each story.
**IDs**: T801… Each task cites the plan's IDs (PF-M3-E#, PF-M3-A#), the spec's FR and SC numbers, and the
decisions (D-PF-#) and contract clauses (T, M, P, S, C, U, G, O) it implements.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and
depends on no unfinished task.

**Paths and connections**
- Paths are relative to the repository root unless a task says otherwise. Python paths are under `apps/ai-api/`
  and PHP paths under `apps/ai-control/`.
- "As the migrator" means the connection of `TEST_DATABASE_URL`.
- "As `ai_app` or `ai_control`" means that URL with the role's user and password, as in
  `tests/integration/test_db_privileges.py:_role_url`.
- PHP Feature tests use `DatabaseTransactions` against `injaz_ai_test`, as `ai_control` (`.env.testing`), never
  `RefreshDatabase`.

---

## Phase 1: Setup

- [x] T801 Create the empty packages and test folders:
  - `app/domain/platform/__init__.py` and `app/application/platform/__init__.py`, each with a docstring citing
    master §5.1 and saying that the package imports nothing from moderation;
  - `tests/platform/__init__.py`;
  - `tests/platform/conftest.py`, with `migrator`, `app_conn` and `control_conn` fixtures built on the
    `_role_url` pattern, mirroring `tests/retention/conftest.py`;
  - `apps/ai-control/app/Filament/Inbox/{Pages,Resources}/` (D-PF-54), outside `/admin`'s discovery paths.
- [x] T802 [P] Record the plan's PF-M3 status line in `docs/plan/platform/multi-tenant-architecture.md` §14 PF-M3:
  "*2026-12-16: specified and planned (`specs/016-pf-m3-tenancy-identity/`).*"

---

## Phase 2: Foundational (revision `0015`, the PHP models and the user factory; blocks every story)

### Tests (write first; they fail until `0015` lands)

- [x] T803 [P] Write `tests/platform/test_migration_0015.py` (FR-801, FR-803, FR-805, FR-833, SC-813). From an empty
  schema, using the drop-to-empty pattern of `tests/retention/test_migration_0014.py`:
  - upgrade to head;
  - tenant 1 has `injazedu`, `InjazEdu`, active, `ar`, `Asia/Riyadh`, not synthetic;
  - seeded operators become active admins of tenant 1, non-operators become nothing, and no owner exists;
  - `users.is_panel_operator` defaults to false, and the two MFA columns exist and are nullable;
  - downgrading to `0014` refuses with `tenancy_downgrade_refused` and the count while a synthetic tenant exists;
  - otherwise the downgrade leaves no `0015` object (tables, view, function), with the `users` columns and
    default equal to `0014`'s;
  - upgrading again succeeds.
- [x] T804 [P] Write `tests/platform/test_privileges_0015.py` (D-PF-45, FR-807, FR-829, SC-803). Act as `ai_app`
  and as `ai_control` through their own logins, and assert each row of D-PF-45's table, allowed and refused:
  - INSERT, UPDATE and DELETE on `tenants`, `capabilities` and `capability_roles` are refused for both roles;
  - for `tenant_memberships`, DELETE is refused for `ai_control`, and everything but SELECT for `ai_app`;
  - for `tenant_role_permissions`, `ai_control` may only SELECT and UPDATE;
  - for `audit_events`, UPDATE, DELETE and TRUNCATE are refused for both roles;
  - `create_tenant()` is refused for both roles, and its EXECUTE ACL names only its owner;
  - neither role holds CREATE on `public`.

  Assert that `tests/retention/test_privileges.py::test_only_app_can_call_the_only_definer` is untouched and still
  passes (F26).
- [x] T805 [P] Write `tests/platform/test_catalogue.py` (FR-813…FR-815, FR-818, D-PF-43, D-PF-57):
  - the two seeded capabilities, with their labels, `is_governance` true, an `admin` pair defaulting to granted,
    and no `agent` pair;
  - inserting a `tenant_role_permissions` row for `(members.manage, agent)` or for role `owner` fails on the
    foreign key or the CHECK;
  - every `capability_roles` pair has exactly one row for tenant 1, holding its default;
  - no `agent` pair exists for any governance capability (the data rule of data-model §3).
- [x] T806 [P] Write `tests/platform/test_member_capabilities_view.py` (FR-819, D-PF-44, P6):
  - pin the SHA-256 of `pg_get_viewdef('tenant_member_capabilities')`, as `tests/retention/test_definition_pins.py`
    does;
  - check semantics on fixtures inside a rolled-back transaction: an owner holds every catalogue key; an admin
    holds the granted keys; an agent holds none at PF-M3's defaults; an ended membership or a suspended tenant
    gives no rows; a revoked admin grant disappears;
  - assert `reloptions` contains `security_invoker=true`.
- [x] T807 [P] Write `tests/platform/test_create_tenant.py` (FR-829, MTD-18, SC-808, T2). As the migrator:
  - a real tenant is refused with `tenant_rls_missing:` naming `tenant_memberships`, `tenant_role_permissions` and
    `audit_events`;
  - a synthetic one is created, with its role permissions at their defaults and one `tenant.created` audit event
    holding `{"synthetic": true}`;
  - a bad slug, a blank name and an unknown timezone are each refused;
  - each case runs inside a transaction that is rolled back.
- [x] T808 [P] Write `tests/platform/test_membership_constraints.py` (FR-802, D-PF-42, data-model §2, §6):
  - a second active membership for the same user and tenant is refused;
  - a second active owner is refused;
  - an ended row without `ended_at`, or an active row with one, is refused;
  - `audit_events.action` refuses `Bad Action` and `x`;
  - `metadata` refuses a JSON array;
  - `UNIQUE (tenant_id, id)` exists on all three tenant-owned tables.

### Implementation

- [x] T809 Write `alembic/versions/0015_tenancy_identity.py` exactly as `data-model.md` §1–§10:
  - tables, constraints and indexes;
  - the tenant 1 seed with `OVERRIDING SYSTEM VALUE` and a sequence reset;
  - the data step mapping operators to admins;
  - the capability seed, and tenant 1's role permissions;
  - the view (`security_invoker`);
  - `create_tenant()` with `REVOKE ALL … FROM PUBLIC`;
  - the `users` columns and default;
  - every REVOKE of §9, and no GRANT;
  - the refusing downgrade.

  The module docstring cites PF-M3-E1, E6, MTD-01/02/04/18 and D-PF-41…D-PF-46. Make T803–T808 green.
- [x] T810 Add `drop_tenancy_objects(conn)` to `tests/support/schema.py`, beside `drop_retention_objects`. It
  drops, with `IF EXISTS` and in data-model §10's order: `create_tenant(text, text, text, text, boolean)`, the
  view, `audit_events`, `tenant_role_permissions`, `capability_roles`, `capabilities`, `tenant_memberships` and
  `tenants`. Call it from every drop-to-empty helper that calls `drop_retention_objects`:
  - `tests/integration/test_migration_0002.py` and `test_migrations.py`;
  - `tests/moderation/actors/test_migration_{0004,0009,0011}.py`;
  - `tests/moderation/attention/test_migration_0005.py`;
  - `tests/moderation/attention_judgement/test_migration_0008.py`;
  - `tests/moderation/classification/test_migration_0007.py`;
  - `tests/moderation/incidents/test_migration_{0006,0010,0012}.py`;
  - `tests/moderation/ingest/test_migration_0003.py`.

  Each call goes *before* the legacy tables are dropped, because `tenant_memberships` references `users`. Update
  the module docstring.
- [x] T811 Write the operator CLI `app/scripts/tenancy.py` (D-PF-46, D-PF-47, contract O), shaped like
  `app/scripts/retention.py`. It connects as the migrator and offers:
  - `create-tenant --slug --name [--locale] [--timezone] [--synthetic]`, which calls `create_tenant()` and prints
    the id and the audit event id;
  - `set-status --slug --status active|suspended`, which updates the tenant and inserts one
    `tenant.status_changed` event in one transaction.

  It logs with ids only. Add the `Makefile` targets `tenant-create` and `tenant-status` through the `migrate`
  container, as `_RETENTION_CLI` does. Write `tests/platform/test_tenancy_cli.py`, covering the refusal printed for
  a real tenant, the synthetic creation, the status change and its event, inside rolled-back transactions.
- [x] T812 In `scripts/check.sh`, after "restoring the test schema for the PHP feature test", add one step. As the
  migrator, on the test database only, it runs `app.scripts.tenancy create-tenant --slug leakage-two --name
  "Leakage two" --synthetic`, and succeeds when the tenant already exists (D-PF-60). The step's comment says why
  `ai_control` cannot do it.
- [x] T813 [P] Add the PHP models, each with `$table`, its casts and its relationships:
  - `app/Models/Tenant.php`, with `getRouteKeyName()` returning `slug`;
  - `TenantMembership.php`;
  - `Capability.php` (read-only: saving throws);
  - `TenantRolePermission.php`;
  - `AuditEvent.php` (append-only: `updating` and `deleting` throw, in the style of `ModerationAction.php`).
- [x] T814 Update `app/Models/User.php` and `database/factories/UserFactory.php` (D-PF-58, F18, F22):
  - `User` implements `HasAppAuthentication` and `HasAppAuthenticationRecovery`, using Filament's
    `InteractsWithAppAuthentication` and `InteractsWithAppAuthenticationRecovery`;
  - add the `memberships()` relation;
  - the factory sets `is_panel_operator => true` and a fixed test TOTP secret by default;
  - add the states `withoutMultiFactor()` and `nonOperator()`.

  Run the full PHP Feature suite: it must stay green except the one test that T838 amends.
- [x] T815 *(agent, development)* Rebuild the `migrate` image and run `make migrate` (`0014 → 0015`). Record in
  `research.md` §4 the memberships created for development's operators.

**Checkpoint**: the schema, privileges and models exist. Every later phase builds on them.

---

## Phase 3: User Story 1 — a member reaches their organisation's workspace, and only theirs (P1) 🎯 MVP

**Goal**: `/inbox` with tenancy, membership gating, the context middleware, and actor subject checks
(PF-M3-E3, E4; FR-808, FR-809, FR-811, FR-824, FR-825; A4).
**Independent test**: sign in as each kind of person and try every `/inbox` route and Livewire action of tenant 1
and `leakage-two`.

### Tests

- [x] T816 [P] [US1] Write `tests/platform/test_tenancy_helpers.py` (FR-824, C1–C3, D-PF-52):
  - `tenant_key(1, "x", "y")` gives `t:1:x:y`;
  - `tenant_path(1, "a", "b.pdf")` gives `tenants/1/a/b.pdf`;
  - empty parts, `..`, `/` and `:` are refused;
  - `tenant_transaction` sets `app.tenant_id` for its transaction only. It is empty after commit and after
    rollback, and it refuses to start when a context is already set;
  - `load_tenant_subject` returns the row for a matching pair, and raises `TenantSubjectMismatch` for a
    `tenant_memberships` row loaded under the other tenant. The log record carries `tenant_id` and the id, and no
    other new key.
- [x] T817 [P] [US1] Write `apps/ai-control/tests/Feature/Concerns/UsesTenancyFixtures.php`. It finds `injazedu`
  and `leakage-two`, and fails with a message naming `make check`'s seed step when `leakage-two` is missing. It
  adds a member with a role to either tenant, and grants or revokes a role permission, all inside the test
  transaction.
- [x] T818 [US1] Write `tests/Feature/InboxAccessTest.php` (FR-808, FR-811, SC-804, SC-809, M6, S6):
  - a user with no membership is refused at `/inbox`, and so is an operator with none;
  - a member lands on `/inbox/injazedu`;
  - `/inbox/leakage-two` is 404 for a tenant-1-only member;
  - a Livewire update on an `/inbox/injazedu` page whose snapshot is rewritten to the `leakage-two` route is 404;
  - ending the membership, or suspending the tenant (updated as the test's own data), refuses the next page request
    and the next Livewire update;
  - `/admin` still refuses a non-operator.
- [x] T819 [P] [US1] Write `tests/Feature/TenantContextMiddlewareTest.php` (FR-825, C5, D-PF-51):
  - during an `/inbox` request, `current_setting('app.tenant_id', true)` equals the tenant's id;
  - after the request it is empty;
  - a request that starts with the context already set fails with 500, and logs the tenant id only;
  - every `/admin` request asserts an empty context.

### Implementation

- [x] T820 [P] [US1] Write `app/domain/platform/tenancy.py`: `TenantId`, `tenant_key` and `tenant_path`. It is
  pure, with no I/O and no clock.
- [x] T821 [US1] Write `app/application/platform/tenancy.py`: `tenant_transaction` and `load_tenant_subject`, with
  `TenantSubjectMismatch`, as in D-PF-52. This is the only place that calls `set_config('app.tenant_id', …)`. Make
  T816 green.
- [x] T822 [US1] Write `app/Http/Middleware/SetTenantDatabaseContext.php` (assert, set, reset on terminate) and
  `AssertNoTenantDatabaseContext.php`. These two files are the only PHP mentions of `app.tenant_id` (D-PF-51).
- [x] T823 [US1] Complete `User` for tenancy (D-PF-54):
  - implement `HasTenants`: `getTenants()` and `canAccessTenant()` read active memberships in active tenants, per
    request;
  - `canAccessPanel()` gives `admin` → `is_panel_operator`, and `inbox` → any active membership in an active
    tenant;
  - `capabilitiesIn(Tenant)` reads `tenant_member_capabilities` once per request and memoises it on the instance.
- [x] T824 [US1] Write `app/Providers/Filament/InboxPanelProvider.php`:
  - id and path `inbox`, `->tenant(Tenant::class, slugAttribute: 'slug')`;
  - the standard middleware stack and `SetPanelLocale` (persistent), as `AdminPanelProvider`;
  - `->tenantMiddleware([SetTenantDatabaseContext::class], isPersistent: true)`;
  - discovery under `app/Filament/Inbox`, and a distinct primary colour.

  Add the empty `app/Filament/Inbox/Pages/Home.php`. Register the provider in `bootstrap/providers.php`. Add
  `AssertNoTenantDatabaseContext` to `AdminPanelProvider` as persistent middleware. Every new string goes through
  `__()`, with `lang/ar.json` entries. Make T818 and T819 green.

**Checkpoint**: US1 is independently testable. `/inbox` admits only members, and only to their tenant.

---

## Phase 4: User Story 2 — owners and admins manage who belongs, in which role (P1)

**Goal**: the Members page, `MembershipService`, the owner rules and the owner and member commands
(PF-M3-E4, E6, E7; FR-803, FR-804, FR-810, FR-812; M1–M5).
**Independent test**: as owner, admin and agent, try every membership action on every kind of member.

### Tests

- [x] T825 [P] [US2] Write `tests/Feature/MembershipServiceTest.php` (FR-810, FR-812, M2–M5, U3):
  - adding a new email creates an account with `is_panel_operator` false and an active membership;
  - an existing email gains the membership with its password hash, MFA secret and operator flag unchanged;
  - a role change ends the old row (`ended_at`, `ended_by_user_id`) and inserts a new one, in one transaction;
  - ending a membership;
  - an admin changing, ending or creating an owner is refused, and so is the owner ending or demoting themselves;
  - a transfer makes the target the owner and the old owner an admin;
  - each act writes exactly one audit event of U3's shape, whose metadata holds no email or name.
- [x] T826 [P] [US2] Write `tests/Feature/MembersResourceTest.php` (FR-810, M6, SC-806):
  - the list shows only the current tenant's members, active by default;
  - the owner and admins see Add, Change role and End;
  - only the owner sees "Make owner";
  - the owner's row offers admins no action;
  - an agent is refused at the page and at each action, through direct Livewire calls;
  - a forged `leakage-two` membership id in any action is refused, and nothing changes.
- [x] T827 [P] [US2] Write `tests/Feature/TenancyCommandsTest.php` (FR-804, O):
  - `app:tenant-owner injazedu <email>` names the owner and records `ownership.named`;
  - a second run for another email refuses without `--transfer`, and transfers with it;
  - an unknown tenant or email fails with a clear message and changes nothing;
  - `app:tenant-member` adds an admin.

### Implementation

- [x] T828 [US2] Write `app/Support/Audit.php` (D-PF-50, U1–U3). `record(string $action, ?int $tenantId, ?User
  $actor, string $actorKind, ?string $subjectType, ?int $subjectId, array $metadata)` refuses a metadata value that
  is not an int, a bool or a known key-like string. It is the only PHP writer of `audit_events`.
- [x] T829 [US2] Write `app/Services/MembershipService.php`: `addMember`, `changeRole`, `end`, `nameOwner` and
  `transferOwnership`. Each runs in a `DB::transaction` with its audit event, and enforces M4. Make T825 green.
- [x] T830 [US2] Write the Members resource under `app/Filament/Inbox/Resources/Members/` (list, the four actions,
  an "ended" filter), scoped by the tenant relationship. Write `app/Policies/TenantMembershipPolicy.php`, which
  requires `members.manage` through `capabilitiesIn()` and applies M4. All strings go into `lang/ar.json`. Make
  T826 green.
- [x] T831 [US2] Write `app/Console/Commands/TenantOwner.php` (`app:tenant-owner {tenant} {email} {--transfer}`)
  and `TenantMember.php` (`app:tenant-member {tenant} {email} {role}`). Both use `MembershipService` with
  `actor_kind` `system`, and print the membership and audit ids only. Add the `Makefile` targets `tenant-owner`
  and `tenant-member` through `$(COMPOSE) exec ai-control php artisan`. Make T827 green.

**Checkpoint**: US2 is independently testable. The pilot's members can be managed safely.

---

## Phase 5: User Story 3 — a stolen password is not enough (P1)

**Goal**: MFA on both panels, required of privileged people; per-account throttling; the sign-in and MFA audit
(PF-M3-E5; FR-820…FR-823; A5; S1–S5).
**Independent test**: sign in at both panels as each role, with and without MFA, right and wrong codes, and six wrong
passwords.

### Tests

- [x] T832 [P] [US3] Write `tests/Feature/MultiFactorRequirementTest.php` (FR-820, SC-805, S1, S2, D-PF-48):
  - for operator, owner, admin and agent, each with and without MFA, on `/admin` and `/inbox` pages, a privileged
    person without MFA is redirected to set-up, and everyone else reaches the page;
  - an enrolled agent is challenged at sign-in;
  - an agent made admin is redirected on their next page request, and gets 403 on their next Livewire update;
  - a recovery code completes a challenge once and is consumed.
- [x] T833 [P] [US3] Write `tests/Feature/SignInThrottleTest.php` (FR-822, SC-810, S4, D-PF-49):
  - after five wrong passwords for one email within 900 s, the right password is refused, including from a second
    `REMOTE_ADDR` and at the other panel;
  - an unknown email is throttled the same way;
  - a success before the fifth failure clears the count;
  - the first refusal records one `sign_in.locked`;
  - `app:sign-in-unlock` clears the lock and records `sign_in.unlocked`;
  - the lock lasts 900 s (travel the clock).
- [x] T834 [P] [US3] Write `tests/Feature/SignInAuditTest.php` (FR-806, SC-811, U2, U3, N5):
  - check `sign_in.succeeded` and `sign_in.failed` (known and unknown email), `mfa.enrolled`, `mfa.disabled` and
    `mfa.reset`;
  - over every audit row written by this file and T825, T833 and T840, no value contains the password, the
    email, the TOTP code, the secret, a recovery code or the test `REMOTE_ADDR`;
  - with `Log::spy()`, no log context or message contains them either.
- [x] T835 [P] [US3] Write `tests/Feature/MfaResetCommandTest.php` (FR-823, S5): `app:mfa-reset <email>` clears
  both MFA columns and records `mfa.reset`. The person's next sign-in is sent to set-up when privileged.

### Implementation

- [x] T836 [US3] Write `app/Http/Middleware/RequireMultiFactorForPrivileged.php` (D-PF-48, S1):
  - privileged means the operator flag, or an active owner or admin membership in an active tenant;
  - it redirects page requests to `Filament::getSetUpRequiredMultiFactorAuthenticationUrl()`, and returns 403 for
    Livewire updates.
- [x] T837 [US3] Write `app/Filament/Auth/Login.php`. It extends `Filament\Auth\Pages\Login`, overrides
  `authenticate()`, and adds the per-account limiter before the credential check (D-PF-49, S4), with the constants
  5 and 900 and the key `sign-in:account:` plus `hash('sha256', strtolower(trim($email)))`.
- [x] T838 [US3] Configure both panel providers. Each gets:
  - `->login(App\Filament\Auth\Login::class)`;
  - `->multiFactorAuthentication([AppAuthentication::make()->recoverable()], isRequired: true)`;
  - `->multiFactorAuthenticationRequiredMiddlewareName(RequireMultiFactorForPrivileged::class)`;
  - the same middleware added as persistent.

  Apply the dated "Amended by PF-M3 (2026-12-16)" change to
  `tests/Feature/UserResourceTest.php::test_a_created_account_stores_a_hash_and_can_sign_in`: the final assertion
  becomes a redirect to MFA set-up. Add `test_a_created_account_reaches_admin_after_enrolling` (D-PF-59). Make
  T832 and T833 green.
- [x] T839 [US3] Write `app/Listeners/RecordSignIn.php` (Laravel `Login` and `Failed`) and
  `app/Observers/UserMultiFactorObserver.php` (`app_authentication_secret` becoming set or null). Register both in
  `app/Providers/AppServiceProvider.php`. Both write through `Audit::record`. Make T834 green.
- [x] T840 [US3] Write `app/Console/Commands/MfaReset.php` (`app:mfa-reset {email}`) and `SignInUnlock.php`
  (`app:sign-in-unlock {email}`), with the `Makefile` targets `mfa-reset` and `sign-in-unlock`. Make T835 green.
- [x] T841 [P] [US3] Change the help text in `app/Filament/Resources/Users/Schemas/UserForm.php` to "Off: this
  account cannot open the admin panel. Your own access cannot be switched off." (D-PF-58). Replace its `lang/ar.json`
  entry, and remove the old key if nothing else uses it.

**Checkpoint**: US3 is independently testable. A5 holds on both panels.

---

## Phase 6: User Story 4 — owners and admins decide what each role may do (P2)

**Goal**: the Role permissions page and `RolePermissionService` (decision 4; FR-813…FR-819; P1–P7; SC-806).
**Independent test**: change each switchable capability as owner and as admin, act as a member of that role on the
next request, and try each refused change.

### Tests

- [x] T842 [P] [US4] Write `tests/Feature/RolePermissionServiceTest.php` (FR-815…FR-818, P2–P5, P7):
  - the owner sets and clears admin and agent rows;
  - an admin sets agent rows while the admin role holds `role_permissions.manage`, and is refused once the owner
    clears it;
  - an admin changing or resetting the admin role is refused;
  - granting the agent role a governance capability is refused by the service, and also by the database through a
    direct insert attempt;
  - no owner row can be written;
  - "back to defaults" restores every row of the role and records one `role_permission.reset` with its count;
  - each switch records one `role_permission.changed`;
  - after the owner clears `members.manage` for admins, an admin's next Members request and next Livewire action
    are refused.
- [x] T843 [P] [US4] Write `tests/Feature/RolePermissionsPageTest.php` (FR-816, D-PF-56):
  - as owner, both columns are switchable, except agent switches on governance capabilities, which do not exist;
  - as an admin with the capability, only the agent column is switchable;
  - as an admin without it, or as an agent, the page is refused;
  - a forged `leakage-two` permission id in a Livewire call is refused, and nothing changes;
  - the defaults column shows §7.2's values.
- [x] T844 [P] [US4] Write `tests/Feature/CapabilityLabelsTest.php` (D-PF-57): every `capabilities.label` in the test
  database has a non-empty `lang/ar.json` entry.

### Implementation

- [x] T845 [US4] Write `app/Services/RolePermissionService.php`: `set(Tenant, User $actor, string $role, string
  $capability, bool $granted)` and `resetToDefaults(Tenant, User $actor, string $role)`. Both enforce P2–P5, run
  in a transaction and audit through `Audit::record`. Make T842 green.
- [x] T846 [US4] Write `app/Filament/Inbox/Pages/RolePermissions.php` and its view (D-PF-56): a table of capabilities
  with label, admin and agent toggles where allowed, the default of each, and one "Back to defaults" action per
  role. It calls the service only. All strings, the two capability labels included, go into `lang/ar.json`. Make
  T843 and T844 green.

**Checkpoint**: US4 is independently testable. Decision 4 is delivered with its safeguards.

---

## Phase 7: User Story 5 — every later milestone is born tenant-aware (P2)

**Goal**: the conformance test, check 5 and the leakage suite's application layer (PF-M3-E2, E3, E8; FR-826…FR-831;
A2, A7, A8; G1–G3).
**Independent test**: plant a violation of each rule and watch the gate fail.

### Tests and guards

- [x] T847 [P] [US5] Write `tests/support/conformance.py` with `conformance_violations(conn) -> list[str]`
  (D-PF-53). It holds the platform list, the frozen legacy allowlist (every table of `0001`–`0014` not on the
  platform list, named explicitly), the append-only list (`audit_events`), the tenant-or-platform list
  (`audit_events`), and the kept list, which names every PF-M3 text or jsonb column with its reason.
- [x] T848 [US5] Write `tests/platform/test_conformance.py` (FR-828, SC-802):
  - `conformance_violations()` is empty at head;
  - inside rolled-back transactions, one planted table per rule is reported with its table name and rule:
    - no `tenant_id`;
    - no `UNIQUE (tenant_id, id)`;
    - a single-column foreign key to `tenant_memberships`;
    - an index leading with another column;
    - an append-only table with UPDATE left to `ai_app`;
    - an unregistered `text` column;
  - a new table absent from both lists is checked, not skipped.
- [x] T849 [US5] Add check 5 to `scripts/check.sh` (FR-826, C6, D-PF-52), in the style of checks 1–4. It fails when:
  - `set_config('app.tenant_id'` appears in `apps/ai-api/app/` outside `app/application/platform/tenancy.py`;
  - `app.tenant_id` appears in `apps/ai-control/app/` outside the two middleware files of T822;
  - a function decorated as a Dramatiq actor under `app/workers/tasks/`, outside the legacy packages listed in the
    check (those existing at `0015`), lacks `tenant_id` as its first parameter.

  Add probes to `tests/moderation/test_boundary_checks.py` (or a sibling `tests/platform/test_check5.py`) that run
  the check's logic on planted snippets for each case.
- [x] T850 [P] [US5] Write `tests/platform/test_leakage_application.py` (FR-831, SC-807, G3; §13 items 2, 4, 6, 7,
  8). Inside rolled-back transactions as the migrator, with a synthetic tenant 2:
  - item 2: a scratch tenant-owned parent and child with a composite foreign key refuses a child pointing at the
    other tenant's parent;
  - item 4: `load_tenant_subject` refuses a forged pair;
  - item 6: keys built for tenants 1 and 2 never collide, and no key without a tenant comes from `tenant_key`;
  - item 7: paths built for tenant 1 cannot resolve inside tenant 2's prefix;
  - item 8: log records from the helpers carry `tenant_id`.
- [x] T851 [P] [US5] Write `tests/Feature/LeakageApplicationTest.php` (§13 item 3, SC-807). It gathers the PHP
  forged-id cases in one suite, each against `leakage-two`: the address, Members actions, Role permissions
  actions, and the tenant menu, which lists only the member's tenants. Comment that each later screen adds its case
  here (G3).

**Checkpoint**: US5 is independently testable. The gate fails on every planted violation.

---

## Phase 8: User Story 6 — moderation and `/admin` carry on as before (P2)

**Goal**: C-1, C-2 and C-10 (PF-M3-A1; FR-832).
**Independent test**: the figure snapshot before and after `0015`, and the full suites.

- [x] T852 [P] [US6] Write `tests/platform/test_figure_snapshot_0015.py` (SC-801, C-2). With
  `tests/support/figure_snapshot.py`, seed the moderation fixtures at `0014`, take the snapshot, upgrade to `0015`,
  and assert the snapshot is identical.
- [x] T853 [P] [US6] Write `tests/Feature/AdminPanelUnchangedTest.php` (C-10):
  - `/admin`'s navigation, resources and pages are the pre-PF-M3 set, with no Inbox class discovered;
  - an enrolled operator reaches each existing resource index with 200;
  - the moderator ↔ user link and its crediting are untouched (a moderator act by a linked operator is credited as
    before).

**Checkpoint**: US6 holds. Nothing in moderation moved.

---

## Phase 9: Polish, verification and operator steps

- [x] T854 Apply the amendments (FR-834), each as a dated "Amended by PF-M3 (2026-12-16)" note:
  - MTD-07 and §7.2's header in `docs/plan/platform/multi-tenant-architecture.md`: the matrix is the default;
    owners and admins adjust it; only the owner changes admins; agents never hold governance;
  - MTD-11 and §16's G6: MFA is optional for agents;
  - §7.4's IP ❓: not stored;
  - master plan C-10 and G6 in `docs/plan/platform/intelligence-platform-master-plan.md`;
  - the PF-M3 status lines in both plans.
- [x] T855 Run `make check` until it is green: ruff, mypy, pytest, check 5, PHP Feature and the secret scan. Fix
  causes, not tests, except the dated amendment named in T838. Confirm from pytest's `-rs` summary that nothing
  under `tests/platform/` was skipped, and that the PHP suite ran the `Inbox*`, `Membership*`, `RolePermission*`,
  `MultiFactor*`, `SignIn*` and `Leakage*` tests.
- [x] T856 *(agent, development)* Run the development smoke (quickstart §0–§1). Record in `research.md` §4:
  - each step's outcome;
  - the audit rows of the smoke (actions only);
  - the `make tenant-create` refusal message.
- [x] T857 *(agent)* Write the acceptance evidence table in `research.md` §4. It maps SC-801…SC-813 and
  PF-M3-A1…A8 to the test or smoke step that proves each. SC-812 needs its production half (T861).
- [x] T858 *(operator)* Approve the context rules (MTD-19, contract C) and the decision that `0015` adds no definer
  function (MTD-17) (PF-M3-O4). *Approved by the operator, 2026-12-20. PF-M3.1's change to contract C5
  (`docs/plan/platform/side/pf-m3-1-one-panel-roles-security.md` §10) was approved the same day.*
- [X] T859 *(operator; replaced by PF-M3.1's O3, done 2026-12-23)* Tell the moderation team that `/admin` will ask them to set up MFA at their next visit
  (quickstart §2).
- [X] T860 *(operator; merged as PR #27, deployed with PF-M3.1 2026-12-23)* Commit, open the PR, merge, and deploy with `scripts/prod/deploy.sh` (PF-M3-O5).
- [X] T861 *(operator; replaced by PF-M3.1's O5, done 2026-12-23)* After the deploy:
  - enrol MFA (PF-M3-O3);
  - run `app:tenant-owner injazedu <your email>` (decision 3);
  - run quickstart §3's SC-812 checks, and record the results in `research.md` §4.

---

## Dependencies

- **Phase 1 → Phase 2.** Phase 2 blocks every story. Within Phase 2:
  - T809 makes T803–T808 green;
  - T810 must land with T809, or every older migration test fails on the next `make check`;
  - T812 needs T811;
  - T814 needs T809.
- **US1 (Phase 3) blocks US2 and US4,** whose pages live in `/inbox`.
- **US3 (Phase 5)** needs only Phase 2 for `/admin`, and US1 for its `/inbox` cases.
- **US5 (Phase 7)** needs Phase 2. T849's PHP part needs T822, and T851 needs US2 and US4.
- **US6 (Phase 8)** needs Phase 2.
- **Inside the stories:**
  - T828 (Audit) is used by US2, US3 and US4, so do it first, whichever story comes first;
  - T838's test amendment must land with T838.
- **Phase 9** follows every story. T858 and T859 come before T860, and T860 before T861.

## Parallel examples

- After T809: T803–T808 were written in parallel, and T813, T816, T817, T847 and T852 can be written at once.
- In US2: T825, T826 and T827 are separate files.
- In US3: T832–T835 are separate files.
- In US4: T842–T844 are separate files.

## Implementation strategy

1. **MVP:** Phases 1–3. The schema, the privileges, and an `/inbox` that only members reach, in their own tenant.
2. **The pilot's essentials:** Phase 4 (members) and Phase 5 (MFA and throttling). This completes A3–A5.
3. **Decision 4:** Phase 6 (role permissions).
4. **The guards and the proof of no regression:** Phases 7 and 8 (A1, A2, A7, A8).
5. **Then** Phase 9: notes, `make check`, smoke and evidence, then the operator's approval, the team notice, the
   deploy, the owner command and MFA.
