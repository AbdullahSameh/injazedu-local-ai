# Feature Specification: PF-M3.1 — One panel, custom roles and security settings

**Feature Branch**: `pf-m3.1/one-panel-roles` (created 2026-12-20 at the operator's request)
**Created**: 2026-12-20
**Status**: Approved, EC-1…EC-7 included (operator, 2026-12-20); planned in [plan.md](plan.md)
**Input**: "PF-M3.1 from `docs/plan/platform/side/pf-m3-1-one-panel-roles-security.md` … I approve the plan, including
D7–D10 and the change to contract C5" (operator, 2026-12-20). The sources are:
- that plan of record: decisions D1–D10, engineering E1–E9, operator steps O1–O5, acceptance A1–A18;
- `specs/016-pf-m3-tenancy-identity/`: the spec and `contracts/tenancy.md`, which this milestone amends;
- `docs/plan/platform/multi-tenant-architecture.md` §4, §5 and §7, and
  `docs/plan/platform/intelligence-platform-master-plan.md` §5.5, §9, §13.2 and ISS-25.

## Overview

PF-M3 gave the platform organisations, members, role permissions and a second sign-in step. It put them in a second
panel, `/inbox`, with three fixed roles and a second step that is written in code.

The operator wants one system instead: Telegram, WhatsApp and every later channel in one place, with access decided by
organisation and role, and one place from which the super admin controls everything, including how people sign in.

PF-M3.1 builds that:
- **one panel** at `/admin`, where each person sees only what their organisation and role allow, and every old link
  still works;
- **a super admin** who sees and controls every part of the app and every organisation;
- **custom roles** per organisation, with one permission for each real action;
- **sign-in security settings**: password only, email code or authenticator app, set per organisation and switchable
  for the whole system at any time;
- **feature switches**, per system and per organisation;
- **a project rule**, R-12: every feature ships with its controls in the panel.

PF-M3 and PF-M3.1 are deployed together. PF-M3 is not deployed alone.

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - revision `0016`: the super admin mark, roles per organisation and what each holds, the link from a membership to
    its role, features, and the security settings;
  - the screens Roles, Security, Organisations, Permissions, Features, System security and My sign-in security;
  - the email-code method, and the panel's first outgoing mail;
  - the operator commands `app:super-admin` and `app:mfa-method`.
- **Moved into `/admin`:** PF-M3's Home and Members. Its Role permissions page is replaced by Roles.
- **Amended, each with a dated "Amended by PF-M3.1" note beside the superseded clause:**
  - MTD-06, MTD-07, MTD-10 and MTD-11 (multi-tenant plan), and §5 rule 3 of the same plan;
  - OCD-12 (omnichannel plan): the inbox is built inside `/admin/{organisation}`;
  - G6, ISS-25, C-2, C-10, R-3, §5.5 (adds R-12) and §13.2 (master plan);
  - contract clauses T2–T4, M1, M3–M6, P1–P6, S1–S6, C5, U3, O, N3, N6 and L3 of 016's `contracts/tenancy.md`. The
    plan's §10 names T2–T4, P1–P5, S1–S3, S6, C5, N3 and N6. The others follow from them.
- **Kept exactly:**
  - every moderation behaviour and figure, the bot, the alerts it sends, and the Python workers;
  - PF-M3's tenant context, audit, sign-in throttling, conformance test and leakage suite;
  - `is_panel_operator`, `tenant_memberships.role` and `tenant_role_permissions`, which stay for rollback and are no
    longer read.

## Clarifications

### Decided by the operator (2026-12-20)

- **D1** One panel, at `/admin`. `/inbox` goes away as a separate panel.
- **D2** The super admin sees and controls every part of the app and every organisation.
- **D3** Custom roles now; teams later (CM-M7).
- **D4** Email and password is the minimum sign-in. Email code and authenticator app are added on top, and the super
  admin can switch each on or off at any time, locally and in production, both together included. InjazEdu may run on
  password only. Every other organisation needs at least password and email code.
- **D5** Every feature ships with a way to control and test it in the panel.
- **D6** Our own permission tables, not a permissions package.
- **D7** `is_panel_operator` stops being read. It is split into the super admin mark (the platform) and memberships
  (an organisation).
- **D8** When the super admin opens an organisation they are not a member of, one audit event is written. Nothing
  blocks them or asks them anything.
- **D9** Permissions are added by code only, so the Permissions screen is read-only.
- **D10** One permission per real action, not seven per model.
- **C5** The change to contract C5 is approved: organisation pages in `/admin` run inside that organisation's context.
- **PF-M3.2** (audit history and system health first, other older features after CM-M1) is a separate milestone.

### Engineering calls made while writing this spec

Each fills a gap the plan left open. **The operator agreed with all seven (2026-12-20).**

- **EC-1: everyone can change their own password** on "My sign-in security", by giving the current one. Today the only
  place to do this is the Users screen, which becomes super-admin only, so members would otherwise lose it.
- **EC-2: raising a minimum asks people to sign in again.** "Remember me" keeps a browser signed in for up to 400 days
  without a code. Without this rule, a raised minimum would not reach those browsers. After they sign in again,
  "Remember me" works as today and does not ask for a code at each visit.
- **EC-3: below level 3, a person with an authenticator may ask for an email code instead.** It meets the same minimum,
  and it helps someone who has lost their phone.
- **EC-4: the "only what you hold" rule also covers taking away.** Nobody can remove a permission they do not hold, or
  change or end the membership of someone whose role holds more than theirs. Otherwise a small "manages members" role
  could remove every admin.
- **EC-5: the four starting roles keep their names and cannot be archived.** The panel shows their names in both
  languages, and transferring ownership needs the Admin role. Their permissions can be edited, except the Owner's.
- **EC-6: a confirmed test email stays valid until the mail settings change.** Email codes can then be switched off
  and on again without a new test.
- **EC-7: opening an organisation is audited once per sign-in session and organisation** (D8), not on every page.

## User Scenarios & Testing *(mandatory)*

### User Story 1: everyone works in one panel, and old links still work (P1)

A person signs in at `/admin` and lands in their organisation. Telegram moderation, members and roles are in one menu.
A moderator who opens an alert link sent months ago reaches the same incident.

**Why this priority**: It is the change the operator asked for first (D1). It is cheapest now, while `/inbox` has three
small screens and no customer organisation exists. Every later screen is built on it.

**Independent Test**: In a test database, sign in as a member of one organisation, of two, and of none. Open every
address that `/admin` and `/inbox` had before, signed in and signed out.

**Acceptance Scenarios**:

1. **Given** an active member of one active organisation, **When** they sign in at `/admin`, **Then** they land in that
   organisation, and the menu shows only the screens they may open.
2. **Given** an alert message already sent to Telegram, **When** its link is opened, **Then** the same incident opens,
   after sign-in if needed.
3. **Given** any address `/admin` had before this milestone, **When** it is opened, **Then** it leads to the same screen
   in InjazEdu, with the same filters.
4. **Given** any `/inbox` address, **When** it is opened, **Then** it leads to `/admin`.
5. **Given** a person with no active membership who is not a super admin, **When** they sign in, **Then** they are
   refused, and the refusal is audited, as in PF-M3.
6. **Given** a member of two organisations, **When** they open the switcher, **Then** it lists those two and no other,
   and each organisation applies the role they hold there.
7. **Given** a member of organisation 1, **When** they open an address of organisation 2, or send an update carrying one
   of its record ids, **Then** nothing of organisation 2 is shown or changed, and the answer is the same as for a record
   that does not exist.

---

### User Story 2: what a person can see and do follows their role (P1)

Today anyone who can open `/admin` can do everything there, including changing another person's password. From this
milestone each screen and each action needs a permission.

**Why this priority**: Putting members, roles and moderation in one panel is safe only if each screen and action is
protected. Between story 1 and this story the panel would be less protected than today, so they ship together.

**Independent Test**: In a test database, for each permission, sign in as a member whose role holds only that
permission, then everything except that permission. Open every screen and call every action.

**Acceptance Scenarios**:

1. **Given** a role without a screen's permission, **When** its member signs in, **Then** the screen is not in the menu,
   its address is refused, and each of its actions is refused.
2. **Given** a member with an incident page open, **When** `incidents.resolve` is removed from their role, **Then** their
   next click on Resolve is refused.
3. **Given** a moderator who had `/admin` access before this milestone, **When** they sign in, **Then** they hold the
   Admin role in InjazEdu, and every Telegram screen and action works as before. They no longer see Users or Model
   profiles, which belong to the super admin.
4. **Given** any organisation other than InjazEdu, **When** anyone opens a Telegram moderation screen there, the super
   admin included, **Then** it is refused, whatever the switches and roles say.
5. **Given** a new screen or action without a permission, **When** the build runs, **Then** it fails and names the screen
   or action.

---

### User Story 3: the super admin controls the platform from one place (P1)

The super admin sees every organisation in the switcher and a Platform group in the menu. They create a test
organisation, suspend it, name its owner, reset a person's authenticator and unlock a sign-in, without a server command.

**Why this priority**: It is decision D2, and it replaces six server commands with screens (D5).

**Independent Test**: In a test database, do each Platform action as a super admin, then try each as an owner and an
admin.

**Acceptance Scenarios**:

1. **Given** the operator has run the super-admin command for their account, **When** they sign in, **Then** they see all
   four menu groups and every organisation in the switcher, suspended ones included.
2. **Given** a super admin, **When** they create a test organisation and switch to it, **Then** it opens, has its starting
   roles and no members, and shows no Telegram screens. They can then add a member and name an owner.
3. **Given** a super admin, **When** they suspend an organisation, **Then** its members are refused on their next request,
   the super admin can still open it, and reactivating it restores access.
4. **Given** anyone, by any route, **When** a real organisation is created before row-level security exists, **Then** the
   database refuses it.
5. **Given** a super admin, **When** they open an organisation they are not a member of, **Then** it opens without a
   question, and one audit event is written for that sign-in session.
6. **Given** a super admin, **When** they try to remove their own mark, **Then** it is refused. The last super admin cannot
   be removed by the panel or by a command.
7. **Given** an owner or an admin who is not a super admin, **When** they open a Platform address or call one of its
   actions, **Then** they are refused, and no role can be given that access.

---

### User Story 4: an owner creates the roles their organisation needs (P2)

The owner opens Roles, creates "Alerts only", ticks "See alerts", and gives the role to a colleague, who then sees only
Home and Alerts.

**Why this priority**: It is decision D3. The starting roles cover today's team, so the panel is usable before the first
custom role exists.

**Independent Test**: In a test database, create, edit, reset, assign and archive roles as the owner, as an admin and as
a member with a custom role, and try every refused change.

**Acceptance Scenarios**:

1. **Given** the owner, **When** they create a role, choose its permissions and assign it, **Then** the member's next
   request follows it.
2. **Given** a new organisation, **When** its Roles screen opens, **Then** it lists Owner (locked), Admin, Agent and
   Telegram moderator, with the starting permissions of FR-920.
3. **Given** an admin, **When** they try to edit the Admin role, or to put a management permission in any role, **Then** it
   is refused. The owner and the super admin can do both.
4. **Given** a member who may manage roles, **When** they try to give or remove a permission they do not hold, or to edit
   the role they hold, **Then** it is refused.
5. **Given** a member who may manage members, **When** they try to assign a role that holds more than theirs, or to change
   or end the membership of someone whose role holds more than theirs, **Then** it is refused.
6. **Given** a role with active members, **When** someone archives it, **Then** it is refused, and the screen says how many
   members hold it. A role with none is archived, and old memberships still show its name.
7. **Given** a starting role that was edited, **When** the owner chooses "Back to defaults", **Then** it holds exactly its
   starting permissions again.

---

### User Story 5: the super admin decides how people sign in (P2)

InjazEdu signs in with a password only. Every other organisation starts at password and email code. The super admin can
change each organisation's minimum, and switch either method on or off for the whole system, locally and in production,
without a restart.

**Why this priority**: It is decision D4, and it replaces the rule PF-M3 wrote in code. It must ship with the others,
because PF-M3's rule would force an authenticator on every InjazEdu admin at the first deploy.

**Independent Test**: In a test database with a local mailbox, sign in under each combination of the two switches, the
minimums, one or two organisations, and with and without an authenticator.

**Acceptance Scenarios**:

1. **Given** the starting settings, **When** an InjazEdu member signs in, **Then** the password is enough, as in
   production today.
2. **Given** email codes are on, **When** a member of an organisation at level 2 signs in, **Then** they are emailed a code
   and need no set-up.
3. **Given** email codes are off, **When** the super admin tries to switch them on without a confirmed test email,
   **Then** it is refused. **When** they send the test and type in its code, **Then** they can switch them on.
4. **Given** a super admin switching a method off, **When** they confirm, **Then** they have seen the affected
   organisations and given their password. With both off, everyone signs in by password only. With one off, people who need
   a second step use the other. Set-ups are kept and work again when the method returns.
5. **Given** an organisation whose platform minimum is level 2, **When** its owner chooses level 3, **Then** it applies.
   **When** they choose level 1, **Then** it is refused.
6. **Given** a member of two organisations at levels 1 and 2, **When** they sign in, **Then** level 2 applies.
7. **Given** a person signed in with a password only, in a remembered browser included, **When** their minimum is raised,
   **Then** their next request asks them to sign in again.
8. **Given** the mail server fails, **When** a person at level 2 signs in, **Then** they see a clear message, not an error
   page, and the server command can switch email codes off without signing in.
9. **Given** any signed-in person, **When** they open "My sign-in security", **Then** they can set up or remove an
   authenticator, get new recovery codes and change their own password.

---

### User Story 6: the super admin switches a feature on or off (P3)

**Why this priority**: The switch is the base for D5's rule. Only one feature exists to switch today.

**Independent Test**: Switch "Telegram moderation screens" off for the system, then for InjazEdu alone, and confirm what
disappears and what continues.

**Acceptance Scenarios**:

1. **Given** the feature is on, **When** the super admin switches it off, **Then** the Telegram group disappears for
   everyone in that organisation on their next request, its addresses are refused, and the bot keeps recording and
   sending alerts. The screen says this before the switch is confirmed.
2. **Given** a feature switched off for the system, **When** an organisation has it on, **Then** it stays off there.

---

### User Story 7: moderation carries on, and the release can be undone (P2)

**Why this priority**: The team uses the Telegram screens daily. This milestone moves their addresses and nothing else.

**Independent Test**: Take the figure snapshot before and after `0016`, run the full suites, then downgrade and upgrade
again.

**Acceptance Scenarios**:

1. **Given** the figure snapshot before `0016`, **When** it is taken after, **Then** it is identical.
2. **Given** accounts, memberships and role permissions before `0016`, **When** it runs, **Then** everyone who could open
   `/admin` still can, and every permission granted in PF-M3 is kept.
3. **Given** `0016` is applied, **When** it is downgraded to `0015`, **Then** every object it created is gone, the earlier
   version works again, and a member with a custom role falls back to the lowest role.

---

### Edge Cases

- **Right after the deploy there is no super admin.** Everyone keeps their organisation's screens, and nobody has the
  Platform group until the command names the first super admin.
- **An operator account whose membership was ended in PF-M3** does not regain access. Only an operator account that never
  had a membership becomes an admin of InjazEdu.
- **A new organisation while email codes are off.** It starts at level 2, so its members need an authenticator. The
  Organisations screen says so.
- **Both methods are off and an organisation is at level 2 or 3.** Password only applies. The setting is kept, and the
  screens show that it has no effect now.
- **A level 3 person with no authenticator** sets one up right after the password, before any other page.
- **A level 3 person tries to remove their authenticator.** It is refused while their level needs it.
- **A wrong email address on an account at level 2.** The person cannot sign in until the super admin corrects it.
- **The super admin loses their only second step.** A server command resets it, or switches the method off.
- **A super admin who is also a member of a stricter organisation** follows the stricter rule.
- **Suspending InjazEdu** asks for confirmation and shows the number of members affected. The bot keeps recording.
- **An organisation asks for a name the panel uses for its own screens,** such as `incidents` or `login`. It is refused.
- **Two people edit the same role at once.** Each saved change is checked and audited. The last one wins.
- **A role is archived while someone is assigning it.** The assignment is refused.
- **An account is created on Users with no membership.** It cannot open the panel until someone adds it to an
  organisation. The screen says so.

## Requirements *(mandatory)*

### Functional Requirements

**One panel (E2; D1)**
- **FR-901** There is one panel, at `/admin`, with one sign-in page. Its addresses name the organisation
  (`/admin/{organisation}/…`). `/inbox` is no longer a panel.
- **FR-902** A person may enter if they have an active membership in an active organisation, or are a super admin.
  Nothing else gives access, and `is_panel_operator` is not read.
- **FR-903** After sign-in a person lands on the address they asked for, or else in the first organisation of their
  switcher. The switcher lists a member's own active organisations. For a super admin it lists every organisation, and
  marks suspended ones.
- **FR-904** The menu has Home and up to three groups:
  - **Telegram groups**: Live attention queue, Incidents, Possible violations, Classification accuracy, Groups,
    Moderators, Alerts, Alert rules;
  - **Organisation**: Members, Roles, Security;
  - **Platform**, for super admins: Organisations, Users, Permissions, Model profiles, Features, System security.
- **FR-905** A screen appears only when the organisation has its feature and the person holds its permission. A hidden
  screen's address, its actions and its background updates are refused too.
- **FR-906** Every address `/admin` had before leads to the same screen in InjazEdu, with its query kept, and every
  `/inbox` address leads to `/admin`. The messages the bot sends do not change.
- **FR-907** No organisation can take a name the panel uses in its own addresses, however the organisation is created.
- **FR-908** Every organisation page runs inside that organisation's tenant context, updates included, and the context is
  cleared when the request ends. Pages outside an organisation, such as sign-in, assert that the context is empty
  (amends C5).
- **FR-909** Until PF-M7, Telegram moderation screens exist for InjazEdu only. One guard in code refuses them, their
  actions and their updates in every other organisation, whatever the switches, the role or the super admin mark say.
  *Amended by DE-M1a (2026-12-25): the labelling screens too, because they show Telegram messages (019 `contracts/labelling.md` X2).*

**The super admin (E3; D2, D7, D8)**
- **FR-910** A super admin holds every permission in every organisation, suspended ones included, and is the only person
  who can open Platform screens. Platform access is not a permission and no role can hold it.
- **FR-911** The super admin mark is off for every account by default. A server command names the first super admin.
  After that the Users screen gives and removes it. Nobody can remove their own, and the last one cannot be removed by
  the panel or a command.
- **FR-912** When a super admin opens an organisation they are not a member of, one audit event is written per sign-in
  session and organisation (EC-7). Nothing blocks them.

**Platform screens (E6)**
- **FR-913** **Organisations** lists each organisation with its name, address, status, whether it is a test one, its
  owner, its number of members and its minimum sign-in. A super admin can create a test organisation, suspend or
  reactivate one, change its name, language and time zone, and set its minimum sign-in. No organisation can be deleted.
- **FR-914** A new organisation starts with its four starting roles, no members, and a minimum sign-in of level 2.
- **FR-915** The database refuses a real organisation until row-level security exists (PF-M5), whoever asks and whatever
  the route. The panel's own database access can add an organisation and change its name, status, language and time zone,
  and nothing else about it.
- **FR-916** **Users** lists accounts with their organisations, super admin mark, sign-in lock and authenticator status.
  A super admin can create an account, edit its name, email and password, give or remove the super admin mark, reset its
  authenticator, and unlock its sign-in. The "Panel access" switch is removed.
- **FR-917** **Permissions** is read-only. It shows each permission, its group, its label in both languages, and which
  starting roles hold it (D9).
- **FR-918** **Model profiles** is unchanged, apart from belonging to Platform.

**Permissions (E4; D6, D9, D10)**
- **FR-919** Every screen and every action needs a permission from the catalogue, or belongs to Platform, or is open to
  every signed-in member (Home, My sign-in security, the language switch, signing out). The build fails when a screen or
  action has none of these.
- **FR-920** The catalogue starts with these 21 permissions. The Owner holds all of them, and the Agent starts with none:

  | Group | Permission | Allows | Admin | Telegram moderator |
  |---|---|---|---|---|
  | Attention | `attention.view` | See the Live attention queue | ✓ | ✓ |
  | | `attention.manage` | Add or dismiss questions | ✓ | ✓ |
  | Incidents | `incidents.view` | See incidents | ✓ | ✓ |
  | | `incidents.open` | Open one by hand, from a question or from a possible violation | ✓ | ✓ |
  | | `incidents.acknowledge` | Acknowledge | ✓ | ✓ |
  | | `incidents.resolve` | Resolve | ✓ | ✓ |
  | | `incidents.close_false_positive` | Close as a false positive | ✓ | ✓ |
  | Classification | `possible_violations.view` | See possible violations | ✓ | ✓ |
  | | `classification_accuracy.view` | See classification accuracy | ✓ | — |
  | Alerts | `alerts.view` | See alerts | ✓ | ✓ |
  | | `alert_rules.view` | See alert rules | ✓ | — |
  | | `alert_rules.manage` | Create and edit alert rules | ✓ | — |
  | | `alert_destination.manage` | Choose or stop the alert group | ✓ | — |
  | Groups | `telegram_groups.view` | See groups | ✓ | — |
  | | `telegram_groups.manage` | Edit groups | ✓ | — |
  | | `group_teams.manage` | Add, end or replace team members | ✓ | — |
  | Moderators | `moderators.view` | See moderators | ✓ | — |
  | | `moderators.manage` | Create and edit moderators | ✓ | — |
  | Management | `members.manage` | Manage members | ✓ | — |
  | | `role_permissions.manage` | Manage roles | ✓ | — |
  | | `security.manage` | Choose the organisation's minimum sign-in | ✓ | — |

  *Amended by PF-M3.2 (2026-12-24): a 22nd permission, `audit.view`, "See the audit history", in the Management group. Admin starts with it; Agent
  and Telegram moderator do not (018 FR-1023).*
  *Amended by DE-M1a (2026-12-25): two more, `labels.create`, "Label messages", and `label_rounds.manage`, "Manage label rounds", in a Labelling
  group. Admin starts with both; Agent and Telegram moderator do not (019 EC-6).*
- **FR-921** One database definition answers "may this person do this in this organisation?", custom roles and super
  admins included. The panel and the Python services read it, and neither computes it again.
- **FR-922** A change to a role, a membership, a feature or an organisation's status applies on each affected person's
  next request, background updates included.

**Roles (E5; D3)**
- **FR-923** Each organisation has four starting roles: Owner, Admin, Agent and Telegram moderator.
  - The Owner role always holds every permission, and cannot be edited, copied or archived. An organisation has at most
    one owner.
  - The other three can be edited, and "Back to defaults" restores FR-920. They keep their names and cannot be archived
    (EC-5).
- **FR-924** A person with `role_permissions.manage` can create a role, rename it, choose its permissions, and archive it.
  Two active roles of one organisation cannot share a name. A custom role belongs to one organisation and is invisible to
  the others.
- **FR-925** The Roles screen lists each role with its kind, its number of active members and its number of permissions.
  The role form groups the permissions, can select all, and can be searched. Ticking an action also ticks the permission
  to see the screen that offers it.
- **FR-926** Only the owner or a super admin can put a management permission in a role, take one out, or edit a role that
  holds one. The form shows these as locked to everyone else.
- **FR-927** A person can give or remove, in a role, only permissions they hold. They can assign a role only if they hold
  everything in it, and can change or end a membership only if they hold everything in that member's role (EC-4).
- **FR-928** Nobody can edit the role they hold, unless they are a super admin.
- **FR-929** A role with active members cannot be archived. An archived role cannot be assigned, and old memberships still
  show its name.

**Members**
- **FR-930** The Members screen moves to `/admin` with PF-M3's rules for adding, changing and ending memberships
  (FR-810, FR-812 of 016). The role list is the organisation's active roles. Besides the owner, a super admin can name
  the first owner and transfer ownership.

**Features (E6; D5)**
- **FR-931** A super admin can switch a feature on or off for the whole system and for each organisation. Off for the
  system wins.
- **FR-932** The first feature is "Telegram moderation screens", on for the system and for InjazEdu at the start.
  Switching it off hides the screens only: recording and alerts continue, and the screen says so before confirming. For
  other organisations it is shown as not available yet (FR-909).
  *Amended by DE-M1a (2026-12-25): a second feature, "Labelling", with the same start. Switching it off hides its screens and keeps every
  label (019 FR-1127).*

**Sign-in levels (E7; D4)**
- **FR-933** There are three levels: (1) password only; (2) password and email code; (3) password and authenticator app.
  At the start InjazEdu and super admin accounts are at level 1, and every other organisation at level 2. The
  authenticator method is on, and email codes are off until mail is tested.
- **FR-934** An organisation's minimum is the stricter of two choices: the platform's, set by a super admin, and the
  organisation's own, set by someone with `security.manage`. The organisation can raise its choice and lower it again,
  and never below the platform's. It applies to every member, whatever their role.
- **FR-935** A person's level is the strictest among their active memberships in active organisations and, for a super
  admin, the super admin minimum.
- **FR-936** An email code is sent to the account's address at sign-in and needs no set-up. It works once, expires within
  minutes, and the number that can be requested is limited. Wrong codes count towards PF-M3's sign-in lock.
- **FR-937** Anyone may set up an authenticator, with recovery codes as in PF-M3, and is then asked for it at sign-in. At
  level 1 or 2, while email codes are on, they may ask for an email code instead (EC-3). At level 3 only the
  authenticator or a recovery code is accepted, and someone without one sets it up before reaching any page.
- **FR-938** The two system switches have the last word. A method that is off is neither offered nor accepted anywhere.
  With both off, everyone signs in by password only. With one off, people who need a second step use the other, at level 3
  included, and set up an authenticator first if that is the one left. Set-ups are kept and work again when the method
  returns.
- **FR-939** Switching a method on or off needs no restart and applies from the next sign-in; FR-941 covers people already
  signed in. Switching one off asks for the super admin's password, and lists the affected organisations with their number
  of members.
- **FR-940** Email codes can be switched on only after a test email's code has been typed in. The confirmation stays valid
  until the mail settings change (EC-6).
- **FR-941** When a person's signed-in session no longer meets what they must pass, their next request asks them to sign
  in again, in a remembered browser included (EC-2). Lowering a minimum signs nobody out. Otherwise "Remember me" works as
  today.
- **FR-942** When a code cannot be sent, sign-in shows a clear message, and no error page. A person with an authenticator
  can use it instead. The failure is logged without the address or the code.
- **FR-943** **System security** shows the two switches, whether mail has been tested and when, the test action, and the
  super admin minimum. While that minimum is level 1, it shows a notice of the risk: one stolen password would open every
  organisation. The notice forces nothing.
- **FR-944** **Security**, in an organisation, shows the platform's minimum, the organisation's choice and which applies
  now.
- **FR-945** **My sign-in security**, open to everyone, lets a person set up or remove their authenticator, get new
  recovery codes, and change their own password by giving the current one (EC-1). Removing an authenticator is refused
  while their level needs it.
- **FR-946** A server command switches a method on or off without signing in. Switching email codes on still needs FR-940's
  confirmed test. PF-M3's commands stay as back doors.

**Mail (E7)**
- **FR-947** The panel sends security codes and the test email, only to its own accounts, and nothing else. One part of the
  code sends them, and a test fails if anything else does.
- **FR-948** Any standard mail provider works. Its settings and password stay in the server's secret settings, never in the
  database or on a screen, until the vault exists (PF-M4b). Development uses a local mailbox that needs no account.

**Audit, controls and language**
- **FR-949** One audit event is written for each of these: an organisation created, changed, suspended or reactivated; a
  super admin mark given or removed; a super admin opening an organisation (FR-912); a role created, changed, reset or
  archived; a member's role changed; a feature switched; a method switched; a minimum changed; a test email sent or
  confirmed; an authenticator set up, removed or reset; a sign-in unlocked; a password changed. An event holds ids and
  keys only: never a code, a password, an email address, a name or an IP address.
  *Amended by PF-M3.2 (2026-12-24): an account created, and an account's name or email changed, are two more (018 FR-1021).*
- **FR-950** R-12 joins the master plan's rules: a feature is finished only when its operator can switch it, set it, see
  its status, test it, control who may use it and have its changes audited, all in the panel. Each later spec carries a
  Controls table, and a row left out needs a written reason and the operator's approval.
- **FR-951** Every new text is shown in English and Arabic, as the panel does today.

**Data and compatibility (E1, E9)**
- **FR-952** Revision `0016` only adds. It creates each organisation's starting roles, keeps every permission granted in
  PF-M3, and links every membership to its role. An operator account that never had a membership becomes an admin of
  InjazEdu. Old columns and tables stay, unread, and a custom-role member is stored there with the lowest role.
- **FR-953** Moderation behaviour, figures, the bot, alerts and the Python workers do not change. Existing tests keep their
  assertions. Three dated amendments are allowed:
  - the tests' way of signing in moves to one shared helper, and a test that opens an old address follows its redirect;
  - the test that `/admin` is unchanged becomes "every old address still reaches its screen";
  - a test of a rule this milestone replaces changes with that rule: PF-M3's own tests, and those of the "Panel access"
    switch. *(Added while planning, 2026-12-20: they assert the old rules, so they cannot pass unchanged. Research F40.)*

  No moderation test changes what it asserts.
- **FR-954** PF-M3's conformance test covers each new table, and its leakage suite covers each new screen and action.
- **FR-955** `0016` can be downgraded to `0015`. The downgrade removes every object it created and restores what it changed.
  Upgrading again succeeds.
- **FR-956** The amendments in "Provenance" are written as dated notes beside each clause.

### Controls (R-12)

| | Roles | Organisations | Features | Sign-in security and mail | Super admins |
|---|---|---|---|---|---|
| **Switch** | Archive a role; give a member another role | Suspend, reactivate | On or off, per system and per organisation | Each method on or off | The "Super admin" switch on Users |
| **Settings** | Permissions of each role | Name, language, time zone, minimum sign-in | — (the switch is the only setting) | Minimums: platform, organisation, super admins | — (the mark is the only setting) |
| **Status** | Members and permissions per role | Status, owner, members, minimum | What is on, and where it was switched off | Mail tested or not, and when; which minimum applies now | Who is a super admin, shown on Users |
| **Test** | Assign the role to a test account and sign in | Create a test organisation and switch to it | Switch it off and look | Send a test email and type in its code | Sign in with the account |
| **Access** | `role_permissions.manage`; owner for management permissions | Super admin | Super admin | Super admin; `security.manage` for the organisation's choice | Super admin |
| **History** | Audited | Audited | Audited | Audited | Audited |

**Approved exceptions** (plan §7): naming the first super admin, the mail password until PF-M4b, and deploys and database
migrations. **Reading** the history in the panel comes with PF-M3.2, the next milestone; until then changes are recorded
and not shown.

### Key Entities

- **Organisation** (existing, "tenant"): gains its platform minimum sign-in and its own choice.
- **Role**: belongs to one organisation. It has a name, the starting role it came from if any, the permissions it holds,
  and an archived date.
- **Membership** (existing): now points to a role of the same organisation.
- **Permission** (existing, "capability"): one action that can be granted. Added by code only.
- **Super admin**: a mark on an account that gives access to the whole platform.
- **Feature**: a part of the app that can be switched on or off, per system and per organisation.
- **Security settings**: the two method switches, the super admin minimum, and the state of the mail test.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-901** (A1) 100% of the addresses `/admin` had before lead to the same screen, every alert link form included
  (a test lists them all).
- **SC-902** (A2, A3) After the deploy, the operator sees all four menu groups, and a moderator finds every Telegram screen
  and action they had, with no Platform group.
- **SC-903** (A14) 100% of screens and actions have a permission, belong to Platform or are on FR-919's open list. A planted
  one with none fails the build.
- **SC-904** (A4, A5) Each of the 21 permissions is tested both ways: a member holding only it, and the permission to see
  its screen, can do exactly what it allows, and a member lacking only it cannot. A removed permission is refused on the
  very next request.
- **SC-905** (A6) Every refused change in FR-923 and FR-926 to FR-929 is refused from the screen and from a forged request.
- **SC-906** (A7, A15) In a second organisation, every moderation screen, action and update is refused, for a role with every
  permission and for a super admin.
- **SC-907** (A8, A16) A suspended organisation's members are refused on their next request. A real organisation is refused by
  the database on every route tried.
- **SC-908** (A17) Every combination of the two switches, the three levels, one or two organisations, and with or without an
  authenticator gives the result in FR-933 to FR-938.
- **SC-909** (A9, A11) Email codes cannot be switched on before a test code is confirmed. Switching a method off and on takes
  effect at the next sign-in with no restart.
- **SC-910** (A10) On the day of the deploy, an InjazEdu member signs in exactly as in production today: email and password.
- **SC-911** A session below a raised minimum is asked to sign in again on its next request, in a remembered browser included.
- **SC-912** (A18) Nothing but security codes and the test email is ever sent. No audit event, log line or error page holds a
  code, a password or an email address.
- **SC-913** (A12) With "Telegram moderation screens" off, its screens are refused, and messages received meanwhile are
  recorded and alerted on as before.
- **SC-914** (A13) 100% of the existing tests pass under FR-953's amendments, and the moderation figures are identical
  before and after `0016`.
- **SC-915** Upgrading to `0016`, downgrading to `0015` and upgrading again succeed on a test database, with no access lost on
  the way up.
- **SC-916** The operator completes the plan's checks A1–A12 in the panel, using a server command only to name the first super
  admin and InjazEdu's owner.

## Assumptions

- The operator's production account is named super admin and owner of InjazEdu right after the deploy (O5).
- Today's `/admin` users are the moderation team. They become admins of InjazEdu, so their Telegram work is unchanged. The
  owner can move them to Telegram moderator or a custom role later.
- Losing Users and Model profiles is intended for everyone but super admins.
- One super admin minimum covers all super admins.
- Email codes reach people within a minute in normal conditions. A delay beyond the code's life means asking for another.
- The operator's mail provider allows the chosen sender address. It is needed only before email codes are switched on (O2).
- Filament decides its sign-in routes at start-up (PF-M3's F19). The design keeps both methods registered (confirmed in
  `research.md` F32 and D-PF-78).
- Separation between organisations still rests on the tenant context, tenant-scoped queries and the leakage tests until
  row-level security (PF-M5). Permissions decide what a person may do, and do not separate organisations.

## Dependencies

- **For building:** PF-M3, merged as PR #27 and not deployed (revision `0015`).
- **For deployment:** one deploy for PF-M3 and PF-M3.1 together, with revisions `0015` and `0016`. Then `app:super-admin` and
  `app:tenant-owner` for the operator's account (O5). The team is told beforehand: one panel, and old links still work (O3).
- **Order:** before DE-M1a and CM-M1, which add screens to this panel.
- **Within the milestone:** stories 1, 2 and 3 are not released apart. The panel would be less protected than today.

## Out of Scope

- The audit history and system health screens, and controls for older features such as AI-opened questions, classification
  thresholds, time limits and retention (PF-M3.2).
- Teams, and permissions limited to a team (CM-M7).
- Telegram moderation for any organisation but InjazEdu (PF-M7), and row-level security (PF-M5).
- Real customer organisations, self-service sign-up, and deleting an organisation.
- SMS codes, single sign-on, passkeys, email invitations, and password reset by email.
- Entering the mail password in the panel (PF-M4b).
- Permissions for features that do not exist yet. Each arrives with its milestone.
- Viewing the panel as another person.
