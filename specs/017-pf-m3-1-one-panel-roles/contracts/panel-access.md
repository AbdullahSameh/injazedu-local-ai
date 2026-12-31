# Contract: one panel, access, roles and the platform (PF-M3.1)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Sign-in and mail**:
[sign-in-security.md](sign-in-security.md)

The labels (A, X, R, B, P, F, K, N, L) are local to this contract. It amends 016's `contracts/tenancy.md` as noted there.

## A — Addresses

- **A1** One panel, `admin`, at `/admin`. An organisation's screens are at `/admin/{slug}/…`.
- **A2** Outside an organisation there are only: login, logout, the language switch, MFA set-up, "My sign-in security", the
  redirects of A4, and `/admin` itself, which leads to the first organisation of the person's switcher.
- **A3** Every request first asserts that no tenant context is set. An organisation's address then sets it for the request,
  updates included, and it is cleared at the end. Pages of A2 run with it empty.
- **A4** Old addresses answer 302, with the rest of the address and the query kept:

  | Old | New |
  |---|---|
  | `/admin/{screen}/…` for `alert-rules`, `alerts`, `classification-accuracy`, `incidents`, `live-attention-queue`, `model-profiles`, `moderators`, `possible-violations`, `telegram-chats`, `users` | `/admin/injazedu/{screen}/…` |
  | `/inbox`, `/inbox/…` | `/admin` |

- **A5** An organisation the person may not open, and one that does not exist, both answer 404. So does an update naming
  one.
- **A6** No organisation can take a reserved name (data-model §8).
- **A7** The switcher lists a member's active organisations, and every organisation for a super admin, in the order they were
  created. A suspended one is marked.

## X — Who may see and do what

- **X1** Entry needs an active membership in an active organisation, or the super admin mark. `is_panel_operator` is not read.
- **X2** Every screen, action and callable method is in this table or in X3. Anything else fails the build (D-PF-71).

  | Screen | To see it | Action | To do it |
  |---|---|---|---|
  | Live attention queue | `attention.view` | The four dismissals; add a question by hand | `attention.manage` |
  | | | Open an incident from a message | `incidents.open` |
  | Incidents (list, one incident) | `incidents.view` | Open by hand | `incidents.open` |
  | | | Acknowledge | `incidents.acknowledge` |
  | | | Resolve | `incidents.resolve` |
  | | | Close as a false positive | `incidents.close_false_positive` |
  | Possible violations | `possible_violations.view` | Open an incident from a row | `incidents.open` |
  | Classification accuracy | `classification_accuracy.view` | — | |
  | Groups (list, one group) | `telegram_groups.view` | Save the group | `telegram_groups.manage` |
  | | | Use as, or stop using as, the alert destination | `alert_destination.manage` |
  | | | Team: add, end, replace | `group_teams.manage` |
  | Moderators (list, one moderator) | `moderators.view` | Create, save | `moderators.manage` |
  | | | Groups: add, end, replace | `group_teams.manage` |
  | Alerts | `alerts.view` | — | |
  | Alert rules | `alert_rules.view` | Create, edit | `alert_rules.manage` |
  | Members | `members.manage` | Add, change role, end | `members.manage`, with R and B |
  | | | Name the first owner | super admin |
  | | | Transfer ownership | the owner, or a super admin |
  | Roles | `role_permissions.manage` | Create, edit, reset, archive | `role_permissions.manage`, with R |
  | Security | `security.manage` | Choose the organisation's minimum | `security.manage` |
  | Organisations, Users, Permissions, Model profiles, Features, System security | super admin | All | super admin |

  **Amended by PF-M3.2 (2026-12-24).** Three more screens, none with an action: Audit history of the organisation (`audit.view`), and Audit
  history and System health of the platform (super admin). See 018's contracts.

  **Amended by DE-M1a (2026-12-25).** Three more screens: Label messages (`labels.create`), Label rounds and one round (`label_rounds.manage`). Their
  actions are in 019's `contracts/labelling.md` X.

  **Amended by PF-M4b (2026-12-28).** Three more screens: Channels (`channels.manage`), Meta apps and one Meta app (super admin). Their actions are in
  022 `contracts/channels-panel.md` A. Confirming an account is the one act on Channels that only a super admin may do.

  **Amended by CM-M2 (2026-12-30).** Two more pages: one number and one WhatsApp account, both `channels.manage`. Their acts are in 023 `contracts/channels-panel.md`
  A. "Confirm" is gone; suspending and resuming an account stay with the super admin.

- **X3** Open to every signed-in person: Home, "My sign-in security", the language switch, signing out.
- **X4** A permission is granted only if an organisation is open, the person holds it there (`tenant_member_capabilities`),
  and its feature is on for the system and the organisation. Without an open organisation the answer is always no.
- **X5** Permissions of the Telegram feature are refused in every organisation but InjazEdu, for everyone, super admins
  included. This guard is one line in `OrganisationAccess`, and PF-M7 removes it.
- **X6** A refused screen is missing from the menu, and answers 403 at its address and to its updates.
- **X7** The pages of one group and one moderator open with the permission to see them. Without the manage permission they are
  read-only, and a forged save is refused (D-PF-72).
- **X8** A link to a screen the person may not open is shown as plain text.
- **X9** A change to a role, membership, feature or organisation applies on the person's next request, updates included.

## R — Roles

- **R1** Each organisation starts with Owner, Admin, Agent and Telegram moderator. Their names are fixed and shown in the
  page's language. They cannot be archived.
- **R2** Owner holds everything, always. It cannot be edited or archived, and nobody is assigned it except by naming or
  transferring ownership.
- **R3** A custom role belongs to one organisation. Its name is unique among that organisation's active roles, ignoring case,
  and is not a starting role's name in either language.
- **R4** An editor may add or remove only permissions they hold.
- **R5** Only the owner or a super admin may add or remove a management permission (`members.manage`,
  `role_permissions.manage`, `security.manage`), or edit, reset or archive a role that holds one. The form shows these locked
  to others.
  *Amended by PF-M3.2 (2026-12-24): `audit.view` is a fourth management permission.*
  *Amended by PF-M4b (2026-12-28): `channels.manage` is a fifth (022 `contracts/channels-panel.md` A1).*
- **R6** Nobody edits, resets or archives the role they hold, except a super admin.
- **R7** "Back to defaults" gives a starting role exactly its default permissions, under R4–R6.
- **R8** A role with active members is not archived. The refusal says how many there are.
- **R9** In the form, ticking an action also ticks the permission to see its screen. The server does not refuse an action
  without it: it simply has no screen to act on.
- **R10** A role not in the open organisation is answered as if it did not exist.

## B — Memberships

- **B1** 016's M1, M2 and M4 hold, with `role_id` in place of the fixed names. A membership row never changes its role.
- **B2** A person assigns only an active role whose every permission they hold.
- **B3** A person changes or ends a membership only if they hold every permission of that member's role.
- **B4** Nobody changes or ends the owner's membership except through a transfer. The old owner then gets the Admin role.
- **B5** A new account starts without the super admin mark and without `is_panel_operator`.

## P — The platform

- **P1** The super admin mark gives every permission in every organisation, suspended ones included, and all Platform screens.
  No role can give Platform access.
- **P2** Nobody removes their own mark. The last mark cannot be removed, by the panel or by the command.
- **P3** One `tenant.opened` event is written per session when a super admin opens an organisation they are not an active
  member of.
- **P4** **Organisations:** create a test organisation, rename, set language, time zone and platform minimum, suspend,
  reactivate. Suspending InjazEdu asks first and shows the number of members. There is no delete, and the address (slug) never
  changes.
- **P5** A real organisation is refused by the database until row-level security exists, whatever the route.
- **P6** **Users:** create, edit name, email and password, give or remove the mark, reset the authenticator, unlock the
  sign-in. An account with no organisation is marked "cannot sign in yet".
- **P7** **Permissions** has no action.

## F — Features

- **F1** A feature is on in an organisation when both switches are on. No organisation row means off.
- **F2** Switching off `telegram_moderation` hides the screens. The bot, recording, alerts and workers never read the switch.
  The confirmation says so.
- **F3** For organisations other than InjazEdu the screen shows "not available yet" and no switch.
  *Amended by DE-M1a (2026-12-25): the same for `labelling`.*

## K — Commands

| Command | Runs as | Does |
|---|---|---|
| `make super-admin EMAIL= [REMOVE=1]` | `ai_control` (`app:super-admin {email} {--remove}`) | Gives or removes the mark, under P2 |
| `make mfa-method METHOD=email_code\|app STATE=on\|off` | `ai_control` (`app:mfa-method`) | [S13](sign-in-security.md) |
| `make tenant-member … ROLE=` | `ai_control` | As in 016; `ROLE` is a starting role other than `owner` |
| The other PF-M3 commands | | Unchanged |

Every command prints ids and the audit event, and never a password, a code or a secret.

## N — Never

- **N1** No moderation table, view, figure, bot message or worker changes.
- **N2** No definer function, and no GRANT but the one on `tenants`.
- **N3** No organisation, role, membership or account is deleted.
- **N4** No permission is computed in PHP from a role's name. Rules R5, R6 and B4 read the role's template and ids.
- **N5** No role name, person's name or email in an audit row or a log line.
- **N6** No test or fixture gives access by `is_panel_operator`.

## L — Limitations

- **L1** Until PF-M5, separation between organisations rests on the tenant context, scoped queries and the leakage suite.
- **L2** Organisations, Users and the switcher read memberships across organisations. PF-M5's row-level security will hide those
  rows, so PF-M5 must give them another way to read (MTD-05: loop over organisations).
  *Amended by PF-M3.2 (2026-12-24): Platform › Audit history reads audit events across organisations and joins this list.*
- **L3** A person without `telegram_groups.view`, such as a Telegram moderator, is refused at an alert's link to a group.
- **L4** A page left open during the deploy is refused once. Refreshing it fixes it.
- **L5** `ai_app` can write `users`, as it always could, the new mark included (F41).
- **L6** `ai_control` can write roles, memberships and the mark directly. Only the services refuse it.
- **L7** If two first requests of a session arrive together, `tenant.opened` may be written twice.
