# Contract: webhook addresses (PF-M4b)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) §2, §5 · **Extends**:
`specs/021-pf-m4a-public-ingress/contracts/ingress.md`

The labels (A, W, V, D, T, H, X, Q, G, B, N, L) are local to this contract. **What is not named here stays as 021 says:** V (the signature), D3–D5,
W5, W7, W8, X1, X3, X5–X7, G and N. 021's W1–W4, W6, S, D1, X2, X4, T1, T2, B7 and L3 are replaced by the clauses below, each with a dated note
there.

## A — The address

- **A1** `https://hooks.injazedu.co/webhooks/whatsapp_cloud/<key>`: the key is 32 letters and digits, made by the panel (`Str::random(32)`, cryptographically
  random). 83 characters in all; Meta allows 200 (F93).
- **A2** The key says which app's secret checks the signature. It is no secret, but it is in no log either, as nothing that a caller wrote is.
- **A3** Each app has one main address, made with the app. An address can also be dedicated to an organisation that may use the app: same secret,
  own token, own switch, own counters. Its button comes with CM-M2 (D-PF-152).
  *Amended by CM-M2 (2026-12-30): the button comes with PF-M9 (023 D-CM-41).*
- **A4** The address never decides whose a message is ([deliveries.md](deliveries.md) F).

## W — What the service answers

First match wins. "Open" is V1.

- **W1** `POST /webhooks/{channel}/{key}`

  | Condition | Answer | Stored |
  |---|---|---|
  | the list of addresses cannot be read (V3) | 503 | no |
  | the address is not open, or does not receive | 404 | no |
  | the signature header is missing or malformed. The body is not read | 401 | no |
  | the body is over 4 MB | 413 | no |
  | *(CM-M2, 2026-12-30; 023 `contracts/receiving.md` X1)* the app of the address is over its limit of 24 hours. The body is not read | 503 | no |
  | four others over 256 KB are in the service, and this one is larger too (D5) | 503 | no |
  | the signature fits neither the current nor the former app secret | 401 | no |
  | the body is not readable JSON, or holds more than 100,000 values (D4) | 400 | no |
  | the database refuses, fails or is too slow | 503 | unknown; a repeat is safe |
  | stored now, or stored before through the same app | 200, after the commit | yes, once, with its app and address |

- **W2** `GET /webhooks/{channel}/{key}`: 503 as above; 404 if it is not open. 200 with the challenge if the token matches; otherwise 403. It does
  not need "receives" (EC-11).
- **W3** Another method: 405 on an open address. Every other path, the old one without a key included: 404.
- **W4** Every answer but the challenge has an empty body. No answer says why.
- **W5** With a former and a current secret, both signatures are computed while the body arrives. Both are always compared.

## V — The list of open addresses

- **V1** An address is **open** when: it is on, its app is on, the access of its organisation has not ended (dedicated), it has a verify token, and
  a current or a former app secret that is still valid, and the service can open them. The database answers the first part
  (`open_webhook_addresses`), the service the last.
- **V2** The service keeps the list with the opened secrets in memory. A call that finds it older than 10 seconds reads it again, one at a time; the
  others wait for it.
- **V3** If reading fails, the old list may be used until it is 30 seconds old. After that every call gets 503, also for an address that never existed.
- **V7** One reading may take 1.5 seconds, inside the 4 seconds that the whole call has. After a reading that failed, the next one waits a second.
- **V4** A key that is not in the list causes no query of its own. So a stranger who guesses causes one query in 10 seconds.
- **V5** `/health` and `/status` also read an old list again. So a change is taken up without traffic.
- **V6** One address that cannot be opened closes that address only.

## D — The database

- **D1** `ai_ingress` may do two things: add a delivery (`provider`, `body_sha256`, `body`, `signature_ok`, `app_id`, `address_id`), and read the
  view `open_webhook_addresses`. Nothing else, no other table, view, function or sequence.
  *Amended by CM-M2 (2026-12-30): and the column `body_bytes`, the size as it arrived.*
- **D2** `record_inbound(conn, provider, raw_body, *, app_id, address_id)`: the statement as before, with two more columns. A repeat is recognised
  within one app (FR-1429).
- **D4** *(review, 2026-12-28; D-PF-157)* Before the body is read as JSON its values are counted, without memory of their own. More than 100,000 are
  refused: 4 MB of `[]` need 361 MB as objects, and the service has 192. A full delivery of Meta, 1,000 messages, has about 23,000. The largest that is
  taken needs about 21 MB. Only UTF-8 is read, as JSON between systems is: in UTF-16 the count would be wrong.
- **D5** At most four bodies over 256 KB are in the service at once, those included that still wait for a database that does not answer. The next one gets
  503 without being read further, and Meta sends it again. The four are stored one after the other. A smaller one waits for none of them.
  After a large one its connection is closed, because it would keep a buffer of that size, and the C library gives large blocks back at once
  (`MALLOC_…` in `docker-compose.yml`). Without these two a long row of large bodies filled the 192 MB.
  Of a refused body nothing is left when the answer goes out: its error holds nothing that holds it.
  *Amended by CM-M2 (2026-12-30), 023 Receive X1, X3: one app holds at most two of the four, and an app over its limit gets 503.*

## T — `/status`

- **T1** `GET /status`, not reachable through nginx:

  ```json
  {"addresses": [{"id": 3, "verified_age_s": 40, "signatures_refused_1h": 0, "unreadable_1h": 0}],
   "secrets": [{"id": 7, "opens": true}]}
  ```
  Ids, ages and counts only. An address is listed while the view has it. The numbers are kept in memory and start again with the service.
- **T2** Every 30 seconds the recorder of `ai-api` reads it, and writes `webhook_address_status` and `vault_checks` (`ingress`):
  - `verified_at` only moves forward;
  - `last_delivery_at` is the newest stored delivery of the address;
  - the three counts of unowned parts are those of the last 7 days ([deliveries.md](deliveries.md) U).
- **T3** It runs after the round of System health, in a step of its own. If it fails, one line is logged with the kind of the error, and System
  health is not affected.
- **T5** The status of an address that is off is not refreshed, because the view does not have it. The page then shows that it is off.
- **T4** If the service does not answer, or answers something else, nothing is written. After 2 minutes the panel says "Not checked for :duration" instead of the numbers.

## H — System health

- **H1** `/health` of the service keeps its four fields. `channels_open` is the number of open addresses that receive.
- **H2** The part **Webhook address** keeps its words and notes. Until CM-M2 it says "No channel is open yet."
- **H3** The part **Messaging** gets two notes. Either one makes it **Needs attention** (FR-1436):

  | Code | English | Arabic |
  |---|---|---|
  | `secrets_unreadable {count}` | Secrets that their service cannot open: :count | قيم سرية لا تستطيع خدمتها فتحها: :count |
  | `tokens_ending {count}` | Access tokens that end within 14 days: :count | رموز وصول تنتهي خلال 14 يوماً: :count |

  An access token counts if it is current, has an end date within 14 days or in the past, and an account uses it.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` S3: four notes more: accounts that Meta blocked, app secrets that it does not accept, apps over
  their limit, and replies that wait for a rule. The last one is no fault.*
- **H4** The job `vault_upkeep` joins the list of jobs: "Secret check", «فحص القيم السرية».

## X — nginx

- **X2** One pattern is forwarded: `location ~ "^/webhooks/whatsapp_cloud/[A-Za-z0-9]{32}$"`, GET and POST only. Everything else gets 404.
- **X4** The log writes `/webhooks/whatsapp_cloud` for a forwarded address, without the key, and `other` for the rest.
- **X8** `scripts/prod/sudo/05-hooks-address.sh`, once, after the deploy:
  1. it stops unless the installed site file has the old `location` line exactly once (F118);
  2. it copies both files to a folder with the date, under `/var/backups/injazedu-ai-nginx/`;
  3. it changes that line in the site file, and installs `conf.d/injazedu-ai-hooks.conf`;
  4. `nginx -t`. If it fails, both copies go back, and nothing was reloaded;
  5. reload; then it asks the address with an invented key: 404 from the service, not from nginx. If not, the copies go back, and nginx is reloaded.

  Running it again changes nothing. No other file is opened.

## Q — The proof that no secret is logged

`make check-ingress-logs` keeps Q1–Q6 with the new address, and also plants and searches for: the sealed values, the private key, the key of the
address, a former app secret. New:

| | Failure | What would leak |
|---|---|---|
| **Q7** | a key file that is missing, of the wrong length, or belongs to another pair | the key or the library's text |
| **Q8** | a damaged sealed value; the view cannot be read | the value, in an exception |

A delivery without a signature and with a large body may get 502 from nginx instead of 401: the service answers without reading it (W1), and nginx is
still sending. Meta always signs, so only strangers see it. The script accepts both.

The panel's side of the proof is [channels-panel.md](channels-panel.md) S6, inside `make check`.

## G — The drill

`scripts/prod/ingress-drill.sh` works as before, with its guard unchanged.
- **G8** It refuses if an address receives, or if a delivery or a number exists. A registered app is allowed: O5 comes before O7.
- **G9** Its database `injaz_ai_drill_test` is a copy of the whole empty schema. In it: a key pair of its own, in a temporary folder that it passes
  as `VAULT_DIR`; one app; one receiving address; sealed secrets. The real database and the real keys are not read.
- **G10** `--short`: the calls of part 1, 2 minutes at 20 a second, and part 3; without the three-minute stop. About 4 minutes. It is what SC-1410 asks for.

## B — Boundary

- **B7** The service may also load `app.infrastructure.vault`, and the library `nacl`.
- **B8** `key`, `path_key`, `sealed` and `opened` join the names that its log calls may not mention.

## N — Never

- **N6** No delivery is stored for an address that does not receive.
- **N7** No list older than 30 seconds decides about a secret.
- **N8** No address, key or organisation in an answer of `/health`.

## L — Limitations

- **L6** "Confirmed by Meta" is seen in memory and written within 30 seconds. If the service stops in between, it is lost; press **Verify and save**
  in Meta once more.
- **L7** The numbers of the last hour start again with the service.
- **L8** Whether a delivery to a dedicated address is signed with the same app secret is not stated by Meta (F104). CM-M2 tests it.
  *Amended by CM-M2 (2026-12-30): not needed before PF-M9, so not tested (023 D-CM-41).*
