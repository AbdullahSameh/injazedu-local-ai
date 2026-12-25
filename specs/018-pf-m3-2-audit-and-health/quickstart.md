# Quickstart: PF-M3.2 (a) — Audit history and system health in the panel

**Spec**: [spec.md](spec.md) · **Contracts**: [audit-history.md](contracts/audit-history.md),
[system-health.md](contracts/system-health.md)

## 0. Before you start (development)

```sh
docker compose -f infra/docker-compose.yml build migrate ai-api ai-worker ai-classifier ai-control   # images may be stale
make migrate                                                                                         # 0016 → 0017
make up
```

Nothing goes into `.env`: `HEALTH_RECORD_INTERVAL_S` is 30 unless you set it.

## 1. Development smoke

The plan's checks A1–A8. Use a second account in a private window where it says "as them".

1. **(A1)** Members › change a member's role. Platform › Audit history: the change is at the top, in one sentence, with
   your name.
2. **(A2)** Organisation › Audit history, as the owner: InjazEdu's changes only. No sign-in, and no other organisation.
3. **(A3)** As a Telegram moderator: `/admin/injazedu/audit-history` is refused, and the menu does not list it.
4. **(A4)** Users › change a test account's email. The Platform history says so, without either address. Save again
   without a change: no new row.
5. Switch to a test organisation, change something there, and open its history as its member: it says "Platform", not your
   name.
6. **(A5)** Platform › System health, then:
   ```sh
   docker compose -f infra/docker-compose.yml stop ai-classifier      # within 2 minutes: AI classifier, Stopped; Worker still Working
   docker compose -f infra/docker-compose.yml start ai-classifier     # within 1 minute: Working
   ```
7. **(A6)** The same with `ai-api`: within 2 minutes "No report since …", and no part is listed. Start it again.
8. **(A7)** As an owner who is not a super admin: `/admin/injazedu/system-health` is refused, and the menu does not list it.
9. **(A8)** Switch the panel to Arabic, and read both screens.
10. `make health` answers as before.
11. What is stored (read-only). No title, name, address or error text:
    ```sh
    docker compose -f infra/docker-compose.yml exec -T postgres psql -U postgres -d injaz_ai -c \
      "SELECT part, state, notes, since, checked_at FROM system_health ORDER BY part"
    ```
12. `make check` is green.

In development, Queues may say "Needs attention" because of old failed tasks. They leave after seven days.

Record the smoke in `research.md` §4.

## 2. Production: deploy

1. Commit, open the PR and merge. Deploy it alone.
2. `scripts/prod/deploy.sh <merged-commit-sha>`. It dumps the database, then migrates `0016 → 0017`. For a rollback follow
   §3, not the line it prints at the end.
3. **Checks** (read-only, `PGOPTIONS='-c default_transaction_read_only=on'`), two minutes after the deploy:
   ```sql
   SELECT version_num FROM alembic_version;                                  -- 0017
   SELECT count(*), min(checked_at) = max(checked_at), bool_and(fresh_until > now()) FROM system_health;   -- 8, t, t
   SELECT t.slug, r.name FROM tenant_role_capabilities c JOIN tenant_roles r ON r.id = c.role_id
     JOIN tenants t ON t.id = c.tenant_id WHERE c.capability_key = 'audit.view';                           -- injazedu, Admin
   ```
4. Work through A1–A4, A7 and A8. A5 and A6 are for development only.
5. `/health` is `ok`, and the moderation figures are unchanged.

## 3. Rollback

- **Only the recorder:** set `HEALTH_RECORD_INTERVAL_S=0` in the server's `.env` and recreate `ai-api`. The screen says
  "No report since …".
- **The whole release,** with the **current** image first, because an older one cannot read `0017`:
  1. take a dump;
  2. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0016`;
  3. deploy the earlier version (`93f0f5f`, or the latest `main` before this PR).

  Only the health table and `audit.view` are lost, custom roles' use of it included. The audit history stays, and the new
  account events with it. Between steps 2 and 3 the API logs one failed health round every 30 seconds, and nothing else is
  affected.
