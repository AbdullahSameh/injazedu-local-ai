# Feature Specification: PF-M4a — The public webhook address and the media store

**Feature Branch**: `pf-m4a/public-ingress` (suggested; the operator creates it)
**Created**: 2026-12-26
**Status**: Approved for development by the operator on 2026-12-27, with changes to EC-5…EC-9. The production deploy needs CM-M1's
next-day check and an approval of its own. *2026-12-28:* live since 2026-12-27 and closed (`research.md` §4.13).
**Input**: "Start the Milestone (PF-M4a)" (operator, 2026-12-26). The sources are:
- the plan of record, `docs/plan/platform/intelligence-platform-master-plan.md` §14.4 (E1, E3, E6, E7, E8; A1–A5, A7; O1–O4), with
  §5.5 (R-1…R-12), §11 (the amendments) and §12 (ISS-21, ISS-29, ISS-30, ISS-50);
- `specs/020-cm-m1-messaging-core/`, which built the table for deliveries and the task that reads it;
- Meta's webhook pages, read again on 2026-12-26 (`research.md` F76).

## Overview

WhatsApp can only deliver messages by calling an address on the internet. This milestone builds that address, and the place where
files are kept:
- **a public address that does one thing:** it checks that a delivery really comes from Meta, stores it, and says "received". It
  cannot read anything, change anything or send anything;
- **nothing is lost when a part of us is down:** "received" is said only after the delivery is stored. Otherwise Meta sends it
  again, for up to 7 days;
- **a store for files** that keeps each organisation's files apart, and hands one out only after checking who asks.

After this milestone the address exists and **is closed**: no channel has its secrets yet, so every call gets "not found". WhatsApp
is connected in CM-M2. Customers and agents notice nothing.

## For your approval

**Approved on 2026-12-27:** all four rows below, with five changes. They are marked "changed 2026-12-27" in EC-5…EC-9.

| | What | Where |
|---|---|---|
| **1** | **The hostname** (G1, PF-M4-O1): `hooks.injazedu.co` | You create the DNS record. Changing it later means a new certificate and a change in the Meta app |
| **2** | **The amendments** to older documents (PF-M4-O4) | [Below](#the-amendments-pf-m4-o4) |
| **3** | **The Controls rows that are left out** for now: no switch, settings or test button in the panel | [Controls](#controls-r-12) |
| **4** | The engineering calls EC-1…EC-10 | [Clarifications](#engineering-calls-made-while-writing-this-spec) |

**Two of the calls touch production:** EC-5 (a load test on the server, in a temporary database) and EC-3 (the file download stays closed
until the inbox). EC-6 no longer does: the database is not restarted.

### The amendments (PF-M4-O4)

Each becomes a dated "Amended by PF-M4a" note beside the clause. No old text is removed.

| Clause | It says | The note |
|---|---|---|
| Core plan §5.1 rule 5 (also D1, §7.1) | "The AI service only ever makes outbound connections. No inbound port is required in v1." | Two inbound surfaces exist: the staff panel, and the signed webhook address `hooks.injazedu.co`. Everything else stays outbound-only |
| `infra/nginx/ai.injazedu.co.conf`, header | "Nothing outside calls this API today" | Still true of `ai-api`. Providers' webhooks go to `hooks.injazedu.co`, a separate service |
| `docs/runbooks/production-deployment.md` §1 | "Telegram is polled, so nothing outside calls the API" | As above; the new service, its port and its secrets join the tables |
| Telegram plan §19.3 | "No inbound port, no tunnel, no public DNS (D-TG-01)." | Telegram stays polled. The webhook address is for other channels and has no Telegram route |
| `docs/runbooks/tg-operator-prerequisites.md` §E | "No DNS record, no TLS certificate, no `setWebhook` call" | Still true for Telegram. The DNS record and certificate of PF-M4a are for WhatsApp |

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - the service `ai-ingress`, reachable only through nginx, and the hostname's nginx file;
  - the database login `ai_ingress`, and revision `0020`, which gives it one right;
  - the media store and its volume; a download route in the panel, closed for now;
  - a "Webhook address" line in Platform › System health;
  - three server scripts: the login, a secret, the drill.
- **Changed:** `record_inbound()` (CM-M1) is worded so that a login that may only add can run it. What it stores is the same.
- **Amended, each with a dated note:** the five clauses above; master plan §14.4 (E3, E6); multi-tenant plan §5 rule 3; 014's
  `contracts/health.md`; 018's `contracts/system-health.md` H1, H3, H4; 020's `contracts/messaging-core.md` I1 and B.
- **Kept exactly:** the 18 messaging tables and their functions; every moderation behaviour, screen and figure; the bot, alerts and
  labelling; roles, permissions and the menu; the overall answer of `/health`; retention (nothing is purged).
- **Already delivered by CM-M1:** PF-M4-E2 (`inbound_events`) and PF-M4-E4 (the dispatcher).

## Clarifications

### Decided by the operator earlier

- Until the vault (PF-M4b), the app secret, the verify token and the pilot's token live in secret files on the server, mode 600,
  outside the repository (master §14.4). The panel never shows a token.
- WhatsApp first; no limits beyond what Meta and the law require (2026-12-25, 2026-12-26). The size and rate limits here protect the
  server, not a business rule. A refused delivery is sent again by Meta, so no customer notices one.
- Every feature ships with its controls in the panel (R-12, 2026-12-20).

### Engineering calls made while writing this spec

- **EC-1: a channel is closed until both its secrets are in place.** Without them every call gets "not found", so nothing can arrive
  before CM-M2, and removing a secret file closes the channel at once.
- **EC-2: the new login may add a delivery and nothing else,** and only its four content columns. It cannot set the state or the time
  of a row. The plan also gave it the number sequence. It does not need it (F75).
- **EC-3: the file download is built and tested, and closed to everyone until the inbox (CM-M3).** No permission for conversations
  exists yet, and a permission is registered with its feature (017). CM-M3 changes one line and its tests.
- **EC-4: a file is always downloaded, never opened inside the panel.** That is the safe default for files from strangers. CM-M3 may
  show images, from a short list of types.
- **EC-5: the load test on the server writes into a temporary database** that its script creates and drops. The plan's 12,000 test
  deliveries would otherwise stay in the real table for good: no login may delete there, and they would block an undo of CM-M1. The
  script refuses to run once a real number is registered.
  **Changed 2026-12-27 (operator): it watches the server and stops by itself.** While it runs it reads the processor, the memory, the disk
  and the health of the existing services every few seconds. It stops at the first limit that is crossed, and puts everything back
  ([contract G](contracts/ingress.md#g--the-guard-of-the-drill)).
- **EC-6: the database is not restarted.** *Changed 2026-12-27 (operator).* A login and its password can be created while Postgres runs. The
  restart came only from my first design, which also gave the password to the Postgres container, for the case of a new, empty server;
  Docker recreates a container when its settings change. Now the container's settings stay as they are, and a script sets the password on
  the running database. On a new server the same script runs once.
- **EC-7: a wrong signature shows as a number in System health and does not raise a warning.** Anyone on the internet can send a wrong
  signature. After a mistake with the secret, this number rises and "Last delivery" gets old.
  **Follow-up (operator, 2026-12-27):** once a real channel is connected, an unusual number of wrong signatures **together with** missing
  valid deliveries must raise a warning. It is recorded as CM-M2-E9 in the omnichannel plan.
- **EC-8: nginx keeps no error log for this hostname.** *Changed 2026-12-27.* Meta puts the verify token into the address of the first call,
  and nginx writes the full address of a failed call into its error log. My first plan kept serious errors. A test then showed that one of
  those carries the token too (F85). The access log stays: it has each call's status and times, and nothing that the caller wrote.
  Plain HTTP goes no further than a redirect without the query.
- **EC-9: a delivery with a right signature that is not readable is refused and not stored.** Meta sends it again. It should never
  happen, and accepting it would lose it silently.
  **Changed 2026-12-27 (operator):** such deliveries have a counter of their own in System health, apart from wrong signatures. Only someone
  with the app secret can cause one, so it means that we or Meta have a fault.
- **EC-10: no client certificate (mutual TLS) for now.** Meta offers it as an option. The signature already proves who sent the
  delivery and that nobody changed it.

### Decided by the operator on 2026-12-27

The hostname `hooks.injazedu.co`, the five amendments, the reduced Controls and EC-1…EC-10, with the changes above. **Deploying to production is
a separate approval.**

## User Scenarios & Testing *(mandatory)*

### User Story 1: a delivery from Meta is stored before we say "received" (P1)

Meta calls the address with a customer's message. The service checks the signature, stores the delivery and answers. If the database
is down at that moment, it says so, and Meta calls again later.

**Why this priority**: This is the only way a customer's message can reach us. If we say "received" and lose it, it is gone.

**Independent Test**: Send signed deliveries to the service, with the database up, down and slow, and count the rows.

**Acceptance Scenarios**:

1. **Given** an open channel and a delivery with a right signature, **When** it arrives, **Then** it is stored, and only then
   answered with 200.
2. **Given** the same delivery again, **When** it arrives, **Then** the answer is 200, and there is still one row.
3. **Given** the database is down or does not answer, **When** a delivery arrives, **Then** the answer is 503 within 5 seconds. **When**
   it is sent again after the recovery, **Then** it is stored once (A3).
4. **Given** Redis and the workers are down, **When** deliveries arrive, **Then** they are stored, and processed once those run again
   (A3).
5. **Given** the first call that Meta makes for a new webhook, **When** the verify token is right, **Then** the answer is Meta's own
   challenge; **when** it is wrong, 403.
6. **Given** the service is stopped for three minutes, as in a slow deploy, **When** it runs again, **Then** nothing is missing (ISS-50).

---

### User Story 2: nobody else can put anything in, or get anything out (P1)

**Why this priority**: It is the first address of ours that strangers can call.

**Independent Test**: Call it with wrong signatures, wrong paths and huge bodies; then log in to the database as the service, and try
everything.

**Acceptance Scenarios**:

1. **Given** a missing, wrong or malformed signature, or a changed body, **When** it arrives, **Then** the answer is 401 and nothing
   is stored (A2).
2. **Given** a body over 4 MB, **When** it arrives, **Then** the answer is 413 and nothing is stored (A2).
3. **Given** any other path, or a channel without its secrets, **When** it is called, **Then** the answer is 404.
4. **Given** the service's database login, **When** it reads, changes or deletes anything, or adds anything but a delivery, **Then** the
   database refuses (A4).
5. **Given** planted texts, tokens and secrets in every kind of call, and every failure that we can cause (service stopped, too slow,
   database down, row refused, broken request, plain HTTP, an error nobody foresaw), **When** all logs are searched, those of nginx, the service
   and Postgres, **Then** none is found (A5).
6. **Given** 40 calls at once with 4 MB each, **When** they arrive, **Then** the service stays within its memory and goes on.

---

### User Story 3: files are kept apart, and handed out only to those who may see them (P2)

**Why this priority**: WhatsApp's links to files live five minutes, so CM-M2 must store files, and they can be photos of documents.

**Independent Test**: Store files for two organisations, and ask for each as a member, a member without permission, and a member of the
other organisation.

**Acceptance Scenarios**:

1. **Given** the same file twice in one organisation, **When** both are stored, **Then** one file exists. **Given** the same file in two
   organisations, **Then** each has its own.
2. **Given** a file larger than the limit, or a connection that breaks, **When** it is being stored, **Then** nothing is left that looks
   like a stored file.
3. **Given** a member with the permission, **When** they ask for a file of their organisation, **Then** it is downloaded.
4. **Given** a file of another organisation, or a stored path that points outside, **When** anyone asks, **Then** the answer is 404.
5. **Given** a web page or an SVG image sent by a customer, **When** it is opened, **Then** the browser downloads it and runs nothing
   (ISS-30).
6. **Given** this milestone's release, **When** anyone asks for any file, **Then** it is refused (EC-3).

---

### User Story 4: the super admin sees whether the address works (P2)

**Why this priority**: When it fails, nobody complains: messages just do not come.

**Independent Test**: Stop the service, take its right away, and send wrong signatures; read System health each time.

**Acceptance Scenarios**:

1. **Given** the service runs and can store, **When** System health is read, **Then** "Webhook address" says Working, with the number of
   open channels and the time of the last delivery.
2. **Given** it is stopped, or cannot store, **When** two minutes have passed, **Then** it says Stopped, and why.
3. **Given** wrong signatures in the last hour, or signed deliveries that were not readable, **When** it is read, **Then** each has its own
   number, and the word stays Working (EC-7, EC-9).

---

### User Story 5: nothing else changes, and the release can be undone (P2)

**Why this priority**: Moderation is live.

**Independent Test**: Run the existing tests, and apply, undo and apply `0020` again. Remove the nginx file.

**Acceptance Scenarios**:

1. **Given** the deploy, **When** the nginx step has not been done, **Then** the service runs and nobody outside can reach it.
2. **Given** the address is open, **When** its nginx file is removed, **Then** it is closed, and nothing else changes.
3. **Given** stored deliveries, **When** `0020` is undone, **Then** they stay, and only the login's right is gone.
4. **Given** the release in production, **When** a day has passed, **Then** no delivery is stored and `/health` is `ok`.
5. **Given** the drill runs, **When** the server or an existing service crosses a limit, **Then** the drill stops by itself, says why, and
   the service has its normal settings again (EC-5).

### Edge Cases

- **The delivery is stored, but our answer is late or lost:** Meta sends it again, and it is recognised.
- **Two copies arrive at the same moment:** one waits for the other; one row.
- **Meta sends letters as `\u0645`:** the signature is checked on the bytes as they came, so the spelling does not matter.
- **The app secret is changed in Meta before the file on the server:** deliveries get 401 meanwhile, and Meta sends them again. No second
  secret is needed.
- **A secret file is empty, or cannot be read:** the channel is closed.
- **A burst of status reports after a broadcast:** up to 50 calls a second from one address, and 200 beyond that at once. More get "try
  later".
- **The Telegram bot:** not affected. It asks Telegram itself, and has no route here.
- **A file without a known type:** stored; its download ends in `.bin`.
- **The disk is full:** the file is not stored, and the error is reported. Deliveries depend on the database's disk, which is the same
  one.

## Requirements *(mandatory)*

### Functional Requirements

**Receiving (E1)**
- **FR-1301** Each channel has one address, `https://hooks.injazedu.co/webhooks/<channel>`. In this milestone only `whatsapp_cloud` is
  known. It is open only while both its secrets are in place (EC-1). Every other path gets 404.
- **FR-1302** The first call of a new webhook is answered with the provider's challenge, only if the mode is right and the verify token
  matches.
- **FR-1303** The signature is checked on the bytes as received, in constant time, before the content is read. Without a right one the
  answer is 401, and nothing is stored.
- **FR-1304** More than 4 MB is refused with 413, by nginx and by the service itself.
- **FR-1305** A delivery is stored through CM-M1's one way in. The answer 200 comes only after it is stored for good, and also when it
  was stored before.
- **FR-1306** If it cannot be stored, the answer is 503 within 5 seconds.
- **FR-1307** A signed delivery that is not readable gets 400 and is not stored (EC-9).
- **FR-1308** The service handles at most 20 deliveries at once, and nginx lets one address send 50 a second. More are told to try later
  (503, 429).
- **FR-1309** The service needs the database and nothing else. Redis, the workers, the model and the panel may all be down.

**Least rights (E1, E3)**
- **FR-1310** The service's login can add a delivery's provider, hash, content and signature mark. It can read, change or delete nothing,
  in any table or view.
- **FR-1311** The service runs without administrator rights and with a read-only file system, and sees its own two secrets per channel
  and its own database password. It does not see the sender's token.
- **FR-1312** Its code may use only a short list of our modules and libraries: no Redis, model, gateway or moderation. `make check`
  enforces it.

**Secrets and logs (E1, E7, O3)**
- **FR-1313** Secrets are files outside the repository, mode 600, in one folder per reader. A script takes the value without showing or
  storing it anywhere else, and prints only a short fingerprint. A new value works at once, without a restart.
- **FR-1314** No body, signature, token, secret, address query or error text appears in any log or exception report, also when something
  fails: not in the service's, nginx's or Postgres's (EC-8).

**The public side (E7, O1, O2)**
- **FR-1315** nginx answers for the hostname over HTTPS with a valid certificate, forwards exactly the one path, and has its own limits
  and its own log. The files of the other sites are not touched.
- **FR-1316** The deploy alone opens nothing to the internet. The nginx step, run by the operator, does.

**Files (E6)**
- **FR-1317** A file is stored under its organisation and by its content. The same content twice in one organisation is one file. Two
  organisations never share one.
- **FR-1318** A file is stored whole or not at all. The size limit applies while it is being received.
- **FR-1319** Reading a file needs the organisation and a path that belongs to it.
- **FR-1320** The panel hands out a file only after sign-in, for the open organisation, with permission, and only if it is marked as
  stored. Otherwise 404, or 403 without permission. **In this milestone nobody has it** (EC-3).
- **FR-1321** A file is sent as a download, with a neutral type, a name that we build, no guessing of the type and no copy in the
  browser's cache (EC-4).
- **FR-1322** Only the worker can write files. The panel can only read them.

**Status (R-12)**
- **FR-1323** Platform › System health has a part "Webhook address": Working if the service answers and can store, otherwise Stopped, or
  Unknown if it could not be checked.
- **FR-1324** Its notes are: channels open, or none yet; in the last hour, the deliveries refused for a wrong signature and, counted apart,
  those with a right signature that were not readable; the time of the last stored delivery.
- **FR-1325** It never changes the overall answer of `/health`. The deploy script waits for the service, and fails if it cannot store.

**Release and compatibility (E8)**
- **FR-1326** A drill on the server measures the time to answer, counts what is stored, stops the service for three minutes, and cleans up
  after itself, also when it fails (EC-5).
- **FR-1331** The drill reads the processor, the memory, the disk and the existing services every 5 seconds. It does not start on a busy
  or unhealthy server, raises the load in steps, and stops by itself at the first limit of contract G.
- **FR-1332** Nothing in this release restarts Postgres: the settings of its container do not change.
- **FR-1327** The amendments are applied as dated notes.
- **FR-1328** Revision `0020` contains only the login's right. It creates no table. Undoing it is always possible.
- **FR-1329** Moderation, figures, the bot, labelling, roles and the menu do not change. An existing test changes only where it lists
  health parts or notes, or pins `record_inbound()`'s wording. Each change carries a dated note.
- **FR-1330** Every new text in the panel is in English and Arabic.

### Controls (R-12)

**Only the status row is complete. Approving this spec approves the other five as they are.**

| | The webhook address and the files | Why it is not complete now |
|---|---|---|
| **Switch** | **On the server:** a channel opens when its secrets are set, and closes when one is removed. Removing the nginx file closes everything | The service cannot read the database, on purpose, so a switch in the panel could not reach it. What the panel will switch is **sending**, per number (CM-M2, CM-M3) |
| **Settings** | None. The limits are fixed in code and in nginx | They protect the server. The secrets move into a panel form with PF-M4b, as decided (master §14.4) |
| **Status** | **Now:** Platform › System health › Webhook address | — |
| **Test** | **On the server:** the drill. **In the panel:** the status is checked again every 30 seconds, the right to store included | A test button needs a connected number: CM-M2 |
| **Access** | **Now:** System health is for super admins. Files: closed to everyone | The permission comes with the inbox (CM-M3) |
| **History** | Every delivery is a row. Who set a secret is not recorded | Audited with the form of PF-M4b |

### Key Entities

- **Delivery** (`inbound_events`, CM-M1): what a provider sent, once. No change to the table.
- **Channel secret:** the app secret, the verify token (both for the receiving service) and the access token (for the sender, from
  CM-M2). Files, not rows.
- **Stored file:** the bytes of an attachment, found by organisation and content. The row that describes it is CM-M1's
  `message_attachments`.

## Success Criteria *(mandatory)*

- **SC-1301** On the server, through the public address: 20 deliveries a second for 10 minutes; 99 of 100 are answered within 1 second and
  every one within 5, and nothing is lost: each is stored exactly once, at the first try or when it is sent again (A1). *Amended on
  2026-12-27 with the operator's approval; it was 300 ms, and all at the first try (D-PF-117).*
- **SC-1302** With the service stopped for 3 minutes during deliveries that are sent again as Meta does, none is missing (ISS-50).
- **SC-1303** No call without a right signature, and none over 4 MB, leaves a row (A2, ISS-29).
- **SC-1304** With the database down, every answer is 503 within 5 seconds, and after the recovery each delivery is stored once (A3).
- **SC-1305** With Redis down, 100 deliveries are stored, and all are processed after the recovery (A3).
- **SC-1306** For every table, view and right, the service's login is refused, except for adding a delivery's four columns (A4).
- **SC-1307** Planted texts, tokens and secrets are found in no log of the service, Postgres or nginx, in each failure of contract Q (A5).
- **SC-1308** The service stays under 192 MB, during the drill and with 40 bodies of 4 MB at once. The server keeps at least 2.0 GB
  available (A7, ISS-21).
- **SC-1309** No route gives a file of another organisation, and no file is ever shown as a page (ISS-30, in part).
- **SC-1310** The certificate is valid, plain HTTP is redirected, and every other path of the hostname gets 404 (ISS-29).
- **SC-1311** A stopped service shows as Stopped in System health within two minutes.
- **SC-1312** `0020` can be applied, undone and applied again, with deliveries stored. The moderation figures and the number of queries of
  each existing page are the same before and after.
- **SC-1314** Postgres has the same start time before and after the deploy.
- **SC-1315** Each limit of the drill, crossed on purpose in development, stops it, and the service has its normal settings again.
- **SC-1313** One day after the deploy: no delivery stored, no warning in the logs, `/health` is `ok`.

## Assumptions

- The server has room: 4.8 GB available on 2026-12-26 (F80).
- Meta calls each webhook from several addresses and sends far less than 20 calls a second in the pilot.
- One instance of the service is enough. Meta's repeated tries cover its restarts.

## Dependencies

- CM-M1 (live 2026-12-26), PF-M1a, PF-M3 with PF-M3.1, PF-M3.2: all live.
- **Before the deploy:** CM-M1's next-day check has passed (T1246; one milestone per deploy, runbook §11).
- **From the operator:** the DNS record (O1) and the nginx step (O2). The real Meta secrets (O3) are needed only for CM-M2.
- After it: CM-M2, PF-M6a, PF-M4b.

## Out of Scope

- Connecting WhatsApp, reading its deliveries, sending, and downloading its files (CM-M2). Registering files with the retention engine
  is CM-M2's as well (R-11); no file is stored before it.
- The vault and the form for secrets (PF-M4b). The inbox, its permissions, image previews and sensitive documents (CM-M3).
- Messenger and Instagram addresses (CM-M5): one line each, when they come.
- Watching the address from outside, and backing up the file volume: PF-M0, the operator's track. The backup must include the volume
  before CM-M4.
