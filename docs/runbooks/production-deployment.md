# Production deployment — Contabo VPS

The whole stack runs on one Contabo VPS (`sambo@84.46.248.13`) in Docker, behind the host's existing
nginx and certbot. Only LLM inference may later move to a GPU host (§10).

- **Plan of record:** `docs/plan/side/contabo-production-deployment-plan.md`.
- **Development is unchanged:** `.env.example`, `make up` on the Mac, Ollama native. This runbook is
  production only.

> **Never on production:** `make check`, `make test`, `make test-php`, `make test-db-reset`, `make migrate-down`,
> `make down-hard`, `php artisan db:seed`, `docker compose down -v`, `docker system prune --volumes`
> (§12). The Makefile and `scripts/check.sh` refuse the first six where `.env` has
> `DEPLOYMENT_ENV=production`.

## 1. Architecture

```
Internet ─443─▶ host nginx ─┬─ ai-control.injazedu.co ─▶ 127.0.0.1:18080 ─▶ ai-control (FrankenPHP)
                            ├─ ai.injazedu.co: GET /health/live only ─▶ 127.0.0.1:18000 ─▶ ai-api
                            └─ hooks.injazedu.co: /webhooks/whatsapp_cloud only ─▶ 127.0.0.1:18090 ─▶ ai-ingress
Compose project "injazedu-local-ai", network 172.31.240.0/24 — nothing else published:
  postgres (pgvector 0.8.6, pg16)   redis (AOF)   ai-worker   ai-media   ai-classifier   ai-telegram
  ollama (0.40.4, CPU) ◀── reached through model_profiles.base_url
```

| Service | Role | Restart | Memory |
|---|---|---|---|
| `postgres` | `pgvector/pgvector:0.8.6-pg16-bookworm`, volume `postgres-data` | unless-stopped | 1g |
| `redis` | Dramatiq broker, AOF on, `noeviction`, volume `redis-data` | unless-stopped | 256m |
| `ollama` | CPU inference, CPUs 1–5, one model loaded, one request at a time, volume `ollama-models` | unless-stopped | `OLLAMA_MEM_LIMIT` (6500m) |
| `ai-api` | FastAPI: `/health`, diagnostics | unless-stopped | 512m |
| `ai-worker` | Dramatiq `default`, `channel_inbound` and `channel_outbound` queues | unless-stopped | 768m |
| `ai-media` | Dramatiq `channel_media`: files from and to WhatsApp, 4 threads (CM-M2). Alone, so that a large file holds up neither a reply nor moderation | unless-stopped | 384m |
| `ai-classifier` | `moderation_attention` + `moderation_classify`, 1 thread | unless-stopped | 384m |
| `ai-telegram` | `getUpdates` poller; **token blank until go-live**, so it exits 0 | **on-failure** | 256m |
| `ai-ingress` | Receives channels' signed deliveries and stores them, as a login that can do nothing else (PF-M4a). Closed while no secret is set | unless-stopped | 192m |
| `ai-control` | Laravel/Filament (`Dockerfile.prod`), volume `control-storage` | unless-stopped | 512m |

The volume `media-data` holds customers' files and the files of replies: written by `ai-media` alone, read by `ai-control`. **It exists nowhere else: a database dump does not hold it (§9).**
The volume `uploads-data` holds the file of a reply for a moment, until `ai-media` has checked and stored it. What is left there after a day is removed. It needs no backup.

Laravel never calls FastAPI; both share Postgres. Telegram is polled, so nothing outside calls the
API. The production override is `infra/docker-compose.prod.yml`; its header lists everything it
changes against the base file.

**Amended by PF-M4a (2026-12-27)**. Still true of `ai-api`. Providers' webhooks go to `hooks.injazedu.co`, which `ai-ingress`
answers. `ai-ingress` needs Postgres alone: no Redis, no model, and no setting but its own database address.

## 2. Layout and environment

```
/var/www/injazedu-ai/
├── repo/          git checkout (detached at the deployed commit); .env lives here (mode 600)
├── fixtures/      real labelled messages for smoke/qualify (0700, files 0600) — never in Git
├── secrets/vault/ the keys that open the channels' secrets (0700, files 0600), written only by
│   │              scripts/prod/vault-keys.sh. The secrets themselves are in the database, encrypted (PF-M4b)
│   ├── ingress/   mounted in ai-ingress only: app secrets and verify tokens
│   └── worker/    mounted in ai-worker and ai-media: app secrets and access tokens
└── dumps/         pg_dump files written before each migration (§9)
```

**`.env`:**
- It is generated once by `scripts/prod/init-env.sh` from `.env.production.example`. The script fills
  every password and the `APP_KEY` with random values and prints none.
- To change a value, edit it with `ssh -t sambo@84.46.248.13 'nano /var/www/injazedu-ai/repo/.env'`.
- Then recreate the services that read it: `scripts/prod/dc up -d <service>…`. A plain `restart`
  does not re-read `.env`.
- **Role passwords are fixed at the volume's first start.** Rotating one means `ALTER ROLE … PASSWORD`
  in `psql` plus the `.env` edit (both the `*_PASSWORD` and the `*_DATABASE_URL`).
- **`ai_ingress` is the exception:** change `AI_INGRESS_PASSWORD` and `INGRESS_DATABASE_URL` in `.env`, run
  `scripts/prod/ingress-role.sh`, then `scripts/prod/dc up -d ai-ingress`. No restart of Postgres.

**Values production sets differently from development:**

| Setting | Value | Note |
|---|---|---|
| `DEPLOYMENT_ENV` | `production` | |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Feeds the `/health` probe only |
| `API_HOST_PORT` / `CONTROL_HOST_PORT` | 18000 / 18080 | |
| `WEBHOOK_BASE_URL` | `https://hooks.injazedu.co` | The base of every webhook address that the panel shows. Without the line this is the default |
| `INGRESS_HOST_PORT` | 18090 | nginx's file names it too. `scripts/prod/ingress-role.sh` adds this line, `AI_INGRESS_PASSWORD` and `INGRESS_DATABASE_URL` |
| `WORKER_PROCESSES` | 1 | |
| `MODERATION_PROMPT_VERSION` | `classify_v2` | |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | blank | See §5 |
| `TELEGRAM_BOT_TOKEN` | blank | See §11 |
| `MODERATION_AI_ATTENTION_FROM` / `MODERATION_ATTENTION_PROMPT_VERSION` | blank | No attention instruction is qualified |
| `MODERATION_PANEL_BASE_URL` | `https://ai-control.injazedu.co` | TG-M6: an alert's "open in the panel" link. Blank means alerts carry none. Read by `ai-worker` and `ai-telegram`; recreate both after a change |

**Commands:**
- `scripts/prod/dc <compose args>` is `docker compose` with both files and `.env`.
- **`make` is not installed on the server** (an Ubuntu default), so this runbook uses the
  `scripts/prod/dc` forms. If you install it (`sudo apt install make`), `make <target>` works too:
  on production it adds the override automatically and refuses the destructive targets.

## 3. Privileged steps (the operator runs them)

Nothing in this deployment uses passwordless sudo. Each script states in its header exactly what it
changes. You read it, then run it yourself and type the sudo password in your own terminal.

| Script | When | Changes |
|---|---|---|
| `scripts/prod/sudo/00-readonly-report.sh` | Before deploying, and any time | **Nothing.** Prints ufw, `nginx -t`, journal size and top writers (counts only), unattended-upgrades runs, and certificate names and expiry |
| `scripts/prod/sudo/01-bootstrap.sh` | Once | `/var/www/injazedu-ai/{repo,dumps,fixtures}`, a 4 GiB `/swapfile` plus its fstab line, `vm.swappiness=10` |
| `scripts/prod/sudo/02-nginx-certbot.sh` | Once DNS resolves (§4), and again when a release adds a site | Five nginx files plus three symlinks, never over an existing one; `nginx -t` (rolls back on failure), reload, `certbot --nginx` per domain |
| `scripts/prod/sudo/05-hooks-address.sh` | Once, after PF-M4b's deploy | One line of `hooks.injazedu.co`'s site file and the log format in `conf.d`, with a dated copy first. `nginx -t`, reload, one test call; it puts both files back if anything is wrong. Running it again changes nothing |
| `scripts/prod/sudo/06-panel-uploads.sh` | Once, after CM-M2's deploy | One `location` in `ai-control.injazedu.co`'s site file, and two zones in our limits file: files up to 100 MB, five at a time, at the one address where the panel takes uploads, 2 MB everywhere else as before. A dated copy first, `nginx -t`, reload, two test calls; it puts the file back if anything is wrong. Running it again changes nothing |
| `scripts/prod/sudo/03-maintenance-journald.sh` | Maintenance window only (§13) | Dry run by default; `--apply` caps the journal at 1 GiB |

**Without sudo,** also run by the operator (PF-M4a, PF-M4b):

| Script | When | Changes |
|---|---|---|
| `scripts/prod/ingress-role.sh` | Before the first deploy that holds `0020`, and on a new server | Creates the login `ai_ingress` on the running database, and three lines in `.env`. Postgres keeps running |
| `scripts/prod/vault-keys.sh prepare` | Before the first deploy that holds `0021`; the deploy does it too | The key folders. Running it again changes nothing |
| `scripts/prod/vault-keys.sh create` | Once, after that deploy | One key for each of the two services. Until then the panel refuses to save a secret, and says why |
| `scripts/prod/vault-keys.sh status` | Any time | **Nothing.** Per service: its key, and how many values it can open |
| `scripts/prod/vault-keys.sh rotate <ingress\|worker>` | When a key may have leaked, or as a habit once a year | A new key; every value is encrypted again. Deliveries go on |
| `scripts/prod/vault-keys.sh new <ingress\|worker>` | When a key file is lost | A new key. The values of that service must be entered again in the panel |
| `scripts/prod/ingress-drill.sh` | Once after PF-M4a's deploy (19 minutes), once after PF-M4b's (`--short`, 4 minutes); in a quiet hour, while no address receives | Nothing in the end. Meanwhile the service has a database, keys and secrets of its own. A guard stops it when the server gets busy |

Channel secrets are entered in the panel: Platform › Meta apps, and Organisation › Channels. No script and no file holds one (PF-M4b).

Scripts 00 and 01 run before the repository is on the server, so copy them from the Mac first:

```bash
ssh sambo@84.46.248.13 'mkdir -p ~/injazedu-ai-sudo'
scp scripts/prod/sudo/00-readonly-report.sh scripts/prod/sudo/01-bootstrap.sh sambo@84.46.248.13:~/injazedu-ai-sudo/
ssh -t sambo@84.46.248.13 'sudo bash ~/injazedu-ai-sudo/00-readonly-report.sh'
ssh -t sambo@84.46.248.13 'sudo bash ~/injazedu-ai-sudo/01-bootstrap.sh'
```

Later scripts run from the checkout:
`ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && sudo bash scripts/prod/sudo/02-nginx-certbot.sh'`.

## 4. DNS and HTTPS

In Cloudflare, zone `injazedu.co`:

| Type | Name | Content | Proxy | TTL |
|---|---|---|---|---|
| A | `ai` | `84.46.248.13` | **DNS only** (grey) | Auto |
| A | `ai-control` | `84.46.248.13` | **DNS only** (grey) | Auto |
| A | `hooks` | `84.46.248.13` | **DNS only** (grey) | Auto |

- Add no AAAA record for now.
- Check with `dig +short @1.1.1.1 ai.injazedu.co` before running script 02.
- Let's Encrypt (HTTP-01) then reaches nginx directly, as for the host's other sites, and the existing
  `certbot.timer` renews the certificates.
- **If you ever switch the proxy on (orange cloud):** set SSL/TLS to *Full (strict)* for these
  hostnames first, or you get a redirect loop. The real client address would then arrive in
  `CF-Connecting-IP`, and nginx would need a `real_ip` configuration for it.

**What the three sites do:**
- **ai-control:** proxies everything to the panel and redirects `/` to `/admin`.
  - Every `X-Forwarded-*` header is set by nginx, overwriting the client's. The panel trusts these
    headers only from the network gateway (`TRUSTED_PROXIES=172.31.240.1`,
    `apps/ai-control/config/trustedproxy.php`).
  - Rate limits: 10 r/s (burst 40) per address; `/admin/login` 10 per minute (burst 10).
  - Filament also throttles failed logins per client address.
  - Security headers; HSTS added by certbot.
- **ai:** only `GET /health/live`. Everything else returns 404 (`/health`, `/docs`, `/openapi.json`,
  `/v1/*`). The full `/health` is for the host only: `curl -s http://127.0.0.1:18000/health`.
- **hooks:** only `/webhooks/whatsapp_cloud`, at most 4 MB, 50 calls a second (burst 200) per address. Everything else returns 404.
  - Its access log, `/var/log/nginx/injazedu-ai-hooks.log`, names no query and no other path, because the first call of a provider
    has our verify token in the query. For the same reason it has **no error log** and its own redirect from plain HTTP
    (certbot runs with `--no-redirect` for it). Do not add `$request`, `$args` or an `error_log` to its file.
  - `make check-ingress-logs` (development) proves it with planted words. Run it after every change of these two files.

## 5. First deployment

On the server, as `sambo`, after §3 scripts 00 and 01:

```bash
git clone git@github.com:AbdullahSameh/injazedu-local-ai.git /var/www/injazedu-ai/repo
cd /var/www/injazedu-ai/repo
scripts/prod/init-env.sh                       # .env, mode 600, random secrets, nothing printed
scripts/prod/dc up -d postgres                 # the two logins below need it, and the migrations need them
scripts/prod/retention-role.sh
scripts/prod/ingress-role.sh
CONFIRM_MIGRATIONS=yes scripts/prod/deploy.sh <pushed-commit-sha>
```

`deploy.sh`:
1. builds the images;
2. starts Postgres, which initialises roles and `vector`, without a test database;
3. applies Alembic 0001–0008 to the empty database;
4. starts every service and waits for `/health` and `/up`.

**Then:**

```bash
scripts/prod/dc --profile tools run --rm migrate python -m app.scripts.seed_profiles   # idempotent
scripts/prod/set-model-endpoint.sh http://ollama:11434/v1 --provider ollama
scripts/prod/dc exec ollama ollama pull gemma4:e2b-it-qat
scripts/prod/dc exec ollama ollama pull embeddinggemma:300m-qat-q4_0
```

**The panel account.** Run this in your own terminal. You type the address and password, they go
straight into a one-off container, and they are never stored in `.env` or the running container:

```bash
ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && read -rp "Email: " ADMIN_EMAIL && read -rsp "Password: " ADMIN_PASSWORD && echo && export ADMIN_EMAIL ADMIN_PASSWORD && scripts/prod/dc run --rm -e ADMIN_EMAIL -e ADMIN_PASSWORD ai-control php artisan app:seed-admin'
```

Running it again with the same address resets that account's password.

**The moderation profile** stays inactive until §8's smoke test and qualification pass. Then: panel →
Model Profiles → `ollama-gemma4-e2b-moderation` → Active. It does nothing until Telegram is live (§11).

## 6. Updating

1. On the Mac: `make check` passes.
2. You commit and push.
3. On the server:

```bash
cd /var/www/injazedu-ai/repo
scripts/prod/deploy.sh <commit-sha>
```

`deploy.sh` does the following:
- refuses if tracked files changed;
- creates the folders of the vault's keys if they are missing (PF-M4b); it needs no key;
- checks out the commit and builds every image, including the `migrate` tool image;
- if migrations are pending, lists them, writes a dump to `../dumps/`, and asks before applying them
  (`CONFIRM_MIGRATIONS=yes` answers for you);
- recreates the changed services and health-gates them. If only `ai-media` does not stay up, the rest is deployed and the script ends with an error that names it (CM-M2);
- prints the rollback command.

**When the postgres service's settings change** (e.g. `jit=off`, 2026-11-11), its `up -d postgres`
step recreates the container. The database is unreachable for a few seconds, and the volume is kept.
The panel and the workers reconnect on their own. Afterwards,
`scripts/prod/dc exec -T postgres psql -U postgres -d injaz_ai -Atc 'show jit'` prints `off`.

**Before answering `yes`, read the pending migrations.** If one drops or rewrites existing data, stop
and decide first.

## 7. Everyday operations

**Status:**
```bash
scripts/prod/dc ps
curl -s http://127.0.0.1:18000/health | python3 -m json.tool
```
The `/health` output has three required components: database, broker and worker heartbeat.

**The webhook service** (`ai-ingress`) has its own report, for the host only: `curl -s http://127.0.0.1:18090/health`. `can_store`
must be true. It never changes the API's `/health`.

**Files from and to WhatsApp** (`ai-media`): the panel's part **Channel files** says how many wait and since when. If the service stands still, messages and replies without a file go on, and
files are fetched afterwards: Meta keeps them for 7 days. It writes nothing more while less than a tenth or 5 GB of the disk is free.

Since PF-M3.2 the panel shows the same without the server: **Platform › System health** (super admins). It lists eleven parts,
each with a word, since when, and why, and is stricter than `/health`: a bot that stopped itself, or a stopped
`ai-classifier` beside a running `ai-worker`, shows there while `/health` stays `ok`. "No report since …" means that
`ai-api` is not writing: look at its logs, and check that `HEALTH_RECORD_INTERVAL_S` is not 0.

**Logs** are JSON lines; message text is never logged:
```bash
scripts/prod/dc logs -f --tail 200 ai-classifier
```

**Restart a service:**
```bash
scripts/prod/dc restart ai-worker
```
After a `.env` change, use `scripts/prod/dc up -d ai-worker ai-classifier` instead.

**Stop or start everything** (volumes are kept):
```bash
scripts/prod/dc stop
scripts/prod/dc up -d
```

**Queues:**
```bash
scripts/prod/dc exec redis redis-cli LLEN dramatiq:moderation_classify
```
- `dramatiq:<queue>` holds pending messages;
- `dramatiq:<queue>.DQ` holds delayed ones;
- `ZCARD dramatiq:<queue>.XQ` counts dead-lettered ones.

**Reading a WhatsApp message or file again** (CM-M2). Only after the reason is gone, for example after a deploy that knows the new
kind of message. Nothing arrives twice: a message that is stored already is left as it is. Make a dump first (§9), then run one of
the two with `scripts/prod/dc exec -T postgres psql -U postgres -d injaz_ai <<'SQL'` … `SQL`.

Messages that failed or could not be read (System health: "Channel messages that could not be processed", "Messages that could not
be read"):
```sql
UPDATE inbound_event_parts SET state = 'pending', attempts = 0, process_error = NULL, processed_at = NULL,
       parse_complete = NULL, dispatched_at = NULL, unreadable_messages = 0
WHERE state = 'failed' OR unreadable_messages > 0;
```
Files that were not fetched. Meta keeps a file for 7 days, so an older one stays lost:
```sql
UPDATE message_attachments a SET download_state = 'pending', attempts = 0, last_error = NULL, claimed_at = NULL, not_before = now()
FROM messages m
WHERE m.tenant_id = a.tenant_id AND m.id = a.message_id AND m.received_at > now() - interval '7 days'
  AND a.download_state IN ('failed', 'expired', 'rejected');
```

**Resources:**
```bash
docker stats --no-stream
free -h
df -h /
scripts/prod/dc exec ollama ollama ps
docker system df -v | grep injazedu
```

**Model latency, last 24 hours** (no message text):
```bash
scripts/prod/dc exec -T postgres psql -U postgres -d injaz_ai -c "
  SELECT p.name, count(*) AS calls, count(*) FILTER (WHERE NOT r.ok) AS failed,
         percentile_disc(0.5)  WITHIN GROUP (ORDER BY r.latency_ms) AS p50_ms,
         percentile_disc(0.95) WITHIN GROUP (ORDER BY r.latency_ms) AS p95_ms
  FROM model_runs r JOIN model_profiles p ON p.id = r.model_profile_id
  WHERE r.created_at > now() - interval '24 hours' GROUP BY p.name;"
```

**Logs on disk:** container logs rotate at 10 MB × 5 per service. Host nginx keeps its own logs under
`/var/log/nginx/`.

**Connecting a database client** (TablePlus, DBeaver, …). Postgres is published on the server's
`127.0.0.1:${POSTGRES_HOST_PORT}` (5434) only, never the internet, so a client reaches it through an
SSH tunnel. The address is fixed: it survives deploys that recreate the container.

| Field | Value |
|---|---|
| Connection type | PostgreSQL, **Over SSH**; tag it *Production* |
| Host / Port | `127.0.0.1` / `5434` |
| User | `ai_control` (reads and writes data, cannot change the schema). Never `postgres`, the superuser |
| Password | `AI_CONTROL_PASSWORD` from the **server's** `.env` (not the example file, not the Mac's `.env`) |
| Database | `injaz_ai` |
| SSL mode | Disable (the SSH tunnel already encrypts) |
| SSH server / port / user / key | `84.46.248.13` / `22` / `sambo` / the key you use for `ssh` |

Read the password in your own terminal, never pasted into a chat or a ticket:
```bash
ssh sambo@84.46.248.13 "grep '^AI_CONTROL_PASSWORD=' /var/www/injazedu-ai/repo/.env | cut -d= -f2-"
```
This is live data, students' messages included. Browse; do not edit rows by hand — the panel's actions
are the audited write path.

## 8. Models

**Endpoints** are data: see `scripts/prod/set-model-endpoint.sh --show` and §10. The runtime settings
are fixed in the override:
- `OLLAMA_CONTEXT_LENGTH=8192` (the profile's `num_ctx` is ignored over `/v1`);
- `NUM_PARALLEL=1`;
- `MAX_LOADED_MODELS=1`;
- `FLASH_ATTENTION=1`;
- `KEEP_ALIVE=24h`;
- **`LLAMA_ARG_THREADS` = `OLLAMA_THREADS` (5), always the number of CPUs in `OLLAMA_CPUSET`.**
  llama.cpp counts the host's cores and ignores the container's CPU set. With one thread more than
  CPUs, generation fell from 18.3 to 0.2 tokens/s (measured 2026-10-16). Change both together.

**Pull or update a model.** Tags are pinned; verify a new tag on ollama.com before pulling it:
```bash
scripts/prod/dc exec ollama ollama pull <tag>
scripts/prod/dc exec ollama ollama list
scripts/prod/dc exec ollama ollama rm <tag>
```

**Upgrade Ollama itself:** change the `ollama/ollama` tag in the override, deploy, then **re-run the
qualification**, because a runtime change can change answers.

**Fixtures** go in `/var/www/injazedu-ai/fixtures/` and are copied from the Mac. They are never in Git,
and the smoke and qualify commands never print their text:
```bash
F=~/Projects/injaz-m5-fixtures
scp -p "$F/real-moderation.jsonl" "$F/real-attention.jsonl" "$F/real-attention-extra.jsonl" \
       "$F/real-attention-fresh-v1.jsonl" sambo@84.46.248.13:/var/www/injazedu-ai/fixtures/
ssh sambo@84.46.248.13 'chmod 600 /var/www/injazedu-ai/fixtures/*.jsonl && cd /var/www/injazedu-ai/fixtures && sha256sum *.jsonl'
(cd "$F" && shasum -a 256 real-moderation.jsonl real-attention.jsonl real-attention-extra.jsonl real-attention-fresh-v1.jsonl)
```

**Smoke and qualify E2B** before activating the moderation profile:
```bash
# one structured generation + one embedding
scripts/prod/dc --profile tools run --rm migrate python -m app.scripts.smoke_llm
# the real labelled messages, through the inactive profile
scripts/prod/dc --profile tools run --rm -T migrate python -m app.scripts.smoke_moderation \
  --profile ollama-gemma4-e2b-moderation --prompt classify_v2 \
  < /var/www/injazedu-ai/fixtures/real-moderation.jsonl
# the qualification (read-only)
scripts/prod/dc --profile tools run --rm -T -v /var/www/injazedu-ai/fixtures:/fixtures:ro migrate \
  python -m app.scripts.qualification --task moderation --profile ollama-gemma4-e2b-moderation \
  --prompt classify_v2 --fixtures-dir /fixtures --repeat 2
```
The smoke and qualify commands write no `model_runs` rows; only the live classifier does.
- Activate only on **QUALIFIED**.
- Moderation gates Q5–Q8, Q11 and Q12; latency is reported, not gated.
- Never edit a prompt or threshold to make it pass.

**E4B is measurement only, never activated.** It is 6.1 GB on disk and 7.3 GB loaded in the
container, so measure it alone:
1. Unload E2B (`scripts/prod/dc exec ollama ollama stop gemma4:e2b-it-qat`). Confirm `free -h` shows
   swap on and at least 8.5 GB available; if not, also run `scripts/prod/dc stop ai-worker ai-control`.
2. Set `OLLAMA_MEM_LIMIT=8500m` in `.env`, then run `scripts/prod/dc up -d ollama`.
3. Pull `gemma4:e4b-it-qat`. Then run the attention smoke and/or the attention qualification, and
   watch `docker stats`:
   - `scripts/prod/dc --profile tools run --rm -T migrate python -m app.scripts.smoke_attention
     --profile ollama-gemma4-e4b-attention --prompt attention_v1
     < /var/www/injazedu-ai/fixtures/real-attention.jsonl`;
   - the qualification command above with `--task attention --profile ollama-gemma4-e4b-attention
     --prompt attention_v1`.
4. Unload E4B with `scripts/prod/dc exec ollama ollama stop gemma4:e4b-it-qat`. Restore
   `OLLAMA_MEM_LIMIT=6500m`, run `scripts/prod/dc up -d` and any started services, then load E2B again
   (its first call after a recreate takes 17–22 s).

**Measured on this host (2026-10-16, 5 threads on CPUs 1-5, Ollama 0.40.4):**

| | E2B `gemma4:e2b-it-qat` (active) | E4B `gemma4:e4b-it-qat` (measurement only) |
|---|---|---|
| Pull | 156 s, 4.3 GB | 224 s, 6.1 GB |
| Cold load | 17–22 s | 17 s |
| Generation (64-token test; the shared vCPUs vary from run to run) | 13.6–18.3 tokens/s | 9.7 tokens/s (one run) |
| Memory loaded | `ollama ps` 4.0 GB; container 4.6–4.8 of 6.35 GiB | `ollama ps` 6.1 GB; container 7.3 of 8.3 GiB; peak at the 8.3 GiB cap (page cache), no OOM; host 3.0 GB available |
| Moderation, `classify_v2`, qualification (176 calls) | **QUALIFIED**; median 4,995 ms, p95 8,496 ms | not run |
| Attention, `attention_v1`, smoke on `real-attention.jsonl` (18 model calls) | not run | clear lines 0 missed, 0 opened wrongly; 5 of 9 ambiguous lines answered `informing` (as on the Mac); median 2,579 ms, warm max 8,859 ms, first call 30 s |

- **Classifier throughput** is bound by the model: one call at a time, about 12 messages a minute at
  the median and 7 at p95. The `default` queue drained 100 diagnostics pings in 1.4 s.
- **Restart:** `scripts/prod/dc restart` is healthy again in about 30 s; `down` + `up -d` in about 45 s,
  with every volume intact.
- **Steady state with E2B:** host about 6.7 of 11.7 GB used, about 5.2 GB available, swap unused.
- E4B halves generation speed and leaves the host only about 3 GB, so it is not an option on this
  server next to the other sites. If it is ever wanted, move inference to a GPU host (§10).

## 9. Database: migrations, export, import, rollback

**Migrations** are additive Alembic revisions applied by `deploy.sh` as `ai_migrator`. Never apply them
as another role, or new tables lose the automatic grants to `ai_app` and `ai_control`. To inspect:
```bash
scripts/prod/dc --profile tools run --rm migrate alembic current
scripts/prod/dc --profile tools run --rm migrate alembic history --indicate-current
```

**Export** (any time; `deploy.sh` does it before migrating):
```bash
( umask 077; scripts/prod/dc exec -T postgres pg_dump -U postgres -d injaz_ai -Fc \
    > /var/www/injazedu-ai/dumps/injaz_ai-$(date -u +%Y%m%dT%H%M%SZ).dump )
```

**Import over the live database.** This replaces all its data, so first stop everything that writes:
```bash
scripts/prod/dc stop ai-api ai-worker ai-media ai-classifier ai-telegram ai-ingress ai-control
scripts/prod/dc exec -T postgres pg_restore -U postgres -d injaz_ai --clean --if-exists --single-transaction \
  < /var/www/injazedu-ai/dumps/<file>.dump
scripts/prod/dc up -d
```

**Import onto a new server:**
1. First deployment (§5) **without** `deploy.sh`'s migration step: start only `postgres`, then run `retention-role.sh` and
   `ingress-role.sh`, because the dump's grants name both logins.
2. `pg_restore -d injaz_ai` the dump; owners and grants come with it, because initdb created the roles.
3. Then `deploy.sh`, which finds the database already at head.
4. **The channels' secrets** (PF-M4b): a dump holds them encrypted, and never the keys. Copy `secrets/vault/` from the old server directly, not
   through a backup. Without it, run `scripts/prod/vault-keys.sh new ingress` and `new worker`, and enter every secret again in the panel.
5. **Customers' files** (CM-M2) are not in the dump. Copy them as well, or the conversations show names of files that nobody can open:
   ```bash
   # on the old server, then on the new one
   ( umask 077; scripts/prod/dc exec -T ai-media tar -C /media -cf - . > /var/www/injazedu-ai/dumps/media-$(date -u +%Y%m%d).tar )
   scripts/prod/dc exec -T ai-media tar -C /media -xf - < /var/www/injazedu-ai/dumps/media-<date>.tar
   ```
   It is private data of customers: remove the copy when it is no longer needed.

**Rollback:**
- **Code only** (no migration ran): `scripts/prod/deploy.sh <previous sha>`. The previous deploy printed
  it.
- **A migration ran:** import the `dumps/…-before-<sha>.dump` file written by that deploy (above), then
  `scripts/prod/deploy.sh <previous sha>`.
- **Once customers' messages arrive (CM-M2), never import an older dump to undo a release:** it would lose what came since. Switch off sending and receiving in the panel, and repair
  forward (`specs/023-cm-m2-whatsapp-channel/quickstart.md` §5).

**Backups.** Contabo Auto Backup copies the whole disk daily (10 versions), including Docker volumes.
- **Its restore is whole-VPS only:** it rolls back every site on the host. It is the last resort.
- A file-level copy of a running Postgres is not guaranteed consistent; the dumps are the reliable
  restore point for this database.
- **It holds the vault's keys beside the encrypted secrets,** because it copies the whole disk (PF-M4b). So whoever gets into the Contabo account can
  open them, as they could read `.env` before. Two-factor sign-in on that account is the protection. A dump file alone opens nothing: never copy
  `secrets/vault/` to where the dumps are kept.

## 10. Switching the inference endpoint (a future GPU host)

Each profile's `base_url` (Postgres, `model_profiles`) decides where its calls go. The gateway already
supports `provider` `ollama` or `vllm`, plus a Bearer key through the profile's `api_key_env`, so no
code change is needed.

1. Run the inference server on the GPU host with the same model and the same runtime version:
   - **Ollama 0.40.4** with the same tags, behind a proxy that checks a Bearer token; or
   - **vLLM** with `--api-key` and `--max-model-len 8192`.

   Expose it only over HTTPS, firewalled to `84.46.248.13`, or only inside a WireGuard/Tailscale
   tunnel.
2. Put the key in `.env` (`INFERENCE_API_KEY=…`), then run
   `scripts/prod/dc up -d ai-worker ai-classifier`. The override already passes the variable through.
3. In the panel, create a new **inactive** profile:
   - same role, model and params;
   - `base_url https://<gpu-host>/v1`;
   - `api_key_env INFERENCE_API_KEY`.

   Alternatively, move an existing profile with
   `scripts/prod/set-model-endpoint.sh https://<gpu-host>/v1 <profile>`.
4. **Qualify it on that host** (the qualification command in §8, with the new profile). A model is qualified on the host that
   serves it.
5. Activate it in the panel; one profile is active per role.
6. Optional: point `OLLAMA_BASE_URL` at the remote for the `/health` probe. That probe speaks Ollama's
   API, so with vLLM it reports the optional `model_runtime` component as unreachable.
7. Stop the local runtime with `scripts/prod/dc stop ollama`. To keep `deploy.sh` from starting it
   again, move `ollama` under a compose profile in the override.

## 11. Telegram activation (separate approval)

**Preconditions:**
1. **No other consumer of this token.** A second poller causes 409 conflicts, and the poller stands
   down after 5 in a row.
   - The Mac's dev stack runs `ai-telegram` with its own `.env` token.
   - Use a different bot for development, or stop the Mac poller with
     `docker compose -f infra/docker-compose.yml --env-file .env stop ai-telegram`.
   - No webhook may be set on the token.
2. You know the production bot's @username.

**Steps:**

1. Put the token in `.env`: `ssh -t sambo@84.46.248.13 'nano /var/www/injazedu-ai/repo/.env'`, setting
   `TELEGRAM_BOT_TOKEN=`. Never paste it into chat or a ticket.
2. Run `scripts/prod/dc --profile tools run --rm migrate python -m app.scripts.tg_doctor` (on the
   server, in the repo). It must show the token present, the expected
   @username from `getMe`, no webhook, and the subscriptions.
3. Start polling: `scripts/prod/dc up -d ai-telegram ai-api`. `ai-api` reads the token for `/health`'s
   Telegram block.
4. In the panel, go to Telegram Chats and mark **only the main groups** as monitored.
5. Watch for the first days:
   - `scripts/prod/dc logs -f ai-telegram ai-classifier`;
   - the queues (§7);
   - latency (§7's query);
   - `/health`'s `telegram_ingestion` block;
   - the panel's Classification Accuracy page.

**Roll back:** blank the token, then `scripts/prod/dc up -d ai-telegram ai-api`. The poller exits 0,
and captured data stays.

**Alerts (TG-M6, migration `0013`).** The full steps are `specs/013-tg-m6-alerts/quickstart.md` §4.
1. Take a `pg_dump`, then deploy as in §6.
2. Set `MODERATION_PANEL_BASE_URL` (§2), then recreate `ai-worker` and `ai-telegram`.
3. In the panel, open Telegram Chats → the moderators' supergroup → **Use as alert destination**.
4. Run `tg_doctor` as in step 2 above. Its `alert destination` line must read `designated — <title>;
   bot can post (member)` (or `administrator`) and `not monitored`, with no ⚠. With no destination
   it reads `none designated`; while a rule is enabled that is a failure, because every alert would
   be recorded as not sent.
5. Create the first rules in the panel (Alert Rules); none is seeded.
6. The next day, read every student group: the bot must have posted nothing.

**Stop alerts at once:** clear the destination with **Stop using**. Each alert fired meanwhile is
recorded as not sent. Disabling the rules stops firing too.

**The link rule (migration `0010`, 2026-10-18).** A link from anyone who is not a **declared moderator**
opens a "Link rule" incident, in text, a caption, a forward or an edit. Anonymous administrators and
the linked channel are exempt.
- **Before deploying it,** compare the group's administrator list in Telegram with the panel's
  Moderators. Declare every administrator who posts links; their earlier messages stay as they were.
- **A moderator declared late** is still a member for messages sent before the declaration:
  `is_from_moderator` is fixed when a message is stored.
- **Check it live:** a non-moderator test account posts a link, and an incident opened by "Link
  rule" appears. A moderator posts one, and nothing opens.

The same release lists an AI advert with no link, phone, handle or forward on Possible Violations
("No link, phone or handle") instead of opening it.

**Answering questions (same release).**
- **Use Telegram's Reply.** A direct reply always answers its question.
- **A plain moderator message** (not a reply) answers only the oldest question asked in the last
  `MODERATION_GROUP_ANSWER_WINDOW_S` (1800 s, 30 minutes).
- **Never an answer:** a forwarded post, a sticker or a photo without text. Promotions and
  announcements no longer close questions.
- **The Live Attention Queue's row actions** sit in one dropdown. It adds **"Answered by a member"**
  for a question another member answered well enough. The **Replies** column shows member replies
  and whether the asker replied back; it never closes anything.

**Weekly attention review (read-only, counts only).** Run it from the deploy date onwards, and keep
the output in the pilot notes (the plan's Step 3 protocol):
```bash
scripts/prod/dc --profile tools run --rm migrate python -m app.scripts.attention_review --from <deploy date> --to <today>
```

**Known limitation:** after a stand-down, `/health` keeps reporting "stood down" until the
`ingestion_state` row is corrected. Restarting the poller resumes capture.

## 12. Never on production

| Command | Why |
|---|---|
| `make check`, `make test`, `make test-php`, `make test-db-reset` | The suite starts its own worker on localhost Redis and resets a test schema. Production has no test database; run the suite on the Mac. *(refused)* |
| `make migrate-down` | Downgrades drop tables. Use a dump instead (§9). *(refused)* |
| `make down-hard`, `docker compose down -v`, `docker volume rm`, `docker system prune --volumes` | Delete the volumes: the database, the queue, the models, the panel's storage. *(`make down-hard` refused)* |
| `php artisan db:seed` | Creates `test@example.com` / `password` as a panel operator |
| `php artisan migrate`, `migrate:fresh`, `db:wipe` | Alembic owns the schema; the destructive ones are blocked by the app |
| Publishing a port on `0.0.0.0` | Docker bypasses ufw |

The one exception to "no test database": `scripts/prod/ingress-drill.sh` creates `injaz_ai_drill_test` for itself and drops it. If it is
ever left behind, running the script again removes it first.

## 13. Maintenance window (needs the operator's approval)

**Package updates and their effects on the running sites:**

| Package | Upgrade | Effect |
|---|---|---|
| `docker-ce` / `containerd` | `apt upgrade` | Restarts dockerd, so **every container**, including the clinic stack, stops and starts. Restart policies bring them back |
| `php8.4-fpm` | `apt upgrade` | Restarts it: kunooz.ai and phpMyAdmin blip |
| A new kernel or libc | Needs a reboot | Every site is down for 1–3 minutes. The Contabo VNC console is the fallback |

**Order:**
1. Take a database dump (§9) and run `00-readonly-report.sh`.
2. In tmux, run `sudo bash ~/injazedu-ai-sudo/04-maintenance-upgrade.sh`. It shows the package list and
   asks before changing anything, keeps every modified config file, removes nothing, never reboots,
   and logs to `/var/log/injazedu-maintenance-<time>.log`. One failed download makes apt install
   nothing; if a repository is down (the `ondrej/php` PPA returned 503 on 2026-10-16), add
   `--skip-origin LP-PPA-ondrej-php` and upgrade that group in a later run. PHP needs no reboot.
3. Check the stack and the other sites (step 5), so an upgrade problem is not mistaken for a boot problem.
4. Optionally `03-maintenance-journald.sh --archive <dir> --apply`.
5. `sudo reboot`, then verify:
   - `scripts/prod/dc ps` shows everything up (`ai-telegram` stays exited while its token is blank);
   - `curl -s http://127.0.0.1:18000/health`;
   - `https://ai-control.injazedu.co/admin` loads;
   - the other sites load: kunooz.ai 302, amin.kunooz.ai 200, and phpMyAdmin on the server's 127.0.0.1:8088 401.

**The journal** is already capped by journald at 4 GiB on this host. Lowering the cap deletes the
oldest entries, so archive first.

## 14. Troubleshooting

| Symptom | Look at |
|---|---|
| The panel shows `http://` links or a redirect loop | Is nginx sending `X-Forwarded-Proto`? Does `TRUSTED_PROXIES` equal the network gateway (`docker network inspect injazedu-local-ai_default`)? |
| Something seems wrong and you are not on the server | Platform › System health in the panel (§7), then Platform › Audit history for what was changed |
| `/health` returns 503 | Its JSON names the failing part (database, broker, or worker heartbeat). Check `scripts/prod/dc ps` and that service's logs |
| Classifications stop | `ai-classifier` logs; `ollama ps`; the queue lengths (§7). The gateway's breaker opens after 5 failures for 30 s, and tasks retry 30/60/120/240 s |
| Ollama is killed (OOM) | `docker inspect -f '{{.State.OOMKilled}}' $(scripts/prod/dc ps -q ollama)`. Check that only one model is loaded, then check `OLLAMA_MEM_LIMIT` |
| Very slow answers (under 1 token/s) | `scripts/prod/dc logs ollama \| grep n_threads`: it must equal the number of CPUs in `OLLAMA_CPUSET` (§8) |
| Slow answers | `docker stats` for CPU steal and saturation; §7's latency query. CPU inference is the limit, and §10 is the way out |
| The webhook address answers 404 | The key in the address is wrong; or the address or its app is off, does not receive (Channels › Receiving messages), or lacks a secret. The panel says which: Platform › Meta apps |
| The webhook address answers 401 | The app secret here and in the Meta app differ. System health and the app's page count them. After changing it in Meta, press **Replace** beside the app secret |
| The panel says "Cannot be opened" beside a secret | The service lacks the key or the value is damaged: `scripts/prod/vault-keys.sh status`. Entering the secret again repairs one value; a lost key needs `new` |
| The panel says "The server has no key for this secret yet" | `scripts/prod/vault-keys.sh create` |
| A channel secret leaked | In Meta: make a new one. In the panel: **Replace**, "It leaked". The old value stops at once. Then look at the audit history for who else changed something |
| A key file leaked | `scripts/prod/vault-keys.sh rotate <service>`, then replace every secret of that service in Meta and in the panel, because a copy of the database could have been opened with it |
| The webhook address answers 502, 503 or 504 | `ai-ingress` is stopped, or cannot store: its logs and its `/health` (§7). Nothing is lost, the provider sends again. If only one app gets 503, it is over its limit of 24 hours: Platform › Meta apps shows its load |
| The panel says that WhatsApp blocked something, or a token ends | `docs/runbooks/whatsapp-connecting.md` §5: every warning, and what it asks for |
| System health: "Files waiting", or "No process is running" at Channel files | `scripts/prod/dc ps ai-media` and its logs |
| System health: "Files that could not be fetched" | `SELECT last_error, count(*) FROM message_attachments WHERE download_state IN ('failed', 'expired', 'rejected') GROUP BY 1;` Once the reason is gone, §7 says how to fetch them again |
| System health: "Files that wait because Meta names a server that we do not know" | Meta uses a new server for files. Its name is in the logs of `ai-media`. Nothing is fetched from it before the code names it (`SERVERS` in `whatsapp_cloud/media.py`, 023 D-CM-58). Meta deletes a file after 7 days, so do not wait with it |
| System health: "Messages that could not be read" | Meta sent a message in a form that the code does not know. The logs of `ai-worker` name the delivery's part, never what it says. After the code knows the form, §7 says how to read them again |
| System health: "The disk is nearly full" | `df -h /` and `docker system df`. Messages go on; files wait until there is room |
| A file over 2 MB cannot be chosen for a reply | `scripts/prod/sudo/06-panel-uploads.sh` has not run (§3) |
| Certificate renewal fails | `sudo certbot renew --dry-run`. If the Cloudflare proxy was switched on, see §4 |
| 409 conflicts in the `ai-telegram` logs | Another poller uses the token (§11) |
| `ai-telegram` exited 0 with "another capture process already holds the poll lease" | A poller died without releasing `ai:tg:poll:lease` (killed, OOM). It lapses within 30 s (`redis-cli PTTL ai:tg:poll:lease` returns -2); then `scripts/prod/dc up -d ai-telegram`. Since 2026-10-21 a `docker stop` releases it, so deploys no longer cause this |
| The `migrate` image runs old code | `deploy.sh` rebuilds it. When running by hand: `scripts/prod/dc --profile tools build migrate` |
