# Tasks: PF-M3.1 — One panel, custom roles and security settings

**Input**: `specs/017-pf-m3-1-one-panel-roles/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-901…SC-916). Tests come before implementation within each story.
**IDs**: T901… Each task cites the plan of record (E#, A#, O#), FR and SC numbers, decisions (D-PF-#) and contract clauses.
Clauses A, X, R, B, P, F, K are in `contracts/panel-access.md`; S and M are in `contracts/sign-in-security.md`.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends on
no unfinished task.

**Paths and rules**
- Python paths are under `apps/ai-api/`, and PHP paths under `apps/ai-control/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never
  `RefreshDatabase`.
- **Amending a test** is allowed only as FR-953 says. Each amended test carries "Amended by PF-M3.1 (2026-12-20)" and the clause
  that changed. No moderation test changes what it asserts.
- Every new English string goes through `__()` and gets its `lang/ar.json` entry in the same task (FR-951). Otherwise
  `PanelTranslationCoverageTest` fails.
- **Nothing is deployed before T968.** Until then the steps may leave the panel less finished than today.

---

## Phase 1: Setup

- [X] T901 Record the baseline in `specs/017-pf-m3-1-one-panel-roles/research.md` §4, before any change:
  - run `make check`, and note the Python and PHP test counts;
  - for each index screen of `/admin`, note the number of queries of one page load, with a temporary script kept in the
    scratchpad. T963 uses these numbers.
- [X] T902 [P] Prepare mail for `ai-control` (D-PF-79, M2, M6; nothing is sent yet):
  - pass the eight `MAIL_*` settings of data-model §17 in `infra/docker-compose.yml`, with empty defaults. The production file
    inherits them; check with `docker compose config`, without printing values;
  - add `mailpit` to `infra/docker-compose.yml` under `profiles: ["devtools"]`, its web port bound to
    `127.0.0.1:${MAILPIT_HOST_PORT:-8025}`, with a pinned image tag and a memory limit, like `dozzle`;
  - set the SMTP `timeout` to 10 and take `log` out of `failover` in `apps/ai-control/config/mail.php`;
  - document the settings in `.env.example`, pointing development at Mailpit.

---

## Phase 2: Foundational (revision `0016`, models, memberships by role, one sign-in helper; blocks every story)

### Tests (write first; they fail until `0016` lands)

- [X] T903 [P] Write `tests/platform/test_migration_0016.py` (FR-952, FR-955, SC-915, data-model §12, §16). From an empty
  schema, as `test_migration_0015.py` does, upgrade to `0015` and prepare:
  - an owner, an admin, an agent and an ended membership;
  - an operator account with no membership, one with an ended membership, and a non-operator;
  - `members.manage` taken from the Admin role of InjazEdu;
  - a second, synthetic organisation.

  Upgrade to `0016` and assert: four starting roles per organisation; the permission that was off is still off, and the 19 new
  ones have their defaults; every membership points to the role of its old name; only the operator who never had a membership
  became an admin; nobody is a super admin; the security rows hold 1 for InjazEdu and 2 for the other.

  Then give a member a custom role, create a third synthetic organisation, take `role_permissions.manage` from Admin, and
  downgrade to `0015`. Assert: no `0016` object is left; the columns, view, `create_tenant()`, labels, CHECK and privileges equal
  `0015`'s; the custom-role member is `agent`; `tenant_role_permissions` has the third organisation's rows and the permission
  taken away. Upgrading again succeeds.
- [X] T904 [P] Write `tests/platform/test_privileges_0016.py` (D-PF-68, FR-915, N2). As `ai_app` and as `ai_control`, through
  their own logins, assert every row of D-PF-68's table, allowed and refused:
  - on `tenants`, `ai_control` may insert the five columns and update the four, and may not change `slug` or `is_synthetic`, nor
    delete;
  - `ai_app` may only read the new tables;
  - nobody may write through the view;
  - the only `SECURITY DEFINER` function in `public` is still `purge_content`.
- [X] T905 [P] Write `tests/platform/test_tenant_triggers.py` (FR-907, FR-914, FR-915, SC-907, D-PF-63, D-PF-67), in rolled-back
  transactions:
  - a real organisation is refused with `tenant_rls_missing:` through `create_tenant()`, through a direct insert as the migrator and
    as `ai_control`, and by turning a synthetic one real;
  - a synthetic one inserted directly has its four roles, their default permissions, a security row at level 2 and no members;
  - an unknown time zone is refused on insert and on update;
  - each reserved name of data-model §8 is refused.
- [X] T906 [P] Write `tests/platform/test_role_constraints.py` (data-model §5–§10):
  - two active roles with the same name in different case are refused, and an archived one frees its name;
  - an archived starting role, a second role with the same template, and a blank or 61-character name are refused;
  - a permission or a membership pointing to another organisation's role is refused by the composite foreign key;
  - `tenant_memberships.role` follows `role_id` whatever value is given, and a second active owner is still refused;
  - levels outside 1–3, a second platform settings row, a half-filled mail confirmation, and email codes switched on without a
    confirmation are refused.
- [X] T907 Amend PF-M3's Python tests of replaced rules (FR-953, F40), each with the dated note:
  - `tests/platform/test_migration_0015.py` and `test_figure_snapshot_0015.py` upgrade to `0015`, not to head;
  - `test_privileges_0015.py`: `tenants` writes for `ai_control` follow T904;
  - `test_catalogue.py`: 21 permissions in FR-920's order, with the groups, features and defaults of data-model §4;
  - `test_member_capabilities_view.py`: the new pin, and the semantics of data-model §11: custom role, no row means no, super
    admin everywhere, suspended organisation gives its members nothing;
  - `test_create_tenant.py`, `test_membership_constraints.py`, `test_tenancy_cli.py`: role ids and the roles created by the
    trigger.

### Implementation

- [X] T908 Write `alembic/versions/0016_roles_and_security.py` exactly as `data-model.md` §1–§13 and §16. The docstring cites
  PF-M3.1-E1 and D-PF-63…D-PF-69, D-PF-82. The draft DDL that was probed is described in research F39. Make T903–T907 green.
- [X] T909 Update the shared test support, together with T908:
  - `tests/support/schema.py::drop_tenancy_objects` drops the new tables, triggers and functions first;
  - `tests/support/conformance.py`: the two platform tables and the kept-list entries of data-model §14;
  - `tests/support/php_seed.py` gives `test_probe.use` to the Admin role of every organisation through `tenant_role_capabilities`;
  - `without_php_tenant` in `tests/conftest.py` also removes the new rows of the seeded organisations.
- [X] T910 Add the PHP models (D-PF-65, D-PF-69):
  - `app/Models/TenantRole.php`, `TenantRoleCapability.php`, `Feature.php`, `TenantFeature.php`,
    `PlatformSecuritySettings.php`, `TenantSecuritySettings.php`, with casts and relations. A role is never deleted: `deleting`
    throws;
  - `User`: the `is_super_admin` cast, `isSuperAdmin()`, and a test that mass assignment ignores it;
  - `TenantMembership`: `role()` relation through `role_id`; `Capability`: `group_label`, `feature_key`;
  - `lang/ar.json`: the 19 new labels, the two changed ones, the group labels and the starting role names. Make
    `tests/Feature/CapabilityLabelsTest.php` cover group labels and role names too.
- [X] T911 Move memberships to `role_id` (B1): `app/Services/MembershipService.php`, `app/Console/Commands/TenantOwner.php`,
  `TenantMember.php`, the Members screen, and `tests/Feature/Concerns/UsesTenancyFixtures.php`. Rules do not change yet. Amend
  `MembershipServiceTest`, `MembersResourceTest` and `TenancyCommandsTest` for the row shape only.
- [X] T912 Remove PF-M3's role permission screen, because `0016`'s view no longer reads its table. Remove
  `app/Services/RolePermissionService.php`, `app/Filament/Inbox/Pages/RolePermissions.php`, its view,
  `app/Models/TenantRolePermission.php`, `RolePermissionServiceTest.php`, `RolePermissionsPageTest.php`, its case in
  `LeakageApplicationTest.php`, and the `lang/ar.json` keys nothing else uses. T944 and T945 bring back each rule these tests
  held; list them in T944's docblock.
- [X] T913 Write `tests/Support/SignsIn.php` (D-PF-81) with `signInAsModerator()` (the Admin role in InjazEdu),
  `signInAsSuperAdmin()` and `signInWith(array $permissions, ?Tenant $tenant = null)`. Each opens the panel and the organisation
  for Livewire tests. Use it in every Feature test that signs in by `is_panel_operator`. In this task the helper still sets that
  flag, so no behaviour changes and no assertion moves.
- [X] T914 *(agent, development)* Rebuild the `migrate` image and run `make migrate` (`0015 → 0016`). Record in `research.md` §4
  the roles, memberships and settings created in development.

**Checkpoint**: `make check` is green. The schema carries roles, features and settings, and the panels work as before.

---

## Phase 3: User Story 1 — everyone works in one panel, and old links still work (P1) 🎯 MVP

**Goal**: one panel at `/admin` with organisations, redirects for every old address, `/inbox` gone (E2; FR-901…FR-904, FR-906,
FR-908; A).
**Independent test**: sign in as a member of one, two and no organisations, and open every old address, signed in and out.

### Tests

- [X] T915 [P] [US1] Turn `tests/Feature/AdminPanelUnchangedTest.php` into `OldAddressesTest.php` (SC-901, A4, D-PF-62). It lists
  each of the 25 old routes of `/admin`, with a query string and, where there is one, a record id. Signed in, each leads to the same
  screen in InjazEdu with the query kept. Signed out, the same after sign-in. Login, logout, language and MFA set-up keep their
  addresses. `/inbox`, `/inbox/injazedu` and `/inbox/injazedu/members` lead to `/admin`. Redirects are 302. The link forms
  in `app/application/moderation/alert_render.py` (`panel_url`) are read from that file, so a new form fails the test.
- [X] T916 [P] [US1] Write `tests/Feature/PanelAccessTest.php` from its current content and `InboxAccessTest.php`, which is
  removed (FR-901…FR-903, X1, A2, A5, A7, N6):
  - no membership, an ended one, and a suspended organisation are refused at sign-in and on the next page and update;
  - `is_panel_operator` alone gives nothing;
  - a member lands in their organisation, and one of two sees exactly those two in the switcher;
  - a super admin sees all, the suspended one marked;
  - another organisation's address and a non-existent one give the same 404, and so does a rewritten update.
- [X] T917 [P] [US1] Amend `tests/Feature/TenantContextMiddlewareTest.php` (FR-908, A3, C5): an organisation page of `/admin` and
  its updates run with that organisation's context, and it is empty afterwards. Login, "My sign-in security" and the redirects
  assert that it is empty.
- [X] T918 [P] [US1] Write `tests/Feature/ReservedNamesTest.php` (FR-907, D-PF-63): every first path segment the panel registers
  outside `{tenant}` is in `ck_tenant_slug_reserved`, read from the database.

### Implementation

- [X] T919 [US1] Rename `app/Http/Middleware/AuthenticateInbox.php` to `AuthenticatePanel.php`. In `app/Models/User.php`:
  - `canAccessPanel()`: an active membership in an active organisation, or the super admin mark;
  - `getTenants()` and `canAccessTenant()`: the same, and every organisation for a super admin, by id;
  - `activeTenants()` removes the tenancy scope of the `admin` panel instead of `inbox`.

  `Tenant` implements `HasName` and marks a suspended one.
- [X] T920 [US1] Give `app/Providers/Filament/AdminPanelProvider.php` the tenancy of `InboxPanelProvider` (D-PF-61):
  `->tenant()`, the searchable switcher, the persistent `AuthenticatePanel`, `SetTenantDatabaseContext` as persistent tenant
  middleware with its cleanup wrapper, and `AssertNoTenantDatabaseContext` as today. Keep
  `RequireMultiFactorForPrivileged` until T953. Remove Filament's dashboard and its two widgets.
- [X] T921 [US1] Move `app/Filament/Inbox/Pages/Home.php` to `app/Filament/Pages/`, and the Members resource to
  `app/Filament/Resources/Members/`. Remove `InboxPanelProvider.php`, its line in `bootstrap/providers.php`, `app/Filament/Inbox/`
  and `resources/views/filament/inbox/`. Set `$isScopedToTenant = false` on the six existing resources (F31). Fix every remaining
  mention of the `inbox` panel, `app/Support/Audit.php` included.
- [X] T922 [US1] Write `app/Http/Controllers/RedirectOldAddress.php`, its routes in the panel's `->routes()`, and the `/inbox`
  redirect in `routes/web.php` (D-PF-62, A4). Check with `php artisan route:cache` that the routes can be cached.
- [X] T923 [US1] Put each screen in its menu group and order (FR-904): Home, Telegram groups, Organisation, Platform.
- [X] T924 [US1] Stop using `is_panel_operator` in tests (N6): `SignsIn` and `database/factories/UserFactory.php` no longer set it.
  Tests that open a fixed old address follow its redirect. Extend `LeakageApplicationTest.php` to the moved screens. Make T915–T918
  green.

**Checkpoint**: there is one panel, and every old link works. Screens are not yet limited by role.

---

## Phase 4: User Story 2 — what a person can see and do follows their role (P1)

**Goal**: a permission for every screen, action and callable method, checked in one place (E4; FR-905, FR-909, FR-919…FR-922; X).
**Independent test**: for each permission, a member with only it, and one with all but it, against every screen and action.

### Tests

- [X] T925 [P] [US2] Write `tests/Feature/PermissionCatalogueTest.php` (D-PF-69): the enum equals the database's keys, without
  `test-seed` ones, and every action names the permission that shows its screen.
- [X] T926 [P] [US2] Write `tests/Feature/OrganisationAccessTest.php` (D-PF-70, X4, X5, X9, SC-906):
  - no open organisation gives no, to a super admin too;
  - a feature off for the system, off for the organisation, or with no row gives no;
  - in `leakage-two`, with the feature switched on there, every Telegram permission is refused to a role holding all of them, to its
    owner and to a super admin;
  - a permission removed from a role is refused on the next request, and the set is read once per request.
- [X] T927 [US2] Write `tests/Feature/AccessWalkTest.php` (SC-903, D-PF-71, X2, X3). It holds contract X2's table as a PHP list and
  compares it, in both directions, with every page, resource, relation manager, action and public method of `app/Filament`. A
  planted page, action and method each fail it and are named.
- [X] T928 [US2] Write `tests/Feature/PermissionMatrixTest.php` (SC-902, SC-904, X6, X7), driven by the same list:
  - with one permission and the one that shows its screen, exactly that screen and action work;
  - with all but one, exactly that one is refused, by address, by action and by a forged update;
  - the menu shows only what can be opened;
  - the Admin role does everything `/admin` offered before, except Users and Model profiles;
  - Platform screens are refused to the owner.

### Implementation

- [X] T929 [US2] Write `app/Support/Permission.php`, the enum of the 21 keys with `screenPermission()`.
- [X] T930 [US2] Write `app/Support/OrganisationAccess.php`, and register `Gate::before` and the `platform` ability in
  `app/Providers/AppServiceProvider.php` (D-PF-70, N4). The InjazEdu-only guard is one marked line that names PF-M7.
- [X] T931 [US2] Write one policy per model in `app/Policies/` (incidents, groups, moderators, team rows, alert rules, model
  profiles, users, memberships), and turn on `strictAuthorization()`. Where the panel has no delete today, the policy refuses it.
- [X] T932 [US2] Add `canAccess()` to the four moderation pages, and `->authorize()` to every custom action of contract X2:
  `LiveAttentionQueue.php`, `PossibleViolations.php`, `Resources/Incidents/Actions/*`, `TelegramChatsTable.php`,
  `Support/TeamMembershipActions.php`. The existing conditions of each action stay.
- [X] T933 [US2] Open the group and moderator edit pages with their view permission (D-PF-72, X7): read-only form, no Save, and the
  save refused, in `EditTelegramChat.php` and `EditModerator.php`. The row links follow.
- [X] T934 [US2] Show a link as plain text when its target may not be opened (X8): the Alerts page, the incident pages, the
  attention queue and Possible violations. Make T925–T928 green, and add the second organisation's cases for every moderation screen
  to `LeakageApplicationTest.php`.

**Checkpoint**: roles decide what each person sees and does. The build fails for a screen or action without a permission.

---

## Phase 5: User Story 3 — the super admin controls the platform from one place (P1)

**Goal**: the super admin mark, and the Organisations, Users and Permissions screens (E3, E6; FR-910…FR-918; P).
**Independent test**: do each Platform action as a super admin, then try each as an owner and an admin.

### Tests

- [X] T935 [P] [US3] Write `tests/Feature/AuditMetadataTest.php` (FR-949, D-PF-80): each action of data-model §15 accepts its own
  keys and refuses any other, any free text, an email and a role name.
- [X] T936 [P] [US3] Write `tests/Feature/SuperAdminTest.php` (FR-910…FR-912, P1–P3, D8, SC-907):
  - the command gives the mark, and `--remove` refuses for the last one;
  - nobody removes their own, and two removals at once leave one;
  - a super admin opens a suspended organisation;
  - opening an organisation they do not belong to writes one `tenant.opened` per session, also when the first request is an update,
    and none for their own.
- [X] T937 [P] [US3] Write `tests/Feature/OrganisationsScreenTest.php` (FR-913, FR-914, P4, P5):
  - create a test organisation, and find its roles and no members;
  - a real one is refused with a clear message, through a forged form too;
  - rename, language and time zone; suspend and reactivate, with the members refused and readmitted on their next request;
  - suspending InjazEdu shows its number of members first;
  - a reserved name is refused with a clear message;
  - each change writes its event, and there is no delete.
- [X] T938 [P] [US3] Amend `tests/Feature/UserResourceTest.php` (FR-916, P6): the "Panel access" tests become tests of the "Super
  admin" switch. Add: organisations, lock and authenticator columns; reset and unlock; "cannot sign in yet" for an account with no
  organisation. Write `tests/Feature/PermissionsScreenTest.php` (FR-917, P7): 21 rows in both languages, and no action.

### Implementation

- [X] T939 [US3] Give `app/Support/Audit.php` one list of allowed keys and types per action (D-PF-80). Change the metadata of
  `membership.*` and `ownership.*` to data-model §15. Make T935 green.
- [X] T940 [US3] Write `app/Services/SuperAdminService.php`, `app/Console/Commands/SuperAdmin.php` and the `Makefile` target
  `super-admin` (D-PF-74, K). Write `app/Http/Middleware/RecordOrganisationOpened.php` as persistent tenant middleware. Make T936
  green.
- [X] T941 [US3] Write `app/Services/OrganisationService.php` and `app/Filament/Resources/Organisations/` (FR-913). The minimum
  sign-in column and action come with T956. Counts across organisations remove the tenancy scope (F31). Make T937 green.
- [X] T942 [US3] Rework `app/Filament/Resources/Users/` (FR-916), using the services behind `app:mfa-reset` and
  `app:sign-in-unlock`, and `SuperAdminService` for the switch. Add "is it locked?" to `app/Support/SignInThrottle.php`. Write the
  read-only `app/Filament/Resources/Permissions/`. Make T938 green.
- [X] T943 [US3] Let a super admin name the first owner and transfer ownership (FR-930, B4) in `MembershipService.php` and
  `MemberActions.php`, with cases in `MembershipServiceTest.php` and `MembersResourceTest.php`.

**Checkpoint**: stories 1 to 3 are complete. The panel is at least as protected as before PF-M3.1.

---

## Phase 6: User Story 4 — an owner creates the roles their organisation needs (P2)

**Goal**: the Roles screen, and the rules for giving roles and permissions (E5; FR-923…FR-930; R, B).
**Independent test**: create, edit, reset, assign and archive roles as the owner, an admin and a custom-role member, and try every
refused change.

### Tests

- [X] T944 [P] [US4] Write `tests/Feature/RoleServiceTest.php` (R1–R8, R10, SC-905): every allowed and refused change, called on the
  service directly, with its audit event. It includes:
  - an admin editing the Admin role, adding a management permission, or adding or removing one they lack;
  - editing one's own role, refused except for a super admin;
  - archiving with active members, refused with their number; an archived role still names old memberships;
  - "Back to defaults" equal to FR-920;
  - two editors at once: the second is checked against what is true then.
- [X] T945 [P] [US4] Write `tests/Feature/RolesResourceTest.php` (FR-923…FR-926, R9): the list's kind, members and permission count;
  groups, select all and search; locked permissions; ticking an action ticks the permission to see its screen; each refused change
  again as a forged update; another organisation's role is not found.
- [X] T946 [P] [US4] Extend `MembershipServiceTest.php` and `MembersResourceTest.php` (FR-927, FR-930, B2–B4, SC-905): assigning,
  changing and ending are refused when the role holds more than the actor does; an archived role cannot be assigned, also when it
  is archived at the same moment; the list offers only active roles of the organisation.

### Implementation

- [X] T947 [US4] Write `app/Services/RoleService.php` (D-PF-73) and `app/Policies/TenantRolePolicy.php`. Make T944 green.
- [X] T948 [US4] Write `app/Filament/Resources/Roles/` (list, create, edit, reset, archive), calling `RoleService` only. Make T945
  green.
- [X] T949 [US4] Add B2–B4 to `MembershipService.php`, and the organisation's roles to `MemberActions.php`. Make T946 green. Add the
  Roles cases to `AccessWalkTest.php`'s list and to `LeakageApplicationTest.php`.

**Checkpoint**: an organisation manages its own roles. Nobody can give, or take away, more than they hold.

---

## Phase 7: User Story 5 — the super admin decides how people sign in (P2)

**Goal**: three levels, two switchable methods, sessions that remember how they signed in, and tested mail (E7; FR-933…FR-948; S, M).
**Independent test**: sign in under each combination of switches, minimums, organisations and authenticators, with a local mailbox.

### Tests

- [X] T950 [P] [US5] Write `tests/Feature/SignInLevelsTest.php` (SC-908, SC-910, S2–S6): contract S5's whole table as a data
  provider, for one and two organisations, for a super admin with a raised minimum, and for a missing settings row. It replaces
  `MultiFactorRequirementTest.php`, whose cases it lists as kept or replaced.
- [X] T951 [P] [US5] Write `tests/Feature/SignInSessionTest.php` (SC-911, S8–S10, D-PF-76, D-PF-77):
  - a raised minimum signs out a password session and a remembered browser on their next page and update (419), and returns them to
    their address after sign-in;
  - other browsers that already meet it stay signed in;
  - a remembered browser that passed a code is not asked again;
  - lowering a minimum, or switching a method off, signs nobody out;
  - a person who must set up reaches only set-up, logout and the language switch;
  - a cookie of another person, or from before a password change, counts for nothing.
- [X] T952 [P] [US5] Write `tests/Feature/SecurityMailTest.php` (SC-909, SC-912, S7, M1–M5, D-PF-78, D-PF-79), with mail faked:
  - a code works once and expires after 10 minutes, the third request in a minute is refused, and a wrong code counts towards the
    lock;
  - a failing mail server shows the message, offers the authenticator if there is one, and logs no address or code;
  - a mailer leading to `log`, directly or through `failover`, is refused;
  - the mail test: five wrong answers end it, the right one confirms, and changed settings need a new test before switching on again;
  - the source holds no other mail: no `Mail::`, `Mailable`, or notification by mail outside `SecurityCode`;
  - a stored authenticator cannot be overwritten while its method is off (S11).

### Implementation

- [X] T953 [US5] Write `app/Services/SignInSecurity.php`, `SignInStamp.php` and `app/Http/Middleware/RequireSignInLevel.php`
  (D-PF-75, D-PF-76). The middleware replaces `RequireMultiFactorForPrivileged.php`, which is removed, in
  `AdminPanelProvider.php`. `UserFactory` stops setting an authenticator by default and gains `withAuthenticator()`.
- [X] T954 [US5] Write `app/Filament/Auth/AppMethod.php`, `EmailCodeMethod.php` and `app/Notifications/SecurityCode.php`
  (D-PF-78). Register both, the authenticator first. `app/Filament/Auth/Login.php` writes the stamp, and does not count a mail
  failure as a wrong code. Make T950 and T951 green.
- [X] T955 [US5] Write `app/Services/MailTest.php` and `app/Filament/Pages/SystemSecurity.php` (FR-939, FR-940, FR-943, S12): the two
  switches, the affected organisations and the password prompt, the test, the super admin minimum and its notice. Write
  `app/Console/Commands/MfaMethod.php` and the `Makefile` target `mfa-method` (FR-946, S13). Make T952 green.
- [X] T956 [US5] Write `app/Filament/Pages/Security.php` (FR-934, FR-944), and add the platform minimum to the Organisations screen
  (FR-913), with "members need an authenticator" while email codes are off. Cases go in `tests/Feature/SecurityPagesTest.php`: an own
  choice below the platform's is refused, also when forged, and every change is audited.
- [X] T957 [US5] Write `app/Filament/Auth/MySignInSecurity.php` as the panel's profile page, with the slug `my-sign-in-security`
  (FR-945, EC-1, S14). Cases go in `tests/Feature/MySignInSecurityTest.php`: set up, recovery codes, removal refused while needed and
  when forged, and a password change that needs the current one, signs out other browsers and is audited.
- [X] T958 [US5] Amend `SignInThrottleTest.php`, `SignInAuditTest.php` and `MfaResetCommandTest.php` for one panel and the new
  methods. Extend the audit and log scan of `SignInAuditTest.php` to every code, secret and address of this phase (SC-912, N1).

**Checkpoint**: sign-in follows the settings, and a switch needs no restart. InjazEdu signs in with a password only.

---

## Phase 8: User Story 7 — moderation carries on, and the release can be undone (P2)

**Goal**: no change in moderation, and a proven way back (E9; FR-952…FR-955; C-1, C-2).
**Independent test**: the figure snapshot before and after `0016`, the full suites, and the round trip of T903.

- [X] T959 [P] [US7] Write `tests/platform/test_figure_snapshot_0016.py` (SC-914), as `test_figure_snapshot_0015.py`: seed at `0015`,
  upgrade to `0016`, and compare.
- [X] T960 [P] [US7] Write `tests/platform/test_moderation_ignores_access.py` (FR-932, N1): no file under `app/` outside
  `app/scripts/tenancy.py` reads `features`, `tenant_features`, the security tables or `tenant_roles`. Switching the feature off in
  the database leaves ingestion, incident opening and alert delivery unchanged.

**Checkpoint**: moderation is proven unchanged, and `0016` goes down and up.

---

## Phase 9: User Story 6 — the super admin switches a feature on or off (P3)

**Goal**: the Features screen (E6; FR-931, FR-932; F).
**Independent test**: switch "Telegram moderation screens" off for the system, then for InjazEdu alone.

- [X] T961 [US6] Write `tests/Feature/FeaturesPageTest.php` (SC-913, F1–F3): off for the system wins; the group disappears, and its
  addresses and updates are refused on the next request; the confirmation says that the bot continues; other organisations show "not
  available yet" and refuse a forged switch; each switch is audited.
- [X] T962 [US6] Write `app/Services/FeatureService.php` and `app/Filament/Pages/Features.php`. Make T961 green.

**Checkpoint**: every story is complete.

---

## Phase 10: Polish, verification and operator steps

- [X] T963 [P] Write `tests/Feature/PanelQueryBudgetTest.php`: no index screen needs more than six queries above T901's baseline, and
  the number does not grow with rows.
- [X] T964 [P] Check the documents (FR-950, FR-956): every clause in the spec's "Provenance" has its dated note. Update the status lines in
  `docs/plan/platform/intelligence-platform-master-plan.md`, `multi-tenant-architecture.md` and the side plan. Update `CLAUDE.md`'s
  PF-M3.1 block and shorten PF-M3's notes that `0016` replaced.
- [X] T965 Run `make check` until it is green. Fix causes, not tests, except FR-953's amendments. Confirm that nothing under
  `tests/platform/` was skipped. List each amended test in `research.md` §4 with the clause that changed it.
- [X] T966 *(agent, development; done 2026-12-23: the operator ran the browser steps and reports all passed: see research.md §4)* Run the development smoke (quickstart §0–§1, all 17 steps) and write the evidence table in
  `research.md` §4: SC-901…SC-916 and A1–A18, each with the test or step that proves it. SC-910 and SC-916 also need T969.
- [X] T967 *(operator; done 2026-12-23: see research.md §4)* Tell the moderation team (O3, quickstart §2): one panel, old links work, sign-in does not change, refresh open
  pages, and Users and Model profiles are now the super admin's.
- [X] T968 *(operator; done 2026-12-23: see research.md §4)* Commit, open the PR, merge, and deploy PF-M3 and PF-M3.1 together with `scripts/prod/deploy.sh` (O4,
  quickstart §3).
- [X] T969 *(operator; done 2026-12-23: see research.md §4)* Right after the deploy (O5): run `app:super-admin` and `app:tenant-owner` for your account, then quickstart §3's
  checks and A1–A12. Record the results in `research.md` §4.
- [ ] T970 *(operator, any later day)* Switch on email codes in production (O2, quickstart §3), and consider raising the super admin
  minimum, which closes ISS-25.

---

## Dependencies

- **Phase 1 → Phase 2 → every story.** T901 comes before any change. Within Phase 2, T908, T909, T911 and T912 land together, because
  `role_id` is required and the old screen's table is no longer read. T913 can be written before them.
- **US1 (Phase 3) blocks every later story:** all their screens live in the one panel.
- **US2 (Phase 4) blocks US3, US4, US5 and US6:** their screens need `OrganisationAccess` and join T927's list.
- **US3 (Phase 5):** T939 (audit) comes first, because US4, US5 and US6 write its events.
- **US4 (Phase 6)** needs US3's T939 and T943.
- **US5 (Phase 7)** needs T902 for mail, and T941 for T956.
- **US7 (Phase 8)** needs only Phase 2.
- **US6 (Phase 9)** needs US2 and T939.
- **Phase 10** follows every story. T967 → T968 → T969 → T970.
- **Every new screen** adds its lines to `AccessWalkTest.php`'s list in its own task. The walk fails otherwise.

## Parallel examples

- Phase 2: T903–T906 are separate files, and T902 runs beside them.
- US1: T915–T918. US2: T925 and T926. US3: T935–T938. US4: T944–T946. US5: T950–T952.
- US7 can run beside any story after Phase 2.

## Implementation strategy

1. **MVP:** Phases 1–3, one panel with every old link working. It is a checkpoint, not a release.
2. **The first protected state:** Phases 4 and 5. Stories 1, 2 and 3 are never released apart (spec, Dependencies).
3. **The organisation's own control:** Phases 6 and 7.
4. **Proof and the last switch:** Phases 8 and 9.
5. **Then** Phase 10: `make check`, the smoke, the team notice, and one deploy with PF-M3.
