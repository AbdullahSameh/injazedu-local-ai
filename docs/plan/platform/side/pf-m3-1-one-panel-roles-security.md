# PF-M3.1 — One panel, custom roles and security settings

> **Status (2026-12-23): live in production** with PF-M3 (PR #28, `93f0f5f`, revision `0016`). Only T970, email codes in
> production, is open.
> *The 2026-12-20 status follows.* The operator approved this plan, including
> D7–D10 and the change to contract C5. The spec is `specs/017-pf-m3-1-one-panel-roles/spec.md`, on branch
> `pf-m3.1/one-panel-roles`. It fills seven gaps this plan left open (EC-1…EC-7 there), which the operator approved. §10's
> notes are written, and the technical plan is in the same folder (`plan.md`). Where the two differ in detail, the technical
> plan is the later one. The tasks are T901–T970 (`tasks.md`). The next
> step is `/speckit-implement`, when the operator asks for it.
>
> **Order:** after PF-M3, and before DE-M1a and CM-M1. DE-M1a adds a page to `/admin`, so building it first would
> mean building it twice.
>
> **Amends PF-M3** (`specs/016-pf-m3-tenancy-identity/`) and parts of the platform plans. §10 lists every clause.

**In one line:** everyone works in one panel at `/admin`, sees only what their organisation and role allow, and the
super admin controls organisations, roles, features and sign-in security from the screen.

Labels: **D** decision, **E** engineering work, **O** operator step, **A** acceptance check. They are local to this
file.

---

## 1. Why

PF-M3 put members and role permissions in a second panel, `/inbox`. The operator wants one system:
- Telegram, WhatsApp and later channels in one place;
- access decided by organisation and role;
- one place for the super admin to control everything.

The change is cheapest now. `/inbox` has three small screens (Home, Members, Role permissions), the permission
catalogue has two entries, and no customer organisation exists.

## 2. What the code does today

| Finding | Where |
|---|---|
| Anyone who can open `/admin` can do everything there, including creating accounts, changing another person's password and editing model profiles. No `/admin` screen has a policy or an access rule. | `app/Filament/Resources/**`; `app/Policies/` holds only `TenantMembershipPolicy` |
| Roles are fixed to `owner`, `admin` and `agent` by a database CHECK. There is no roles table. `capability_roles` holds only the defaults a new organisation starts with. | revision `0015` |
| Moderation tables have no `tenant_id` until PF-M7. | `tests/support/conformance.py` (`LEGACY_TABLES`) |
| MFA's rule is written in code: required for owners, admins and `/admin` operators. The only method is the authenticator app. | `RequireMultiFactorForPrivileged`; both panel providers |
| Filament includes email codes. It has no SMS method. | `vendor/filament/filament/src/Auth/MultiFactor/` |
| The panel sends no email. The default mailer only writes to the log, and neither compose file sets a mail server. | `.env.example`; `infra/docker-compose*.yml` |
| Alert messages already sent to Telegram link to `/admin/incidents/{id}`, `/admin/live-attention-queue` and `/admin/telegram-chats/{id}/edit`. | `alert_render.py:42-44` |
| The panel's database role cannot create or suspend an organisation. | `0015`, `_privileges()` |

## 3. Decisions

**Made by the operator, 2026-12-20**

- **D1** One panel, at `/admin`. `/inbox` goes away as a separate panel.
- **D2** The super admin sees and controls every part of the app and every organisation.
- **D3** Custom roles now; teams later (CM-M7, unchanged).
- **D4** Email and password is the minimum sign-in. Email code and authenticator app are added on top, and the super
  admin can switch each on or off at any time, locally and in production, both together included.
  - InjazEdu may run on password only.
  - Every other organisation needs at least password and email code, because some people, older ones especially, find
    an authenticator app hard to use.
- **D5** Every feature we build ships with a way to control and test it in the panel (§7).
- **D6** Our own permission tables, not Spatie's package. Python must check the same permissions, and Alembic owns
  the schema.

**Proposed here, and approved by the operator with this plan (2026-12-20)**

- **D7** `is_panel_operator` stops being read. It is split into `users.is_super_admin` (the platform) and
  memberships (an organisation). The old column stays, for rollback.
- **D8** When the super admin opens an organisation they are not a member of, one audit event is written. Nothing
  blocks them or asks them anything.
- **D9** Permissions are added by code only, so the Permissions screen is read-only. A permission typed into a
  screen would do nothing until code checked it.
- **D10** One permission per real action (`incidents.resolve`), not seven per model.

## 4. The panel

```
/admin/injazedu                [InjazEdu ▾]  ← organisation switcher
├─ Home
├─ Telegram groups             Live attention queue · Incidents · Possible violations ·
│                              Classification accuracy · Groups · Moderators · Alerts · Alert rules
├─ Organisation                Members · Roles · Security
└─ Platform (super admin)      Organisations · Users · Permissions · Model profiles ·
                               Features · System security

Later: Inbox (CM-M3) · Knowledge (KB-M1) · Labelling (DE-M1a) · Channels (CM-M1) · Teams (CM-M7)
```

- **Who gets in:** an active member of an active organisation, or a super admin. Anyone else is refused as today.
- **What they see:** a screen appears only when the organisation has the feature **and** the person holds the
  permission. A hidden screen's address is refused too, and so is each of its actions.
- **The switcher** lists a member's own organisations. The super admin sees all of them, suspended ones included.
- **Moderation belongs to organisation 1 only, until PF-M7.** Its tables cannot tell organisations apart. One guard
  in code refuses these screens in every other organisation, whatever the switches, the role or the super admin
  flag say. PF-M7 removes it.
- **Platform screens** read only tables that belong to no organisation, so PF-M5's row-level security will not
  affect them.
- **Old addresses keep working.** Each existing `/admin/...` address redirects to the same screen under
  `/admin/injazedu/...`, and `/inbox` redirects to `/admin`. The bot's messages do not change. Screen names such as
  `incidents` and `login` become reserved, so no organisation can take one as its address.

## 5. Roles and permissions

### 5.1 Screens

```
Roles                                                              [New role]
┌────────────────────┬──────────┬─────────────┬───────────────────────────────┐
│ Owner              │ locked   │ 1 member    │ every permission              │
│ Admin              │ template │ 3 members   │ 21 permissions       [Edit]   │
│ Agent              │ template │ 0 members   │ 0 permissions        [Edit]   │
│ Telegram moderator │ template │ 4 members   │ 9 permissions        [Edit]   │
└────────────────────┴──────────┴─────────────┴───────────────────────────────┘

Edit role: Telegram moderator                          [Back to defaults] [Save]
Name [Telegram moderator      ]      [ ] Select all      Search [          ]
  Attention queue   [x] See      [x] Add or dismiss questions
  Incidents         [x] See      [x] Open   [x] Acknowledge   [x] Resolve   [x] False positive
  Alerts            [x] See      [ ] Manage alert rules
  Management        [ ] Members 🔒   [ ] Roles 🔒   [ ] Security 🔒     (owner only)
```

This follows kunooz's Roles form (grouped checkboxes, select all, search), with two differences: roles belong to
one organisation, and the Permissions list is read-only.

### 5.2 Rules

1. **Owner** always holds every permission. It cannot be edited, copied or deleted. An organisation has one owner.
2. **Admin, Agent and Telegram moderator** are starting templates, copied into each organisation. They can be
   edited, and reset with "Back to defaults".
3. **Management permissions** are `members.manage`, `role_permissions.manage` and `security.manage`. Only the owner
   or the super admin can put one in a role, or edit a role that holds one.
   *This widens PF-M3's two rules: only the owner changes the admin role, and agents cannot govern.*
4. Nobody can give a role, or assign a member a role, with a permission they do not hold themselves.
5. Nobody can edit the role they hold.
6. A role with active members cannot be removed. A removed role is archived, so old memberships still show its name.
7. A change applies on the member's next request, as in PF-M3.

### 5.3 First permissions

Taken from the actions that exist in the panel today.

| Group | Permission | Admin | Telegram moderator |
|---|---|---|---|
| Attention | `attention.view` | ✓ | ✓ |
| | `attention.manage` (add or dismiss) | ✓ | ✓ |
| Incidents | `incidents.view` | ✓ | ✓ |
| | `incidents.open` (by hand, or from a possible violation) | ✓ | ✓ |
| | `incidents.acknowledge` | ✓ | ✓ |
| | `incidents.resolve` | ✓ | ✓ |
| | `incidents.close_false_positive` | ✓ | ✓ |
| Classification | `possible_violations.view` | ✓ | ✓ |
| | `classification_accuracy.view` | ✓ | — |
| Alerts | `alerts.view` | ✓ | ✓ |
| | `alert_rules.view`, `alert_rules.manage` | ✓ | — |
| | `alert_destination.manage` | ✓ | — |
| Groups | `telegram_groups.view`, `telegram_groups.manage` | ✓ | — |
| | `group_teams.manage` (add, end, replace) | ✓ | — |
| Moderators | `moderators.view`, `moderators.manage` | ✓ | — |
| Management | `members.manage`, `role_permissions.manage`, `security.manage` | ✓ | never by default |

- The Owner holds all of them. The Agent template starts with none: its permissions arrive with the inbox (CM-M3),
  from multi-tenant §7.2.
- Platform screens are not in this list. They belong to the super admin and cannot be granted.

### 5.4 How it is enforced

- **One definition.** The view `tenant_member_capabilities` still answers "may this person do this here?". It now
  reads custom roles, and gives a super admin every permission in every organisation. PHP and Python both read it.
- **In Laravel:** `Gate` reads that set, so `$user->can('incidents.resolve')` and normal Policies work as they do
  in kunooz.
- **Nothing is open by accident.** Filament's `strictAuthorization()` raises an error for a resource without a
  policy. A test walks every screen and action, and fails on any with no permission.
- Policies decide what a person may do. They do not separate organisations: that stays with the tenant context, the
  leakage tests and PF-M5's row-level security.

## 6. Sign-in security (MFA)

### 6.1 Three levels

| Level | Sign-in |
|---|---|
| 1 | Password only |
| 2 | Password and email code |
| 3 | Password and authenticator app |

| Who | Minimum at the start | Changed by |
|---|---|---|
| InjazEdu | Level 1 | Super admin |
| Every other organisation | Level 2 | Super admin. Its owner can raise it, and lower it again, but never below the super admin's choice |
| Super admin accounts | Level 1 | Super admin |

**Nothing changes at sign-in on the day of the deploy:** InjazEdu starts at password only, as production works today.

### 6.2 Screens

```
Platform › System security                                        (super admin)
  Methods, for the whole system
    [off] Email code            Mail server: not tested   [Send test email]
    [on ] Authenticator app
  Super admin accounts          [Password only ▾]

Platform › Organisations › InjazEdu                               (super admin)
  Minimum sign-in               [Password only ▾]

Organisation › Security                                           (needs security.manage)
  Minimum sign-in               [Password and email code ▾]       set by the platform: email code or stronger

User menu › My sign-in security                                   (everyone)
  Authenticator app             not set up   [Set up]
```

### 6.3 Rules

1. **A minimum applies to everyone in the organisation,** whatever their role. This replaces PF-M3's rule, which
   required MFA of owners and admins and left it optional for agents.
2. **The strictest rule wins.** Sign-in happens before an organisation is chosen, so a person in two organisations
   follows the stricter one.
3. **Email codes need no set-up.** A person at level 2 is simply emailed a code at sign-in.
4. **An authenticator is always accepted instead of an email code.** Anyone may set one up under "My sign-in
   security", and is then asked for it. Nobody has to, unless their organisation is at level 3.
5. **The system switches have the last word.** A method that is off is neither offered nor accepted, anywhere:
   - with both off, everyone signs in by password only;
   - with one off, people who need a second step use the other one;
   - existing set-ups are kept, and work again when the method is switched back on.
6. **Switching a method off asks for your password** and lists the organisations it affects. To relax InjazEdu
   alone, change InjazEdu's minimum and leave the switches on.
7. **Email codes cannot be switched on until a test email has arrived.** The screen sends a code, and you type it
   in. This prevents locking everyone out with a broken mail server.
8. **If the mail server fails later,** sign-in shows a clear message, not an error page. A server command switches a
   method on or off without signing in (E7).
9. Every change is audited. Codes never appear in a log line or an audit row.
10. **SMS** is not built. It would be a third method here, and needs its own code and a paid provider.

**A risk to know about.** A super admin can open every organisation. At level 1, one stolen password would open all
of them, including those that require email codes. The panel was probed by an exploit tool on 2026-10-22 (ISS-25).
*Advice:* raise the super admin minimum to email code in production once mail works, and before the first customer
organisation joins. System security shows this as a notice. It does not force it.

### 6.4 Mail

- The panel sends security codes and the test email, and nothing else. One class sends them, and a test fails if
  anything else does.
- **Any provider works,** through standard mail (SMTP) settings:
  - production reuses the operator's existing mail provider, with a sender address that provider allows;
  - development uses a local mailbox (Mailpit, opt-in like Dozzle), which needs no account. A free provider such as
    Resend also works, for testing real delivery.
- The mail password stays in the server's secret settings, not in the database or on a screen, until the
  credentials vault exists (PF-M4b). The screen shows whether mail works, and sends the test.

---

## 7. The rule for every feature: control it from the panel

**New project rule R-12 (from D5).** A feature is finished only when its operator can do all of this in the panel:

| | What the panel must offer |
|---|---|
| Switch | Turn it on and off, per system or per organisation |
| Settings | Change the values that shape it |
| Status | See whether it is working, and when it last ran |
| Test | Try it safely and see the result |
| Access | A permission says who may use each of the above |
| History | Every change is audited |

- Each milestone's spec gets a **Controls** table with these rows. A row left out needs a written reason and the
  operator's approval.
- A command may exist as a back door. It is never the only way, apart from the approved exceptions.

**Applied to this milestone**

| Today, by command | In the panel |
|---|---|
| `make tenant-create`, `make tenant-status` | Platform › Organisations: create, suspend, reactivate |
| `make tenant-owner`, `make tenant-member` | Members: name or transfer the owner, add a member |
| `make mfa-reset`, `make sign-in-unlock` | Platform › Users: "Reset MFA", "Unlock sign-in" |
| none (the MFA rule is written in code) | Platform › System security, and each organisation's minimum (§6) |
| none | Platform › Features: switch a feature per system and per organisation |
| none | Platform › Users: "Super admin" switch |

- **Creating an organisation:** until PF-M5 the panel creates **test** organisations only. The database refuses a
  real one, as today, even if the screen is bypassed.
- **Features** starts with one entry, "Telegram moderation screens". Switching it off hides the screens. Recording
  and alerts continue, and the screen says so, because stopping the bot would lose messages. WhatsApp, knowledge
  and the others add their entries when they are built.

**Exceptions in this milestone**
- Naming the first super admin, because nobody can sign in to do it.
- The mail password, until PF-M4b.
- Deploys and database migrations.

**Not covered here: older features without a panel control**

| Feature | Controlled today by |
|---|---|
| AI-opened questions | `.env`: `MODERATION_AI_ATTENTION_FROM`, `MODERATION_ATTENTION_PROMPT_VERSION` |
| Classification instruction and thresholds | `.env`: `MODERATION_PROMPT_VERSION`, `MODERATION_CONFIDENCE_FLOOR`, `MODERATION_INCIDENT_CONFIDENCE` |
| Question and incident time limits | `.env`: the `MODERATION_*_S` settings |
| Retention: status, dry run, approve, enable, pause | `make retention-*`. Approval is command-only by design (MTD-20) |
| System health, Telegram set-up check | `make health`, `make tg-doctor` |
| Audit history | no screen |

They go to a separate milestone, **PF-M3.2** (agreed 2026-12-20):
- **first, right after PF-M3.1:** the audit history and system health screens, which only read;
  - *Amended by PF-M3.2 (2026-12-24). The screens only read. System health also needs a recorder in `ai-api` and a richer worker
    heartbeat, both in Python (018).*
- **after CM-M1:** the rest, which also needs Python changes.

---

## 8. Engineering

- **PF-M3.1-E1 — Revision `0016`, adding only.**
  - `users.is_super_admin`, false by default.
  - `tenant_roles`: organisation, name, template, archived date.
  - `tenant_role_capabilities`: what each role holds. A missing row means "not granted".
  - `tenant_memberships.role_id`, pointing to a role of the same organisation.
  - `features` and `tenant_features`.
  - `platform_security_settings` (one row: the two switches and the super admin minimum) and
    `tenant_security_settings` (the platform's minimum and the owner's choice), with §6.1's starting values.
  - Data step: create the templates for each organisation, copy PF-M3's grants, and link every membership. An old
    `is_panel_operator` account that never had a membership becomes an admin of organisation 1.
  - `tenant_memberships.role` and `tenant_role_permissions` stay for rollback, and are no longer read. A
    custom-role member is stored there as `agent`, the lowest role.
  - The check "no real organisation before row-level security" moves from `create_tenant()` into a trigger on
    `tenants`, so the panel cannot bypass it.
  - `ai_control` may then insert an organisation, and update its name, status, language and time zone only. No
    definer function is added.
- **PF-M3.1-E2 — One panel.** Tenancy on `admin`; PF-M3's tenant-context middleware moved over unchanged; the
  redirects and reserved names; `InboxPanelProvider` removed.
- **PF-M3.1-E3 — Super admin.** Access to every organisation; the audit event of D8; the Users switch; the command
  `app:super-admin {email}`. Nobody can remove their own flag, and the last super admin cannot be removed.
- **PF-M3.1-E4 — Permissions on every screen.** §5.3's catalogue, a policy per resource, access rules on the custom
  pages, a permission on every action, and the organisation-1 guard.
- **PF-M3.1-E5 — Roles, Members and Permissions screens**, with §5.2's rules in one service.
- **PF-M3.1-E6 — Organisations, Users and Features screens** (§7).
- **PF-M3.1-E7 — MFA settings.**
  - Both methods stay registered in the panel, and each asks the settings whether it is on. Filament decides its MFA
    routes at start-up (PF-M3's F19), so this lets a switch work without a restart.
  - One service works out a person's level from §6.3. The middleware and both methods ask it.
  - §6.2's four screens, the email method, the mail test, and the `app:mfa-method` command. "My sign-in security" is
    new: today the panel has no page where a person can add or remove their authenticator.
- **PF-M3.1-E8 — Arabic** for every new text (`lang/ar.json`).
- **PF-M3.1-E9 — Tests and documents.**
  - The leakage suite covers each new screen.
  - 37 PHP test files use `is_panel_operator`, mostly to sign in. They move to one shared sign-in helper, and their
    assertions stay as they are. This is the dated amendment C-1 asks for.
  - `AdminPanelUnchangedTest` becomes "every old address still reaches its screen".

**Build order:** E1 → E2 and E3 together → E4 → E5 → E6 → E7 → E8 and E9. There is one deploy, at the end: between
E2 and E4 the panel would be less protected than today.

## 9. Operator steps and acceptance

**Operator**
- **PF-M3.1-O1** Approve this plan. *Done, 2026-12-20.*
- **PF-M3.1-O2** Put your mail provider's settings on the server, with a sender address it allows. Needed only before
  switching email codes on.
- **PF-M3.1-O3** Tell the team: one panel, and the old links still work. Sign-in does not change. *(Replaces T859.)*
- **PF-M3.1-O4** Commit, open the PR and merge. Deploy PF-M3 and PF-M3.1 together.
- **PF-M3.1-O5** After the deploy: run `app:super-admin` and `app:tenant-owner` for your production account, then
  work through the table below. *(Replaces T861. Setting up an authenticator is no longer required.)*

**Test it yourself in the panel**

| # | Do this | You should see |
|---|---|---|
| A1 | Open an old alert link from Telegram | The same incident, after sign-in |
| A2 | Sign in as super admin | All four menu groups, and every organisation in the switcher |
| A3 | Sign in as a moderator with the Admin role | The same moderation screens as before, and no Platform group |
| A4 | Create a role "Alerts only", give it `alerts.view`, assign it to a test account and sign in as them | Only Home and Alerts; the Incidents address is refused |
| A5 | Remove `incidents.resolve` from a role while its member has an incident open | Their next click on Resolve is refused |
| A6 | As an admin, try to edit the Admin role, or to grant a management permission | Refused |
| A7 | Create a test organisation and switch to it | It opens with no Telegram group screens |
| A8 | Suspend that organisation | Its members are refused; you can still open it |
| A9 | Send a test email, type in its code, then switch email codes on | The switch turns on only after the code is accepted |
| A10 | Sign in as a member of a test organisation, then as an InjazEdu member | The first is emailed a code; the second signs in by password only |
| A11 | Switch both methods off, then on again | A list of affected organisations and a password prompt; then everyone signs in by password only; then codes are back |
| A12 | Switch "Telegram moderation screens" off | The group disappears, and the bot keeps recording |

**Checked by tests**
- **A13** `make check` is green, and the moderation figures are identical (`test_figure_snapshot_0015.py`).
- **A14** Every screen and action has a permission. A planted one without it fails the test.
- **A15** With every permission, or as super admin, organisation 2 is refused every moderation screen, Livewire
  updates included.
- **A16** Inserting a real organisation directly as `ai_control` is refused by the database.
- **A17** Every combination of §6.3: the two switches, the minimums, one or two organisations, with and without an
  authenticator. An owner cannot go below the platform's minimum.
- **A18** Nothing but the security-mail class sends email from the panel.

**Rollback.** PF-M3 and PF-M3.1 are deployed together, so going back usually means going back to before both:
downgrade `0016`, then `0015`, and deploy the earlier version. `0015` refuses to downgrade while any organisation
besides InjazEdu exists, so remove production test organisations first, with the migrator. The old columns and tables
are intact. Accounts created after the deploy have no `/admin` access until `is_panel_operator` is set.

**Constitution check**

| Question | Answer |
|---|---|
| 1. High-risk behaviour tested | Permissions per screen, organisation separation, MFA rules, the organisation trigger, redirects |
| 2. Database tests | `injaz_ai_test` only, through the existing guards |
| 3. `injazedu/` | Not touched |
| 4. Git | The operator's |
| 5. Traceable | This file, then its own spec |

## 10. What this amends

Each gets a dated note when the spec is written.

| Clause | Change |
|---|---|
| MTD-06, C-10, contract S6 | `/admin` access is a membership or super admin, no longer `is_panel_operator` |
| MTD-07, contract P1–P5 and N6 | Custom roles per organisation, with §5.2's rules |
| MTD-10, OCD-12 | One panel. The omnichannel inbox is built in `/admin/{organisation}` |
| MTD-11, G6, contract S1–S3 | The minimum is set per organisation and applies to every role. Email codes are added |
| ISS-25 | No longer closed by PF-M3 alone. It closes when the super admin minimum in production is email code or stronger |
| C-2, C-10 | `/admin` addresses change, with redirects. Figures and bot behaviour do not change |
| Contract C5 | Organisation pages in `/admin` set the tenant context. Only sign-in pages assert that it is empty |
| Contract T2–T4; multi-tenant §5 rule 3 | `ai_control` may create test organisations and update four columns of `tenants` |
| R-3, contract N3 | The panel may send security email to its own users. It still calls no platform and no model |
| Master plan §5.5 | Adds R-12 (§7) |
| Master plan §13.2 | PF-M3.1 comes between steps 3 and 4 |

**Not changed:** moderation behaviour, figures, the bot, alerts, the Python workers, teams (CM-M7) and row-level
security (PF-M5).

## 11. The operator's answers (2026-12-20)

1. **Both methods off in production:** allowed. Password only is the minimum, InjazEdu may use it, and every other
   organisation starts at email code (§6).
2. **Deploy:** PF-M3 and PF-M3.1 together.
3. **PF-M3.2:** audit history and system health first, the rest after CM-M1 (§7).
