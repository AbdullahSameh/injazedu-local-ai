# Quickstart: PF-M4b — Channels, Meta apps and encrypted secrets

**Spec**: [spec.md](spec.md) · **Contracts**: [vault](contracts/vault.md), [webhook addresses](contracts/webhook-addresses.md),
[deliveries](contracts/deliveries.md), [the panel](contracts/channels-panel.md)

## 0. Before you start (development)

```sh
docker compose --env-file .env -f infra/docker-compose.yml --profile tools build migrate   # it may be stale
make vault-keys CMD=prepare
make migrate                                                                               # 0020 → 0021
make vault-keys CMD=create
make up                                                                                    # with the panel's image built again
```

## 1. Development smoke

Only invented secrets, and a synthetic organisation. Record it in `research.md` §8.

1. **(agent)** `make check` is green. It holds SC-1402, SC-1403, SC-1406, SC-1408, SC-1409, SC-1411, SC-1412 and SC-1414.
2. **(agent)** `make check-ingress-logs` (SC-1404 for the service).
3. **(agent)** Replacing under traffic (SC-1405): 5 signed deliveries a second for 3 minutes; replace the app secret as a normal change, then as
   leaked. Count.
4. **(agent)** Rotation under the same traffic (SC-1407): `make vault-keys CMD="rotate ingress"`, then `worker`. No delivery is lost, every secret
   says "In use", and only the new key file is there.
5. **(agent)** Move the worker's key file away (`new` refuses while it is usable), then `make vault-keys CMD="new worker"` with an access token set: the
   page says "Cannot be opened"; entering the same token again repairs it, and the same app secret too.
6. **(agent)** The short drill against the container (SC-1410's limits, in development):
   ```sh
   DC="docker compose --env-file .env -f infra/docker-compose.yml" scripts/prod/ingress-drill.sh --url http://ai-ingress:8080 --short
   ```
7. **(operator)** With a stopwatch (SC-1401): switch "Channels" on for the test organisation, add an own app, enter the address and token where you
   like, add an account, confirm it, add a token, press **Choose the token** on the account, and add a number. Read the steps. Under 10 minutes.
   (A token that is there before the account can be chosen in the account's own form.)
   Then, without the stopwatch: suspend the account, look at its number, and resume it.
8. **(operator)** Platform › Meta apps: add a shared app, give it to the test organisation, and withdraw it again. Read both histories.
9. **(operator)** The same pages in Arabic, and on a phone.
10. **(operator)** The queue, incidents, alerts and figures look as before.

Afterwards the agent removes the invented rows with the migrator's login. For a confirmed account it switches the trigger `whatsapp_account_kept` off for that step
(D-PF-161); in development only.

## 2. Production: deploy

**First:** PF-M4a is closed (done, 2026-12-28). A quiet hour on a working day; this release alone.

1. **Commit, open the PR and merge.**
2. **On the server:**
   ```sh
   cd /var/www/injazedu-ai/repo
   git fetch origin && git checkout --detach <merged-commit-sha>
   scripts/prod/vault-keys.sh prepare             # the folders; the deploy does it too
   scripts/prod/deploy.sh <merged-commit-sha>     # dump, 0020 → 0021; Postgres is not restarted
   scripts/prod/vault-keys.sh create              # one key per service; prints two names, no key
   ```
   **Do not use the rollback line that the deploy prints this time;** use §4.
3. **The agent checks, read-only:** revision `0021`; the start time of Postgres as before; the rights of data-model §6; `/health`; every part of
   System health; the logs; moderation and its figures as before; no app, no account, no delivery.
4. **The nginx step (O6):**
   ```sh
   ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && sudo bash scripts/prod/sudo/05-hooks-address.sh'
   ```
   It changes one line of the site and one file, tests them, and puts both back if anything is wrong. The other two sites stay as they are.
5. **The short drill (O7, SC-1410),** about 4 minutes, before any real secret:
   ```sh
   scripts/prod/ingress-drill.sh --short
   ```
   Then look for the token that it prints, in nginx's logs, the ones of earlier days included: they get a new name every midnight. It asks for the
   token, so that the token is in no shell history. Each file must say 0 twice, and "lines" shows that it was really read:
   ```sh
   read -rsp 'Drill token: ' DRILL; echo
   for f in $(ls /var/log/nginx/{access,error,injazedu-ai-hooks}.log*); do
     printf '%-45s lines %-7s token %-3s verify_token %s\n' "$f" "$(sudo zcat -f "$f" | wc -l)" \
       "$(sudo zcat -f "$f" | grep -cF -- "${DRILL:?no token}")" "$(sudo zcat -f "$f" | grep -cF 'hub.verify_token')"
   done; unset DRILL
   ```
6. **Look at it:** Channels for InjazEdu, and Platform › Meta apps. Both are empty. Email codes should be on by now (T970): a stolen password is
   enough to replace a secret otherwise.
7. **The next day,** the agent reads again (SC-1413).

**Nothing is switched on.** Receiving and sending stay locked until CM-M2.

## 3. The real values (O3 (b))

When CM-M0 has them. No command; everything in the panel:

1. **Channels › Add own app,** for InjazEdu as for Labbik (D-PF-163). Name, App ID, app secret (Meta: App settings › Basic). Not under Platform › Meta apps: that cannot
   be changed afterwards.
2. Copy the address and the verify token into Meta: WhatsApp › Configuration, "Verify and save". The page says "Confirmed by Meta" within half a minute.
3. **Wait for CM-M2 with the account, the token and the number** (D-PF-165, 2026-12-29). What a super admin adds is confirmed at once and for ever, and nothing can
   arrive before CM-M2 anyway. From then on Meta's own answer confirms it.

**A secret leaked?** Channels, or Meta apps › the app › Replace › "It leaked". Then revoke it in Meta too.

## 4. Rollback

- **The nginx step only:** the script prints the folder with both former files and the command to put them back. Then `sudo nginx -t && sudo
  systemctl reload nginx`.
- **The whole release,** while there is no app and no delivery. An older image cannot read `0021`, so downgrade with the **current** one first:
  1. take a dump;
  2. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0020`;
  3. put nginx back as above;
  4. `scripts/prod/deploy.sh <the commit that runs today>`.

  The key files stay and do no harm.
- **Once an app or a delivery exists,** the downgrade is refused. Then switch "Channels" off, or the app, and repair forward.

## 5. The keys later

```sh
scripts/prod/vault-keys.sh status            # names, dates, how many secrets each can open
scripts/prod/vault-keys.sh rotate ingress    # or worker; once a year, or after somebody left who had the server
scripts/prod/vault-keys.sh new worker        # only if the key file is lost; its secrets are entered again
```

## 6. What comes next

- **CM-M2:** WhatsApp's reader and sender. It unlocks receiving and sending, tests a token at Meta, confirms accounts by Meta's answer, connects the
  account's webhook, and adds the button for a dedicated address after a test with the test number (F104).
- **PF-M5:** row-level security, also for these tables (data-model §8).
- **PF-M9:** Embedded Signup, as a second way in, with the platform app in a Meta business of its own, and the release of an account (`research.md` §11).

## 7. Before Labbik is activated: its Meta app

Labbik brings its own Meta business and app, so there is no App Review (`research.md` F119). Check these, in this order, after CM-M2 and PF-M5:

1. **All four are in Labbik's own Meta business:** the app, the WhatsApp account, the number, the System User. No other business uses the app.
2. **App Dashboard › App Review › Permissions and Features:** the three permissions of F119 show at least "Standard Access".
3. **App settings › Basic** is filled in, and the app is **Live**.
4. **The System User** has "Manage app" on the app, and access to **both** the WhatsApp account and the Messaging account.
5. **The token** never ends, and has exactly the three permissions. "Test connection" (CM-M2) shows the same, and Labbik's account among those it
   reaches. An error 200 from Meta here means that the account is not Labbik's own: stop, and see F119.
6. **If Labbik is another company than the one that runs this platform:** a written agreement that the platform uses Labbik's data only for Labbik and at its direction. Meta's
   terms ask for it before the token is shared (F122). Asking Meta's support, as F119 says, is a precaution.
7. **Business Verification:** not needed to start. Start it anyway if Labbik wants more than 2 numbers, or to write first to more than 250 people a day.

## 8. An account was confirmed for the wrong organisation

The panel cannot undo it (D-PF-161). Not possible in production before Labbik: until PF-M5 the database refuses a second real organisation.

1. **At once:** Channels of the wrong organisation › the account › **Suspend**. From then on nothing is stored for it, and nothing is lost.
2. **A minute later, look** (read-only; `<id>` is the row of `whatsapp_accounts`):
   ```sql
   SELECT p.state, count(*) FROM whatsapp_accounts a
   JOIN inbound_event_parts p ON p.tenant_id = a.tenant_id AND p.business_account = a.waba_id
   WHERE a.id = <id> GROUP BY 1;
   ```
   Nothing, or only `released`: nothing was stored, go on with 3. `processed` or `failed`: go to 4. `pending`: wait, and look again.
3. **Nothing was stored.** Take a dump. Then one step with the migrator's login, after the operator's approval. It must say `UPDATE 1`. With `UPDATE 0` it
   found a reason not to, so stop and go to 4:
   ```sql
   BEGIN;
   ALTER TABLE whatsapp_accounts DISABLE TRIGGER whatsapp_account_fixed;
   UPDATE whatsapp_accounts a
   SET confirmed_at = NULL, confirmed_by = NULL, confirmed_by_user_id = NULL, suspended_at = NULL
   WHERE a.id = <id> AND a.suspended_at IS NOT NULL
     AND NOT EXISTS (
         SELECT FROM inbound_event_parts p
         WHERE p.tenant_id = a.tenant_id AND p.business_account = a.waba_id
           AND p.state <> 'released')
     AND NOT EXISTS (
         SELECT FROM channel_accounts n
         JOIN channel_threads t ON t.tenant_id = n.tenant_id AND t.channel_account_id = n.id
         WHERE n.tenant_id = a.tenant_id AND n.whatsapp_account_id = a.id);
   UPDATE channel_accounts n SET status = 'disconnected', sending_enabled = false
   FROM whatsapp_accounts a
   WHERE a.id = <id> AND a.confirmed_at IS NULL
     AND n.tenant_id = a.tenant_id AND n.whatsapp_account_id = a.id;
   ALTER TABLE whatsapp_accounts ENABLE TRIGGER whatsapp_account_fixed;
   COMMIT;
   ```
   **Amended by CM-M2 (2026-12-30):** the second `UPDATE` is new, and only the first one must say `UPDATE 1`. Since `0022` a number exists once in the whole
   system until its organisation disconnects it, so the wrong organisation has to let go of it. "Confirm it" is now "Test connection" and "Connect this
   account".
   Then add the account to the right organisation, connect it and confirm it. It gets what waited within seconds. The wrong organisation's entry stays in the
   list as "Not confirmed yet": do not confirm it again. Write down who did what, when and why: this step is not in the panel's history.
4. **Something was stored: a privacy incident.** The account stays suspended. The operator decides, and tells whoever must be told. The way: a dump; delete the
   wrong organisation's records of this account (messages, conversations, people, parts); the step of 3; open those deliveries again, so that they are sorted for the
   right organisation. Never copy records from one organisation to the other. The tool for this comes with PF-M6a's erasure, before Labbik.

**A company was sold, or a number changes hands:** not this. The new owner makes a WhatsApp account in its own Meta business, and the number moves at Meta. Here:
disconnect it in the one organisation and add it in the other. The history stays where it is.
