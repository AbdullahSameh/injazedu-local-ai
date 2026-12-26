# Quickstart: CM-M1 — The messaging core, with a fake channel

**Spec**: [spec.md](spec.md) · **Contracts**: [messaging-core.md](contracts/messaging-core.md),
[messaging-policy.md](contracts/messaging-policy.md)

## 0. Before you start (development)

```sh
docker compose --env-file .env -f infra/docker-compose.yml --profile tools build migrate   # it may be stale
make migrate                                                                               # 0018 → 0019
make up                                                                                    # builds and starts the rest
```

Nothing goes into `.env`. Always pass `--env-file .env` to `docker compose` here.

## 1. Development smoke

There is nothing to click except one line in System health. The flows run in the tests, on `injaz_ai_test`.

1. **(agent)** `make check` is green. It holds A1–A9:
   ```sh
   cd apps/ai-api && uv run pytest tests/communication -v       # with check.sh's variables
   ```
2. **(operator)** Platform › System health: **Messaging** says Working; Queues lists nothing new; the scheduler has "Message
   dispatch". Switch to Arabic and read it again.
3. **(agent)** Stop the worker for three minutes. Worker says Stopped, and Messaging still says Working, because nothing waits.
   Start it again: no failed task appears, and only a few dispatches waited, one for each minute:
   ```sh
   docker compose --env-file .env -f infra/docker-compose.yml stop ai-worker
   docker compose --env-file .env -f infra/docker-compose.yml exec -T redis redis-cli llen dramatiq:channel_inbound   # 4 at most
   docker compose --env-file .env -f infra/docker-compose.yml start ai-worker
   ```
4. **(agent)** One row by hand in development's `inbound_events`, for `whatsapp_cloud` with an invented account. It stays
   `pending`, because no channel exists yet, and Messaging says "1 waiting" after two minutes. Remove that row afterwards, by its
   id.
5. **(operator)** The queue, incidents, alerts and figures look as before.

Record it in `research.md` §4.

## 2. Production: deploy

1. Commit, open the PR and merge. Deploy it alone (runbook §11.2, step 5).
2. `scripts/prod/deploy.sh <merged-commit-sha>`. It dumps the database, then migrates `0018 → 0019`. For a rollback follow §3, not
   the line it prints at the end.
3. **Checks** (read-only, `PGOPTIONS='-c default_transaction_read_only=on'`), ten minutes after the deploy and again the next day:
   ```sql
   SELECT version_num FROM alembic_version;                                                       -- 0019
   SELECT (SELECT count(*) FROM inbound_events), (SELECT count(*) FROM channel_accounts),
          (SELECT count(*) FROM outbound_messages), (SELECT count(*) FROM contacts);              -- 0, 0, 0, 0
   SELECT part, state, notes FROM system_health WHERE part IN ('messaging', 'queues', 'scheduler', 'worker');
   SELECT key, action, enabled_at, scope_approved_at FROM retention_classes ORDER BY key;         -- 9 rows, no approval
   ```
4. `/health` is `ok`. The moderation screens and figures are unchanged.
5. **The next morning:** `retention_daily` counted nine classes without an error.

**Nothing is switched on.** Nothing can be received before PF-M4a, or sent before CM-M2.

## 3. Rollback

An older image cannot read `0019`, so downgrade with the **current** one first:
1. take a dump;
2. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0018`;
3. deploy the earlier version (`75e8d1b`, or the latest `main` before this PR).

Nothing is lost, because the tables are empty. Between steps 2 and 3 the dispatcher logs one error every 5 seconds, and nothing
else is affected. **Once a customer's message or consent is stored** (from PF-M4a on), the downgrade refuses with
`customer_data_exist`: repair forward.

## 4. What comes next

- **PF-M4a:** the public address, the check of the signature on the bytes, and storage for files. It calls `record_inbound()`.
- **CM-M2:** the WhatsApp channel joins the list, and P2, P3 and P6–P9 the rules. It needs the test number (CM-M0).
- **CM-M3:** the inbox calls the functions of `0019`.
