# Implementation Plan: PF-M3.1 — One panel, custom roles and security settings

**Branch**: `pf-m3.1/one-panel-roles` (created 2026-12-20 at the operator's request) | **Date**: 2026-12-20 |
**Spec**: [spec.md](spec.md)
**Input**: `specs/017-pf-m3-1-one-panel-roles/spec.md`; the plan of record,
`docs/plan/platform/side/pf-m3-1-one-panel-roles-security.md`; 016's `contracts/tenancy.md` as amended

## Summary

Everyone works in one panel at `/admin`, sees only what their organisation and role allow, and the super admin controls
organisations, roles, features and sign-in security from the screen.
- **Revision `0016`,** adding only:
  - the super admin mark;
  - roles per organisation and what each holds, and `tenant_memberships.role_id`;
  - 19 permissions, making 21;
  - features and security settings;
  - two triggers on `tenants`, so that a real organisation is refused and a new one is complete whatever the route.
- **One panel:** PF-M3's tenancy and its context middleware move to `admin`. Old addresses redirect.
- **One way to ask "may they?":** the database view for roles and super admins, then the feature switch, then the
  InjazEdu-only guard for moderation. A test walks every screen, action and callable method.
- **Roles, Members, Security** for an organisation; **Organisations, Users, Permissions, Features, System security** for the
  super admin; **My sign-in security** for everyone.
- **Sign-in in three levels,** per organisation. Both of Filament's methods stay registered and ask our settings, so a switch
  needs no restart.
- **Mail:** one kind of message, through any SMTP provider, tested from the screen before it can be required.

Approach and alternatives: `research.md` D-PF-61…D-PF-82.

## Technical Context

**Language/Version**: PHP 8.4 with Laravel 12.69, Filament 5.10.3 and Livewire 4.4.8 (`apps/ai-control`); Python 3.12
(`apps/ai-api`, the revision, one command and tests); SQL in the revision.
**Primary Dependencies**: existing only: Filament's tenancy, MFA and profile page; Laravel's gate, policies, mailer and
notifications. **No new library.** Development gains one opt-in container, Mailpit.
**Storage**: Postgres 16, revision `0016` ([data-model.md](data-model.md)). Codes and locks stay in the panel's file cache.
**Testing**: pytest and PHPUnit against `injaz_ai_test` only, as in PF-M3, including acting as `ai_app` and `ai_control`.
**Target Platform**: Docker Compose on the existing VPS. No superuser step.
**Project Type**: web service, workers and an admin panel (modular monolith)
**Performance Goals**: at most six more queries per page than `/admin` today, and none per row. Existing query-count tests stay
as they are.
**Constraints**:
- no moderation change (C-1, C-2), and no old address lost;
- no definer function, and one GRANT only, on `tenants`;
- no code, password, address or typed name in logs or audit;
- every new text in English and Arabic.
**Scale/Scope**: about 110 files: 1 revision, about 10 Python files, about 55 PHP source files, about 45 PHP test files (37 of
them only for signing in), and documents. One real organisation, tens of members.

## Constitution Check

*Checked before research and again after design: it passes. One deviation is recorded under question 4.*

| # | Question | Answer |
|---|---|---|
| 1 | High-risk behaviour tested · exempt | **Tested:** the revision (up, down, up; equality with `0015`; the data step, with a permission switched off, an ended operator membership and a later operator); every privilege as each real role; the triggers on every route; the view's pin; every old address; each permission alone and all but that one; the walk with planted cases; the InjazEdu-only guard against a full role and a super admin; every refused role and membership change, from the screen and forged; the super admin rules; the sign-in table (switches × levels × one or two organisations × with or without an authenticator); sessions and remembered browsers after a raised minimum; the mail test, a failing mail server, the `log` refusal and the one sender; audit content; the leakage suite; the figure snapshot. **Exempt:** the layout of the screens beyond their actions and access, the `make` targets (checked by the smoke), and documents. |
| 2 | Database tests | `injaz_ai_test` only, through the existing Python and PHP guards. PHP uses `DatabaseTransactions`. Mail in tests is faked: nothing is sent. |
| 3 | `injazedu/` | Not touched. |
| 4 | Git | Operator only: commits, the PR, merge and deploy. **Deviation:** the agent created the branch, because the operator asked for it on 2026-12-20 ("First create the branch pf-m3.1/one-panel-roles from main"). Nothing was committed or pushed. The Spec Kit Git hooks are skipped. |
| 5 | Traceable | Each task maps to PF-M3.1-E1…E9 and to A1–A18, through FR-901…FR-956 and SC-901…SC-916. |

## Project Structure

### Documentation (this feature)

```text
specs/017-pf-m3-1-one-panel-roles/
├── plan.md                          # this file
├── research.md                      # F28–F41, D-PF-61…D-PF-82, risks
├── data-model.md                    # revision 0016
├── quickstart.md                    # smoke, deploy, mail, break-glass, rollback
├── contracts/panel-access.md        # A, X, R, B, P, F, K, N, L
├── contracts/sign-in-security.md    # S, M, N, L
├── checklists/requirements.md
└── tasks.md                         # /speckit-tasks
```

### Source code (repository root)

```text
apps/ai-api/
├── alembic/versions/0016_roles_and_security.py            # NEW (data-model.md)
└── tests/
    ├── platform/                                          # NEW: migration, privileges, triggers, roles and settings
    │                                                      #      constraints, figure snapshot for 0016
    │                                                      # AMENDED (dated): catalogue, create_tenant, view pin, memberships,
    │                                                      #      tenancy CLI, and 0015's own tests pinned at 0015
    └── support/{conformance,schema,php_seed}.py           # new tables; new drops; the probe given to roles
apps/ai-control/
├── app/Providers/Filament/AdminPanelProvider.php          # tenancy, menu groups, both methods, profile page, redirects
├── app/Providers/Filament/InboxPanelProvider.php          # REMOVED, with app/Filament/Inbox/
├── app/Providers/AppServiceProvider.php                   # Gate::before
├── app/Http/Controllers/RedirectOldAddress.php            # NEW (D-PF-62)
├── app/Http/Middleware/
│   ├── AuthenticatePanel.php                              # renamed from AuthenticateInbox
│   ├── RequireSignInLevel.php                             # replaces RequireMultiFactorForPrivileged
│   └── RecordOrganisationOpened.php                       # NEW (D8)
├── app/Models/{TenantRole,TenantRoleCapability,Feature,TenantFeature,PlatformSecuritySettings,TenantSecuritySettings}.php  # NEW
├── app/Models/{User,Tenant,TenantMembership,Capability}.php
├── app/Policies/                                          # NEW: one per resource and relation-manager model
├── app/Support/
│   ├── {Permission,OrganisationAccess}.php                # NEW (D-PF-69, D-PF-70)
│   └── {Audit,SignInThrottle}.php                         # per-action metadata; "is it locked?"
├── app/Services/
│   ├── {RoleService,OrganisationService,FeatureService,SuperAdminService}.php   # NEW
│   ├── {SignInSecurity,SignInStamp,MailTest}.php          # NEW (D-PF-75, 76, 79)
│   ├── MembershipService.php                              # role ids, B2–B4, super admin as owner-namer
│   └── RolePermissionService.php                          # REMOVED
├── app/Filament/Auth/
│   ├── Login.php                                          # writes the stamp
│   ├── {AppMethod,EmailCodeMethod}.php                    # NEW (D-PF-78)
│   └── MySignInSecurity.php                               # NEW, the panel's profile page
├── app/Notifications/SecurityCode.php                     # NEW, the only mail
├── app/Filament/Pages/                                    # Home (moved); Security, Features, SystemSecurity (NEW);
│                                                          # the four moderation pages gain canAccess and authorize
├── app/Filament/Resources/                                # Members (moved), Roles, Organisations, Permissions (NEW);
│                                                          # the six existing gain scoping, groups and authorize
├── app/Console/Commands/{SuperAdmin,MfaMethod}.php        # NEW; TenantOwner and TenantMember use role ids
├── config/mail.php                                        # timeout 10 s; failover without log
├── routes/web.php                                         # /inbox redirect
├── lang/ar.json                                           # every new string
└── tests/
    ├── Support/SignsIn.php                                # NEW, the one sign-in helper (D-PF-81)
    └── Feature/                                           # NEW: OldAddresses, AccessWalk, PermissionMatrix, Role*, SuperAdmin*,
                                                           #      Organisation*, Feature*, SignInLevels, SignInStamp, MailTest*
infra/docker-compose.yml, docker-compose.prod.yml          # MAIL_* for ai-control; mailpit (devtools)
.env.example                                               # the mail settings
Makefile                                                   # super-admin, mfa-method
scripts/check.sh                                           # unchanged steps; the seed's new probe
docs/plan/platform/**, specs/016…/contracts/tenancy.md     # status, MTD-04, U3's list
CLAUDE.md                                                  # active feature
```

**Structure decision:**
- Everything the panel shows lives under `app/Filament/{Pages,Resources}` again, because there is one panel.
- Rules live in services. Screens, commands and forged requests reach the same ones.
- Python changes nothing at run time. It owns the revision and the tenant commands, and reads the same view.

### Implementation order

Each step ends with `make check` green. **Nothing is deployed before step 8.** `tasks.md` has the tasks.

1. **E1, revision `0016`,** its Python tests first: the data step, up and down, triggers, privileges, the view's pin, conformance, the
   drop helper. (the base of every story)
   - The PHP models and `MembershipService` follow at once, so that memberships carry `role_id`. PF-M3's role permission screen is
     removed here, because `0016`'s view no longer reads its table.
   - The shared sign-in helper for the tests, with no change of behaviour.
2. **E2, one panel:** tenancy on `admin`, the moved screens, redirects, menu groups, `inbox` removed. (US1)
   - PF-M3's sign-in rule stays until step 6.
3. **E4, permissions on every screen:** the enum, `OrganisationAccess`, policies, `authorize()` on every action, the two read-only
   edit pages, the walk and the permission matrix. (US2)
4. **E3 and most of E6, the super admin:** the mark's service and command, `tenant.opened`, audit metadata, Organisations, Users and
   Permissions. (US3)
5. **E5, Roles and Members,** with `RoleService`. (US4)
6. **E7, sign-in security:** the levels, the session stamp and cookie, `RequireSignInLevel`, the two methods, the mail test, System
   security, Security, My sign-in security, `app:mfa-method`. (US5)
7. **E9's proof and E6's last screen:** the figure snapshot, and Features. (US7, US6)
8. **E8 and E9:** the query budget, the documents, the development smoke (quickstart §1), then the operator's deploy.

## Complexity Tracking

| Item | Why needed | Simpler alternative rejected because |
|---|---|---|
| Three triggers (`tenants` twice, `tenant_memberships` once) | FR-914 and FR-915 must hold "whoever asks and whatever the route", and the old `role` column must stay right for rollback | Rules in PHP alone can be bypassed by the panel's own database login, which may now insert an organisation |
| The panel's role may insert into `tenants` (a GRANT) | D2 and D5: organisations are created from the screen | A definer function, rejected by the plan; a server command only, rejected by D5 |
| A session stamp and a cookie for how someone signed in | EC-2: a raised minimum must reach remembered browsers, and ask once | Filament knows only whether a method is set up, not whether this session used it |
| Filament's two MFA providers subclassed | Filament fixes its MFA routes at start-up (F19), and the switches must work without a restart | Registering methods from the settings would need a restart for each change |
| A test that walks screens, actions and methods | Filament allows a custom action by default (F29), so one forgotten line would be an open door | Review alone; the panel has about 40 actions today, and every later milestone adds more |
