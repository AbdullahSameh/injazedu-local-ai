# Contract: tenancy and identity (PF-M3)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Decisions**:
[../research.md](../research.md)

The labels below (T, M, P, S, C, U, G, O, N, L) are local to this contract. None of them refers to a label with the
same letter in another spec.

> **PF-M3.1 amends this contract** ([017](../../017-pf-m3-1-one-panel-roles/spec.md), approved 2026-12-20). Its notes
> below take effect when revision `0016` is implemented. Until then the original text describes the code. Where a clause
> says `/inbox`, read the organisation pages of `/admin`.

## T — Tenants

- **T1** A tenant is a row of `tenants`. Tenant 1 is InjazEdu, seeded by `0015`.
- **T2** Only `create_tenant()`, run by the migrator through `make tenant-create`, adds a tenant. It refuses a
  non-synthetic tenant while any tenant-owned table lacks row-level security or a policy, naming them (MTD-18).
- **T3** Only the operator CLI (`make tenant-status`) suspends or reactivates a tenant. A suspended tenant's
  members are refused at `/inbox` on their next request (FR-811).
- **T4** Neither runtime role can insert, update or delete a tenant.

**Amended by PF-M3.1 (2026-12-20)**. T2–T4: a super admin creates test organisations, suspends and reactivates from the panel.
`ai_control` may insert a tenant and update its name, status, language and time zone, and never delete one. The refusal
of a real tenant moves into the database, whatever the route (017, FR-913…FR-915).

## M — Memberships

- **M1** A membership gives one user one role (`owner`, `admin` or `agent`) in one tenant. A user has at most one
  active membership per tenant. A tenant has at most one active owner.
- **M2** A membership row never changes its role. A role change or ownership transfer ends the current row and
  inserts a new one in one transaction, with one audit event. Rows are never deleted.
- **M3** Only these change memberships: the Members page, through `MembershipService`, and the artisan commands
  `app:tenant-owner` and `app:tenant-member`, which use the same service.
- **M4** The owner rules, enforced by the service and refused by the panel:
  - nobody but the owner can change, end or create an owner;
  - the owner can neither end nor demote their own membership, except by transferring ownership to another
    active member, who becomes the owner while the old owner becomes an admin;
  - `app:tenant-owner` names an owner when none exists, and with `--transfer` replaces one.
- **M5** Adding a member whose email has no account creates the account with `is_panel_operator = false`. An email
  with an account gains the membership, and the account's password, MFA and `/admin` access are untouched.
- **M6** `/inbox` admits a user with at least one active membership in an active tenant, and opens only the tenants
  where they have one. Any other tenant's address, or a Livewire update naming one, gets 404.

**Amended by PF-M3.1 (2026-12-20)**.
- M1, M3: a membership points to one of its tenant's roles, custom ones included.
- M4: a super admin may also name the first owner and transfer ownership. Nobody changes or ends the membership of someone
  whose role holds more than theirs (017, FR-927, FR-930).
- M5, M6: `is_panel_operator` is not read. A super admin may open every tenant, suspended ones included (017, FR-902,
  FR-910).

## P — Role permissions

- **P1** A capability is registered by the milestone that builds its feature, in its revision, with its §7.2
  default for each grantable role (`capability_roles`), and with a row in `tenant_role_permissions` for every
  existing tenant.
- **P2** The owner holds every registered capability in every tenant. There is no row to change, and no switch.
- **P3** A governance capability (`is_governance`) has no agent pair, so the agent role can never hold it. The
  database refuses such a row (foreign key).
- **P4** The owner changes the admin and agent roles. An admin changes the agent role only, and only while the
  admin role holds `role_permissions.manage`. No admin can change, or reset, the admin role.
- **P5** "Back to defaults" sets a role's every row to its `default_granted`, under P4. It is one audit event.
- **P6** "Does user U, in tenant T, hold capability C?" is answered by `tenant_member_capabilities` alone. PHP loads
  the signed-in member's set once per request and computes no role rule of its own, apart from M4 and P4.
- **P7** A change takes effect on each member's next request, Livewire updates included.

**Amended by PF-M3.1 (2026-12-20)**. P1–P6: each tenant has its own roles. Admin, Agent and Telegram moderator are starting roles
that can be edited and reset. Only the owner or a super admin grants a management permission, and may grant it to any
role. Nobody edits the role they hold, or gives or removes a permission they do not hold.
`tenant_member_capabilities` stays the one definition, and covers custom roles and super admins (017, FR-919…FR-929).

**PF-M3's capabilities:** `members.manage` and `role_permissions.manage`. Both are governance capabilities, held by
admins by default.

## S — Sign-in, MFA and throttling

- **S1** A person is **privileged** while they are `is_panel_operator`, or hold an active owner or admin membership
  in an active tenant. A privileged person without MFA reaches no page of either panel: a page request is
  redirected to MFA set-up, and a Livewire update gets 403.
- **S2** A non-privileged member may enrol. Once enrolled, they are challenged at every sign-in.
- **S3** MFA is TOTP by authenticator app, with one-time recovery codes. The secret and codes are stored encrypted,
  shown once, never logged, and never read by Python.
- **S4** Five failed sign-ins for one email within 900 s lock that email's sign-in for 900 s, at both panels,
  whatever the address. The key is a hash of the lower-cased email, and unknown emails are throttled the same way.
  The per-IP limit stays.
- **S5** `app:mfa-reset {email}` clears a person's MFA. `app:sign-in-unlock {email}` clears their lock.
- **S6** `/admin` admits `is_panel_operator` alone, as before (C-10). `/inbox` admits per M6. The two panels share
  one session: a person signed in at one is signed in at the other, and each panel still decides entry.

**Amended by PF-M3.1 (2026-12-20)**.
- S1, S2: "privileged" goes away. A person's level is the strictest minimum of their organisations, whatever their role:
  password only, password and email code, or password and authenticator (017, FR-933…FR-938).
- S3: email codes are added. A super admin can switch either method off.
- S4: unchanged, at the one sign-in page.
- S5: a super admin can do both from the Users screen. The commands stay.
- S6: there is one panel, and entry follows M6.

## C — Tenant context

- **C1** **Python:** tenant-scoped work runs in `tenant_transaction(conn, tenant_id)`. It asserts that the context
  is empty, then sets `app.tenant_id` for that transaction only. This is the only place that sets it.
- **C2** **Python:** an actor's subject is loaded with `load_tenant_subject(conn, table, tenant_id, id)`, which
  selects by both columns and raises `TenantSubjectMismatch` otherwise. The actor does nothing more, and logs ids
  only.
- **C3** **Python:** tenant-scoped Redis keys come from `tenant_key()` (`t:{tenant_id}:…`) and file paths from
  `tenant_path()` (`tenants/{tenant_id}/…`). Machine-wide keys (lanes, breakers, leases) stay global, as documented
  in multi-tenant §8.
- **C4** **Python:** every Dramatiq actor outside the legacy packages takes `tenant_id` as its first parameter.
  **Amended by CM-M1 (2026-12-26)**, 020 EC-7. One exception, by file and name in check 5: `dispatch_channel_work`, which finds
  the organisation of a delivery and hands it out with it.
- **C5** **PHP:** every `/inbox` request, Livewire updates included, asserts that no context is set, sets it to the
  URL's tenant for the request, and resets it when the request ends. Every `/admin` request asserts that the
  context is empty.
  **Amended by PF-M3.1 (2026-12-20)**. Organisation pages in `/admin` set the context in the same way. Only pages outside an
  organisation, such as sign-in, assert that it is empty (approved by the operator; 017, FR-908).
- **C6** `scripts/check.sh` check 5 enforces C1 (only the helper sets the context), C4, and C5's single PHP place.

## U — Audit

- **U1** `audit_events` is append-only by privilege. Both runtime roles can insert and read it, and nothing else.
- **U2** Each event holds:
  - the tenant (NULL for a platform act);
  - the actor, and the actor's kind;
  - the action, the subject's type and id, and the time;
  - metadata of ids, role names and capability keys.

  It never holds a password, a code, a secret, an IP address, an email, a name or any message text.
- **U3** PF-M3's vocabulary:

  | Action | Tenant | Actor | Subject | Metadata |
  |---|---|---|---|---|
  | `sign_in.succeeded` | NULL | the user | user | `{"panel": "admin"\|"inbox"}` |
  | `sign_in.failed` | NULL | NULL | user, or NULL for an unknown email | `{"panel": …}` |
  | `sign_in.locked` | NULL | NULL | user, or NULL | `{"panel": …}` |
  | `sign_in.unlocked` | NULL | system | user, or NULL | `{}` |
  | `mfa.enrolled` / `mfa.disabled` | NULL | the user | user | `{}` |
  | `mfa.reset` | NULL | system | user | `{}` |
  | `membership.created` | T | the user or system | membership | `{"user_id", "role"}` |
  | `membership.role_changed` | T | the user | membership (new) | `{"user_id", "from", "to", "ended_membership_id"}` |
  | `membership.ended` | T | the user or system | membership | `{"user_id", "role"}` |
  | `ownership.named` | T | system | membership | `{"user_id"}` |
  | `ownership.transferred` | T | the user or system | membership (new owner) | `{"from_user_id", "to_user_id"}` |
  | `role_permission.changed` | T | the user | role_permission | `{"role", "capability", "granted"}` |
  | `role_permission.reset` | T | the user | NULL | `{"role", "changed": <count>}` |
  | `tenant.created` | T | system | tenant | `{"synthetic"}` |
  | `tenant.status_changed` | T | system | tenant | `{"from", "to"}` |

  A later milestone adds actions with dated notes here.
  **Amended by PF-M3.1 (2026-12-20)**. PF-M3.1 adds actions for organisations, super admins, roles, features, sign-in methods and
  minimums, the mail test and password changes (017, FR-949). They are listed in 017's
  `data-model.md` §15, which also changes the metadata of `membership.*` to role ids.

## G — Guards for later milestones

- **G1** The conformance test fails for any table outside the platform list and the legacy allowlist that breaks
  multi-tenant §5's rules 1–3 or 8, naming the table and the rule. A new exception needs an entry on the kept list
  with its reason.
- **G2** The legacy allowlist is frozen at `0014`'s tables and only shrinks (PF-M7).
- **G3** The leakage suite's application layer (items 2, 3, 4, 6, 7 and 8) runs on every `make check`. A milestone
  that adds a screen, actor, Redis key or path adds its case.

## O — Operator commands

| Command | Runs as | Does |
|---|---|---|
| `make tenant-create SLUG= NAME= [SYNTHETIC=1]` | migrator (migrate container) | T2 |
| `make tenant-status SLUG= STATUS=active\|suspended` | migrator | T3 |
| `make tenant-owner TENANT= EMAIL= [TRANSFER=1]` | `ai_control` (`php artisan app:tenant-owner`) | M4 |
| `make tenant-member TENANT= EMAIL= ROLE=` | `ai_control` (`app:tenant-member`) | M3, break-glass |
| `make mfa-reset EMAIL=` | `ai_control` (`app:mfa-reset`) | S5 |
| `make sign-in-unlock EMAIL=` | `ai_control` (`app:sign-in-unlock`) | S5 |

In production each target has a `scripts/prod/dc exec` equivalent, given in the quickstart. Every command prints the
tenant, the subject and the audit event id, and never a password or a secret.

**Amended by PF-M3.1 (2026-12-20)**. Each command gains an equivalent screen in the panel and stays as a back door. `app:super-admin`
and `app:mfa-method` are added (017, FR-911, FR-946).

## N — Never

- **N1** No moderation table, view, figure, route or behaviour changes.
- **N2** No `GRANT` and no `SECURITY DEFINER` function in `0015`.
- **N3** No email is sent, and no external call is made, by the panel or the commands.
  **Amended by PF-M3.1 (2026-12-20)**. The panel sends security codes and a test email to its own accounts, and no other email
  (017, FR-947).
- **N4** No module-level "current tenant" exists, in either language.
- **N5** No password, MFA secret, recovery code or IP address in any log line, audit row or error page.
- **N6** No owner row in `tenant_role_permissions`, and no agent row for a governance capability.
  **Amended by PF-M3.1 (2026-12-20)**. `tenant_role_permissions` is no longer read. The Owner role still cannot be edited, and any
  other role may hold a management permission if the owner or a super admin puts it there.

## L — Limitations

- **L1** Row-level security is PF-M5's. Until then a missed tenant filter in PHP or Python is caught by the
  leakage tests and code review, not by the database. `create_tenant()` keeps any real second tenant out (T2).
- **L2** Adding a member by an email that has an account tells that tenant's admin the account exists. With one
  real tenant this reveals nothing outside InjazEdu (PF-M9).
- **L3** `ai_control` can insert an owner membership directly. Only the service and the panel's policies refuse
  it. The database keeps it to one active owner per tenant.
  **Amended by PF-M3.1 (2026-12-20)**. The same holds for the super admin mark, for roles and for what they hold.
- **L4** Sign-in locks live in the panel's file cache, so restarting `ai-control` lifts them.
- **L5** A role or permission change reaches a member on their next request, not instantly on an open page.
