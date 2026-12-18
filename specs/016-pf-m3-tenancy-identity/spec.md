# Feature Specification: PF-M3 — Tenancy and identity foundation

**Feature Branch**: `pf-m3/tenancy-identity` (created 2026-12-16 at the operator's approval)
**Created**: 2026-12-16
**Status**: Draft
**Input**: "Start PF-M3" (operator, 2026-12-16), with the operator's four decisions of the same day (below). The
sources are:
- `docs/plan/platform/multi-tenant-architecture.md`:
  - §14 PF-M3: tasks PF-M3-E1…E8, operator steps O1…O5, acceptance A1…A8;
  - §4: MTD-01…MTD-11, MTD-15 and MTD-17…MTD-19;
  - §5: rules 1–8 and the tables PF-M3 introduces;
  - §6.2 (setting the context), §7 (identity and access, the matrix), §8 (tenant-context propagation) and §13
    (the leakage suite's application layer).
- `docs/plan/platform/intelligence-platform-master-plan.md`:
  - R-5…R-8 and C-1…C-12;
  - ISS-25, ISS-27, ISS-46, ISS-52, ISS-53 and ISS-64;
  - G6 (MFA for agents), which returns at PF-M3 (§19).

## Overview

Today the system knows one organisation and one kind of user. Anyone with `users.is_panel_operator` signs in to
the one panel, `/admin`, with a password alone, and sees everything. Nothing records which organisation a row
belongs to, and nothing distinguishes an owner from an agent (ISS-46, S13).

The WhatsApp pilot needs more than that. Agents will read customers' conversations and phone numbers in a new
workspace, `/inbox`, which must be reachable only by members of its organisation, in the role they were given,
behind a sign-in that a stolen password alone cannot pass (ISS-25). The platform is meant to serve other
organisations later, so every new table must be born tenant-aware, and the code must make a missing tenant a
visible failure rather than a silent leak.

PF-M3 builds that foundation and nothing on top of it:
- **tenants** (InjazEdu is tenant 1), **memberships** with three roles (owner, admin, agent), and an append-only
  **audit** of who did what;
- the **`/inbox` workspace**, empty except for its Members and Role permissions pages;
- **MFA** for owners, admins and `/admin` operators, optional for agents, and per-account sign-in throttling;
- **role permissions** that owners and admins can adjust per tenant, starting from the approved matrix;
- the **rules and tests** every later milestone builds on: the conformance test, the tenant-context helpers, the
  `create_tenant()` gate, and the application layer of the leakage suite.

Moderation does not change. `/admin` keeps every screen; its one visible change is that operators enrol MFA.

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - revision `0015`: `tenants` (tenant 1 seeded), `tenant_memberships`, `audit_events`, the capability catalogue
    and the per-tenant role permissions, the MFA columns on `users`, and the `create_tenant()` gate;
  - the `/inbox` panel with tenancy, its Members page and its Role permissions page;
  - MFA and per-account throttling on both panels;
  - the tenant-context helpers in Python and PHP, the subject-tenant check for actors, and their `scripts/check.sh`
    rules;
  - the conformance test and the application-layer leakage tests;
  - operator commands: name or transfer a tenant's owner, add a membership, reset a person's MFA, create a tenant.
- **Amended, each with a dated "Amended by PF-M3" note beside the superseded clause:**
  - **MTD-07 and §7.2** (multi-tenant plan): the matrix becomes each capability's **default**, and owners and admins
    may adjust the admin and agent roles per tenant (operator decision 4, below). The owner role stays complete.
  - **MTD-11 and G6:** MFA is optional for agents (operator decision 2).
  - **`users.is_panel_operator`:** its database default becomes `false`, so an account created without saying so
    cannot reach `/admin`. Its meaning is unchanged: access to `/admin` (MTD-06). The `/admin` Users form keeps
    its explicit toggle, and its help text stops saying "this account can no longer sign in", which becomes untrue
    once an account can belong to `/inbox` alone.
  - **C-10** (master plan): `/admin` keeps every screen and URL, and gains the MFA step at sign-in.
- **Kept exactly:**
  - every moderation behaviour, figure, route, Redis key and panel screen (§15: PF-M3 changes no moderation
    behaviour);
  - every legacy table's columns and privileges, except `users`' new MFA columns and its changed default; legacy
    tables gain `tenant_id` only in PF-M7 (C-7);
  - `/admin`'s access rule, `is_panel_operator` alone (MTD-06, C-10).

## Clarifications

### Recorded before this specification (the operator, 2026-12-16)

- **Decision 1 (PF-M3-O1):** the §7.2 matrix for owner, admin and agent is confirmed as written.
- **Decision 2 (PF-M3-O1, G6):** MFA is **optional for agents**. It stays required for owners, admins and `/admin`
  operators (MTD-11).
- **Decision 3 (PF-M3-O2):** the operator's own existing panel account is the **owner of tenant 1** (InjazEdu).
  Every other `is_panel_operator` account becomes an **admin** of tenant 1 (PF-M3-E6).
- **Decision 4 (new):** owners and admins need **a page in the panel to control the permissions of each role**.
  The §7.2 matrix is the default, and it can be adjusted per tenant. This amends MTD-07's fixed matrix. Safeguards
  against locking a tenant out are part of this specification.

### Engineering calls under PD-29 (recorded here; details in `research.md`)

- **The owner is named by an operator command after the deploy, not by the revision.** A revision cannot know
  which account is the operator's, and development and production hold different accounts. The revision makes
  every operator an admin of tenant 1; the command then makes the named account the owner. Until it runs, tenant 1
  has admins and no owner, which loses nothing: an admin holds every default capability except changing the owner.
- **MFA is required of a person, not of a panel.** It is required of anyone who is an `/admin` operator or holds
  the owner or admin role in any active membership, at both panels. An agent who is none of these may enrol, and
  is not forced to.
- **The capability catalogue is platform data, owned by revisions,** like `retention_classes`. A capability ships
  with the milestone that builds its feature, with its §7.2 default per role (the pattern of R-11). PF-M3 registers
  only the capabilities whose screens it builds. Conversations, knowledge, channels and the rest register theirs
  when they arrive, so the Role permissions page never lists a switch that does nothing.
- **One definition of "this member may do this".** A single database definition answers whether a user, in a
  tenant, holds a capability. The panel's policies read it, and later SQL functions re-check writes with it
  (MTD-07). PHP does not re-implement it.
- **Adding a member creates the account** (name, email, a first password) and the membership in one step. If the
  email already has an account, that account gains the membership and its password is unchanged. With one real
  tenant this reveals nothing to anyone outside InjazEdu. With several tenants, it would tell one tenant's admin
  that an email has an account elsewhere; that is recorded as a limitation for PF-M9. There is no email sending
  (§7.3): the first password is handed over by hand, as today.
- **`/admin` runs with an empty tenant context in PF-M3.** It is platform-level and serves moderation, which has no
  tenant until PF-M7 (MTD-10).
- **Audit records hold no IP address and no password, and a failed sign-in for an unknown email records no
  email.** That closes §7.4's ❓ on the conservative side. A later milestone can add a truncated address if it is
  ever needed.
- **Sign-in throttling per account:** 5 failed attempts within 15 minutes lock that account's sign-in for 15
  minutes, in addition to the existing per-IP limits. The lock is audited, and the operator command can lift it.

### Session 2026-12-16

- Q: May an admin change the admin role's own permissions, or does only the owner change the admin role? → A:
  **Only the owner changes the admin role. Admins change the agent role only.** No admin can widen or narrow
  their own role's powers (FR-817).
- Q: Which capabilities may ever be granted to agents? → A: **Every capability except the two governance
  capabilities**, managing members and roles and managing role permissions, which agents can never hold. Only the
  owner can create another owner (FR-818).

## User Scenarios & Testing *(mandatory)*

### User Story 1: a member reaches their organisation's workspace, and only theirs (P1)

A person with an active membership signs in to `/inbox`, lands in their tenant's workspace, and sees only that
tenant. A person with no membership, an ended membership or a suspended tenant cannot get in. A member of one
tenant who types, or forges, another tenant's address or record id sees nothing of it.

**Why this priority**: Every pilot feature lives in `/inbox`. Isolation between tenants and between members and
non-members is the property the rest of the platform relies on (PF-M3-A4, A7; ISS-46, ISS-52, ISS-64).

**Independent Test**: In a test database, create tenant 1 and a synthetic tenant 2, each with members. Sign in as
each kind of person and try every route, every Livewire action and every record id of both tenants.

**Acceptance Scenarios**:

1. **Given** a user with no active membership, **When** they sign in to `/inbox`, **Then** they are refused, and
   the refusal is audited.
2. **Given** a member of tenant 1, **When** they open a tenant-2 address, or send a Livewire update carrying a
   tenant-2 record id, **Then** nothing of tenant 2 is shown or changed, and the response is the same as for a
   record that does not exist.
3. **Given** a member whose membership is ended while they are signed in, **When** they make their next request,
   a Livewire update included, **Then** it is refused.
4. **Given** a suspended tenant, **When** any of its members signs in or makes a request, **Then** it is refused.
5. **Given** any `/inbox` request, **When** it starts, **Then** it carries no tenant context left over from an
   earlier request, and when it ends, the context is cleared.
6. **Given** a background actor handed a `(tenant_id, id)` pair that does not match the subject's own row,
   **When** it runs, **Then** it refuses, does nothing, and logs the refusal with ids only.

---

### User Story 2: owners and admins manage who belongs, in which role (P1)

The owner and admins open the Members page. They add a member with a role, change a member's role, and end a
membership. The tenant can never be left without its owner, and an admin can never change the owner. After the
deploy, the operator names their own account as tenant 1's owner, and every other operator is already an admin.

**Why this priority**: The pilot's agents must be added and removed by the organisation itself, safely
(PF-M3-E4, E6; decision 3).

**Independent Test**: In a test database, sign in as the owner, an admin and an agent, and try every membership
action on every kind of member, the owner included.

**Acceptance Scenarios**:

1. **Given** the revision has run, **When** the memberships of tenant 1 are listed, **Then** every account with
   `is_panel_operator` is an active admin, and no other account is a member.
2. **Given** the operator runs the owner command with their own account, **When** it finishes, **Then** that
   account is tenant 1's only active owner, and the change is audited. **When** it is run again for another
   account while an owner exists, **Then** it refuses unless it is asked to transfer ownership.
3. **Given** an owner or admin, **When** they add a member with a new email, a name, a first password and a role,
   **Then** the account and the membership are created together. **When** the email already has an account,
   **Then** that account gains the membership and its password is unchanged.
4. **Given** an admin, **When** they try to change the owner's role, end the owner's membership, or make anyone
   an owner, **Then** they are refused.
5. **Given** the owner, **When** they try to end their own membership or demote themselves, **Then** they are
   refused; they can transfer ownership to another active member, who becomes the owner while they become an
   admin.
6. **Given** an agent, **When** they open the Members page or call any of its actions, **Then** they are refused.
   No tenant can grant agents this capability (FR-818).
7. **Given** any change to a membership, **When** it is saved, **Then** one audit event records the actor, the
   member, the old and new role or status, and the time, and holds no other personal data.

---

### User Story 3: a stolen password is not enough (P1)

Owners, admins and `/admin` operators must pass a second factor (an authenticator code, or a one-time recovery
code) to finish signing in, at either panel. Agents may enrol and are not forced to. Repeated wrong passwords lock
the account's sign-in for a while. Every sign-in, success or failure, is audited without the password.

**Why this priority**: The panels are public and were probed (ISS-25). Agents will see customers' conversations
from the pilot on (PF-M3-A5; MTD-11; decision 2).

**Independent Test**: In a test database, sign in at both panels as an operator, an owner, an admin and an agent,
with and without MFA enrolled, with right and wrong codes, and with six wrong passwords in a row.

**Acceptance Scenarios**:

1. **Given** an owner, an admin or an operator without MFA, **When** they sign in, **Then** they must enrol before
   they reach any page, at either panel.
2. **Given** an owner, an admin or an operator with MFA, **When** they give the right password and a wrong code,
   **Then** they are not signed in, and the failure is audited.
3. **Given** an agent who is not an operator and holds no owner or admin membership, **When** they sign in without
   MFA, **Then** they are signed in. **When** they enrol, **Then** the code is required from then on.
4. **Given** an agent without MFA who is made an admin, **When** they make their next request, **Then** they must
   enrol before they reach any page.
5. **Given** an account, **When** 5 wrong passwords are given within 15 minutes, **Then** its sign-in is locked
   for 15 minutes, whatever the address the attempts come from, and the lock is audited.
6. **Given** a person who lost their authenticator and their recovery codes, **When** the operator runs the MFA
   reset command for them, **Then** their next sign-in asks them to enrol again, and the reset is audited.
7. **Given** any sign-in attempt, **When** it is audited, **Then** the record holds no password, no code and no IP
   address, and a failure for an unknown email holds no email.

---

### User Story 4: owners and admins decide what each role may do (P2)

The owner and admins open the Role permissions page. It shows, for each capability, whether the admin and agent
roles hold it in this tenant, starting from the approved matrix. They switch a capability on or off for a role,
or put a role back to its defaults. The owner role always holds everything and cannot be changed. A change takes
effect on each member's next request and is audited.

**Why this priority**: The operator asked for it on 2026-12-16 (decision 4). It matters more as capabilities arrive
with each milestone, so it is P2: PF-M3 registers only the capabilities of the screens it builds.

**Independent Test**: In a test database, change each switchable capability for each role as the owner and as an
admin, then act as a member of that role and confirm the change on the next request. Try each refused change.

**Acceptance Scenarios**:

1. **Given** a new tenant, **When** its role permissions are read, **Then** each role holds exactly its §7.2
   default for every registered capability.
2. **Given** the owner or an admin, **When** they switch a capability on or off for a role they are allowed to
   change, **Then** the next request of every member in that role follows the change, and one audit event records
   the actor, the role, the capability and the new value.
3. **Given** anyone, **When** they try to change the owner role's permissions, **Then** the page offers no such
   switch and the database refuses it.
4. **Given** an admin, **When** they try to change the admin role's permissions, or put the admin role back to its
   defaults, **Then** the page offers no such switch and the change is refused. The owner can make both.
5. **Given** the owner or an admin, **When** they try to grant the agent role a governance capability (managing
   members and roles, or managing role permissions), **Then** the page offers no such switch and the change is
   refused. Every other registered capability can be granted to or removed from the agent role.
6. **Given** a later milestone registers a new capability, **When** it is deployed, **Then** every existing tenant
   receives that capability's default, and nothing already adjusted changes.
7. **Given** the owner or an admin, **When** they put a role back to its defaults, **Then** the role holds exactly
   the §7.2 defaults again, and the reset is audited as one event.

---

### User Story 5: every later milestone is born tenant-aware (P2)

Engineering adds tables, actors, Redis keys and file paths in every later milestone. The build fails when a new
table lacks its tenant column, its composite keys or its retention registration, when code sets the tenant
context outside the one helper, or when a real second tenant would be created before row-level security exists.

**Why this priority**: These are the mechanical guards that make tenancy hold as the platform grows (PF-M3-A2,
A3, A8; MTD-18, MTD-19; ISS-27, ISS-53).

**Independent Test**: Plant a table without `tenant_id`, a second `set_config` call, an actor without a tenant
parameter and a direct audit update in a scratch branch of the test database and code, and run the gate.

**Acceptance Scenarios**:

1. **Given** a new table that is not on the platform-level or legacy lists, **When** it lacks `tenant_id`, its
   `(tenant_id, id)` uniqueness, a composite foreign key to a tenant-owned parent, or registration of a text or
   personal-data column with the retention engine, **Then** the conformance test fails and names the table and
   the rule.
2. **Given** `ai_app` or `ai_control`, **When** either tries to update, delete or truncate `audit_events`, **Then**
   the database refuses.
3. **Given** `create_tenant()`, **When** it is asked for a real tenant while any tenant-owned table lacks
   row-level security and its policy, **Then** it refuses and names the tables. **When** it is asked for a tenant
   marked synthetic, **Then** it creates it.
4. **Given** Python or PHP code outside the one helper per language, **When** it sets the tenant context, **Then**
   `make check` fails.
5. **Given** a tenant-scoped Redis key or file path, **When** it is built, **Then** it comes from the helper and
   carries the tenant (`t:{tenant_id}:…`, `tenants/{tenant_id}/…`), and the application-layer leakage tests
   prove a tenant-2 key or path is never reached from tenant 1.

---

### User Story 6: moderation and `/admin` carry on as before (P2)

**Why this priority**: §15 promises that PF-M3 changes no moderation behaviour (PF-M3-A1; C-1, C-2, C-10).

**Independent Test**: Take the figure snapshot, apply `0015`, take it again, and run the full Python and PHP suites.

**Acceptance Scenarios**:

1. **Given** the figure snapshot before `0015`, **When** it is taken after, **Then** it is identical.
2. **Given** an operator who has enrolled MFA, **When** they use `/admin`, **Then** every screen, URL, figure and
   action is as before.
3. **Given** a moderator linked to a panel account, **When** moderation records their acts, **Then** nothing about
   it changes: the link, the crediting and the figures are as before.

---

### Edge Cases

- **The deploy happens while operators are signed in.** Their next request at `/admin` takes them to MFA
  enrolment. Nothing else is interrupted. The team is told beforehand (quickstart).
- **No owner yet.** Between the deploy and the owner command, tenant 1 has admins only. Nobody can be made an
  owner from the panel; only the command can name one.
- **The owner loses their authenticator and recovery codes.** The operator's MFA reset command restores access.
  If the owner is the operator, the command runs on the server with the migrator's credentials, as PF-M6b's
  retention commands do.
- **Every admin is locked out at once.** The owner, or the operator's commands, recover; the commands need no
  panel sign-in.
- **A person belongs to two tenants** (tenant 1 and a synthetic tenant 2 in tests). They choose a tenant after
  signing in, see only tenants they belong to, and each tenant's role applies only inside it.
- **An operator with no membership opens `/inbox`.** They are refused: `/admin` access does not imply
  membership.
- **A membership is ended for someone who is also an operator.** They keep `/admin`, and lose that tenant's
  `/inbox`.
- **An account whose email already exists is added to a tenant.** It gains the membership and keeps its password
  and its MFA.
- **Two admins edit role permissions at the same time.** Each switch is saved and audited separately; the last
  change to a switch wins.
- **A capability is removed from a role while one of its members has the page open.** Their next action is
  refused, and the page shows they no longer have access.
- **A Livewire update arrives without a tenant in the address** (a forged or stale request). It is refused, and the
  tenant context stays empty.
- **The downgrade of `0015`.** It removes every object `0015` created and restores `users` exactly as `0014` had
  it. It refuses while any tenant other than tenant 1 exists, naming the count, so that no tenant's memberships are
  lost silently.

## Requirements *(mandatory)*

### Functional Requirements

**Tenants and memberships (PF-M3-E1, E6)**
- **FR-801** A platform-level table `tenants` holds each tenant's slug (unique), name, status (`active` or
  `suspended`), default locale, timezone, whether it is synthetic, and its creation time. Revision `0015` seeds
  tenant 1: slug `injazedu`, name "InjazEdu", active, locale `ar`, timezone `Asia/Riyadh`, not synthetic.
- **FR-802** `tenant_memberships` gives a user one role in one tenant: `owner`, `admin` or `agent`, with its
  status, who created it, when, and when it ended. A user has at most one active membership per tenant, and a
  tenant at most one active owner. It follows §5's rules 1–2 (MTD-01, MTD-02).
- **FR-803** Revision `0015` makes every account with `is_panel_operator` an active admin of tenant 1, and no other
  account a member (PF-M3-E6). It names no owner.
- **FR-804** An operator command names a tenant's owner from an existing account (decision 3). It refuses while an
  active owner exists, unless asked to transfer, in which case the old owner becomes an admin. It is audited.
- **FR-805** `users.is_panel_operator` defaults to `false`. Its meaning, access to `/admin`, is unchanged.

**The audit (§7.4)**
- **FR-806** `audit_events` records each act PF-M3 performs or guards:
  - sign-in success and failure, and sign-in locks;
  - MFA enrolment and reset;
  - membership changes, ownership changes and tenant creation;
  - role-permission changes and resets.

  Each event holds the tenant (empty for platform acts), the actor and its kind (`user`, `system` or `ai`), the
  action, the subject's type and id, the time, and ids or keys only. It never holds a password, a code, an IP
  address, message text or any other personal data.
- **FR-807** `audit_events` is append-only by privilege: `ai_app` and `ai_control` cannot update, delete or
  truncate it (R-7, PF-M3-A3).

**The `/inbox` workspace (PF-M3-E4)**
- **FR-808** A new panel at `/inbox`, with tenancy: its address names the tenant, and only a user with an active
  membership in an active tenant may enter it. `/admin` is unchanged (C-10).
- **FR-809** In PF-M3, `/inbox` holds an empty home page, the Members page (User Story 2) and the Role permissions
  page (User Story 4). Every string goes through the panel's translations in English and Arabic, as `/admin`'s do.
- **FR-810** Members page: the owner, and admins while the admin role holds the capability, list members with their
  role and status, add a member (FR-812), change a role, and end a membership. Nobody but the owner can change, end or
  create an owner. The owner cannot end or demote their own membership, except by transferring ownership to
  another active member.
- **FR-811** Every policy decision in `/inbox` is re-checked on every request, Livewire updates included: ending a
  membership, suspending a tenant or removing a capability takes effect on the next request (§7.3).
- **FR-812** Adding a member with an email that has no account creates the account (name, email, first password,
  no `/admin` access) and the membership together. With an email that has an account, that account gains the
  membership, and its password, MFA and `/admin` access are unchanged.

**Role permissions (decision 4; amends MTD-07)**
- **FR-813** A platform-level capability catalogue lists each capability with its key, its label in English and
  Arabic, its §7.2 default for each role, and whether the agent role can ever hold it (FR-818). Revisions alone change it; the runtime roles can only read it.
  Revision `0015` registers the capabilities of the screens PF-M3 builds:
  - managing members and roles (default: owner, admin);
  - managing role permissions (default: owner, admin).

  A later milestone that builds a capability registers it in its own revision, with its §7.2 default.
- **FR-814** Each tenant has its own role permissions: for each registered capability, whether the admin role
  holds it and whether the agent role holds it. A new tenant starts from the defaults. A newly registered
  capability gives every existing tenant its default, and changes nothing a tenant has already set.
- **FR-815** The owner role holds every capability in every tenant, always. No page, command or database write can
  remove one from it.
- **FR-816** The Role permissions page shows every registered capability with each role's current value and its
  default. It offers switches only where FR-815, FR-817 and FR-818 allow, and a "back to defaults" action per role.
  Each change takes effect on the next request (FR-811) and writes one audit event.
- **FR-817** Who may change which role (clarified 2026-12-16): the owner changes the admin and agent roles. An
  admin changes the agent role only, and only while the admin role holds "managing role permissions". No admin can
  change, or reset, the admin role.
- **FR-818** What the agent role may be granted (clarified 2026-12-16): every registered capability except the two
  governance capabilities, managing members and roles and managing role permissions, which the agent role can
  never hold. The catalogue marks each capability that agents can never hold, so a later governance capability is
  locked the same way. Nobody but the owner can create another owner (FR-810).
- **FR-819** One database definition answers "does this user, in this tenant, hold this capability". `/inbox`'s
  policies read it, and later SQL functions re-check their writes with it. PHP does not compute it.

**Sign-in, MFA and throttling (PF-M3-E5)**
- **FR-820** MFA, by authenticator app with one-time recovery codes, is required of anyone who is an `/admin`
  operator or holds an active owner or admin membership. It is required at both panels, before any page is
  reached. An agent who is none of these may enrol, and once enrolled is always asked (decision 2).
- **FR-821** The MFA secret and recovery codes are stored encrypted, never logged, never shown again after
  enrolment, and never readable by the Python services.
- **FR-822** Sign-in is throttled per account: 5 failures within 15 minutes lock that account's sign-in for 15
  minutes, whatever the address. This is in addition to the existing per-IP limits.
- **FR-823** Operator commands, run on the server, reset a person's MFA and lift a sign-in lock. Each is audited.

**Tenant context and its guards (PF-M3-E3, MTD-19)**
- **FR-824** Python: a tenant id type; one helper that runs a unit of work with the tenant context set for that
  transaction only; helpers that build tenant-scoped Redis keys (`t:{tenant_id}:…`) and file paths
  (`tenants/{tenant_id}/…`); and a subject check that loads an actor's subject by `(tenant_id, id)` and refuses a
  mismatch.
- **FR-825** PHP: a persistent middleware sets the tenant context for every `/inbox` request, Livewire updates
  included, after first asserting that none was inherited, and clears it when the request ends. `/admin` runs with
  the context empty (MTD-10, MTD-15).
- **FR-826** `scripts/check.sh` fails when the tenant context is set anywhere but the one helper per language, and
  when a tenant-scoped function or actor in the new contexts does not take the tenant as its first parameter.
- **FR-827** Tenant-scoped log lines carry `tenant_id` (already whitelisted by PF-M1a) and no other new key, unless
  this milestone adds it to the whitelist.

**The conformance test and `create_tenant()` (PF-M3-E2, E7)**
- **FR-828** The conformance test reads the database catalogue after migrating to head. It fails, naming the table
  and the rule, when a table outside the platform-level list (MTD-04) and the legacy allowlist breaks §5's rules
  1–3 or 8. The legacy allowlist is today's tables; PF-M7 empties it. A planted table without `tenant_id` makes it
  fail (PF-M3-A2).
- **FR-829** `create_tenant()` is the only way to add a tenant. It is an operator command. It refuses a real tenant
  while any tenant-owned table lacks row-level security and its policy, naming them, and accepts a synthetic one
  (MTD-18, PF-M3-A8). Neither runtime role can insert or delete a tenant.
- **FR-830** Any definer function `0015` adds is owned by a NOLOGIN least-privilege role, sets its `search_path`,
  and grants EXECUTE explicitly (MTD-17). The existing test that lists definer functions and their owners covers it.

**The leakage suite's application layer (PF-M3-E8, §13)**
- **FR-831** With a synthetic tenant 2 mirroring tenant 1's fixtures, tests prove that tenant 1 never reaches
  tenant 2 through: composite foreign keys; panel addresses and Livewire actions with forged ids; an actor given a
  mismatched pair; Redis key names; file paths; and log lines (items 2, 3, 4, 6, 7, 8). Each later milestone that
  adds a screen, actor, key or path extends these tests.

**Compatibility**
- **FR-832** The existing Python and PHP suites pass unchanged, and the figure snapshot is identical before and
  after `0015` (C-1, C-2, PF-M3-A1). There is one dated amendment: `UserResourceTest::test_a_created_account_stores_a_hash_and_can_sign_in`
  ends by asserting that an operator without MFA is sent to MFA set-up, because FR-820 forbids the page it used
  to reach (research F23, D-PF-59). The user factory, which is test support, sets `is_panel_operator` and an MFA
  enrolment explicitly (D-PF-58).
- **FR-833** Revision `0015` is expand-only, with a downgrade that removes every object it created and restores
  `users` exactly as `0014` had it, and refuses while a tenant other than tenant 1 exists. Upgrading again
  succeeds. Its migration tests reset the schema with the existing drop-to-empty helper, extended for `0015`'s
  objects that no CASCADE reaches.
- **FR-834** The amendments in "Provenance" are applied as dated notes: MTD-07 and §7.2, MTD-11 and G6,
  `is_panel_operator`'s default and the `/admin` Users form's wording, and C-10.

### Key Entities

- **Tenant**: an organisation the platform serves. InjazEdu is tenant 1. It has a slug, a name, a status, a locale,
  a timezone, and whether it is synthetic (tests only).
- **Membership**: one user's role in one tenant (owner, admin or agent), with its status and history. A tenant has
  at most one active owner.
- **Capability**: something a member may do in a tenant, such as managing members. It is registered by the
  milestone that builds it, with a default per role.
- **Role permission**: whether, in one tenant, the admin or agent role holds one capability. The owner role always
  holds all.
- **Audit event**: one recorded act, with its actor, tenant, action, subject and time, holding ids and keys only.
- **User** (existing): a person's global account. `/admin` access is `is_panel_operator`; `/inbox` access is an
  active membership. It gains MFA enrolment.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-801** (A1) 100% of the existing Python and PHP tests pass, and the figure snapshot is identical before and
  after `0015`.
- **SC-802** (A2) A planted table without `tenant_id` fails the conformance test, as does a planted table breaking
  each of §5's rules 1–3 and 8 (one test per rule).
- **SC-803** (A3) `ai_app` and `ai_control` are refused on every UPDATE, DELETE and TRUNCATE of `audit_events`
  (test per role and statement).
- **SC-804** (A4) A user without an active membership is refused at `/inbox`, and a tenant-1 member opening any
  synthetic tenant-2 address or record id sees nothing of tenant 2 (tests).
- **SC-805** (A5) No owner, admin or operator can reach any page of either panel without passing MFA, and an agent
  who is none of these can (test per role and panel).
- **SC-806** (A6) Every registered capability is tested for each of the three roles, at its default and after a
  change on the Role permissions page, and every refused change in FR-815, FR-817 and FR-818 is refused (tests).
- **SC-807** (A7) The application-layer leakage tests pass for items 2, 3, 4, 6, 7 and 8, including a Livewire
  update with a forged id and an actor given a forged `(tenant_id, id)` pair.
- **SC-808** (A8) `create_tenant()` refuses a real second tenant and names the tables without row-level security,
  and creates a synthetic one (test).
- **SC-809** A membership ended, a tenant suspended or a capability removed is enforced on the member's very next
  request, a Livewire update included (test for each).
- **SC-810** After 5 wrong passwords within 15 minutes, a 6th attempt with the right password is refused for 15
  minutes from any address (test).
- **SC-811** No audit event, log line or error page holds a password, an MFA code or secret, or an IP address (test
  over every audited action).
- **SC-812** In production after the deploy: tenant 1 exists, the operator's account is its only owner, every other
  operator is an admin, and every operator who signs in has enrolled MFA (query and a sign-in).
- **SC-813** Upgrading to `0015`, downgrading to `0014` and upgrading again all succeed on the test database, and
  after the downgrade `users` equals `0014`'s and no `0015` object remains (test).

## Assumptions

- The pilot has three roles (owner, admin, agent). Supervisor, viewer and teams arrive with CM-M7, which widens the
  role check and registers their capabilities (G6, decided 2026-12-08).
- Operators who are also moderators become admins of tenant 1. Their `/inbox` is empty in PF-M3, so this exposes
  nothing, and the owner can change their role before the pilot.
- The panel sends no email (§7.3). First passwords are handed over by hand, as with `/admin` today; resets are
  done by an owner or admin who changes the password, or by the operator. Email invitations come later.
- Filament 5 provides MFA by authenticator app with recovery codes, and a persistent tenant middleware that runs on
  Livewire updates. Both are ⚠ in the plan, and `research.md` verifies them before design.
- `/inbox` stays empty of customer data until CM-M3, so PF-M3's leakage tests prove the mechanisms on fixtures.
- FrankenPHP stays in classic mode. If worker mode is ever enabled, the leakage suite must pass in that mode first
  (MTD-15).
- Row-level security is PF-M5's. Until then isolation rests on composite keys, tenant-scoped queries, policies and
  the leakage tests, and `create_tenant()` refuses any real second tenant.

## Dependencies

- **For building:** PF-M1a (the PHP test-database guard, `tenant_id` in the log whitelist) and PF-M6b (revision
  `0014`, the retention registry that rule 8 checks against, and the migration tests' drop-to-empty helper), both
  live.
- **For deployment:** the operator's deploy with `scripts/prod/deploy.sh`, then the owner command (decision 3), then
  enrolling MFA on their accounts (PF-M3-O3). The moderation team is told beforehand that `/admin` will ask them to
  enrol.
- **Approvals at the end of PF-M3:** the context rules (MTD-19) and definer ownership (MTD-17), PF-M3-O4.

## Out of Scope

- Row-level security and the database layer of the leakage suite (PF-M5).
- `tenant_id` on legacy moderation tables, and per-tenant moderation settings (PF-M7).
- Teams, the supervisor and viewer roles, phone-number masking (CM-M7).
- Every capability of a feature not built here: conversations, contacts, channels, knowledge, AI modes, workflows,
  broadcasts, exports, audit and usage screens. Each registers itself with its milestone (FR-813).
- A tenant profile or settings page, and an audit log page.
- The credentials vault (PF-M4b) and the ingress (PF-M4a).
- Email for invitations and password resets; single sign-on.
- A per-tenant MFA policy, such as requiring MFA of a tenant's agents.
- Storing IP addresses in the audit.
