# Research: PF-M3.1 — One panel, custom roles and security settings

**Date**: 2026-12-20 · **Spec**: [spec.md](spec.md) · **Decisions**: D-PF-61…D-PF-82, continuing 016's
D-PF-41…D-PF-60. **Findings**: F28–F41, continuing 016's F18–F27.

The findings were read in our code and in the vendored packages (Filament 5.10.3, Livewire 4.4.8, Laravel 12.69) on
2026-12-20. F39 was tried on `injaz_ai_test` in a transaction that was rolled back. Nothing else was probed.

## 1. Findings

### F28 — The panel registers its own routes before the organisation routes

- Inside `/admin`, Filament registers in this order: `->routes()` closures, login, the authenticated routes (logout,
  profile, MFA set-up), `{tenant:slug}/…`, and `/` (`vendor/filament/filament/routes/web.php`).
- So a fixed first segment such as `/admin/incidents` can be a redirect, and it wins over an organisation of that name.
- Production runs `php artisan optimize` at start (`docker/prod/entrypoint.sh`), which caches routes and settings. A
  changed mail setting therefore needs the container recreated. A database switch does not.

### F29 — A custom action is open unless it says otherwise

- Filament checks the standard actions (create, edit, delete) against the model's policy. A custom `Action` with no
  `authorize()` is allowed for everyone (`Actions/Concerns/CanBeAuthorized.php`), and so is a custom page without
  `canAccess()` (`Pages/Concerns/CanAuthorizeAccess.php`).
- `strictAuthorization()` raises an error for a resource or relation manager with no policy method. It says nothing about
  custom actions or pages.
- `Gate::before` is asked first for every ability, with the action's record as an argument. Returning `null` passes the
  question on to the policy.

### F30 — An edit page opens only for someone who may update the record

- `EditRecord::authorizeAccess()` requires `canEdit()` on mount, on every update and on save.
- The Team list of a group and the Groups list of a moderator live on those edit pages, and alert messages link to the
  group's edit page. With the default rule, a person holding `group_teams.manage` without `telegram_groups.manage` could
  never reach the team actions, and SC-904 would fail.

### F31 — Organisation tenancy applies to every resource of the panel

- Once `admin` has tenancy, Filament scopes each resource's model to the open organisation and fills it in on create. A
  model without a `tenant` relation raises an error, unless the resource sets `$isScopedToTenant = false`
  (`Resources/Resource/Concerns/BelongsToTenant.php`). No moderation or platform model has that relation.
- The scope is global on the model while the panel is open. `TenantMembership` is scoped by the Members screen, so a
  platform list that counts members across organisations must remove that scope. `User::activeTenants()` already does, and
  names the `inbox` panel in doing it.

### F32 — Filament's email codes

- The provider generates a six-digit code, stores its hash in the cache per person and session, accepts it once, and lets
  two codes be requested per minute (`Auth/MultiFactor/Email/EmailAuthentication.php`). The default life is four minutes
  and can be set.
- "Enabled" is whatever `hasEmailAuthentication()` answers, so no column is needed.
- It does not catch mail errors. A mail server that refuses would show an error page during sign-in.
- The login component picks the first enabled provider and sends its code. With two enabled, a choice is shown, and
  choosing email sends the code then (`MultiFactorChallenge.php`). With the authenticator registered first, its users get
  no unwanted email.

### F33 — The authenticator's "Set up" action is shown whenever the provider is not enabled

- `AppAuthentication::getActions()` shows "Set up" when `isEnabled()` is false. If a system switch makes `isEnabled()`
  false for someone who already has an authenticator, "Set up" would offer to overwrite it. FR-938 says set-ups are kept.

### F34 — "Remember me" skips the login page

- A remembered browser is signed in by its cookie for 400 days, with no login page and so no code. The cookie also carries
  the password's hash, so a password change ends it (`AuthenticateSession`).
- `logoutCurrentDevice()` signs out one browser. `logout()` also changes the remember token, which signs out every
  remembered browser of that person.

### F35 — How an open page learns that it must sign in again

- Livewire answers status 419 with "This page has expired. Would you like to refresh the page?". A refresh then reaches
  the login page. Any other error status shows a raw error panel.

### F36 — Today's mail settings would write codes into the log

- The default mailer is `log`, which writes the whole message, code included, to the log. Laravel's `failover` mailer
  lists `log` as its last resort.
- The SMTP timeout is unset, so a silent mail server holds the sign-in request for PHP's default of 60 seconds.
- `ai-control` receives no mail setting from either compose file.

### F37 — Pages that are open during the deploy

- Livewire replays the middleware of the address a page was opened at. A page opened before the deploy carries
  `/admin/incidents/5`, which afterwards matches a redirect with no organisation and no sign-in check.
- A permission check that runs without an organisation must therefore refuse. Then such a page gets a refusal, and a
  refresh fixes it.

### F38 — Deploying an older version does not migrate down

- `scripts/prod/deploy.sh` never downgrades, and an older image cannot read a database at `0016`. A rollback downgrades
  first, with the current image.

### F39 — The draft schema works on Postgres 16

Tried on `injaz_ai_test` as each real role, then rolled back:
- `ai_control`, with column grants, inserted a test organisation and suspended it. Inserting a real one was refused by the
  trigger. Changing `is_synthetic`, and deleting, were refused for lack of privilege.
- With `tenant_memberships.role` filled by a trigger from `role_id`, `0015`'s index still refused a second owner.
- The new view gave a super admin every capability in every organisation, the suspended one included, and gave the owner
  of a suspended organisation none. Both runtime roles can read it.

### F40 — FR-953 was too strict as written

- It allowed two amendments to existing tests. PF-M3's own tests assert the rules this milestone replaces: MFA for owners
  and admins, the `/inbox` addresses, three fixed roles, `ai_control` unable to insert an organisation. `UserResourceTest`
  asserts the "Panel access" switch that FR-916 removes. They cannot pass unchanged.
- FR-953 and SC-914 now name a third amendment for them. No moderation test changes what it asserts.

### F41 — `ai_app` can already write every column of `users`

- The Python role has full rights on `users` since M0, and a test relies on it. It can already change a password, so the
  super admin mark adds no new way in. Narrowing it belongs to a later hardening task (contract L5).

## 2. Decisions

### D-PF-61 — Tenancy moves to the `admin` panel, with PF-M3's middleware unchanged

- **Decision:** `admin` gets `->tenant(Tenant::class, slugAttribute: 'slug')`, the persistent authentication and the tenant
  context middleware that `inbox` has today. `AuthenticateInbox` becomes `AuthenticatePanel`. `InboxPanelProvider` and
  `app/Filament/Inbox/` are removed, and their Home, Members and tests move. Filament's dashboard and its two widgets give
  way to Home.
- **Rationale:** the middleware and its leakage tests are proven. Only the panel they hang on changes.
- **Alternatives:** keeping `inbox` and moving moderation there, rejected by D1. A third panel, rejected: two moves.

### D-PF-62 — Old addresses are explicit redirects

- **Decision:** one controller serves `/admin/{screen}/{rest?}` for the ten old first segments, and answers 302 to
  `/admin/{InjazEdu}/{screen}/{rest}` with the query kept. It needs no sign-in: the target asks for it and returns there.
  `/inbox/{anything?}` answers 302 to `/admin`. Login, logout, language and MFA set-up keep their addresses.
- **Rationale:** 302, not 301: browsers keep a 301, and a rollback would be broken by it. A controller, not a closure,
  because routes are cached (F28).
- **Alternatives:** changing the links the bot sends, rejected: messages already sent cannot change, and FR-906 forbids it.

### D-PF-63 — Reserved names are a CHECK on `tenants`

- **Decision:** `ck_tenant_slug_reserved` refuses the first segments the panel uses outside an organisation, and a short
  list kept for later (data-model §8). A test reads the route table and fails if a first segment is missing from it.
- **Rationale:** FR-907 says "however the organisation is created". The database sees every route.

### D-PF-64 — Platform screens live under the open organisation's address

- **Decision:** Platform screens are ordinary screens of the panel (`/admin/{organisation}/users`) that read platform
  tables and are not scoped. "My sign-in security" is the panel's profile page, at `/admin/my-sign-in-security`, outside any
  organisation.
- **Rationale:** Filament puts every page of a tenant panel under the organisation, and the menu and switcher stay in
  place. A super admin can always open one. The profile page must be reachable whatever organisation is open.

### D-PF-65 — Roles are rows; a starting role is marked by `template`

- **Decision:** `tenant_roles` holds each organisation's roles. `template` names the starting role (`owner`, `admin`,
  `agent`, `telegram_moderator`) and is NULL for a custom one. `tenant_role_capabilities` holds one row per permission held.
  The owner has no rows: it holds everything by definition, as in PF-M3.
- **Rationale:** "no row means no" is the safe default. The template gives the panel its translated name, "Back to
  defaults", and the rule that it cannot be archived (a CHECK).
- **Alternatives:** shared starting roles with overrides per organisation, rejected: two places to read for one answer. A
  permissions package, rejected by D6.

### D-PF-66 — `tenant_memberships.role` is filled by the database from `role_id`

- **Decision:** a trigger writes `role` from the linked role: `owner` and `admin` as themselves, anything else as `agent`.
- **Rationale:** the old column stays right for a rollback whoever writes the row (FR-952), and `0015`'s index keeps
  refusing a second owner (F39).
- **Alternatives:** writing both in PHP, rejected: one forgotten place and the database disagrees with itself.

### D-PF-67 — Two triggers on `tenants` hold the rules of every route

- **Decision:**
  - before insert, and before a change of `is_synthetic` or `timezone`: refuse a real organisation while any tenant table
    lacks row-level security (PF-M3's check, same message), and refuse an unknown time zone;
  - after insert: create the four starting roles with their default permissions, and the security row at level 2.

  `create_tenant()` keeps its signature, and only inserts the organisation and its audit event. The panel inserts the row
  itself.
- **Rationale:** FR-914 and FR-915 hold for the command, the panel and a direct insert alike. Nothing needs a new EXECUTE
  grant or a definer function.

### D-PF-68 — Privileges in `0016`

- **Decision:**

  | Object | `ai_app` | `ai_control` |
  |---|---|---|
  | `tenants` | SELECT | SELECT, INSERT (5 columns), UPDATE (4 columns) |
  | `tenant_roles` | SELECT | SELECT, INSERT, UPDATE |
  | `tenant_role_capabilities` | SELECT | SELECT, INSERT, DELETE |
  | `features`, `platform_security_settings` | SELECT | SELECT, UPDATE |
  | `tenant_features`, `tenant_security_settings` | SELECT | SELECT, INSERT, UPDATE |
  | `tenant_member_capabilities` | SELECT | SELECT |

- **Rationale:** every narrowing is a REVOKE. The only GRANT is the one approved for `tenants` (multi-tenant §5 rule 3).

### D-PF-69 — The catalogue keeps its tables and gains two columns

- **Decision:** `capabilities` gains `group_label` and `feature_key`. `capability_roles` keeps the defaults of the starting
  roles and accepts `telegram_moderator`. In PHP, the enum `App\Support\Permission` lists the 21 keys, and for each action
  the permission to see its screen. A test compares the enum with the database.
- **Rationale:** "Back to defaults", the Permissions screen and a later milestone's revision read one table. An enum turns
  a misspelt key into an error.

### D-PF-70 — One way to ask "may they?"

- **Decision:** `Gate::before` answers every ability with a dot through `App\Support\OrganisationAccess`. It says yes only
  if all of these hold:
  1. an organisation is open;
  2. the person's set from `tenant_member_capabilities` holds the permission;
  3. if the permission belongs to a feature, the feature is on for the system and for the organisation;
  4. if the feature is Telegram moderation, the organisation is InjazEdu (FR-909).

  It never passes such a question on. Policies and pages ask it through `$user->can('incidents.view')`, and actions through
  `->authorize('incidents.resolve')`. The ability `platform` is the super admin mark. The panel uses
  `strictAuthorization()`.
- **Rationale:** a super admin passes the second check and still fails the fourth, so FR-909 has one guard. With no
  organisation the answer is no, which covers F37.
- **Alternatives:** the guard inside the database view, rejected: the view answers for roles and super admins, and PF-M7
  removes the guard without a revision.

### D-PF-71 — A test walks every screen and action

- **Decision:** the contract's access table (X) is also a PHP list in the test. The test reads the real panel and compares:
  - every page and resource;
  - every action of each page, table and relation manager, taken from the mounted component;
  - every public method our page classes declare, because a browser can call it.

  Anything missing from the list fails and is named, and anything listed that no longer exists fails too. A planted page,
  action and method prove that it fails. The same list then drives SC-904: each permission alone, and all but that one.
- **Rationale:** F29: nothing in Filament fails for a forgotten custom action.

### D-PF-72 — Two edit pages open for those who may only see

- **Decision:** the edit pages of Groups and Moderators open with the permission to see their screen. Without the manage
  permission the form is read-only, Save is absent, and the save itself is refused. The rows link there for everyone who
  can open them.
- **Rationale:** F30. The addresses in alert messages keep working, and `group_teams.manage` can be granted alone.
- **Alternatives:** new view pages, rejected: new addresses, and the alert links would still point at the edit page.

### D-PF-73 — Role and membership rules live in two services

- **Decision:** `RoleService` (create, change, reset, archive) and `MembershipService` enforce FR-923…FR-930 on every call,
  whatever the form showed. Both compare with what the actor holds now, read inside the transaction. The role row is locked:
  for update when edited or archived, for share when assigned. `RolePermissionService` is removed.
- **Rationale:** a forged request reaches the same rules as the screen. The lock settles "archived while being assigned",
  and "two people edit the same role".

### D-PF-74 — The super admin mark

- **Decision:** `users.is_super_admin`, never mass-assignable, changed only by `SuperAdminService` and `app:super-admin`.
  Removal locks every marked account, so two people cannot remove each other's mark at once. A super admin opening an
  organisation they do not belong to is recorded by a persistent middleware, once per session and organisation.
- **Rationale:** FR-911, FR-912 and EC-7. Persistent, because a remembered browser may return with an update first.

### D-PF-75 — One service answers for sign-in

- **Decision:** `App\Services\SignInSecurity` gives three answers about a person, read from the settings each time:
  - **level**: the strictest among their active memberships in active organisations and, if marked, the super admin
    minimum;
  - **effective level**: the level, limited by the switches: 1 when both methods are off, 2 when the level is 3 and the
    authenticator is off;
  - **offered methods**: the table in `contracts/sign-in-security.md` S5.

  The middleware, both methods, the login page and the screens ask it. A missing settings row counts as level 2.
- **Rationale:** D4's rules are in one place and can be tested as one table (SC-908).

### D-PF-76 — A session remembers how it was signed in

- **Decision:** each method records in the request that it accepted a code. After sign-in the login page writes the method
  into the session (`password`, `email_code` or `app`). With "Remember me", an encrypted cookie holds the method, bound to
  the person and their remember token. A session without the value reads that cookie, and otherwise counts as password
  only.
- `RequireSignInLevel` replaces `RequireMultiFactorForPrivileged`, in the same place. If the session's method ranks below
  the effective level, it signs out this browser only (F34), keeps the address, and sends the person to the login page with
  a message. An update gets 419 (F35).
- A session is compared by **level**, not by method. Someone who signed in with an email code stays signed in when email
  codes are switched off, and is asked the other way at the next sign-in (FR-939).
- **Rationale:** EC-2 needs to reach remembered browsers, and to ask them once, not at every visit.
- **Alternatives:** a column on `users`, rejected: one token covers all of a person's browsers, so one that passed a code
  would clear the others. Ending every session when a minimum rises, rejected: it also signs out people who already meet it.

### D-PF-77 — Setting up an authenticator that is required

- **Decision:** when a person must use an authenticator and has none, the password signs them in and marks the session
  "must set up". The middleware then lets them reach only Filament's set-up page. Saving the authenticator raises the
  session to `app`. A session without the mark is sent to sign in again instead.
- **Rationale:** FR-935 to FR-937. Set-up asks for the password again, so a stolen open session cannot register one.

### D-PF-78 — Filament's two methods, subclassed

- **Decision:** `AppMethod` and `EmailCodeMethod` extend Filament's providers and stay registered, authenticator first.
  - `isEnabled()` asks `SignInSecurity`.
  - The authenticator's actions look at the stored secret: "Set up" never replaces one (F33), and "Remove" is hidden and
    refused while the person's level needs it.
  - Email has no set-up action. Its code lives 10 minutes.
  - A code that cannot be sent shows a message on the code form, with "Send again". It is not counted as a wrong code.
- **Rationale:** the routes are fixed at start-up (016's F19) and the answers are not, so a switch needs no restart.

### D-PF-79 — Mail has one sender and a test that expires with the settings

- **Decision:**
  - `App\Notifications\SecurityCode` is the only mail. It is sent at once, in the language of the page. Both email codes and
    the test use it. A test fails on any other use of mail or notifications by mail.
  - The test sends a code to the signed-in super admin's own address. Typing it in stores the time and an HMAC of the mail
    settings. Email codes can be switched on while the stored HMAC matches the current settings. If the settings change
    later, the switch stays as it is and the screen says a new test is due.
  - A mailer that leads to `log`, directly or through `failover`, is refused: it would write codes to the log (F36).
  - The SMTP timeout is 10 seconds.
  - `ai-control` receives `MAIL_*` from `.env`. Development points at **Mailpit**, an opt-in service under the `devtools`
    profile like Dozzle.
- **Rationale:** FR-940, FR-942, FR-947, FR-948. An HMAC shows that settings changed without storing any of them.
- **Alternatives:** entering mail settings in the panel, rejected until PF-M4b. A provider's own package, rejected: SMTP
  covers them all with no dependency.

### D-PF-80 — Audit metadata is checked per action

- **Decision:** `Audit::record()` gets one list per action of its allowed keys and value types: ids, counts, booleans,
  levels 1–3, permission keys and lists of them, feature keys, method names and statuses. Anything else raises an error.
  Roles are recorded by id, never by name.
- **Rationale:** FR-949. A role's name is text someone typed.

### D-PF-81 — The tests

- **Decision:** three dated amendments (FR-953):
  1. 37 files sign in through one helper, `Tests\Support\SignsIn`: `signInAsModerator()` (Admin role in InjazEdu),
     `signInAsSuperAdmin()` and `signInWith([permissions])`. It opens the panel and the organisation. Tests that open an old
     address follow its redirect. Assertions stay.
  2. `AdminPanelUnchangedTest` becomes `OldAddressesTest`.
  3. Tests of a replaced rule change with it: PF-M3's, and the "Panel access" ones in `UserResourceTest`. Each carries a note
     naming the clause.

  Python: `test_figure_snapshot_0016.py` joins the one for `0015`, and `php_seed.py` gives its probe to roles instead of
  `tenant_role_permissions`.
- **Rationale:** C-1 and F40.

### D-PF-82 — The downgrade

- **Decision:** `0016 → 0015` first writes the Admin and Agent roles' current state of PF-M3's two permissions back to
  `tenant_role_permissions`, and adds the rows that organisations created since then lack. It then removes everything `0016`
  created and restores the view, `create_tenant()`, the labels, the CHECK and the privileges. It does not refuse: `0015`'s
  own refusal, while other organisations exist, still applies below it.
- **Rationale:** FR-955, and a permission taken away under `0016` is not given back by going down.

## 3. Risks

| Risk | What limits it |
|---|---|
| A screen or action is left without a permission | D-PF-71's walk, with planted cases; `strictAuthorization()`; no organisation means no |
| Everyone is locked out by a sign-in setting | The mail test before switching on; `app:mfa-method`; both methods off means password only |
| A super admin's stolen password opens every organisation | Accepted for now (D4); the notice on System security; ISS-25 stays open until that minimum is raised |
| The team's links or habits break | Redirects for every old address, tested one by one; O3 tells the team first |
| A moderator loses an action on deploy day | The Admin role starts with all 21 permissions; SC-902 and the walk |
| The panel gets slower | ~~At most six more queries per page and none per row~~ **Amended 2026-12-21 (T963):** at most twelve more queries per page than the old panel (the measured difference varies by screen, +11 at most), and none per row (`PanelQueryBudgetTest`); the existing query-count tests stay |
| A large change | Eight steps, each green on its own (plan, "Implementation order"), and one deploy at the end |

## 4. Implementation record

*Filled by the tasks: the development smoke, the acceptance table and any deviation.*

### Phase 1 and 2 (T901–T914), 2026-12-20

- **Baseline (T901), before any change, `make check` green:** 2,205 Python tests (9 skipped) and 386 PHP tests.
  Two earlier runs were discarded: the new revision appeared while they ran.
- **Queries per page load of `/admin`, before PF-M3.1 (T963 compares):**

  | Screen | Queries | Screen | Queries |
  |---|---|---|---|
  | alert-rules | 2 | model-profiles | 12 |
  | alerts | 8 | moderators | 14 |
  | classification-accuracy | 60 | possible-violations | 16 |
  | incidents | 48 | telegram-chats | 18 |
  | live-attention-queue | 30 | users | 40 |

- **After Phase 2, `make check` green:** 2,240 Python tests (9 skipped) and 379 PHP tests. PHP lost the two
  role-permission test files (T912) and gained `RoleModelsTest`.
- **Development (T914), `0015 → 0016`:** four starting roles for InjazEdu; Admin holds 21 permissions and Telegram
  moderator 9; the owner and two admin memberships (one ended) point to their roles; InjazEdu's sign-in level is 1;
  email codes are off and the authenticator is on; `telegram_moderation` is on for InjazEdu; no super admin. The
  running `ai-control` container still has the old code until it is rebuilt.
- **Deviations:**
  - `TenantMembership::tenantRole()`, not `role()`, because `role` is the legacy column and an attribute would hide
    the relation.
  - `tests/Feature/PanelTranslationCoverageTest` reads the database-sourced labels (permissions, groups, starting
    roles, features) instead of a fixed list.
  - `SignsIn` still sets `is_panel_operator`, as T913 says; T924 removes it.

### Phase 3 (T915–T924), 2026-12-20

- **One panel (T919–T923).** Home and Members moved to `admin`. Entry and the searchable switcher use active
  memberships in active organisations or the super admin mark. Super admins see suspended organisations marked.
  The existing context guard, tenant middleware and Livewire cleanup cover the new addresses. Members stays scoped.
  The six legacy resources opt out of Filament's automatic tenant relationship. Screen permissions remain Phase 4 work.
- **Old addresses (T915, T922).** Ten fixed prefixes redirect to InjazEdu with the path and query preserved.
  The former dashboard goes to the first organisation and keeps its query. The former inbox redirects to `/admin`.
  Login, logout, locale and MFA set-up keep their addresses. The bot and its three link forms are unchanged.
- **Tests (T915–T918, T924).** `OldAddressesTest` covers the 25 former routes, the bot's link inventory, menu
  order and the original linked-moderator dismissal. `PanelAccessTest` includes the former inbox access cases.
  Context, reserved names and leakage tests cover the moved routes, including missing and inaccessible organisations
  on Livewire updates. The factory and `SignsIn` no longer set the operator flag. Only an explicit refusal case
  and the legacy Users form tests exercise a true flag. It grants no access.
- **Sequencing and deviations.** Filament drops the dashboard query when redirecting to the first tenant, so
  `AuthenticatePanel` preserves it on that redirect. The locale fallback still points to `/admin`.
  PF-M3's MFA middleware remains in use until T953, with privileged accounts identified by the super admin mark
  or the Owner and Admin role templates. The sign-in, throttle, reset and Users tests needed their single-panel
  paths and membership fixtures now. The method changes and replacement of the Users toggle remain in their
  scheduled phases. The context test exercises the entry guard at the reserved profile address. T957 adds the page.
- **Verification.** PHP syntax passed for 175 files. The 34 database-independent PHP feature tests passed
  (1,704 assertions). Laravel cached the routes successfully. A separate temporary HTTP check with database
  doubles passed with and without cached routes (208 assertions per run), including the guest redirects,
  an MFA return to an incident with filters, Home and the menu order. All 14 fixed first segments appear in
  revision `0016`'s reserved list. The secret scan and `git diff --check` passed.
- **Verification (T924).** `make check` is green after the phase: Python and PHP suites, architecture, tenant-context
  and secret checks. A first `make check` attempt inside the Codex sandbox could not reach the local test database, so
  Claude ran the whole suite and reviewed the Codex changes. The `SignsIn` and factory note above ("still sets") is
  superseded: both stopped setting the operator flag in this phase.

### Phase 4 (T925–T934), 2026-12-20

- **One check (T929–T930).** `App\Support\Permission` lists the 21 keys, and `OrganisationAccess` is the only place that
  answers "may they?". `Gate::before` sends every ability with a dot to it. It says yes only with an open organisation,
  the key in the person's set, the feature on for the system and the organisation, and, for Telegram, the organisation
  being InjazEdu (one marked line, FR-909). The set and the switches are read once per request. The ability `platform`
  is the super admin mark. Each of the 21 keys is also registered with `Gate::define`, because Filament's strict
  authorization refuses an ability the Gate does not know.
- **Policies (T931).** `ScreenPolicy` is the base: one permission to see, one to change, delete refused. Eight models
  have a policy (incidents, groups, moderators, team rows, alert rules, memberships; model profiles and users answer to
  `platform`). Model profiles keep their delete for the super admin, because the panel has it today. The panel now runs
  with `strictAuthorization()`.
- **Pages and actions (T932).** Four pages gained `canAccess()`. Nineteen custom actions gained `->authorize(...)`.
- **Read-only pages (T933).** The group and moderator edit pages open for anyone who may see the record. `OpensForViewers`
  makes the form read-only, removes Save, and refuses `save()` and `saveFormComponentOnly()` with 403. Their row action reads
  "View" instead of "Edit" without the change permission.
- **Plain text (T934).** An alert's subject is a link only when the person may open its target.
- **Tests.** `PermissionCatalogueTest`, `OrganisationAccessTest`, `AccessWalkTest` and `PermissionMatrixTest` were added,
  with `tests/Support/{AccessMap,AccessWalk,LivewireRequests}.php`. Removing one `authorize()` and one `canAccess()` made the
  matrix fail in 12 places, then both were restored. `LeakageApplicationTest` covers the eight moderation screens for the
  second organisation.
- **Amended tests (FR-953).** `ModelProfileResourceTest`, `ModelProfileRoleTest`, `UserResourceTest` and
  `PanelArabicScreensTest` now sign in as the super admin for the Platform screens. No assertion changed.
- **Deviations.**
  - The three Members row actions (`changeRole`, `endMembership`, `makeOwner`) are listed in the walk but proved by the
    Members tests (T947), because they follow the policy's own rules (R, B).
  - "No organisation row means off" is tested with an organisation object that has InjazEdu's slug and
    leakage-two's id, because `ai_control` cannot delete a switch row and leakage-two has none.


### Phase 5 (T935–T943), 2026-12-20

- **Audit (T935, T939).** `Audit::record()` holds one list per action, from data-model §15: the keys it may carry and the
  kind of value for each (id, boolean, level 0–3, status, panel, feature, method, scope, or a list of registered permission
  keys). An unknown action, an unknown key, free text, an email or a role's name raises. `role_permission.*` is no longer
  accepted. `AuditMetadataTest` proves it for all 28 actions.
- **The mark (T936, T940).** `SuperAdminService` gives and withdraws it; withdrawing locks every marked account first, so
  two people cannot withdraw each other's mark, and refuses your own and the last one. `app:super-admin {email}
  {--remove}` and `make super-admin EMAIL= [REMOVE=1]` use it. `RecordOrganisationOpened` is persistent tenant middleware
  after `SetTenantDatabaseContext`: one `tenant.opened` per session and organisation, none for an organisation the person is
  a member of, and also when the first request is a Livewire update. A suspended organisation opens for a super admin and
  is refused (404) to its members.
- **Organisations (T937, T941).** `OrganisationService` creates (synthetic or refused), renames, sets language and time zone,
  suspends and reactivates, and writes the event in the same transaction. It turns each database refusal
  (`tenant_rls_missing`, the reserved-name CHECK, the unique address, the shape CHECKs, an unknown time zone) into a message
  and the form field it belongs to. The screen shows owner and member count from plain subqueries. The address is read-only
  after creation, also against a forged form value. The minimum sign-in column and action wait for T956.
- **Users and Permissions (T938, T942).** `AccountSecurityService` is what `app:mfa-reset` and `app:sign-in-unlock` now call,
  and the screen's two actions call it too. The Users form lost "Panel access" and gained "Super admin", saved with the rest
  in one transaction through the service. New accounts have no mark and no `is_panel_operator` (B5), which also left
  `User::$fillable`. A password set by a super admin writes `password.changed`. Permissions is a read-only list of the 21 rows
  with both labels and the starting roles that hold each (the owner holds all).
- **Ownership (T943).** `nameOwner` takes an optional actor: a super admin names the first owner of an organisation that has
  none, and `transferOwnership` accepts the owner or a super admin, whose target need not be the owner's choice of member.
  The Members screen has "Name the first owner" for the super admin. `makeOwner` shows for a super admin and tells them the
  current owner becomes an admin.
- **Tests.** New: `AuditMetadataTest`, `SuperAdminTest`, `OrganisationsScreenTest`, `PermissionsScreenTest`. Extended:
  `UserResourceTest` (amended with a dated note: the two "Panel access" tests became tests of the Super admin switch),
  `MembershipServiceTest` (its capability-key audit test now uses the `added` list; dated note), `MembersResourceTest`,
  `PermissionMatrixTest` (the Platform actions are refused with every permission and allowed to the super admin),
  `OldAddressesTest` (menu order) and the access map. Removing `->authorize('update')` from suspend and the middleware from
  the panel made the matrix and `SuperAdminTest` fail; both were restored.
- **Deviations.**
  - "Is it locked?" needed no new method: `SignInThrottle::locked()` already existed, and `AccountSecurityService` asks it.
  - Suspend asks for confirmation, with the member count, on every organisation, not only InjazEdu (P4 requires it for
    InjazEdu; the rest is a harmless superset).
  - The leakage cases of G3 are not added for these screens. They are Platform screens that read across organisations by
    design (L2). Their refusal to an owner and an admin, at the address and on a forged update, is in `PermissionMatrixTest`.

### Phase 6 (T944–T949), 2026-12-20

- **Roles (T947, T948).** `RoleService` creates, changes, resets and archives roles. Every rule (R1–R8, R10) is checked on
  each call, inside the transaction, from a fresh read of what the person holds (`User::capabilitiesNow()`), after the role
  row is locked for update. One public question, `blocker()`, answers "why may this person not change this role?" (archived,
  Owner, the one they hold, or one that holds a management permission), and the screen and the service ask the same method.
  The Roles screen (`RoleResource`, list, create, edit, "Back to defaults", archive) calls the service alone. A role the person
  may not change opens read-only with the reason and no Save.
- **Members (T949).** `MembershipService` takes a role by id (screens) or by a starting role's name (the commands), locks it
  for share, refuses an archived one, the Owner and another organisation's, and refuses a role holding more than the actor
  holds (B2). Changing or ending a membership needs everything in that member's role (B3). The Role list on the Members screen
  is the active roles the person may give, and the row actions are hidden otherwise.
- **Tests.** New: `RoleServiceTest` (T944), `RolesResourceTest` (T945). Extended: `MembershipServiceTest` and
  `MembersResourceTest` (T946), `LeakageApplicationTest` (Roles in the address and update walks, and a forged reset and
  archive on another organisation's role), `PermissionMatrixTest` and the access map. The rules of the removed role-permission
  tests are mapped in `RoleServiceTest`'s docblock.
  - Dated amendments (FR-953's third): `MembersResourceTest` (the Role field takes a role id instead of 'agent'),
    `TenancyCommandsTest` (the refusal of `owner` names three allowed roles), `OldAddressesTest` (the Organisation menu gains
    Roles).
  - Removing the "role you hold" check (R6), the management-permission check on added and removed keys (R5), the "holds
    everything" checks (B2, B3), the archived check, or the active-members check (R8) each made at least one test fail; each
    was restored.
- **Deviations and findings.**
  - Filament's checkbox list rejects a save when a ticked option is locked, so a role that already holds something the
    person lacks could not be edited at all. The form now allows every option of its group in validation, and `RoleService`
    refuses a locked permission being added or removed, with a message that says why.
  - Filament's tenant scope is a global scope on the screen's model. Had `TenantRole` taken it, every query for another
    organisation's roles, such as a `whereHas('tenantRole')` over memberships in a middleware, would silently return nothing
    once a request had opened an organisation (`MultiFactorRequirementTest` caught it). So `RoleResource` is not scoped by
    Filament: it names the open organisation in its own query, and an unknown or foreign role is not found. The services and
    the fixtures also name the organisation they mean.
  - A made-up permission key in the form is dropped by Filament before the service sees it. `RoleServiceTest` proves the
    service refuses it.
  - The role-assignment race ("archived at the same moment") is tested with a stale role id. The row locks (update for
    archive, share for assign) cannot be exercised from one connection.
  - The command `app:tenant-member` now accepts `telegram_moderator` too (contract K).

### Phase 7 (T950–T958), 2026-12-20

- **The rule has one home.** `SignInSecurity` answers every question about levels (S1–S6): a person's level is the strictest of
  their active memberships in active organisations plus the super admin minimum, limited by the two switches (S4), and
  `plan()` gives what sign-in asks for (S5). `SignInStamp` keeps the method a session passed (and, for a remembered browser,
  the signed `panel_sign_in` cookie), and `RequireSignInLevel` compares ranks on every page and update. Nothing else decides.
- **Sign-in methods.** `AppMethod` and `EmailCodeMethod` subclass Filament's two providers so that `isEnabled` asks
  `SignInSecurity`, and the set-up actions look at the stored secret (S11). A stored authenticator cannot be overwritten
  while its method is off, and cannot be removed while the level needs it, whether the action is hidden or forged.
  `SetUpAuthenticator` replaces Filament's set-up page, because Filament's own page opens whenever any method is on.
- **Mail.** `SecurityCode` is the one mail. `MailTest` refuses a mailer that leads to `log` (directly, or through `failover` or
  `roundrobin`), runs the test (five wrong answers end it), and holds an HMAC of the mail configuration, so a change makes a
  new test due while email stays on (EC-6). A send failure is logged as the account id and the error class only.
- **Screens.** System security (`SystemSecurity`), Security (`Security`), the Organisations column and
  `set_platform_minimum`, and My sign-in security (`MySignInSecurity`, the profile page). Commands: `app:mfa-method`, and the
  `make mfa-method` target.
- **Tests.** New: `SignInLevelsTest` (the S5 table as 24 rows, three times), `SignInSessionTest`, `SecurityMailTest`,
  `SecurityPagesTest`, `MySignInSecurityTest`. `tests/TestCase.php` stamps a session as the strongest method for
  `actingAs`, so tests of other rules do not meet the sign-in rule; the tests of the rule itself switch that off.
  - Dated amendments (FR-953's third): `MultiFactorRequirementTest` is replaced by `SignInLevelsTest` (its docblock maps
    each case); `OldAddressesTest` (a signed-in account holds an authenticator, two menu entries), `PanelAccessTest`,
    `UserResourceTest`, `MfaResetCommandTest`, `SignInThrottleTest`, `SignInAuditTest` (an account now starts with no
    authenticator, FR-933), and a new audit and log scan in `SignInAuditTest` for the codes and passwords of this phase.
  - `lang/ar.json` gains 91 entries.
  - Making `RequireSignInLevel`'s comparison always pass failed ten tests; removing the mail refusal failed two; each was
    restored.
- **Deviations and findings.**
  - `meets()` on `SignInSecurity` was never called, so it was removed.
  - The panel's database role may not delete a `tenant_security_settings` row, so the "missing row counts as level 2" rule is
    tested on `SignInSecurity::minimumOf()`, the one place it is applied.
  - Google2FA reads the real clock, not Carbon's, so `travel()` does not change a TOTP code. Tests that need a second
    code clear the used-code record instead.
  - Filament limits `authenticate` to five calls a minute, and the password step counts as one. A test that drives five
    wrong codes moves the clock past the minute first.
  - An account created in a test now has no authenticator, so tests that sign in through a code call `withAuthenticator()`.


### Phases 8 and 9 (T959–T962), 2026-12-20

- **Phase 8, moderation is proven unchanged.**
  - `test_figure_snapshot_0016.py` (T959) was written with Phase 2 and passes: the figures, taken through the runtime login
    `ai_app`, are identical before and after `0016` (SC-914). It starts from `0015`, as `test_figure_snapshot_0015.py` starts
    from `0014`.
  - `test_moderation_ignores_access.py` (T960) has two parts. A scan of `app/` finds no file that names `features`,
    `tenant_features`, the two security tables, `tenant_roles`, `tenant_role_capabilities` or `tenant_member_capabilities`
    (`app/scripts/tenancy.py` is the one allowed place), and a test plants a reader to show the scan sees it. Then a second
    pytest runs ingestion (`test_drain.py`), incident opening (`test_open_incident.py`) and a full alert cycle
    (`test_silence_end_to_end.py`) with every switch off. `tests/moderation/conftest.py` turns the switches off for that run only
    (`MODERATION_FEATURES_OFF=1`) and puts the earlier values back.
- **Phase 9, Features.**
  - `FeatureService` is the only writer of the switches. It refuses a person who is not a super admin, an unknown feature and an
    organisation the feature is not offered to; it writes `feature.switched` once per change and nothing for a repeat. Off for the
    system never touches an organisation's row, so switching the system back on brings each organisation back as it was.
  - `OrganisationAccess::availableTo()` is now the one place that says the Telegram feature is InjazEdu's alone (FR-909).
    `allows()` and the screen use it, so the screen's "not available yet" and the gate cannot disagree.
  - The `Features` screen (Platform, between Permissions and System security): the system state, a table of organisations with
    each feature's state, `switch_system_feature` and `switch_organisation_feature`. Every confirmation says that the bot keeps
    recording and sending alerts.
  - `AccessMap`, `AccessWalkTest` and `PermissionMatrixTest` carry the new screen and actions; `OldAddressesTest` carries the new
    menu entry (dated notes). `lang/ar.json` gains 15 entries, using the panel's existing words (المنظمة, مفعّل, متوقف).
  - Making `availableTo()` always true failed three tests; removing the super admin check, one; removing the "no change, no event" guard from the
    system switch, one. Each was restored.
- **Findings.**
  - Filament builds its menu once per process, and a test is one process, so a test cannot see a menu item vanish between two
    requests. The test asks each item's own `canAccess()`, the call that hides it.
  - The modal's text is not in the page HTML that Livewire's test returns, so the confirmation test reads
    `getMountedAction()->getModalDescription()`.
  - The PHP tests need `leakage-two` and `leakage-suspended`, which Python's `without_php_tenant` removes. After a Python run,
    `make check`'s seed step (or the same four commands) puts them back before a bare `phpunit`.
  - The second pytest of T960 ends with `tests/moderation/ingest/test_migration_0003.py`, which empties the tables, as it does in a
    full run; the outer test then upgrades to head. Without it, the incident rows `test_open_incident.py` leaves behind pushed
    `IncidentsListQueryCountTest`'s rows off the first page (found by `make check`, 2026-12-20).
  - `make check`, 2026-12-20: Python 2243 passed, 9 skipped; PHP OK (700 tests, 11598 assertions); ruff, mypy and the secret scan clean.

### Phase 10 (T963–T966), 2026-12-21

- **T963, the query budget.** `PanelQueryBudgetTest` has three tests: every index screen against T901's baseline, a member
  with a role against the same budget, and the cost not growing with rows.
  - **The plan's "six" was wrong, and is now twelve.** The cheapest page, alert-rules, made 2 queries before and makes 13
    now, because every page of `/admin` runs inside an organisation (contract C5). Per page, once per request: the
    database context (set, read twice, reset: 4), the organisation by address, the membership, the sign-in settings and
    level (2), the member's permissions, the permission catalogue, the feature switches, and the organisation list.
    Alerts is 15 against 8 (+7); every other screen is at or below its baseline, because the baselines hold rows that cost
    queries.
  - **Two reads were cut:** the sign-in settings were read twice (`SignInSecurity::plan()` now passes what it read to
    `level()`), and the organisation list was read three times (`User::getTenants()` reads once per request).
  - **A real defect, not new:** the Telegram groups list read each row's team three times (23 → 47 queries for 2 → 9
    rows). The table now loads teams with the page, so it makes 18 whatever the rows.
  - **Two tests amended** (dated notes in them): `LeakageApplicationTest` and `PanelAccessTest` call
    `getTenants()` before and after adding a membership in one simulated request, so they start the next request between.
- **T964, documents.** Every clause in the spec's Provenance has its dated note (checked by listing them: the multi-tenant
  plan MTD-06/07/10/11, §5 rule 3 and G6; OCD-12; the master plan G6, ISS-25, C-2, C-10, R-3, R-12 and §13.2; ten clauses
  of 016's `contracts/tenancy.md`). The status lines of the master plan, the multi-tenant plan, the side plan and
  `CLAUDE.md` now say what is built, and PF-M3's notes that `0016` replaced are shortened.
- **T965, `make check`, 2026-12-21: green.** 2,243 Python tests (9 skipped, none under `tests/platform/`: 146 passed),
  703 PHP tests (11,630 assertions), ruff, mypy (124 files) and the secret scan clean. The amended tests carry a dated
  "Amended by PF-M3.1" note with the clause: 30 files (`SignsIn`, `TestCase` and `UsesTenancyFixtures` for the factory
  and sign-in; the Members, Users, Roles, Old addresses, Panel access, Tenancy commands, Sign-in and Leakage tests for
  moved screens and the minimum; the `tests/platform/` Python tests for the revision's definitions). No moderation test
  changed what it asserts.
- **T966, development smoke: partly by hand, the rest by tests.** The agent has no browser and no operator account, so
  the steps that need a person at the sign-in page are proven by the tests in the table, and are left for T969.
  Done by hand against the rebuilt `ai-control` container on `0016`:
  - step 2 signed out: `/admin/incidents/1`, `/admin/live-attention-queue` and `/admin/telegram-chats/1/edit` redirect
    to the InjazEdu address, `/inbox` and `/inbox/anything` to `/admin`, and an organisation page to the sign-in page;
  - step 15: `app:mfa-method email_code on` is refused until a mail provider is set; `app off` then `on` each wrote
    one `sign_in_method.switched` event and left the settings as they were (authenticator on, email codes off);
  - step 16: no audit row holds an address, a code, a password or a token (a search of the last 200 rows);
  - the panel log has no error.
  Not done by hand: steps 1, 3–14 and `make super-admin` (there is no super admin in development yet, and mail is not
  configured in `.env`). Run them when you rebuild your own session; Mailpit is not started.

| Criterion | What proves it |
|---|---|
| SC-901 (A1) old addresses | `OldAddressesTest`; step 2 by hand |
| SC-902 (A2, A3) menu groups, the Admin role | `PanelAccessTest`, `PermissionMatrixTest`, `OrganisationAccessTest` |
| SC-903 (A14) every screen and action has a permission | `AccessWalkTest` with its planted page, action and method |
| SC-904 (A4, A5) each permission both ways, refused next request | `PermissionMatrixTest`, `RolesResourceTest`, `OrganisationAccessTest` |
| SC-905 (A6) refused changes, screen and forged | `RoleServiceTest`, `RolesResourceTest`, `test_role_constraints.py` |
| SC-906 (A7, A15) a second organisation has no moderation | `OrganisationsScreenTest`, `LeakageApplicationTest`, `test_leakage_application.py`, `FeaturesPageTest` |
| SC-907 (A8, A16) suspended refused, real refused by the database | `OrganisationsScreenTest`, `test_tenant_triggers.py`, `test_create_tenant.py` |
| SC-908 (A17) every sign-in combination | `SignInLevelsTest` |
| SC-909 (A9, A11) mail test before codes, switches off and on | `SecurityMailTest`, `SecurityPagesTest`; step 15 by hand |
| SC-910 (A10) InjazEdu signs in by password | `SignInLevelsTest` (the day of the deploy); T969 |
| SC-911 a raised minimum signs out, a remembered browser too | `SignInSessionTest` |
| SC-912 (A18) only security mail; no code or address recorded | `SecurityMailTest`, `AuditMetadataTest`, `SignInAuditTest`; step 16 by hand |
| SC-913 (A12) feature off hides screens, the bot goes on | `FeaturesPageTest`, `test_moderation_ignores_access.py` |
| SC-914 (A13) existing tests pass, figures identical | `make check`; `test_figure_snapshot_0015.py`, `test_figure_snapshot_0016.py` |
| SC-915 up, down, up again | `test_migration_0016.py` |
| SC-916 the operator does A1–A12 in the panel | T969 (operator) |

**T966, the operator's smoke, recorded 2026-12-23.** The operator ran quickstart §0–§1 in the browser and reports that
all 17 checks passed. This replaces "Not done by hand" above. Read from the development database afterwards:

- **The audit log agrees** for the super admin mark, both feature switches (step 12), the mail test (step 9), the role
  create, assign and edit steps (4, 5), the test organisation with its suspension and reactivation (steps 7, 8) and the
  minimum raised and lowered (step 13). Steps that write no event (refusals, redirects, menus) rest on the report.
- **No trace of step 11 after the mail test** (both methods off, then on, from the panel). The authenticator had been off
  since 2026-12-21 16:18 UTC, before mail was set up. The agent switched it back on (audit 79).
- **Step 15, run by the agent:** email codes off, then on (audit 80, 81), and `app:super-admin … REMOVE=1` on the only
  super admin is refused.
- **Step 16:** no audit row matches an address, password, code, secret or token.
- **Settings after the smoke:** authenticator on, email codes on, super admin minimum 1, InjazEdu minimum 1, Telegram
  moderation on everywhere.
- **Left in development:** the test organisation `labbik`, the custom role `test role` with one member, InjazEdu's
  ownership moved to the super admin's account, and InjazEdu's Admin role without `moderators.view` and
  `moderators.manage` (audit 60).

**T967–T969, the joint deploy, 2026-12-23.** The operator reports the team notice, the deploy, both commands and the
checks done. PF-M3.1 was committed as `38a79e9` and merged as `93f0f5f` (PR #28); PF-M3 and PF-M3.1 went out together.
Read from production afterwards (read-only, 2026-12-23 16:15 UTC):

- The server is at `93f0f5f`, revision `0016`. `/health` is `ok`, the bot had an update within two minutes, and the
  panel log has no error.
- One organisation, `injazedu`, active and real. One super admin. No former panel operator lost access.
- Active memberships: 1 Owner and 2 Telegram moderators. Both role changes are audited (16:10 UTC), after the
  migration had made them Admin.
- Authenticator on, email codes off, super admin minimum 1, InjazEdu minimum 1, Telegram moderation on.
- The audit log has two sign-ins, the super admin mark, the owner's naming and the two role changes. No row matches an
  address, password, code, secret or token.
- A1–A12 on production (SC-916) and the unchanged moderation figures rest on the operator's report.

**Open: T970.** Email codes in production, and the super admin minimum. ISS-25 stays open until the minimum is raised.
