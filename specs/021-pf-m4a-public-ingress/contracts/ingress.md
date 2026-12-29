# Contract: the public webhook address (PF-M4a)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Files**: [media-store.md](media-store.md)

The labels (W, V, D, S, X, Q, H, T, G, B, N, L) are local to this contract. *Changed on 2026-12-27, after the operator's approval:* W6–W8, D5,
X3–X6, Q, H1, T2–T5 and G.

**Amended by PF-M4b (2026-12-28).** An address has a key of its own, and its secrets come from the database, encrypted. 022 `contracts/webhook-addresses.md` replaces the clauses
that are marked below. What has no mark still holds.

## W — What it answers

`ai-ingress` serves `app.ingress_main:app` (Starlette) on port 8080. Production publishes it on `127.0.0.1:18090`, for nginx only.

- **W1** `POST /webhooks/{channel}`, first match wins:

  | Condition | Answer | Stored |
  |---|---|---|
  | the channel is unknown or closed (S2) | 404 | no |
  | the channel is open, and the method is neither POST nor GET | 405 | no |
  | the signature header is missing or malformed. The body is not read | 401 | no |
  | the body is over 4 MB (4,194,304 bytes), by its declared or its real length | 413 | no |
  | the signature is wrong | 401 | no |
  | the body is not readable JSON (`UnreadableBody`) | 400 | no |
  | the database refuses, fails or is too slow | 503 | unknown; a repeat is safe |
  | stored now, or stored before | 200, after the commit | yes, once |

  *Amended by PF-M4b (2026-12-28): `POST /webhooks/{channel}/{key}`; the table is 022 `contracts/webhook-addresses.md` W1.*

- **W2** `GET /webhooks/{channel}`: 404 if unknown or closed. 200 with `hub.challenge` as `text/plain` if `hub.mode` is `subscribe` and
  `hub.verify_token` matches. Otherwise 403.
  *Amended by PF-M4b (2026-12-28): with the key in the path (022 `contracts/webhook-addresses.md` W2).*
- **W3** Every answer but the challenge has an empty body. No answer says why.
- **W4** The known channels are a list in the code: `whatsapp_cloud`. CM-M5 adds `messenger` and `instagram`, here and in nginx.
  *Amended by PF-M4b (2026-12-28): still so; which addresses exist is read from the database (022 `contracts/webhook-addresses.md` V).*
- **W5** At most 20 requests at once (`--limit-concurrency 20`); one more gets 503 from the server. A body is held in one buffer, and its
  signature is computed while it arrives.
- **W6** `GET /health`, not reachable through nginx: 200 or 503 with
  `{"can_store": bool, "channels_open": n, "signatures_refused_1h": n, "unreadable_1h": n}`. `signatures_refused_1h` counts the answers
  401, and `unreadable_1h` the answers 400. `can_store` is a query as the service's own login:
  `has_column_privilege('inbound_events', 'body', 'INSERT')`.
  *Amended by PF-M4b (2026-12-28): `channels_open` counts the open addresses that receive. A second report, `/status`, is 022 `contracts/webhook-addresses.md` T.*
- **W7** An error that nobody foresaw is caught around the whole application: 503, and a log line with its class only.
- **W8** The process is started as `python -m app.ingress_main`, so that its own code sets the server up: no access log, no server header, at
  most 20 requests, 5 seconds to finish at a stop, and one log format for every line, the server's included. That format never writes an
  error's text or traceback, only the class. The same holds for an error that ends the process.

## V — The proof of the sender

`app/providers/channels/meta_webhook.py`, standard library only. CM-M2's adapter uses the same two functions for its
`verify_signature` and `verify_handshake`.

- **V1** The header is `X-Hub-Signature-256`, exactly once: `sha256=` and 64 lower-case hex digits. The older `X-Hub-Signature` is ignored.
- **V2** HMAC-SHA256 with the app secret as the key, over the bytes as received. Nothing is decoded before.
- **V3** Signatures and tokens are compared as bytes with `hmac.compare_digest`.
- **V4** An empty secret or token never matches.

## D — The database

- **D1** The login is `ai_ingress`: LOGIN, no other attribute, a member of nothing. Its only right is INSERT on `provider`,
  `body_sha256`, `body` and `signature_ok` of `inbound_events` ([data-model](../data-model.md) §1).
  *Amended by PF-M4b (2026-12-28): also on `app_id` and `address_id`, and it may read one view, `open_webhook_addresses` (022 `contracts/webhook-addresses.md` D1).*
- **D2** Storing goes through `record_inbound()` (020 I1). Its statement becomes `INSERT … ON CONFLICT DO NOTHING`, without a conflict
  target and without `RETURNING`: both would need the right to read (F75). "New" is the number of rows inserted.
- **D3** Connecting may take 2 seconds and a statement 2 seconds, so every answer comes within 5. The pool has 5 connections, and checks
  one before using it.
- **D4** Errors of the database are created without parameter values (`hide_parameters`), and only their class is logged.
- **D5** Postgres repeats a refused row in the DETAIL of its own log, and unreadable JSON in the CONTEXT. For this login it writes neither, and
  no parameters: `log_error_verbosity = terse`, `log_parameter_max_length = 0` and `log_parameter_max_length_on_error = 0`, set on the role.
  The role cannot change the first two, and the first leaves out what the third would add.

## S — Secrets

- **S1** On the server, next to the checkout and not in it:
  ```
  /var/www/injazedu-ai/secrets/            700
    ingress/whatsapp_cloud/app_secret      600   read by ai-ingress
    ingress/whatsapp_cloud/verify_token    600   read by ai-ingress
    sender/whatsapp_cloud/access_token     600   mounted nowhere before CM-M2
  ```
  `ai-ingress` gets `secrets/ingress` only, read-only, at `/run/secrets/ingress`. In development the folder is `.secrets/`, ignored by Git.
  *Amended by PF-M4b (2026-12-28): S1 to S4 are replaced. Secrets are entered in the panel and stored encrypted; the server holds only the key of each
  service, in `secrets/vault/` (022 `contracts/vault.md` K, S). `set-secret.sh` is gone, and the folders above were never used.*
- **S2** A channel is open while both its files exist, are readable and are not empty after removing white space around the value.
- **S3** The files are read on every request, so a new or removed one counts at once.
- **S4** `scripts/prod/set-secret.sh <channel> <app_secret|verify_token|access_token>` asks for the value without showing it, writes a
  temporary file with mode 600, and renames it. It prints the first 8 hex digits of the value's SHA-256. The value is never an argument.
- **S5** The service gets its database address as `DATABASE_URL` and nothing else. It does not load the application's `Settings`, which
  want Redis and know the bot's token.

## X — nginx

- **X1** `infra/nginx/hooks.injazedu.co.conf`, installed by `scripts/prod/sudo/02-nginx-certbot.sh`, which gets a third hostname. The
  script adds what is missing and leaves the two existing sites, their limits file and their certificates unchanged.
- **X2** One path is forwarded: `= /webhooks/whatsapp_cloud`, GET and POST only. Everything else gets 404. `client_max_body_size 4m`.
  *Amended by PF-M4b (2026-12-28): one pattern, with the key of 32 letters and digits (022 `contracts/webhook-addresses.md` X2).*
- **X3** Its own zone, `injazedu_ai_hooks`: 50 requests a second per address, 200 more at once, then 429.
- **X4** `infra/nginx/injazedu-ai-hooks.conf` (installed in `conf.d`) holds the zone and a log format of its own: time, address, method,
  the forwarded path or `other`, status, sizes and times. Nothing else that the caller wrote is in it: no query, no other path, no header.
  *Amended by PF-M4b (2026-12-28): the forwarded path is written without its key (022 `contracts/webhook-addresses.md` X4).*
- **X5** `error_log /dev/null crit` for this server. nginx writes the whole request line of a failed call, the verify token included, at the
  level `error` (F77) and in some failures at `crit` too (F85). The statuses and times in the access log tell what failed.
- **X6** certbot adds the certificate and the TLS listener only (`--no-redirect`). The redirect is in our file: any call over plain HTTP
  gets 301 to `https://hooks.injazedu.co/`, without its path and query, and is never forwarded. So both ports have the same log rules. HSTS is in our file too.
- **X7** A client certificate is not asked for (EC-10). If it is ever wanted: Meta's own authority `meta-outbound-api-ca-2025-12.pem`,
  common name `client.webhooks.fbclientcerts.com` (F76).

## Q — The proof that no secret is logged

`scripts/check_ingress_logs.sh` (`make check-ingress-logs`) runs the real image, a Postgres and nginx 1.24 with the real files, all throwaway.
It plants an app secret, a verify token, a database password, a signature and a message, and then searches every log of the three for each.
The failures it causes:

| | Failure | What would leak |
|---|---|---|
| **Q1** | the handshake with a right and a wrong token, over HTTPS and over plain HTTP | the token, in an access log or a redirect |
| **Q2** | the service stopped, frozen, and out of outgoing ports (nginx: refused, too slow, `crit`) | the token, in nginx's error log |
| **Q3** | more calls than the rate limit; a body over 4 MB; a caller who hangs up half-way; a request that is not HTTP | the token or the message |
| **Q4** | Postgres stopped, frozen, with a wrong password, and without the right to insert | the password or the message, in an exception |
| **Q5** | Postgres refuses the row; JSON it cannot read | the message, in Postgres's own log |
| **Q6** | an error that nobody foresaw, in the handler and at the start | anything, in a traceback |

The unit tests repeat Q4 to Q6 inside `make check`. There is no service for exception reports, and none is added.

## H — System health

- **H1** A tenth part, `ingress`, before `messaging`. A new optional probe in `ai-api` asks `http://ai-ingress:8080/health` and reads the
  time of the newest row of `inbound_events`. The service cannot report by itself, because it may only add deliveries.

  | Condition, first match wins | Word | Notes |
  |---|---|---|
  | the probe gave no report of its own | unknown | `check_failed` |
  | no answer | stopped | `ingress_gone` |
  | it answers and cannot store | stopped | `ingress_cannot_store` |
  | otherwise | working | `channels_open` or `no_channel_open`; `signatures_refused` if any; `unreadable_refused` if any; `last_delivery` if any |

- **H2** It never changes the overall answer of `/health`.

| Code | English | Arabic |
|---|---|---|
| part `ingress` | Webhook address | عنوان استقبال الرسائل |
| `ingress_gone` | It does not answer. The channels keep their messages and send them again. | لا يستجيب. تحتفظ القنوات برسائلها وتعيد إرسالها. |
| `ingress_cannot_store` | It cannot store what arrives. The channels will send it again later. | لا يستطيع حفظ ما يصل إليه. ستعيد القنوات إرساله لاحقًا. |
| `channels_open {count}` | Channels open: :count | القنوات المفتوحة: :count |
| `no_channel_open` | No channel is open yet. | لا توجد قناة مفتوحة بعد. |
| `signatures_refused {count}` | Refused in the last hour because the signature was wrong: :count | المرفوض خلال آخر ساعة لأن التوقيع غير صحيح: :count |
| `unreadable_refused {count}` | Refused in the last hour although the signature was right, because it could not be read: :count | المرفوض خلال آخر ساعة رغم صحة التوقيع لأنه تعذّرت قراءته: :count |
| `last_delivery {age_s}` | Last delivery stored :ago | آخر رسالة حُفظت :ago |

- **H3** `scripts/prod/deploy.sh` waits for `http://127.0.0.1:18090/health`, like the other two, and stops with an error if it does not
  become 200.

## T — The drill

`scripts/prod/ingress-drill.sh`, run by the operator on the server, with the sender `app/scripts/ingress_drill.py`.

- **T1** It refuses if `channel_accounts` or `inbound_events` has a row, or if a secret is set: then the address is in use.
  *Amended by PF-M4b (2026-12-28): it refuses if an address receives, or if a delivery or a number exists (022 `contracts/webhook-addresses.md` G8). `--short` is G10 there.*
- **T2** It creates the database `injaz_ai_drill_test` with a copy of the empty table `inbound_events` and its rights, writes two random
  secrets into a temporary folder, and starts `ai-ingress` with both. Its ending, also after an error or Ctrl-C, starts the service with
  its normal settings, drops that database and deletes that folder.
  *Amended by PF-M4b (2026-12-28): the copy holds the whole empty schema, an app, an address and secrets, encrypted for a key pair of its own (022 `contracts/webhook-addresses.md` G9).*
- **T3** The sender calls the public address, over HTTPS, with synthetic signed deliveries, and signs with code of its own. The name is looked up
  once, before anything is changed (D-PF-116). In order:
  1. one call per row of W1's table that can be made from outside, and W2;
  2. 5 a second for 30 seconds, 10 a second for 30 seconds, then 20 a second for 10 minutes; one of them has 3 MB. Only the 10 minutes count
     for A1: 99 % within 1 second, every answer within 5 seconds, and nothing lost. After each step the refused ones are sent again, with
     growing pauses and at most 5 times; what is stored then is not lost (D-PF-117, 2026-12-27);
  3. 40 calls at once with 4 MB and a wrong signature;
  4. 1 a second for 5 minutes, with the service stopped for 3 of them; an answer other than 200 is tried again with growing pauses.
- **T4** The guard (G) runs before part 1 and during every part. It prints the counts, the 50th and 99th percentile, the longest answer, the memory of the service, the lowest, highest and mean
  value of each signal of G before and during the drill, and one line per criterion: pass or fail. No body, no secret.
- **T5** `--minutes N` shortens part 2. Development uses 1. `--stricter SIGNAL=LIMIT`, with `--from-part N`, lets a person see the guard
  work: a limit can only be made stricter, never looser.
- **T6** While part 4 runs, System health shows **Webhook address** as stopped for about three minutes. That is the drill.

## G — The guard of the drill

- **G1** Every 5 seconds it reads the signals below. A mean is taken over the last 30 seconds.

  | Signal | The drill stops when | Normal on 2026-12-27 (F87) |
  |---|---|---|
  | Memory available on the server | once under 2.0 GB | 4.7 GB |
  | Processor used by everything except the model's container, of all six | mean over 45 % | 11–19 % |
  | Disk busy | mean over 60 % | 4–7 % |
  | `/health` of `ai-api` | twice in a row not `ok`, or no answer in 5 seconds | `ok`, 0.5 s |
  | The panel's `/up` | twice in a row no answer in 5 seconds | — |
  | The oldest Telegram update not yet processed | twice in a row over 60 seconds | none waits |
  | Memory of `ai-ingress` | once over 180 MB, or the kernel ended it | — |
  | Deliveries (parts 2 and 4, outside of the stop) | mean over 5 % not stored, or 99th percentile over 2 seconds, of at least 20 | — |

- **G2** The model's container is left out because it uses its five processors fully whenever a message is judged. The rest counts, because the
  model gets slower when others take its processors.
- **G3** **Before the start** it watches for 60 seconds without any load. It does not start if a limit is crossed, if the processor is over
  30 %, or if less than 10 GB of disk is free.
- **G4** When a limit is crossed it sends nothing more, names the signal, its value and its limit, and ends with status 3. The script then
  runs its normal ending (T2).
- **G5** If the guard itself cannot read a signal twice in a row, that counts as crossed. So does a guard that fails, or that was silent
  for 30 seconds.
- **G6** Its container has one processor and 256 MB at most.
- **G7** The limits are our choice, to protect what runs there. They are constants in the code, and a test crosses each one.

## B — Boundaries (check 6 grows)

- **B7** `app/ingress_main.py`, with everything it imports from `app`, directly or not, may use only: itself,
  `app.application.communication.inbox`, `app.domain.communication.events`, `app.providers.channels.meta_webhook` and
  `app.infrastructure.logging`; and of other libraries only Starlette, SQLAlchemy and Uvicorn. Its image is the shared one; what it loads is this list.
  *Amended by PF-M4b (2026-12-28): also `app.application.communication.addresses`, `app.infrastructure.vault` and the library `nacl` (022 `contracts/webhook-addresses.md` B7).*
- **B8** Its log calls follow B4, and name no query, path, header, signature, secret or token either. It never calls `print()`.
  *Amended by PF-M4b (2026-12-28): nor a key, a sealed or an opened value (022 `contracts/webhook-addresses.md` B8).*

## N — Never

- **N1** No 200 before the commit, and none for something that is not stored.
- **N2** No body, signature, token, secret, query or error text in a log, an answer or a health note.
- **N3** No read of a table by the service, and no call to any other service.
  *Amended by PF-M4b (2026-12-28): it reads one view, and still no table (022 `contracts/webhook-addresses.md` D1).*
- **N4** No port of `ai-ingress` on another address than `127.0.0.1`.
- **N5** No drill while a real number or secret exists.
  *Amended by PF-M4b (2026-12-28): no drill while an address receives, or a number or delivery exists. A registered app does not stop it (022 `contracts/webhook-addresses.md` G8).*

## L — Limitations

- **L1** System health looks from inside. A wrong DNS record, an expired certificate or a stopped nginx does not show there. An outside
  monitor (PF-M0) can call `https://hooks.injazedu.co/webhooks/whatsapp_cloud`: 403 means open, 404 means closed or gone.
- **L2** The number of refused signatures is kept in memory and starts again at 0 with the service.
- **L3** Who set a secret is not recorded before PF-M4b.
  *Amended by PF-M4b (2026-12-28): it is now, in the history (022 `contracts/channels-panel.md` H).*
- **L4** Meta's "test" button may send a sample for an invented number. It would be stored and marked "not registered here" (020 D2).
  CM-M2's checklist says so.
- **L5** Messenger stops sending to a webhook that fails for an hour. That matters from CM-M5 on; WhatsApp keeps trying for 7 days.
