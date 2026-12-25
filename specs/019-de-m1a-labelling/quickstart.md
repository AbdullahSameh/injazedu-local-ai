# Quickstart: DE-M1a — Labelling page and sampler

**Spec**: [spec.md](spec.md) · **Contracts**: [sampling.md](contracts/sampling.md), [labelling.md](contracts/labelling.md) ·
**Guide**: [`docs/runbooks/labelling-guide.md`](../../docs/runbooks/labelling-guide.md)

## 0. Before you start (development)

```sh
docker compose --env-file .env -f infra/docker-compose.yml --profile tools build migrate   # it may be stale
make migrate                                                                               # 0017 → 0018
make up                                                                                    # builds and starts the rest
```

The agent did this on 2026-12-25. Always pass `--env-file .env` to `docker compose` here: without it the services start with blank
settings and stop.

Nothing goes into `.env`. Development has few messages. A last day of **2026-10-21** gives the most: 42 bursts, 26 that the rules
open and 16 that they decline.

## 1. Development smoke

All in the panel, as the super admin. Use a second account in a private window where it says "as them".

1. **(US1)** Labelling › Label rounds › Start a round: last day 2026-10-21, 4 weeks, 50 and 50, 5 labelled twice. Within two
   minutes it says Ready, smaller than asked, with the counts per stratum. Starting another is refused.
2. **(US2)** Labelling › Label messages: label five bursts. Look for any hint of an item, an answer or a stratum. There is none.
3. Answer Yes: the question about harm appears, and is required. Answer No: it is gone.
4. Correct my last label: change it, and save.
5. **As a Telegram moderator:** neither screen is in the menu, and both addresses are refused. Organisation › Roles: give the
   role "Label messages". They see Label messages, and not Label rounds.
6. **As them:** label until the page says nothing is left. Give at least one burst another answer than yours.
7. **(US3)** Open the round: the disagreement is listed, without names. Settle it.
8. **(US4)** Compare the counts with what you did. Export them, and open the file: no text, no title, no name.
9. Close the round. As them: a save is refused.
10. Organisation › Audit history: "Started label round 1" and "Closed label round 1".
11. Platform › Features: switch Labelling off. Both screens are refused. Switch it on again: the round is still there.
12. Platform › System health: the scheduler lists "Label round check".
13. Switch the panel to Arabic, and read both screens and the guide.
14. What is stored (read-only). Numbers and fixed words only:
    ```sh
    docker compose --env-file .env -f infra/docker-compose.yml exec -T postgres psql -U postgres -d injaz_ai -c \
      "SELECT * FROM decision_labels ORDER BY id DESC LIMIT 5" -c "SELECT * FROM label_samples ORDER BY id DESC LIMIT 5"
    ```
15. `make check` is green, and the queue and incidents look as before.

The agent runs SC-1103 beside this, read-only: the rebuilt bursts against development's items. Record all of it in
`research.md` §4.

## 2. Production: deploy

1. Commit, open the PR and merge. Deploy it alone.
2. `scripts/prod/deploy.sh <merged-commit-sha>`. It dumps the database, then migrates `0017 → 0018`. For a rollback follow §4,
   not the line it prints at the end.
3. **Checks** (read-only, `PGOPTIONS='-c default_transaction_read_only=on'`):
   ```sql
   SELECT version_num FROM alembic_version;                                                    -- 0018
   SELECT t.slug, r.name, c.capability_key FROM tenant_role_capabilities c
     JOIN tenant_roles r ON r.id = c.role_id JOIN tenants t ON t.id = c.tenant_id
     WHERE c.capability_key IN ('labels.create', 'label_rounds.manage');                       -- injazedu, Admin, both
   ```
4. `/health` is `ok`, System health shows the new job, and the moderation screens and figures are unchanged.

## 3. The first round (DE-M1a-O1, DE-M0-O2…O4)

1. Approve the guide and the meaning of harm (G16).
2. Try it yourself: a round of 50 and 50 on an earlier period, a few labels, then close it. Use an earlier period so that you
   do not meet the same messages in the real round.
3. Organisation › Roles: give "Label messages" to those you named, by a role of their own or by the moderators' role.
4. Label rounds › Start a round, with the defaults: 100 and 100, 20 of each labelled twice.
5. When nothing waits: settle the disagreements, export the counts, close the round. Send the file or its numbers; DE-M1b starts
   from them.

## 4. Rollback

- **Only the screens:** Platform › Features › Labelling, off. The labels stay. This is the normal way back.
- **The whole release, before any label exists,** with the **current** image first, because an older one cannot read `0018`:
  1. take a dump;
  2. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0017`;
  3. deploy the earlier version (`681ab83`, or the latest `main` before this PR).
- **Once a label exists,** the downgrade refuses with `labels_exist`. Use the switch, and repair forward.
