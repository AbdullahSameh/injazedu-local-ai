# Quickstart: PF-M3.1 — One panel, custom roles and security settings

**Spec**: [spec.md](spec.md) · **Contracts**: [panel-access.md](contracts/panel-access.md),
[sign-in-security.md](contracts/sign-in-security.md)

## 0. Before you start (development)

Add to `.env` (the same lines are in `.env.example`):

```sh
MAIL_MAILER=smtp
MAIL_HOST=mailpit
MAIL_PORT=1025
MAIL_FROM_ADDRESS=panel@localhost.test
MAIL_FROM_NAME="InjazEdu AI"
```

```sh
docker compose -f infra/docker-compose.yml build migrate ai-control   # both images may be stale
make migrate                                                          # 0015 → 0016
make up
docker compose -f infra/docker-compose.yml --profile devtools up -d mailpit
make super-admin EMAIL=<your panel email>
```

Mailpit shows every email at `http://127.0.0.1:8025`. It needs no account and sends nothing out.

## 1. Development smoke

The plan's checks A1–A12, in an order that works. Use a second account in a private window where it says "as them".

1. **(A2)** Sign in at `/admin`. You see Home, Telegram groups, Organisation and Platform, and every organisation in the
   switcher.
2. **(A1)** Open `/admin/incidents/<an id>`, `/admin/live-attention-queue`, `/admin/telegram-chats/<an id>/edit` and `/inbox`,
   signed in and signed out. Each leads to the right screen, after sign-in if needed.
3. **(A3)** As a member with the Admin role: the eight Telegram screens and their actions work, and there is no Platform group.
4. **(A4)** Roles › New role "Alerts only", with `See alerts`. Members › give it to the test account. As them: only Home and
   Alerts, and `/admin/injazedu/incidents` is refused.
5. **(A5)** Give them a role with `incidents.view` and `incidents.resolve`, and have them open an incident. Take
   `incidents.resolve` out of the role. Their next click on Resolve is refused.
6. **(A6)** As an Admin: editing the Admin role and ticking a management permission are both locked.
7. **(A7)** Organisations › create a **test** organisation, and switch to it. It has four roles, no members and no Telegram
   screens. Ticking "real" is not offered.
8. **(A8)** Add the test account to it, then suspend it. They are refused, and you can still open it. Reactivate it.
9. **(A9)** System security › "Send test email". Type in the code from Mailpit. Only then does "Email code" switch on.
10. **(A10)** Sign in as the member of the test organisation: a code arrives in Mailpit. Sign in as an InjazEdu member: the
    password is enough.
11. **(A11)** Switch both methods off. Each asks for your password and lists the organisations affected. Everyone then signs in by
    password. Switch both on again: codes are back.
12. **(A12)** Features › switch "Telegram moderation screens" off. The group disappears, and the bot keeps recording. Switch it on.
13. **Remember me:** sign in with it as an InjazEdu member, then raise InjazEdu's minimum to level 2. Their next click asks them
    to sign in again, with a code. Close and reopen the browser: no code this time. Lower the minimum again.
14. **Broken mail:** stop Mailpit and sign in as a level 2 member. You see a clear message, not an error page. Start it again.
15. **Commands:** `make mfa-method METHOD=email_code STATE=off`, then `on`. `make super-admin EMAIL=<yours> REMOVE=1` is refused
    while you are the last one.
16. **Audit** (read-only):
    ```sh
    docker compose -f infra/docker-compose.yml exec -T postgres psql -U postgres -d injaz_ai -c \
      "SELECT action, tenant_id, actor_kind, subject_type, metadata FROM audit_events ORDER BY id DESC LIMIT 40"
    ```
    No row holds a name, an email, a code, a password or an address.
17. `make check` is green.

**Clean up:** a test organisation cannot be deleted, and `0015` refuses to downgrade while one exists. That does not matter in
development unless you want to go below `0015`.

Record the smoke in `research.md` §4.

## 2. Production: before the deploy

- **O3, tell the team:** one panel from now on, the old links still work, sign-in does not change. Refresh any panel page left
  open. Users and Model profiles are now for the super admin only.
- **O4:** commit, open the PR and merge. This one deploy carries PF-M3 and PF-M3.1.
- Nobody needs an authenticator. PF-M3's own quickstart §2 and §3 no longer apply.

## 3. Production: deploy and first steps

1. `scripts/prod/deploy.sh <merged-commit-sha>`. It dumps the database, then migrates `0014 → 0015 → 0016`. Ignore
   the one-line rollback it prints at the end: for this release, follow §5.
2. **O5**, for your production account:
   ```sh
   scripts/prod/dc exec ai-control php artisan app:super-admin <your panel email>
   scripts/prod/dc exec ai-control php artisan app:tenant-owner injazedu <your panel email>
   ```
3. **Checks** (read-only, `PGOPTIONS='-c default_transaction_read_only=on'`):
   ```sql
   SELECT slug, status, is_synthetic FROM tenants;                        -- one row: injazedu, active, false
   SELECT r.name, count(*) FROM tenant_memberships m JOIN tenant_roles r ON r.id = m.role_id
    WHERE m.status = 'active' GROUP BY r.name;                            -- Owner 1, Admin = the other operators
   SELECT count(*) FROM users WHERE is_super_admin;                       -- 1
   SELECT count(*) FROM users u WHERE u.is_panel_operator AND NOT EXISTS
    (SELECT FROM tenant_memberships m WHERE m.user_id = u.id AND m.status = 'active');   -- 0: nobody lost access
   SELECT app_enabled, email_code_enabled, super_admin_min_level FROM platform_security_settings;   -- t, f, 1
   ```
4. Open an old alert link from Telegram. Ask one moderator to sign in and resolve or dismiss something.
5. `/health` is `ok`, and the moderation figures are unchanged.
6. Work through A1–A12 (§1) as far as you want to on production. Creating a test organisation there has one cost: remove it with
   the migrator before any downgrade (§5).

**O2, email codes in production (when you want them, any day):**
1. Put your provider's settings in the server's `.env`: the same names as in §0, with `MAIL_SCHEME`, `MAIL_USERNAME` and
   `MAIL_PASSWORD`. Use a sender address the provider allows. Put a value that contains `$` in single quotes.
2. Recreate the panel: `scripts/prod/dc up -d ai-control`.
3. System security › send the test email, type in the code, switch "Email code" on.
4. *Advice:* then raise the super admin minimum to "Password and email code". ISS-25 closes when you do.

## 4. Break-glass

| Situation | Command (production: `scripts/prod/dc exec ai-control php artisan …`) |
|---|---|
| Mail is broken and people cannot sign in | `app:mfa-method email_code off` |
| The authenticator must not be asked for | `app:mfa-method app off` |
| One person lost their authenticator | Users › "Reset authenticator", or `app:mfa-reset <email>` |
| One person is locked out | Users › "Unlock sign-in", or `app:sign-in-unlock <email>` |
| No super admin can sign in | `app:super-admin <another email>` |
| No owner or admin can sign in | `app:tenant-member injazedu <email> admin` |

## 5. Rollback

- **One feature:** switch it off in the panel. Nothing needs a deploy.
- **The whole release:** go back to before PF-M3, with the **current** image first, because an older one cannot read `0016` (F38):
  1. take a dump;
  2. remove any test organisation, with the migrator (`0015` refuses to downgrade while one exists);
  3. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0014`;
  4. deploy the earlier version (`ab9df3b`, or the latest `main` before PR #27).

  This discards memberships, roles, security settings, authenticator set-ups and the audit history. Moderation data is untouched.
  Accounts created after the deploy cannot open the old `/admin` until `is_panel_operator` is set for them.
- **Only `0016`:** `alembic downgrade 0015`, and deploy PF-M3's version. Not planned: PF-M3 is not meant to run alone.
