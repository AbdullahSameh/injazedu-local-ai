# Quickstart: PF-M3 — Tenancy and identity foundation

**Spec**: [spec.md](spec.md) · **Contract**: [contracts/tenancy.md](contracts/tenancy.md)

Keep an authenticator app ready (any TOTP app), and somewhere offline to keep recovery codes.

## 0. Before you start (development)

```sh
make up
docker compose -f infra/docker-compose.yml build migrate   # the migrate tool image may be stale
make migrate                                                # 0014 → 0015
```

`make migrate` refuses nothing new. `0015` needs no superuser step: it creates no role.

## 1. Development smoke

1. **Sign in to `/admin`** with your operator account. You are sent to MFA set-up. Scan the code, enter a code,
   and store the recovery codes. Every existing screen then works as before.
2. **Name the owner of tenant 1:**
   ```sh
   make tenant-owner TENANT=injazedu EMAIL=<your panel email>
   ```
   It prints the membership and the `ownership.named` audit event id.
3. **Open `/inbox`.** You land in `/inbox/injazedu`. Members lists you as owner, and every other operator as admin.
4. **Add an agent** on the Members page: a new email, a name, a password and the role "agent".
5. **Role permissions:** as owner, you can switch both columns, and the agent column shows no switch for the two
   governance capabilities. Switch "Manage role permissions" off for admins, then back on. Each change appears in
   `audit_events`.
6. **Sign in as the agent** in a private window. You are not asked for MFA. `/admin` refuses the agent, and the
   Members page refuses them.
7. **Make the agent an admin** from your window, then make any request in theirs. They are sent to MFA set-up.
8. **Throttling:** give a wrong password five times for one email. The sixth attempt, with the right password, is
   refused. Then run:
   ```sh
   make sign-in-unlock EMAIL=<that email>
   ```
9. **The gate:**
   ```sh
   make tenant-create SLUG=second NAME=Second
   ```
   This is refused and names the tables without row-level security. Do not create a synthetic tenant in
   development: the downgrade refuses while any tenant besides tenant 1 exists (§5). The synthetic case is proved
   by the test suite inside rolled-back transactions.
10. **Check the audit** (read-only):
    ```sh
    docker compose -f infra/docker-compose.yml exec -T postgres psql -U postgres -d injaz_ai -c \
      "SELECT action, tenant_id, actor_kind, subject_type, metadata FROM audit_events ORDER BY id DESC LIMIT 20"
    ```
    No row holds an email, a name, a password, a code or an address.
11. **Run `make check`.** It runs ruff, mypy, pytest (with the conformance and leakage tests), the PHP Feature
    suite, check 5 and the secret scan, and must be green.

Record the smoke in `research.md` §4 (T-task).

## 2. Production: before the deploy

- **Tell the moderation team:** at their next visit to `/admin` they must set up MFA with an authenticator app,
  which takes about a minute, and keep their recovery codes.
- Make sure you have your authenticator at hand.

## 3. Production: deploy and first steps

1. Deploy with `scripts/prod/deploy.sh`. It dumps the database, then migrates `0014 → 0015`.
2. Sign in to `/admin` and enrol MFA, as in §1 step 1.
3. Name yourself the owner of tenant 1:
   ```sh
   scripts/prod/dc exec ai-control php artisan app:tenant-owner injazedu <your panel email>
   ```
4. **Checks** (read-only, `PGOPTIONS='-c default_transaction_read_only=on'`), for SC-812:
   ```sql
   SELECT slug, status, is_synthetic FROM tenants;                      -- one row: injazedu, active, false
   SELECT role, count(*) FROM tenant_memberships
    WHERE tenant_id = 1 AND status = 'active' GROUP BY role;            -- owner 1, admin = operators − 1
   SELECT count(*) FROM users
    WHERE is_panel_operator AND app_authentication_secret IS NULL;      -- falls to 0 as operators sign in
   ```
5. `/health` is `ok`, and the moderation screens and figures are unchanged.

## 4. Break-glass

| Situation | Command (production) |
|---|---|
| Lost authenticator and recovery codes | `scripts/prod/dc exec ai-control php artisan app:mfa-reset <email>` |
| Locked out by throttling | `scripts/prod/dc exec ai-control php artisan app:sign-in-unlock <email>` |
| No owner or admin can sign in | `scripts/prod/dc exec ai-control php artisan app:tenant-member injazedu <email> admin` |
| Transfer ownership | `scripts/prod/dc exec ai-control php artisan app:tenant-owner injazedu <email> --transfer` |

Each command writes one audit event.

## 5. Rollback

- **Normal rollback:** deploy the previous image (`bfe5c56` or later on `main`). Revision `0015` is additive, and
  the old code ignores the new tables and columns. The old `/admin` asks for no MFA, and `/inbox` disappears.
  Nothing is lost, and redeploying PF-M3 restores everything, enrolments included.
- **Downgrade, only if the schema itself must go:** `make migrate-down` in development, or the equivalent migrate
  command in production. It refuses while any tenant other than tenant 1 exists. It **discards every MFA
  enrolment, membership, permission and audit event**, and restores `users` exactly as `0014` had it.
