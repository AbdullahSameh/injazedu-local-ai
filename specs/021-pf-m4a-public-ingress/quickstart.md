# Quickstart: PF-M4a — The public webhook address and the media store

**Spec**: [spec.md](spec.md) · **Contracts**: [ingress.md](contracts/ingress.md), [media-store.md](contracts/media-store.md)

## 0. Before you start (development)

```sh
make ingress-role                                                                          # the login, in both databases
docker compose --env-file .env -f infra/docker-compose.yml --profile tools build migrate   # it may be stale
make migrate                                                                               # 0019 → 0020
make up                                                                                    # Postgres keeps running (EC-6)
```

`make ingress-role` adds the missing lines to `.env`. Always pass `--env-file .env` to `docker compose` here.

## 1. Development smoke

1. **(agent)** `make check` is green. It holds A2, A3, A4, A5 and most of A7.
2. **(agent)** `make check-ingress-logs`: every failure of contract Q, and no planted word in any log.
   Then `curl -s http://127.0.0.1:18090/health`: `can_store` is true and `channels_open` is 0. A POST to
   `/webhooks/whatsapp_cloud` gets 404.
3. **(agent)** The drill, one minute, and the three-minute stop, against the container:
   ```sh
   DC="docker compose --env-file .env -f infra/docker-compose.yml" scripts/prod/ingress-drill.sh \
       --url http://ai-ingress:8080 --minutes 1
   ```
   Afterwards `/health` is as in step 2, and `injaz_ai_drill_test` and the temporary folder are gone.
4. **(agent)** The guard of the drill, crossed on purpose: a limit set below the normal value stops it in each part, and the service has its
   normal settings again.
5. **(agent)** Put two invented secrets into `.secrets/`. Stop Postgres, send a signed delivery: 503 within 5 seconds. Start it, send
   again: 200, one row. Stop Redis and the worker, send ten: ten rows. Then remove the rows by their ids, and the secrets.
6. **(operator)** Platform › System health: **Webhook address** says Working, "No channel is open yet". Read it in Arabic too.
7. **(operator)** The queue, incidents, alerts and figures look as before.

Record it in `research.md` §4.

## 2. Production: deploy

**First:** CM-M1's next-day check has passed (T1246). Take a quiet hour on a working day.

1. **DNS (O1).** In Cloudflare, zone `injazedu.co`: A, name `hooks`, content `84.46.248.13`, **DNS only** (grey), no AAAA. Check:
   `dig +short @1.1.1.1 hooks.injazedu.co`.
2. **Commit, open the PR and merge.** Deploy it alone (runbook §11.2, step 6).
3. **The login, then the deploy,** on the server. The first line brings the script there (F83):
   ```sh
   cd /var/www/injazedu-ai/repo
   git fetch origin && git checkout --detach <merged-commit-sha>
   scripts/prod/ingress-role.sh                 # prints "ai_ingress ready", and no value
   scripts/prod/deploy.sh <merged-commit-sha>   # dump, 0019 → 0020; Postgres is not restarted
   ```
   It ends only when the new service can store. **Do not use the rollback line it prints this time;** use §4.
4. **The agent checks, read-only:** revision `0020`; Postgres has the start time from before the deploy; the login's rights as data-model §1; every part of System health; the logs of all services;
   moderation as before. Nobody outside can reach the service yet.
5. **Open the address (O2):**
   ```sh
   ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && sudo bash scripts/prod/sudo/02-nginx-certbot.sh'
   ```
   It adds `hooks.injazedu.co` and leaves the other two sites as they are. `https://hooks.injazedu.co/` gives 404.
6. **The drill (A1, A2, A7, ISS-50),** about 19 minutes, in a quiet hour. It must run before any real secret is set. It first watches the
   server for a minute, and stops by itself at a limit of [contract G](contracts/ingress.md#g--the-guard-of-the-drill):
   ```sh
   scripts/prod/ingress-drill.sh
   ```
   Every line must say pass. If it stopped by itself, it says which limit was crossed; everything is back as before, and we look at it
   together before another try. Then look for the drill's planted token, which it prints at the end, in nginx's logs. The answer must be 0:
   ```sh
   sudo grep -c <planted-token> /var/log/nginx/injazedu-ai-hooks.log /var/log/nginx/access.log /var/log/nginx/error.log
   ```
   *Amended by PF-M4b (2026-12-28): nginx's logs get a new name every midnight, so this finds nothing the next day, whether the token was logged or not. And it puts the
   token on a command line that sudo logs. Use the loop in 022 `quickstart.md` §2, step 5.*
7. **The next day,** the agent reads again: no delivery stored, no warning in the logs, `/health` is `ok`, memory (SC-1313).

**Nothing is switched on.** The address is reachable, and closed.

## 3. The secrets (O3)

**Not needed for this release.** They open the channel, so set them when CM-M2 starts, in your own terminal:

```sh
ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && scripts/prod/set-secret.sh whatsapp_cloud app_secret'
ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && scripts/prod/set-secret.sh whatsapp_cloud verify_token'
ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && scripts/prod/set-secret.sh whatsapp_cloud access_token'
```

- `app_secret`: Meta app › App settings › Basic. `verify_token`: a long random text of your own, the same one in the Meta app.
  `access_token`: the System User token.
- **To change the app secret:** reset it in Meta, then set it here at once. Deliveries in between are refused, and Meta sends them again.
- **To close the channel:** `rm /var/www/injazedu-ai/secrets/ingress/whatsapp_cloud/app_secret`. It works at once.

## 4. Rollback

- **Close the address only:** `sudo rm /etc/nginx/sites-enabled/hooks.injazedu.co && sudo nginx -t && sudo systemctl reload nginx`. Meta keeps
  its deliveries for up to 7 days.
- **The whole release.** An older image cannot read `0020`, so downgrade with the **current** one first:
  1. take a dump;
  2. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0019`;
  3. `scripts/prod/deploy.sh 4140e59` (or the latest `main` before this PR). It removes the container of `ai-ingress`.
     Postgres keeps running.

  Stored deliveries stay. The login, the secrets and the volume stay unused, and do no harm.

## 5. What comes next

- **CM-M2:** the WhatsApp channel, its download job on the media store, the real secrets, and the webhook in the Meta app:
  `https://hooks.injazedu.co/webhooks/whatsapp_cloud`. Its item E9 is the warning for wrong signatures (EC-7).
- **CM-M3:** the permission that opens the download route.
- **PF-M0, before the pilot:** an outside monitor for the address (contract L1), and a backup that includes `media-data`.
