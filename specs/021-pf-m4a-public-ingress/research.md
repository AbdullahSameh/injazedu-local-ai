# Research: PF-M4a — The public webhook address and the media store

**Date**: 2026-12-26 · **Spec**: [spec.md](spec.md) · **Decisions**: D-PF-96…D-PF-117 · **Findings**: F75…F90, continuing 020's
F60–F74.

Read in our code, on Meta's own pages and, read-only, on the server on 2026-12-26. Database probes ran on `injaz_ai_test` in one
transaction that was rolled back. The web probes ran in throwaway containers on the development machine and are gone.

## 1. Findings

**F75 — `record_inbound()` cannot run under a login that may only add.** Tried as a temporary role with INSERT on four columns:

| Statement | Result |
|---|---|
| `ON CONFLICT ON CONSTRAINT … DO NOTHING RETURNING id` (today's) | permission denied |
| the same without `RETURNING` | permission denied: a named constraint needs the right to read its columns |
| `ON CONFLICT DO NOTHING RETURNING id` | permission denied |
| `ON CONFLICT DO NOTHING` | works: 1 row, and 0 for the repeat |
| setting `state`; reading any table | permission denied |

It needed no right on the identity's sequence, which the plan had listed. → D-PF-96, D-PF-97

**F76 — Meta's webhook rules, read again.**
- The first call: `hub.mode`, `hub.challenge`, `hub.verify_token`; answer with status 200 and the challenge. For a wrong token: "a
  400-level HTTP status code, or anything other than status `200`" ([endpoint][w1]).
- The signature: `X-Hub-Signature-256`, `sha256=` and an HMAC-SHA256 with the app secret as the key ([endpoint][w1]). For Messenger it is
  made from "an *escaped unicode* version of the payload, with lowercase hex digits" ([Messenger][w3]). The bytes that arrive are that
  version, so checking the bytes is right for both.
- "Webhook payloads can be up to 3 MB." Any status other than 200 is tried again "with decreasing frequency", for "up to 7 days", and
  "these retries can result in duplicate webhook notifications" ([overview][w2]).
- Up to 1,000 updates in one call ([endpoint][w1]).
- Time to answer: not stated for WhatsApp. "5 or less seconds" for Messenger, which also stops a webhook that fails for an hour
  ([Messenger][w3]). → D-PF-103
- A valid certificate; none signed by ourselves ([endpoint][w1]).
- Addresses change, so no list of addresses; mutual TLS instead, if wanted ([overview][w2]). Its certificates come from Meta's own
  authority; the earlier DigiCert one ended on 2026-04-15 ([Graph][w4]). → EC-10
- An own address per number or business account is possible, up to 200 characters ([override][w5]). Not needed. Not stated: whether the
  test button signs its sample.

[w1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint
[w2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview
[w3]: https://developers.facebook.com/docs/messenger-platform/webhooks
[w4]: https://developers.facebook.com/docs/graph-api/webhooks/getting-started
[w5]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/override

**F77 — nginx writes the verify token into its error log.** With the service stopped, a planted `hub.verify_token` was found in the error
log at the normal level `error`, and not at `crit`. The access log had none, because its format leaves out the query. → D-PF-104

**F78 — The design holds under load.** A small copy of the planned service, with the planned nginx file in front (nginx 1.24, the server's
version), without a database:
- right signature 200; wrong or malformed 401; a 3 MB body 200; 4 MB and one byte 413; other paths 404; the service gone 504;
- 20 a second for 20 seconds: all 200, 99 of 100 within 17 ms;
- 40 calls at once with 4 MB and a wrong signature: 33 × 401 and 7 × 503. The service peaked at 101 MB of 192 MB and went on;
- it ran as an ordinary user, with a read-only file system and no capabilities.

Not measured: the database's part, HTTPS, and the server. That is the drill (SC-1301).

**F79 — What the service would load.** `inbox.py` pulls in only `events.py` and SQLAlchemy; no Redis, httpx, Dramatiq or `Settings`. With
Starlette it takes about 61 MB on the development machine, with FastAPI 72 MB. Starlette 1.6.0 is already installed, as FastAPI's base.
→ D-PF-99, D-PF-100

**F80 — The server, read-only, 2026-12-26, 17:59 UTC:** 4.8 GB available of 11.7, 0.5 MB of swap used, 45 GB of disk free; nginx 1.24; port
18090 free; 12 of 100 database connections; `synchronous_commit` on; revision `0019`; `inbound_events` empty; the nine parts of System health
working. `hooks.injazedu.co` has no DNS record. An unknown hostname is dropped by a default site. The deploy user is uid 1000.

**F81 — The panel has nothing for files yet.** No model of a messaging table, no permission for conversations, no disk but Laravel's own.
`message_attachments` has no column for a file's name. Filament's `authenticatedTenantRoutes()` puts a route behind the same checks as a
page. → D-PF-109

**F82 — A delivery without an adapter waits.** The dispatcher takes only channels of the application's list (020 D2), which is empty until
CM-M2. A delivery stored before would stay `pending`, and Messaging would ask for attention after two minutes. → EC-1

**F83 — A server script of a release is not on the server before it.** `deploy.sh` checks the release out by itself, then migrates, and
`0020` needs the login first. In PF-M6b the SQL was sent by hand for that reason. → quickstart §2: check out, run the script, then deploy.
`deploy.sh` then prints the new release as "previous", so its rollback line is wrong that one time.

**F84 — `02-nginx-certbot.sh` can take a third hostname.** It never overwrites a file, skips a certificate that exists, and removes what it
added if `nginx -t` fails. → D-PF-105

**F85 — `crit` is not quiet enough** (2026-12-27, for the operator's point 4). With nginx 1.24 unable to open its own connection to the service, a
planted verify token was in the error log at the level `crit`: `[crit] … bind(…) failed (99: Address not available) … request: "GET
/webhooks/whatsapp_cloud?hub.mode=subscribe&hub.verify_token=…"`. A server that runs out of outgoing ports gets the same error. With
`error_log /dev/null crit` nothing was written. → D-PF-104
The certbot step of the other two sites also makes a block for plain HTTP that sends the whole address back, with its query. → D-PF-112

**F86 — Postgres logs a refused row.** Its DETAIL repeats the values, up to 64 bytes each, and for JSON that it cannot read the CONTEXT repeats
the text. `record_inbound()` removes what `jsonb` is known to refuse (020 F72), so this needs a case that nobody foresaw. In production
`log_parameter_max_length_on_error` is 0 and no statement is logged. → D-PF-113

**F87 — The server's normal load** (read-only, 2026-12-27, 00:49–01:50 UTC): the processor is 15 % busy on average in 10-minute steps, 11–19 % in
10-second steps, with the model idle; the model has processors 1–5 for itself and fills them when it works. The disk is 4–7 % busy. 4.7 GB of
memory is available. `/health` takes 0.5 seconds. Its Telegram part misses its one second now and then, which does not change the overall
answer. `/proc` and the kernel's counters per container can be read without extra rights. → D-PF-114

**F88 — Creating a login needs no restart** (for the operator's point 2). Postgres reads its roles from its own tables, not from its settings. The
only reason for a restart was that the compose file would have given the password to the Postgres container, and Compose recreates a container
when its settings change. → D-PF-106

**F89 — The server's name service stalls now and then** (2026-12-27, after the first drill). Measured from a container on the server, 5 a second
for 5 minutes: of 1500 lookups that no cache could answer, 55 took over 0.3 s, and those of 18:50:22–18:50:26 UTC took 5.1 s each. Connections to
the same address without a lookup, in the same seconds, stayed under 0.5 s. Asked directly, the two name servers of the host answer within
1–18 ms. The random names of this measurement may have made it worse. A provider asks its own name service, so this does not touch deliveries.
CM-M2's own calls to Meta start with a lookup here, and must allow for one of 5 seconds. → D-PF-116

**F90 — The server's host pauses it at the start of a minute** (read-only, 2026-12-27, 19:44–19:51 UTC, without any load). The server is a virtual
machine (KVM) on a shared host. In the first 8 seconds of a minute all six of its processors stop at the same moment for 30–143 ms, several
times, and a disk write takes about 80 ms instead of 0.5. Between seconds 12 and 59 this happened once in the same time. Nothing of ours, and
no job of the other projects, starts at those moments, and the processors are 2–10 % busy then. So it comes from outside this server. The kernel
does not report it as stolen time, so no graph on the server shows it.

## 2. Decisions

| ID | Decision | Rejected | Why |
|---|---|---|---|
| D-PF-96 | **Four column rights** and nothing else | INSERT on the table, plus the sequence (the plan) | F75. The service cannot mark a delivery processed or change its time |
| D-PF-97 | `ON CONFLICT DO NOTHING`, and "new" is the number of rows | A definer function; the right to read | F75; A4. No other unique key can conflict |
| D-PF-98 | **The two checks live in `app/providers/channels/meta_webhook.py`,** and CM-M2's adapter calls them | In `ingress_main.py`; an unfinished WhatsApp adapter now | One definition. The list of channels stays empty (020 EC-15) |
| D-PF-99 | **Starlette,** named in `pyproject.toml`. No package is added to the image | FastAPI; a bare ASGI function | F79; no documentation pages to switch off; no own code for reading requests |
| D-PF-100 | **Its own two settings,** not `Settings` | A second settings class in `config.py` | It must run without Redis, and must not know the bot's token |
| D-PF-101 | **Secret files, read on every request,** in one folder per reader | `.env`; reading at start | Master §14.4; a new secret needs no restart; `.env` reaches many services |
| D-PF-102 | The signature is computed while the body arrives; 20 at once; no body without a well-formed header | Reading first, checking then | F78: bounded memory |
| D-PF-103 | 2 seconds to connect and 2 for a statement | Waiting as long as the provider | F76. A late answer only means a repeat, and a repeat is safe |
| D-PF-104 | Own access log format, and **no error log** for this hostname | `crit`, as first planned | F77, F85. The access log's statuses and times tell what failed |
| D-PF-105 | One more name in the existing nginx script | A new script | F84 |
| D-PF-106 | **One script creates the login and its password on the running database,** for every cluster | initdb with the password in the container's environment, as first planned | F88, EC-6: no restart. Cost: one more command on a new server |
| D-PF-107 | **`ai-api` asks the service** for its state | The service writes a heartbeat | It may only add deliveries. The new probe joins the few files that `check.sh` lets use httpx for a liveness check |
| D-PF-108 | **Files by content, inside the organisation's folder;** a fixed root, no setting | One pool for all; a setting | Two organisations must never share a file. Nobody would change the setting |
| D-PF-109 | **The download route exists and says no to everyone** until CM-M3 | A new permission now; leaving the route to CM-M3 | E6 asks for it here, and 017 registers a permission with its feature. The checks are tested now |
| D-PF-110 | **The drill has its own database, `injaz_ai_drill_test`,** and needs an unused address | 12,000 rows in the real table; a second copy of the service | EC-5. The name follows constitution II. The real service, nginx and HTTPS are measured |
| D-PF-111 | Check 6 gets two more rules | A seventh check | It already reads the syntax tree and knows the messaging code |
| D-PF-112 | **Our file does the redirect,** and drops the query | certbot's own redirect | F85: one set of log rules for both ports |
| D-PF-113 | **The role logs tersely,** set by the superuser | Trusting that no row is ever refused | F86. It costs nothing, and only this login is affected |
| D-PF-114 | **The guard runs in the drill's own process** and reads the kernel's counters | `docker stats` in the shell; a monitoring service | F87. One place decides, and the sender stops at once. PF-M0 brings monitoring |
| D-PF-115 | Wrong signatures and unreadable deliveries: **two counters, no warning** yet | A warning now | The operator, 2026-12-27. The rule needs real traffic: CM-M2-E9 |
| D-PF-116 | **The drill looks the public name up once,** before it changes anything | A higher limit for the slowest answers | F89. The drill opens a new connection for every call, so one slow lookup held up all of them. The limits of the guard stay as they are |
| D-PF-117 | **A1 asks for 1 second (99 %) and 5 seconds (all),** and a refused delivery counts as lost only if it is never stored | 300 ms, all at the first try; a server with processors of its own | F90. The operator, 2026-12-27. 300 ms was our choice; a provider waits longer and sends again |

## 3. Risks

| Risk | What limits it |
|---|---|
| A fault in the first public service | It can only add rows. It runs without rights, behind one exact path, and closed |
| Someone fills the table with deliveries | Without the app secret nothing is stored |
| Someone floods the address | nginx's limit per address, 20 at once, 192 MB. An attack from many addresses is a matter for the hosting provider or Cloudflare |
| The drill disturbs live moderation | The guard (contract G): it does not start on a busy server, raises the load in steps and stops by itself. 20 small inserts a second; a quiet hour |
| The drill leaves the service on the wrong database | Its ending restores it in every case, and `/health` and SC-1313 check it. No channel is open then |
| The app secret in a file | Mode 600, one reader. The vault does not hold it either (multi-tenant §9): it stays a platform secret |
| Memory: the pilot adds more services | SC-1308 now, and 7 days of measuring (ISS-21) before CM-M4 |

## 4. Implementation record

### 4.1 Approval (2026-12-27)

The operator approved the package for development and asked for five things:

| | Asked | Answer |
|---|---|---|
| 1 | EC-5: watch processor, memory and disk during the load test, and stop by itself | Contract G, FR-1331, SC-1315 |
| 2 | EC-6: why the restart, and can it be avoided? | It can: F88, D-PF-106, FR-1332, SC-1314 |
| 3 | EC-7: a counter for now, and a follow-up | CM-M2-E9 and A8 in the omnichannel plan |
| 4 | EC-8: verify that no secret can appear in any log, failures included | F85 and F86 changed the design; contract Q proves it |
| 5 | EC-9: a counter of its own | `unreadable_1h`, `unreadable_refused` |

### 4.2 Baseline (T1301, 2026-12-27, before any change)

- `make check`: all passed; Python 3046 passed, 9 skipped, 2 deselected; PHP 853 tests; 7:37 in all.
- Production, read-only, 00:53–01:05 UTC: CM-M1's next-day check is good (020 `research.md` §4.4). The guard's normal values are F87.
- Memory of the development services: `ai-api` 82 MB, `ai-worker` 154, `ai-classifier` 76, `ai-scheduler` 56, `ai-telegram` 68,
  `ai-control` 91, Postgres 121. The new `ai-ingress`: 51.

### 4.3 What was built differently from the plan

| | Planned | Built, and why |
|---|---|---|
| Another method on an open channel | not said | 405 (W1) |
| Plain HTTP | 301 to the same path without the query | 301 to `https://hooks.injazedu.co/`: the path is the caller's text too |
| Late work on a dead database | cancelled | Left behind and forgotten when it ends: a connection that gets no answer cannot be cancelled either. The caller has its 503 after 4 seconds |
| A service that is full, asked for its health | not said | Its short refusal is no report, so System health says "could not be checked" |
| The guard's rule for deliveries | a mean | Only from 20 deliveries on: one slow answer of three says nothing |
| The guard itself | not said | If it fails or is silent for 30 seconds, the drill ends |

### 4.4 The proof that nothing secret is logged (EC-8; contract Q; `make check-ingress-logs`)

Real image, real migrations, nginx 1.24 with the two real files. Planted: the app secret, the verify token, the signatures, the text of a
message, the database's password and a wrong one.

- **Every failure happened and was logged without them:** a wrong token; plain HTTP; a token in another path; half a body; not HTTP; a
  header and an address that are too long; 5 MB; 700 calls at once (about 490 refused with 429); Postgres frozen, stopped, without the right,
  with the login closed, with a wrong password; a row refused by a CHECK; JSON that Postgres cannot read; the service frozen and stopped;
  nginx without a connection to open.
- **0 planted words** in about 955 lines of nginx, 14 of the service and 96 of Postgres.
- **The search can fail:** with nginx's error log back at `crit` it finds the token, and without the role's `terse` it finds the text.
- `tests/communication/test_ingress_logs.py` adds what a container cannot show: errors nobody foresaw, a task nobody waits for, an error in
  `__del__`, and an error at the start.
- There is no service for exception reports in the project (no Sentry, Bugsnag or the like), so these logs are all there is.

### 4.5 The deliberate faults (T1336)

| Fault | Tests that failed |
|---|---|
| The answer before the commit | 14 |
| The signature after decoding | 8 |
| `==` on the first 8 characters | 1 |
| No limit without a declared length | 1 |
| A key that is not checked, in Python | 7 |
| The same in the panel | 1 |
| A policy that says yes | 1 |

### 4.6 Development smoke (T1323, T1337; 2026-12-27)

- **Postgres stopped:** a signed delivery got 503 in 0.03 s and `/health` said `can_store: false`. After the start the same delivery got
  200, its repeat 200 too, and there was one row.
- **Redis and the worker stopped:** ten deliveries, ten times 200, ten new rows.
- **The rows stay `pending`,** also after the worker is back. That is 020 D2: the dispatcher hands out only what has an adapter, and
  WhatsApp's comes with CM-M2. That stored deliveries are then processed is proven with the fake channel (`test_ingress_failure.py`).
- **The secrets work without a restart:** one file left the channel closed, the second opened it, and removing them closed it (404).
- **The drill refused to start** while a secret was set, and while rows existed. Nothing was changed.
- The eleven rows were removed by their ids, and the two invented secrets too.
- **Media:** a file written by the worker in `/media` is readable in the panel, which can neither write nor delete there. `ai-ingress`,
  `ai-api` and `ai-classifier` do not have the volume. The file was removed.
- Steps 6 and 7 of the quickstart are the operator's.

### 4.7 The gate (T1335, 2026-12-27)

- `make check`: all passed; Python 3261 passed, 9 skipped, 2 deselected; PHP 879 tests, 15681 assertions; 8:55 in all.
- Again on the final files, after the changes of §4.7 and §4.8: all passed; Python 3264 passed, 9 skipped, 2 deselected; PHP 879 tests; 8:19.
- **The secret scan reads tracked files only,** so it had not seen the new ones. Run over a copy with them, it flagged three assignments whose
  variable names looked like credentials. No value was real. The variables were renamed, and the scanner was not changed.

### 4.8 The drill and its guard in development (T1331, 2026-12-27)

**The full drill, one minute of load: PASSED** (8:12, exit 0).

| | Result |
|---|---|
| One call of each kind | all 11 as contract T2 says |
| A1, 20 a second | 1200 of 1200 stored; 50 % within 14 ms, 99 % within 28 ms, longest 101 ms |
| 40 calls at once, 4 MB each, wrong signature | 31 × 401, 9 × 503; a good delivery right after got 200 |
| A2, the service stopped for 180 s | 300 of 300 stored; 181 had to be sent again, at most 11 tries |
| The database | 1952 rows for 1952 deliveries that got 200 |
| A7, memory | the service 71 MB of 192; the server kept 5.3 GB |

**Two earlier runs were ended by the guard for real reasons,** each with exit 3 and a clean ending: `/health` was not ok (the development
containers had been started with the test's settings), and another project had the Mac's processor at 39.6 %.

**A fault found by closing the terminal.** The ending stopped with status 4 and left `injaz_ai_drill_test`. Cause: bash 3.2 (macOS) keeps
the text of an `echo` that failed and puts it into the next `$( )`, so the script asked Postgres for a role with that text in its name.
Fixed: the ending first tests whether anybody can still read it. `tests/unit/test_ingress_drill_ending.py` failed before the fix and passes
now. Bash 5.2, which the server has, passes with and without the fix: it was never at risk.

**The guard and the ending, tried on purpose.** After each one the service had its normal settings and no channel was open, and the drill's
database, folder and container were gone.

| Ended by | Exit | |
|---|---|---|
| the guard in part 1 | 3 | A limit below the normal value. Part 1 lasts a few seconds and most limits need a mean over 30, so it ends in the first step of part 2 |
| the guard in part 2 | 3 | the same, with the processor |
| the guard in part 3 | 3 | the same, with the service's memory |
| the guard in part 4, with the service stopped | 3 | The panel was frozen: two bad answers of `/up` in a row, 23 s later |
| Ctrl-C, with the service stopped | 130 | 2 s later |
| the terminal closed | 129 | 3 s later (after the fix above) |
| a kill | 143 | 3 s later |
| a row in `inbound_events`; a secret; a channel account | 2 | It never started, and nothing was changed |

### 4.9 Postgres was not restarted for the login (SC-1314 in development, 2026-12-27)

- Its start time was `2026-12-25T14:26:06.269992105Z` before the login's script, and the same after the script, revision `0020` and
  `make up` with the new service.
- Its Compose configuration has the same hash before and after this change, in development and in production, so a deploy has no reason to
  recreate it.
- The smoke of §4.6 stopped it later, on purpose.

### 4.10 Production: the deploy (T1338–T1340, T1348; 2026-12-27)

Merged as `c385296` (PR #35), and deployed alone by the operator at 18:15 UTC. Read afterwards without changing anything, at 18:32 UTC:

- **Revision `0020`;** the dump before it is `injaz_ai-20261227T181423Z-before-c385296906aa.dump` (6.9 MB). Its label names the new revision, because the new
  revision was checked out for the login's script first.
- **Postgres was not restarted (SC-1314):** its start time is `2026-11-26T11:26:13.821443962Z`, as before the deploy. Redis and the model too.
- **The login:** it may sign in, has no attribute and no membership, logs tersely, and may insert four columns of `inbound_events`. It can read,
  change or delete nothing, and run no definer function.
- **The service:** can store, no channel open, a POST gets 404; user 1000, read-only file system, no capabilities, 52 MB of 192. Its only setting
  of ours is `DATABASE_URL`. It listens on 127.0.0.1 only, and port 18090 is closed from outside.
- **All ten parts of System health are working,** and "Webhook address" says that no channel is open. `/health` is `ok`.
- **Moderation goes on:** an update of 18:28 was stored and classified one second later. No container restarted, and no log has a warning.
- 0 deliveries, 0 accounts, 0 secrets. 4.8 GB of memory available, as before (F87: 4.7).

### 4.11 Production: the address, and the first drill (T1341, T1342; 2026-12-27)

**The address is open (T1341).** The operator ran the nginx script; the two other sites, their limits file and their certificates were left
unchanged. From outside, 18:37 UTC:
- the certificate is for `hooks.injazedu.co`, by Let's Encrypt, until 2027-03-27; HSTS is sent;
- `/`, `/health` and the webhook path (GET and POST) give 404, because no channel is open;
- plain HTTP with a token in the query gives 301 to `https://hooks.injazedu.co/`, without the query.

**The first drill did not pass.** Part 1 did, with all 14 lines. The guard stopped part 2 in its first step, at 5 a second: the slowest answer took
4.0 s, over 2.
- **The server was not busy** (processor 10 %, disk 2 %, 4.7 GB available) and nothing was lost: 142 answers of 200.
- **The service was not slow.** nginx's log has 0.12 s as the longest call, for the one with 3 MB, and 0.05 s for the next.
- **The time passed before nginx.** From 19:35:34 to 19:35:38 (server time) no call arrived, and then 22 in one second. F89 is the explanation that
  fits. The stall itself was not caught in the act, so the next drill is the proof.
- **The ending worked:** normal settings, no channel open, no drill database, no secret, all ten parts of System health working.
- **Fixed:** D-PF-116. The limits were not changed.

**Open:** in the same measurement 1.2 % of the direct connections took over 0.3 s (longest 0.84 s), with no busy processor in the minute that was
watched. A1 asks for 99 % within 0.3 s, so that line may be close.

### 4.12 Production: the second drill (T1342; 2026-12-27, 19:05–19:21 UTC, script `0d821f3`)

**All four parts ran, and two lines of A1 failed.** D-PF-116 worked: the guard did not stop it.

| | Result |
|---|---|
| One call of each kind (A2) | all 14 as wanted |
| A1, 20 a second for 10 minutes | **FAIL:** 11991 of 12000 got 200 at the first try; 50 % within 24 ms, **99 % within 864 ms** (wanted 300), longest 2.5 s |
| 40 calls at once with 4 MB | 40 × 401; a good delivery right after got 200 |
| The service stopped for 180 s (ISS-50) | 300 of 300 stored, after at most 12 tries; 185 had to be sent again |
| The database | 12743 rows for 12743 deliveries that got 200 |
| A7, memory | the service 86 MB of 192; the server kept 4.5 GB |
| The guard | highest values: processor 29.5 %, disk 23.8 %; `/health` and `/up` always good |

**Why A1 failed,** from nginx's log of the 12296 small deliveries answered with 200:

| Second of the minute | Deliveries | Over 0.3 s | 50 % | 99 % |
|---|---|---|---|---|
| 0–11 | 2507 | 6.74 % | 18 ms | 794 ms |
| 12–59 | 9789 | 0.05 % | 9 ms | 113 ms |

That is F90. The nine others got 503: in two such pauses (19:10:04 and 19:10:09) more than 20 calls waited at once, which is our own limit (W5).
Meta sends such a delivery again, and part 4 shows that nothing is lost then. Part 2 did not send again, so it counted them as not stored.

**Whose limit is it?** 300 ms is ours. Meta names no time for WhatsApp, and 5 seconds for Messenger (F76).

**The logs:** the planted token is not in `injazedu-ai-hooks.log`. nginx's two general logs need the operator's sudo.
**Afterwards:** no delivery, no drill database, no secret, no channel open; all ten parts of System health working.

**Decided (operator, 2026-12-27):** A1 is now 99 % within 1 second, every answer within 5 seconds, and nothing lost (D-PF-117). This drill meets
the times (864 ms and 2.5 s), and is accepted as passed. The nine refused deliveries were not sent again in it; that such a delivery arrives
is taken from part 4, where 185 did. From now on part 2 sends them again itself. No new run is needed.

**Still open in T1342:** the operator's search for the token in nginx's two general logs. *Done on 2026-12-28, §4.13.*

### 4.13 Production: the search in nginx's logs, and the next day (T1342, T1343; 2026-12-28)

**No token in any log of nginx (T1342).** The operator searched all 31 files with sudo: `access.log` and `error.log` with their 14 older ones each, and
`injazedu-ai-hooks.log` with its 17,314 lines. The drill's token and the word `hub.verify_token`: 0 times in every file. T1342 is closed.

**The next day (14:53 UTC, 20 hours after the deploy, read-only): good (SC-1313).**
- `/health` is `ok`, and all ten parts of System health are `working`; "Webhook address" says that no channel is open. No container has restarted.
- 0 deliveries, 0 accounts, 0 secrets. The login `ai_ingress` has the same rights as after the deploy.
- **The service's own log has two lines, both of its start.** It uses 50 MB of 192. From outside every path gives 404, and plain HTTP 301.
- Postgres has the same start time as before the deploy.
- Moderation goes on: 135 updates since the deploy, none waits; 53 messages, all evaluated.

**Warnings in other services, not from PF-M4a:**
- Five deadlocks between two moderation tasks. They have come on every day since 2026-11-11 (1 to 36 a day, 4 on the day before) and are recorded in
  `docs/plan/side/moderation-deadlocks.md`. Dramatiq ran the tasks again; no message was left out.
- The Telegram poller could not reach Telegram 28 times, in 19 short spells, the longest of 99 seconds. It tried again by itself. Its older log went away
  with the deploy, so there is no number to compare with.
