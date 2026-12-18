# Implementation Plan: PF-M3 — Tenancy and identity foundation

**Branch**: `pf-m3/tenancy-identity` (created 2026-12-16 at the operator's request) | **Date**: 2026-12-16 |
**Spec**: [spec.md](spec.md)
**Input**: `specs/016-pf-m3-tenancy-identity/spec.md`; multi-tenant §4, §5, §6.2, §7, §8, §13, §14 PF-M3; master
§5.5, §9, §12

## Summary

PF-M3 gives the platform tenants, members and roles, and makes every later table and actor tenant-aware by rule:
- **Revision `0015`:**
  - `tenants` (InjazEdu seeded as tenant 1);
  - `tenant_memberships` (history rows; one active owner);
  - the capability catalogue (`capabilities`, `capability_roles`) and per-tenant `tenant_role_permissions`;
  - the view `tenant_member_capabilities`, the one definition of "may do";
  - `audit_events`, append-only;
  - `create_tenant()`, with its row-level-security gate;
  - two MFA columns on `users`, and `is_panel_operator` defaulting to false.

  Every privilege narrowing is a REVOKE; the revision contains no GRANT and no definer function.
- **`/inbox`:** a second Filament panel with tenancy, holding Members and Role permissions.
- **Sign-in on both panels:** app-based MFA with recovery codes, required of privileged people by our own
  middleware (F19), and per-account throttling.
- **Python:** `TenantId`, `tenant_transaction`, `load_tenant_subject`, the key and path helpers, and check 5 in
  `scripts/check.sh`.
- **Tests:** the conformance test, the leakage suite's application layer, and the figure snapshot before and after.
- **Operator commands:** tenant create and status (migrator), owner, member, MFA reset and unlock (artisan).

Approach and alternatives: `research.md` D-PF-41…D-PF-60.

## Technical Context

**Language/Version**: Python 3.12 (`apps/ai-api`); PHP 8.4 with Laravel 12.69, Filament 5.10.3 and Livewire 4.4.8
(`apps/ai-control`); SQL in the Alembic revision.
**Primary Dependencies**: existing only. Filament's bundled MFA (`AppAuthentication`, F18) and tenancy (F21);
Laravel's rate limiter and encrypted casts; SQLAlchemy Core and Alembic. **No new dependency.**
**Storage**: Postgres 16, with revision `0015` (`data-model.md`). Sign-in locks live in the panel's cache (file in
the containers).
**Testing**:
- pytest against `injaz_ai_test`, as the migrator, `ai_app` and `ai_control` (the existing privilege-test pattern);
- PHPUnit Feature tests with `DatabaseTransactions` against `injaz_ai_test`, guarded by PF-M1a's PHP guard.
**Target Platform**: Docker Compose on the existing VPS. No superuser step.
**Project Type**: web service, workers and an admin panel (modular monolith)
**Performance Goals**: an `/inbox` request adds at most two queries for tenancy (tenant and member capabilities).
The figure-snapshot and panel query-count tests stay as they are.
**Constraints**:
- no moderation change (C-1, C-2);
- no GRANT and no `SECURITY DEFINER` in `0015`;
- no password, secret, code or IP address in logs or audit;
- every new UI string in English and Arabic.
**Scale/Scope**: about 45 files changed or added: 1 revision, about 12 Python files, about 25 PHP files, and docs.
One real tenant, tens of members.

## Constitution Check

*Checked before research and again after design: it passes. One deviation is recorded under question 4.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** the revision (upgrade, downgrade with its refusal, upgrade again, equality with `0014`); every REVOKE, by acting as each real role; the agent/governance foreign key and the owner's absence from permission rows; the view's definition pin; `create_tenant()`'s refusal and synthetic acceptance; the conformance test with one planted violation per rule; the tenancy helpers, the subject mismatch and check 5; panel entry per role, tenant and status; 404 for forged tenant addresses and Livewire ids; every owner rule; every role-permission rule per role and capability; MFA required and waived per role and panel, including a Livewire update after promotion; throttling and unlock; the audit content of every action (nothing sensitive); the context middleware's assertion, set and reset; `/admin` unchanged; the figure snapshot before and after. **Exempt:** the Blade and Filament layout of the two pages beyond their actions and access, the Makefile targets and `dc` wrappers (checked by the smoke), and the docs and amendment notes. |
| 2 | Database tests | `injaz_ai_test` only. Python goes through the existing guard (`tests/conftest.py`) and PHP through PF-M1a's guard. PHP uses `DatabaseTransactions`, never `RefreshDatabase`. The synthetic tenant for PHP is seeded by `make check` on the test database only (D-PF-60). |
| 3 | `injazedu/` | No. The folder no longer exists. |
| 4 | Git | Operator only: commits, the PR, merge and deploy. **Deviation:** the agent created the branch `pf-m3/tenancy-identity`, because the operator chose "You create it" on 2026-12-16. Principle IV reserves branch creation to the operator, so this is recorded here; nothing was committed or pushed. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Every task maps to PF-M3-E1…E8 or decision 4, and to A1…A8, through FR-801…FR-834 and SC-801…SC-813. |

## Project Structure

### Documentation (this feature)

```text
specs/016-pf-m3-tenancy-identity/
├── plan.md                  # this file
├── research.md              # F18–F27, D-PF-41…D-PF-60, risks
├── data-model.md            # revision 0015
├── quickstart.md            # smoke, deploy, owner, break-glass, rollback
├── contracts/tenancy.md     # T, M, P, S, C, U, G, O, N, L
├── checklists/requirements.md
└── tasks.md                 # /speckit-tasks
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0015_tenancy_identity.py           # NEW (data-model.md)
├── app/domain/platform/__init__.py, tenancy.py          # NEW: TenantId, tenant_key, tenant_path (pure)
├── app/application/platform/__init__.py, tenancy.py     # NEW: tenant_transaction, load_tenant_subject
├── app/scripts/tenancy.py                               # NEW operator CLI: create-tenant, set-status (migrator)
└── tests/
    ├── platform/                                        # NEW: migration_0015, privileges, catalogue, view pin,
    │                                                    #      create_tenant, conformance (+ planted), helpers,
    │                                                    #      subject mismatch, check-5 probes, figure snapshot
    └── support/schema.py                                # + drop_tenancy_objects(); every drop-to-empty helper calls it
apps/ai-control/
├── app/Models/{Tenant,TenantMembership,Capability,TenantRolePermission,AuditEvent}.php   # NEW
├── app/Models/User.php                                  # HasTenants, MFA contracts, canAccessPanel per panel
├── app/Providers/Filament/InboxPanelProvider.php        # NEW
├── app/Providers/Filament/AdminPanelProvider.php        # + MFA, shared Login, context assertion
├── app/Filament/Auth/Login.php                          # NEW: per-account throttling (D-PF-49)
├── app/Http/Middleware/{RequireMultiFactorForPrivileged,SetTenantDatabaseContext,AssertNoTenantDatabaseContext}.php  # NEW
├── app/Filament/Inbox/                                  # NEW: home page, Members resource, Role permissions page
├── app/Services/{MembershipService,RolePermissionService}.php   # NEW
├── app/Support/Audit.php                                # NEW, the one PHP audit writer
├── app/Observers/UserMultiFactorObserver.php            # NEW (mfa.enrolled / mfa.disabled)
├── app/Listeners/RecordSignIn.php                       # NEW (Login, Failed)
├── app/Console/Commands/{TenantOwner,TenantMember,MfaReset,SignInUnlock}.php   # NEW
├── app/Filament/Resources/Users/Schemas/UserForm.php    # help text (D-PF-58)
├── database/factories/UserFactory.php                   # operator + enrolled by default; states
├── lang/ar.json                                         # every new string
└── tests/Feature/                                       # NEW: Inbox*, Membership*, RolePermission*, Mfa*,
                                                         #      SignInThrottle*, Audit*, TenantContext*, Leakage*
                                                         # AMENDED (dated): UserResourceTest (one test, D-PF-59)
scripts/check.sh                                         # check 5; seed the synthetic PHP tenant after re-migrating
Makefile                                                 # tenant-create, tenant-status, tenant-owner, tenant-member,
                                                         # mfa-reset, sign-in-unlock
docs/plan/platform/multi-tenant-architecture.md         # dated notes: MTD-07/§7.2, MTD-11/G6, §7.4 (IP), §14 PF-M3 status
docs/plan/platform/intelligence-platform-master-plan.md # dated notes: C-10, G6, PF-M3 status
CLAUDE.md                                                # active feature
```

**Structure decision:**
- Tenancy is a platform package (`app/{domain,application}/platform`, master §5.1) that imports nothing from
  moderation.
- The panel's tenant work lives under `app/Filament/Inbox/`, so `/admin`'s discovery (`Filament/Resources`,
  `Filament/Pages`) does not pick it up, and the reverse.
- Identity rules live in two PHP services, shared by the panel and the artisan commands.

### Implementation order

1. **Revision `0015`, with its Python tests first:** migration up, down and up; privileges; the catalogue's
   foreign key; the view pin; `create_tenant()`; and `drop_tenancy_objects()` wired into every drop-to-empty
   helper. This is User Story 5's database half.
2. **The conformance test,** with its planted violations and kept list (US5).
3. **Python tenancy helpers, check 5, and the subject-mismatch test** (US1's actor case, US5).
4. **PHP models, `User` contracts, the factory change, and the dated `UserResourceTest` amendment.**
5. **MFA and the shared login on `/admin`:** the middleware, throttling, the sign-in audit and the MFA observer
   (US3).
6. **The `/inbox` panel with tenancy and the context middleware;** access, 404 and Livewire-forgery tests (US1).
7. **`MembershipService` and the Members resource;** the owner rules; the artisan owner, member, MFA-reset and
   unlock commands (US2).
8. **`RolePermissionService` and the Role permissions page;** every rule per role and capability (US4).
9. **The leakage-suite cases in PHP and Python** (items 2, 3, 4, 6, 7, 8), and the synthetic tenant seeded in
   `check.sh`.
10. **The figure snapshot before and after `0015`; `/admin` unchanged** (US6).
11. **The operator CLI and Makefile targets; the amendment notes; `make check`; the development smoke**
    (quickstart §1).

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| Our own MFA middleware replacing Filament's | Decision 2 makes MFA depend on the person, and Filament decides "required" when routes are registered (F19) | `isRequired` as a closure is evaluated with no user, and requiring MFA of agents contradicts decision 2 |
| Operator commands in two languages | Tenants are migrator-only rows (D-PF-45). Passwords, encrypted MFA and the rate limiter are Laravel's (D-PF-47). | Python for all would need `APP_KEY` and Laravel's hashing. PHP for all would need the migrator's credentials in `ai-control`. |
| A synthetic tenant seeded on the test database by `make check` | PHP tests run as `ai_control`, which may not insert tenants (D-PF-45), and the leakage tests need tenant 2 | Granting `ai_control` INSERT on tenants would weaken FR-829 in production |
