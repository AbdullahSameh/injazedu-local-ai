# Feature Specification: PF-M4b — Channels, Meta apps and encrypted secrets

**Feature Branch**: `pf-m4b/channels-and-secrets` (created by the operator)
**Created**: 2026-12-27
**Status**: Approved by the operator on 2026-12-28, with its eight points; the plan and the tasks approved the same day, with three points to
clarify ([below](#clarified-with-the-approval-of-the-plan-2026-12-28)). Built, and merged on 2026-12-29 as `093f527` (PR #38). Live in production since
2026-12-29 (revision `0021`); the short drill passed on 2026-12-31 (`research.md` §12). Closed. CM-M2 (`specs/023-cm-m2-whatsapp-channel/`) amends some clauses; each carries a dated note.
**Input**: the operator, 2026-12-27: approval of the new order and of a wider PF-M4b, with the requirements listed under
[Clarifications](#decided-by-the-operator-on-2026-12-27). The sources are:
- the plan of record, `docs/plan/platform/intelligence-platform-master-plan.md` §14.4 (E5, E9, E10…E16; A6, A8…A15; O3 (b), O5…O8) and §4.7;
- `docs/plan/platform/multi-tenant-architecture.md` §9 (the vault, MTD-09) and §7.2 (who may manage channels);
- `specs/020-cm-m1-messaging-core/` and `specs/021-pf-m4a-public-ingress/`, which this milestone extends;
- Meta's documentation, read on 2026-12-27 ([research.md](research.md) F91–F104).

## Overview

Today a WhatsApp number would be connected with a script and three files on the server, for one Meta app only. This milestone moves that
into the panel, for any number of organisations:
- **a Channels page per organisation:** its WhatsApp accounts, numbers, access tokens and webhook addresses, with their status;
- **a Meta apps page for the platform:** the apps that several organisations share, and who may use each;
- **secrets that can be written and never read back.** They are stored encrypted. The panel has no key to open them;
- **each organisation gets only its own messages,** also when one Meta app delivers for several of them in one call.

Nothing talks to Meta yet. That is CM-M2, the next milestone. Until then an address answers Meta's verification call and refuses
deliveries, and sending stays locked.

### The cases it covers

| Case | Meta app | Webhook address | WhatsApp accounts, numbers, tokens | Needed from Meta |
|---|---|---|---|---|
| **InjazEdu now** | An app that belongs to **InjazEdu**, with its own app secret *(until 2026-12-29: a platform app; [below](#after-the-review-against-metas-documentation-2026-12-29))* | That app's own address | InjazEdu's | Nothing special: an own business needs no App Review |
| **Labbik, in the same Meta business** | The same app, given to Labbik too | The same address; or one of its own, for message deliveries | Its own account, number and token | Nothing special |
| **Labbik, a separate Meta business, with its own app** | An app that belongs to **Labbik**, with its own app secret | That app's own address | Its own | Nothing special |
| **Labbik, a separate Meta business, on the shared app** | The platform app | As above | Its own | App Review with Advanced Access, and Business Verification (F96) |
| **Later: customers who sign up by themselves** | The platform app, in a Meta business that is not InjazEdu's | The main address | Created by Meta's Embedded Signup instead of a person | The same, and Tech Provider status (PF-M9) |

**Decided on 2026-12-28: Labbik has a Meta business of its own,** so it is the third row: its own app, and no App Review. The other rows stay
possible and use the same screens.

## For your approval

| | What | Why it needs you | Where |
|---|---|---|---|
| **1** | **The public webhook service may read one thing, and gets a key of its own.** Today it may read nothing | It must know each app's secret to check a signature, and you want to set that in the panel. It can never open an access token | EC-1, EC-2 |
| **2** | **One WhatsApp account belongs to one organisation.** Two organisations never share one, even inside the same Meta business | Everything in an account shares its templates, its bill and its tokens. Labbik gets an account of its own | EC-3 |
| **3** | **A super admin confirms each new WhatsApp account once,** until CM-M2 lets Meta confirm it | Otherwise an organisation could type another's number and receive its messages | EC-4 |
| **4** | **After an app secret is replaced, the old one is still accepted for 7 days,** unless you say it leaked | Meta does not say how it signs deliveries that were already waiting (F98) | EC-6 |
| **5** | **The encrypted value is erased** when a secret is replaced or revoked. The history keeps who, when and a fingerprint | A replaced token can still work at Meta. We should not keep it | EC-7 |
| **6** | **Three things stay outside the panel:** creating the keys, one nginx step, and a short drill | They must not be reachable from the panel | [Controls](#controls-r-12) |
| **7** | **The Test row of R-12 is only partly there** | "Test connection" calls Meta: CM-M2 | [Controls](#controls-r-12) |
| **8** | The other engineering calls, and the changes to earlier contracts | | [Clarifications](#clarifications), [Provenance](#provenance-what-this-milestone-changes-and-what-it-keeps) |

## Provenance: what this milestone changes, and what it keeps

- **New:**
  - the pages Platform › Meta apps and Organisation › Channels; the permission `channels.manage`; the feature "Channels";
  - the vault: encrypted secrets, two key pairs, a script that creates and rotates them;
  - Meta apps, WhatsApp accounts, the connection between them, access tokens and webhook addresses, as rows;
  - revision `0021`.
- **Changed:**
  - `ai-ingress` finds the app by the address that was called, and takes its secrets from the vault instead of files;
  - a stored delivery says which app's address it came through;
  - a delivery with parts for several organisations is processed for each of them. Today it is refused (020 L4).
- **Removed:** the secret files of PF-M4a and `set-secret.sh`. No real secret was ever stored in them, so there is nothing to move.
- **Amended, each with a dated note, when it is built:**

  | Clause | It says | The note |
  |---|---|---|
  | 021 FR-1310, SC-1306, contract D1, N3; master PF-M4-A4 | The service can add a delivery and read nothing | It can also read the open addresses with their two encrypted values. Nothing else |
  | 021 FR-1301, EC-1, contract W1–W4, S1–S4, X2 | One fixed address per channel; two files open it | One address per app or organisation; the vault opens it |
  | 021 contract B7 | The libraries that the service may load | Plus the one that opens sealed values |
  | 021 contract T1, T2 | The drill plants two files, and needs that no number exists | It plants encrypted rows in its own database, and needs that no address is receiving |
  | 020 D2, P3, P4, L4 | A delivery belongs to one organisation | It is split |
  | 020 data-model §1 | A delivery is stored once per channel and content | Once per **app** and content (EC-5) |
  | 020 data-model (`uq_channel_account_route`), MTD-03 | A number exists once in the whole system | On WhatsApp the **confirmed account** does (EC-4, FR-1406) |
  | 017 R5 | Four management permissions | `channels.manage` is the fifth |

- **Kept exactly:** 200 only after the commit; the checks of the signature; every limit of 021; the rules for sending (`policy_v1`); a
  message is stored once and a reply leaves at most once; the panel never calls Meta (R-3); all of moderation, its figures and the bot;
  retention, where nothing is purged.

## Clarifications

### Decided by the operator on 2026-12-27

- **The order:** PF-M4b, CM-M2, CM-M3, PF-M6a, the pilot on InjazEdu (CM-M4), PF-M5, then Labbik.
- **From the beginning:** organisations that share a Meta app, and organisations with their own; several WhatsApp accounts and numbers per
  organisation; shared and dedicated webhook addresses; secrets managed in the panel, with replacement, rotation, revocation and history.
- **Shared apps are managed by the platform; an organisation's own channel secrets by that organisation.**
- **No one-to-one link** between an organisation and a Meta app.
- **Ready for Meta's Embedded Signup, without building it.**

### Decided by the operator on 2026-12-28

- **The spec is approved,** with its eight points and the changes to earlier contracts.
- **Labbik uses its own Meta business, not InjazEdu's** (G23). It brings its own Meta app, WhatsApp account and number. No App Review is needed for it (F96).
- **Labbik may want Telegram moderation, but not now** (G24). So PF-M7 is not needed before Labbik, and stays where it is in the order.
- *Settled while planning, inside the approved scope* (`research.md` D-PF-133…D-PF-152). Two of them can be seen in the panel:
  - **a dedicated address gets its button with CM-M2.** Only a call to Meta can enter one there (F93). Here its data, its receiving and its sorting are
    built and tested (FR-1423);
  - **a super admin can take a confirmation back,** in case the wrong account was confirmed (FR-1406). *(Replaced the same day by suspending and
    resuming; below.)*

### Clarified with the approval of the plan (2026-12-28)

- **Messages that belong to nobody, after the 7 days.** They are kept, whole. Only the automatic look, once an hour, stops. No clean-up can take them:
  the retention rule for raw deliveries (30 days) covers only what was processed and fully read. A super admin can press **Look for the owner
  again** at an address at any time, for deliveries of any age (FR-1445). What finds its owner keeps the time the customer wrote it.
- **Taking a confirmation back** stops routing at once: from the moment the panel says "done", nothing more is stored for that organisation, a
  delivery that was already waiting included (FR-1446). What it had received stays in its own history. **Nobody else ever gets it,** also not
  after the account is confirmed for another organisation. While checking this, two gaps were found in the approved sorting rules and closed before
  building: a later look could have given a second organisation a message that the first already had, and a message for a number that was added
  later could have been left out (`research.md` D-PF-154). *(Replaced the same day; below.)*
- **Labbik with its own Meta app needs no App Review,** no Advanced Access and no Business Verification to start. The conditions, what Meta does
  want, and the one question that its pages do not answer are in `research.md` F119. They are checked before Labbik is activated
  ([quickstart.md](quickstart.md) §7).

### A confirmed account belongs to its organisation for ever (2026-12-28, later)

Organisations are completely independent: each has its own Meta business, app, account, number and token. The operator decided, after a review of all cases
(`research.md` §10), that a confirmed account can never go to another organisation:

- **A confirmation is for ever.** The database refuses to change the organisation, the ID or the confirmation of a confirmed account, and to delete it, for
  every login. The question before a confirmation says so.
- **Suspend and Resume** take the place of "Take the confirmation back". A suspended account receives and sends nothing and stays its organisation's. What
  arrives meanwhile waits for it.
- **An own app belongs to its organisation for ever** too. Until then only the panel said so; now the database does.
- **The cost:** a confirmation for the wrong organisation cannot be undone in the panel, not even before a message has come. The operator does it in the
  database ([quickstart.md](quickstart.md) §8).
- **CM-M2 opens receiving for an account only after Meta itself has confirmed it** with the organisation's own token. So a mistake is found before the first
  message.

### After the review against Meta's documentation (2026-12-29)

The operator asked whether this design fits a platform for many businesses, and approved five decisions (`research.md` §11). **No code of PF-M4b changes.**

- **InjazEdu's Meta app is registered as InjazEdu's own,** not as the platform's. An own app can become the platform's later: switch it off, and add it again
  under Platform › Meta apps. The other way round is not possible.
- **The platform app comes later, in a separate Meta business,** before the first external customer (PF-M9). The operator chooses the company (G25).
- **The permanent lock stays, and from CM-M2 on only Meta's own check confirms an account.** Until then no real account is added or confirmed in production:
  what a super admin adds is confirmed at once, and for ever. Before customers sign up by themselves, an account can be **released** (PF-M9).
- **The ways to connect:** Embedded Signup version 5 for WhatsApp, Unified Login for Instagram, Facebook Login for Business for Messenger.
- **PF-M4b ships as it is built.**

### Words used here

Meta changed its account model in autumn 2026 (F91). A "WhatsApp Business Account" (WABA) is now called a **Messaging account**. It holds the
templates, the bill and the webhook subscription, and it keeps its old ID. The number sits in a **WhatsApp account** of its own. This spec says
**WhatsApp account** for the first one, as people know it, and the screens show Meta's name and "WABA ID" beside it.

### Engineering calls made while writing this spec

- **EC-1: two keys, one per reader.** Whatever is typed is encrypted in the panel for the service that needs it. The public webhook service
  can open app secrets and verify tokens. The worker, which will send, can open access tokens and app secrets. Neither the panel, `ai-api`, the
  classifier nor the bot has a key. The worker gets the app secret because CM-M2 must check tokens with it, and Embedded Signup needs
  it later (F98, F100).
- **EC-2: the webhook service reads the encrypted values from the database.** The other way was to let the worker write them into files. Then
  the secrets would lie on the disk in plain text, and one service would hold both keys.
- **EC-3: a WhatsApp account belongs to one organisation.** An app and an organisation have no fixed link: each account says through which app
  it is connected. An account may be connected to two apps for a while, to move from a shared app to its own. One of them sends; both may
  deliver, until the old one is ended.
- **EC-4: an account counts only when it is confirmed.** Before, it receives nothing, and it does not stop the real owner from
  registering it. A super admin confirms with one click, for ever; what a super admin adds is confirmed at once. From CM-M2 on, Meta's own answer to the
  organisation's token does it. Numbers follow their account. *(Review, 2026-12-28)* The ID that the super admin compared is the one that is
  confirmed; if it was changed in the meantime, the confirmation is refused.
  *(2026-12-29)* With CM-M2 the click goes away: only Meta's answer confirms, also for what a super admin adds (D-PF-165).
  *Amended by CM-M2 (2026-12-30): done. Nobody confirms by hand any more (023 FR-1503).*
- **EC-5: the signature proves the app, not the organisation.** Whoever owns an app can sign any content. So a part of a delivery is accepted
  only if its account is connected to **the app that signed it**. For the same reason a delivery is recognised as a repeat only within one app:
  otherwise a wrong copy could make us skip the right one.
- **EC-6: replacing an app secret asks one question:** a normal change, or did it leak? Normal: the old one is still accepted, for
  receiving only, for 7 days, which is how long Meta repeats a delivery. It can be ended earlier. Leaked: it stops at once. Access tokens
  have no such time: the new one is used from the next call.
- **EC-7: a secret that is over is erased.** What stays is its kind, its fingerprint (8 characters of its hash), who and when. Older database
  backups still hold the encrypted value, and the keys are never in a backup of the database.
- **EC-8: the panel makes the verify token** and shows it once, to copy into Meta. Nobody has to invent one, so none is weak. If it is lost,
  a new one is made. Meta needs it only when an address is entered.
- **EC-9: an address contains a long random key,** such as `https://hooks.injazedu.co/webhooks/whatsapp_cloud/<key>`. It tells which app's secret
  to use. It is not a secret itself; the signature is the proof. The old address without a key answers "not found".
- **EC-10: the content decides the organisation, never the address.** A dedicated address gives an organisation its own switch and counters.
  Meta sends template and account news only to the app's main address (F93), so every app needs that one, and it must sort news for all.
- **EC-11: until CM-M2, an address answers Meta's verification call and refuses deliveries.** Nothing in the system could read them yet, and
  they would wait and raise a warning (021 F82).
- **EC-12: losing a key loses no data.** The secrets are entered again from Meta. So the keys need no backup, and must not lie beside one.
- **EC-13: the two-step PIN of a number is not stored.** Meta is retiring it for numbers on this API (F101).
- **EC-14: the mail password stays in the server's `.env`.** 017 had meant to move it here. But the panel itself sends the mail, so it would
  need the key, and then a break-in at the panel could read secrets. It is one platform setting and changes rarely.

## User Scenarios & Testing *(mandatory)*

### User Story 1: connect an organisation from the panel (P1)

An owner opens Channels, adds their Meta app or picks the shared one, enters the secrets, adds a WhatsApp account and a number, and copies the
webhook address into Meta. No server command.

**Why this priority**: It replaces the server script of CM-M2, and every later organisation needs it.

**Independent Test**: With a synthetic organisation, go from an empty page to a number whose list of steps shows everything done that this
release can do.

**Acceptance Scenarios**:

1. **Given** an organisation without channels, **When** its owner adds an app with its App ID and app secret, **Then** the page shows the app's
   webhook address and, once, its verify token.
2. **Given** that address and token entered in Meta, **When** Meta calls it, **Then** it gets its answer, and the page says "Confirmed by Meta"
   with the time.
3. **Given** two WhatsApp accounts and three numbers, **When** they are added, **Then** each number shows its account, and each account its app
   and token. One token may serve both accounts.
4. **Given** a number, **When** its page is read, **Then** a list says what is done and what is missing, in this order: app secret, address,
   account confirmed, access token, connection to WhatsApp ("comes with the next release").
5. **Given** a number that another organisation has, **When** it is added, **Then** it is refused, without saying who has it.

---

### User Story 2: several organisations share one app, and each gets only its own (P1)

**Why this priority**: A mistake here shows one organisation's customers to another.

**Independent Test**: Two synthetic organisations on one shared app, and a third with an app of its own. Send signed deliveries of each kind.

**Acceptance Scenarios**:

1. **Given** a shared app, **When** a super admin gives it to organisations A and B, **Then** both can connect accounts to it, and a third
   organisation does not even see it.
2. **Given** one delivery with messages for A and B, **When** it is processed, **Then** each has exactly its own messages, and a failure in A's
   part does not hold up B's.
3. **Given** a delivery signed with C's own app that names A's number, **When** it is processed, **Then** nothing reaches A. It is kept and counted
   as "for an account that is not connected to this app".
4. **Given** news about a template or an account, which names no number, **When** it arrives at the shared app's main address, **Then** it goes to
   the organisation that has that account.
5. **Given** an account connected to two apps during a move, **When** both deliver the same message, **Then** it is stored once.
6. **Given** a member of A, **When** they look at the shared app, **Then** they see its name and whether it works: no secret's date or
   fingerprint, and no other organisation.
7. **Given** a super admin who withdraws the app from B, **When** B still has accounts on it, **Then** the panel says which accounts stop, and
   asks first. A is not affected.

---

### User Story 3: a secret goes in and never comes out (P1)

**Why this priority**: Whoever has an access token can write to customers as us.

**Independent Test**: Enter planted secrets, then search everything that leaves the panel, every table with the panel's login, and every log.

**Acceptance Scenarios**:

1. **Given** a saved secret, **When** any page is opened by anyone, a super admin included, **Then** it shows only: set or not, fingerprint, who
   and when.
2. **Given** the panel's database login, **When** it tries to read an encrypted value, change one or delete one, **Then** the database refuses.
3. **Given** the webhook service's key and login, **When** they are used on an access token, **Then** it can neither be read nor opened.
4. **Given** an error at any moment while saving, **When** the logs, the error page, the session and the browser's page state are searched,
   **Then** the value is not there.
5. **Given** a server without keys, **When** someone tries to save a secret, **Then** the panel refuses and says what is missing. It never
   stores one unencrypted.
6. **Given** a secret that its service cannot open, **When** a minute has passed, **Then** the page says so, instead of "In use".

---

### User Story 4: replace or revoke a secret without losing messages (P1)

**Why this priority**: It will happen in a hurry one day.

**Independent Test**: Keep sending signed deliveries while secrets are replaced and revoked, and count.

**Acceptance Scenarios**:

1. **Given** deliveries arriving all the time, **When** the app secret is replaced as a normal change, **Then** those signed with the old and
   with the new one are accepted, and none is lost.
2. **Given** "It leaked", **When** it is replaced, **Then** the old one is refused within 30 seconds.
3. **Given** an access token that is revoked, **When** 30 seconds have passed, **Then** nothing can be sent with it, its numbers show why, and
   customers' messages still arrive.
4. **Given** a replaced or revoked access token, **When** it is done, **Then** the panel reminds that it must be revoked at Meta too, because we
   cannot do that.
5. **Given** the same value entered again, **When** it is saved, **Then** the panel says it is the one already in use, and changes nothing. *(2026-12-28)* If a
   service cannot open the current one, the same value is accepted and repairs it.
6. **Given** a token with an end date, **When** 14 days are left, **Then** the Channels page and System health say so.

---

### User Story 5: see whether receiving works (P2)

**Why this priority**: When a webhook fails, nobody complains. Messages just do not come.

**Independent Test**: Cause each state and read the page.

**Acceptance Scenarios**:

1. **Given** an address, **When** its card is read, **Then** it shows: receiving or not, confirmed by Meta or not, the last delivery, and for
   the last hour the deliveries refused for a wrong signature and those that were not readable, each as a number.
2. **Given** an address that is switched off, **When** Meta calls, **Then** it gets "not found" and tries again for up to 7 days. The
   confirmation of the switch says this.
3. **Given** a paused number, **When** a customer writes, **Then** the message arrives; only sending stops.
4. **Given** several addresses, **When** a super admin reads System health, **Then** "Webhook address" sums them up in one line, as today.

---

### User Story 6: every change has a name and a time (P2)

**Why this priority**: These settings can stop a business or expose it.

**Independent Test**: Do each act, and read both history screens.

**Acceptance Scenarios**:

1. **Given** any act on this page, **When** the organisation's history is read, **Then** there is one sentence, in English or Arabic, with who and
   when. A secret appears by its kind and fingerprint.
2. **Given** a change to a shared app, **When** an organisation reads its history, **Then** it sees only what concerns it: that it was given the
   app, or lost it.
3. **Given** a member without the permission, **When** they open the page or call its actions directly, **Then** they are refused.

---

### User Story 7: rotate the keys, and undo the release (P2)

**Why this priority**: The keys protect everything else, and moderation is live.

**Independent Test**: Run the rotation in development with secrets in use; apply, undo and apply `0021`.

**Acceptance Scenarios**:

1. **Given** secrets in use, **When** the operator rotates a key with the script, **Then** every current secret is encrypted again for the new key,
   deliveries go on, and the old key can be removed (A6).
2. **Given** the release in production, **When** it is undone before any Meta app is registered, **Then** nothing of it stays. **When** one
   is, or a delivery is stored, **Then** the undo is refused, as for CM-M1.
3. **Given** the deploy, **When** nobody has opened Channels, **Then** nothing in production behaves differently.

### Edge Cases

- **Meta's new app secret is active before it is entered here:** deliveries get 401 meanwhile, and Meta sends them again.
- **An address is entered in Meta before the app secret is set here:** the page says that the app secret is missing; the call gets "not found".
- **The same number appears under two accounts,** which Meta now allows (F92): it is one number here, with one account chosen for sending.
  Deliveries through the other account are accepted if the same organisation has it.
- **A number of the right account that nobody added:** its messages are kept as "not registered here". When it is added, they can be processed.
- **An organisation is suspended, or "Channels" is switched off for it:** the page closes. Customers' messages keep arriving.
- **Somebody posts to an address that does not exist, or guesses one:** "not found", without work for the database.
- **Two people replace the same secret at once:** both are in the history, and the later one counts.
- **A value with spaces or line breaks around it, from copying:** they are removed. Spaces inside, or an empty value, are refused.
- **The database is down:** the service answers 503 as today, and Meta repeats.
- **A shared app is switched off:** every organisation on it stops receiving. The panel lists them and asks first.

## Requirements *(mandatory)*

### Functional Requirements

**Meta apps (E10)**
- **FR-1401** A Meta app is registered with a name, its App ID and its app secret. It belongs either to the platform or to one organisation. An
  App ID exists once among the apps that are switched on and those of the platform. *(Review, 2026-12-28; before: once at all, so whoever typed it first kept it for ever.)*
- **FR-1402** Only a super admin creates and manages platform apps, and gives them to organisations or withdraws them. An organisation sees and uses
  only its own apps and the platform apps it was given.
- **FR-1403** An organisation may use several apps, and a platform app may serve several organisations.
- **FR-1404** An app can be switched off. All its addresses then answer "not found". Before that, and before a withdrawal, the panel lists what
  stops.

**WhatsApp accounts, connections, numbers (E12)**
- **FR-1405** An organisation can have any number of WhatsApp accounts, and each account any number of numbers.
- **FR-1406** An account counts only once it is confirmed (EC-4). A confirmed account ID exists once in the whole system, and stays with its organisation for
  ever; the account can be suspended and resumed *(2026-12-28; D-PF-161)*. An unconfirmed one receives nothing and blocks nobody. *(Review, 2026-12-28)* A phone number ID exists once in its organisation; whose a message is, the confirmed account decides. Before, a
  number that somebody else had typed first, under any confirmed account, blocked its owner.
  *Amended by CM-M2 (2026-12-30): Meta confirms, not a person. And a number that Meta has confirmed exists once in the whole system until its
  organisation disconnects it (023 FR-1506, D-PF-168).*
- **FR-1407** A connection joins one account, one app that its organisation may use, and one access token of the same organisation and app. One
  token may serve several accounts of its organisation, never another organisation's.
- **FR-1408** An account may have several connections, of which exactly one is for sending. A connection can be ended; its app's deliveries for that
  account are then refused.
- **FR-1409** A number has a display name, its phone number ID, the account it sends through and a time zone. New ones have sending off.
- **FR-1410** A number can be paused and resumed (only sending stops) and disconnected (it neither sends nor receives; its history stays, and it can
  be connected again). Nothing is deleted.
- **FR-1411** Each number shows the list of User Story 1.4. The sending switch is visible and locked, with the reason, until CM-M2.

**Secrets (E5, E9)**
- **FR-1412** Three kinds: the app secret (per app), the verify token (per address) and the access token (per organisation and app). Adding a
  kind later needs no change to the existing ones.
- **FR-1413** A value is encrypted in the panel for the service or services that need it (EC-1), before it is stored. Only those can open it.
- **FR-1414** Nobody can read a value back, on any screen or with the panel's database login. Shown are: set or not, fingerprint, who, when, end
  date, and whether its service can open it.
- **FR-1415** A value that was typed is in no page, page state, session, cache, queue, log, error report or audit row afterwards.
- **FR-1416** Saving is refused while the server has no key for it. There is no unencrypted fallback.
- **FR-1417** Each secret can be replaced and revoked. A change counts within 30 seconds, without a restart.
- **FR-1418** Replacing an app secret keeps the former one valid for receiving for 7 days, or ends it at once (EC-6). The page shows until when,
  with a button to end it now. At most one former secret is valid.
- **FR-1419** The encrypted value of a secret that is over is erased within a day (EC-7). Its history stays.
- **FR-1420** The verify token is made by the panel and shown once (EC-8).
- **FR-1421** An access token can have an end date. From 14 days before, the Channels page and System health say so (ISS-38).
- **FR-1422** The keys are created and rotated by a script on the server. A rotation encrypts every current secret again and loses no delivery
  (A6). Each key is readable by one service only.

**Webhook addresses (E11)**
- **FR-1423** Every app has one main address. For message deliveries, an organisation can also have dedicated ones, for its accounts on a shared
  app. An address is at most 200 characters long (F93).
  *Amended by CM-M2 (2026-12-30): the button for a dedicated address comes with PF-M9 (023 D-CM-41).*
- **FR-1424** The address that was called decides which app's secret checks the signature. All other rules of 021 for receiving stay.
- **FR-1425** An unknown address, one that is switched off and one whose app has no secret all answer "not found".
- **FR-1426** An address answers Meta's verification call when the token matches. Whether it accepts deliveries is a switch of its own, locked
  until CM-M2 (EC-11).
- **FR-1427** The page shows the address with a copy button, what to do with it in Meta, and which news only the main address receives.
- **FR-1428** The public service can add a delivery and read the open addresses with their encrypted values. It can read, change or delete nothing
  else (EC-2).

**Sorting deliveries (E13)**
- **FR-1429** A stored delivery records the app and the address it came through. A repeat is recognised within one app.
- **FR-1430** Each part of a delivery goes to the organisation that has its account and number, and only if that account is connected to the app that
  signed it.
- **FR-1431** Parts of several organisations in one delivery are processed separately, each in its own organisation's context, with its own tries
  and state. No organisation can see another's part, nor that there was one.
- **FR-1432** Parts that name only an account, and no number, are sorted by the account.
- **FR-1433** Parts that belong to nobody are kept, counted and shown to super admins with one of three reasons: unknown account, unknown number,
  not connected to this app. The delivery counts as fully processed only when every part is, so the later clean-up (PF-M6a) keeps it.
- **FR-1445** *(clarified 2026-12-28)* What belongs to nobody is kept after the 7 days, until it has an owner or the operator approves a rule for it.
  A super admin can have an address's kept deliveries looked at again, whatever their age. The page says how many there are. The act is in the history.
- **FR-1446** *(clarified 2026-12-28)* Once an account is suspended, a connection is ended or an app is withdrawn, nothing more is stored for that
  organisation from it. A message that one organisation has received is never given to another, nor its copy that came through another app.

**Status (E15)**
- **FR-1434** Per address: the facts of User Story 5.1, at most two minutes old. The panel reads them from the database and calls no service.
- **FR-1435** Per secret: "In use", "Waiting for the service", or "Cannot be opened".
- **FR-1436** System health keeps its one line for the address. It adds a note for tokens that end soon and for secrets that cannot be opened.

**Access and history (E14)**
- **FR-1437** `channels.manage` opens the Channels page and all its acts. Owner and Admin have it by default. Only the owner or a super admin can give
  it to another role.
- **FR-1438** The feature "Channels" is a switch per organisation, on for InjazEdu and off for others at the start. Switching it off hides the page
  and stops no traffic, and the confirmation says so.
- **FR-1439** Every act writes one audit event with a sentence. An organisation sees its own; acts on a platform app are the platform's.
- **FR-1440** Every new text is in English and Arabic.

**Release (E16)**
- **FR-1441** Revision `0021` only adds, apart from two rules that change: what counts as a repeat (FR-1429) and when a number is unique (FR-1406). It can be
  undone while no Meta app and no delivery exists.
- **FR-1442** The new nginx file is put in place by one operator script, which checks it first and puts the old one back if it is wrong. The other
  sites are not touched. Postgres is not restarted.
- **FR-1443** The proof of 021 that no secret reaches a log (contract Q) also covers the encrypted values, the keys and the panel.
- **FR-1444** Moderation, its figures, the bot, labelling and all existing pages do not change. An existing test changes only where a clause of the
  table above does.

### Ready for Embedded Signup, without building it

Meta's Embedded Signup lets a customer connect their own WhatsApp in a pop-up. This is what it returns, and where it would go (F100):

| It gives or needs | Its place here |
|---|---|
| A code that is valid for 5 minutes, exchanged with the App ID and app secret | The worker can open the app secret (EC-1) |
| An access token per customer and app | An access token of that organisation (FR-1412) |
| One or several account IDs; from version 5 also the ID of the new "WhatsApp account" | Rows of FR-1405; the new ID is one more column, and nothing depends on it |
| A phone number ID | A number (FR-1409) |
| Proof that the customer owns the account | Meta's answer confirms it, as from CM-M2 on (EC-4) |
| News that an account was added or removed, sent to the app's main address | Sorted by account (FR-1432) |

**The rule:** nothing in the data or its rules assumes that a person typed a value or that a server command was run. So PF-M9 adds a second way in and
changes no key. **Not included:** the pop-up, Tech Provider status and App Review.

**What PF-M9 still has to add** *(2026-12-29; `research.md` §11)*: the exchange of the code by a Python service, which can store
a sealed token from CM-M2 on (D-PF-169); the release of an account, which changes the rule of `uq_whatsapp_account_confirmed`; and turns between the organisations of one app.

### The screens

```
Organisation › Channels                                                                    InjazEdu
┌─ Numbers ─────────────────────────────────────────────────────────────────────────── [Add number] ┐
│ Support      +966 5… · ID …4821   Account: InjazEdu main     Sending: locked       4 of 5 steps  │
│ Admissions   +966 5… · ID …7310   Account: InjazEdu main     Paused                4 of 5 steps  │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
┌─ WhatsApp accounts ────────────────────────────────────────────────────────────────  [Add account] ┐
│ InjazEdu main   WABA ID …9034   Confirmed   App: InjazEdu platform (shared)   Token: 7c1e09ab      │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
┌─ Access tokens ──────────────────────────────────────────────────────────────────────  [Add token] ┐
│ 7c1e09ab   In use   set by the owner, 2027-01-04   no end date                [Replace] [Revoke]  │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘
┌─ Meta apps and webhook addresses ─────────────────────────────────────────────────  [Add own app] ┐
│ InjazEdu platform (shared, managed by the platform)                                     Working   │
└──────────────────────────────────────────────────────────────────────────────────────────────────┘

Platform › Meta apps › InjazEdu platform                              App ID …5527      On [Switch off]
  App secret        3fa2b81c   In use   set by the owner, 2027-01-04              [Replace] [Revoke]
  Main address      https://hooks.injazedu.co/webhooks/whatsapp_cloud/k3v9…              [Copy]
                    Confirmed by Meta 2027-01-04 11:20 · Receiving: locked until the next release
                    Last delivery: none · last hour: 0 wrong signatures, 0 not readable
  Verify token      set 2027-01-04                                             [Make a new one]
  Used by           InjazEdu (1 account, 2 numbers)                            [Give to an organisation]
```

### Controls (R-12)

| | In the panel | Left out, and why |
|---|---|---|
| **Switch** | "Channels" per organisation; each app; each number (pause) | Receiving and sending are shown and locked until CM-M2: nothing could read or send yet |
| **Settings** | Everything of this page | The keys and the nginx file: on the server, once. Whoever has the panel must not get them. The limits of the public service stay fixed (021) |
| **Status** | Per address, secret, account and number; System health | — |
| **Test** | Each secret is tested by the service that uses it ("In use"). Meta's own "Verify" button tests the address, and the page shows the result | "Test connection" calls Meta: CM-M2 |
| **Access** | `channels.manage`; platform apps for super admins | — |
| **History** | Both history screens | — |

### Key Entities

- **Meta app:** App ID, name, owner (the platform or one organisation), on or off.
- **App access:** which organisation may use which platform app.
- **WhatsApp account** (Meta: Messaging account; WABA ID): belongs to one organisation, for ever once it is confirmed; by whom; suspended or not.
- **Connection:** account, app and access token; the one for sending, or receiving only; ended or not.
- **Number** (`channel_accounts`, CM-M1): gains the account it sends through.
- **Access token:** organisation, app, end date.
- **Webhook address:** app, random key, main or dedicated to one organisation, receiving or not, confirmed by Meta when.
- **Secret:** the kind, what it belongs to, the encrypted value per reader (erased when over), key, fingerprint, who, when, until when.
- **Key:** the public half, for which reader, current or former. The private half is a file on the server.
- **Delivery** (`inbound_events`, CM-M1): gains its app and address. **Delivery part:** one place of it (account and number), with the organisation it belongs to, its state and tries.

How they are laid out in tables, and what row-level security will need for apps that belong to no organisation, is for the plan.

## Success Criteria *(mandatory)*

- **SC-1401** With the values from Meta at hand, an owner connects a new organisation up to the last step this release has, in under 10 minutes and
  without a server command.
- **SC-1402** Of 200 deliveries on one shared app, 100 of them with parts for two organisations, each organisation has exactly its own messages, once.
- **SC-1403** No delivery signed by one app changes anything for an account that is connected only to another, in every combination of own, shared
  and ended connections.
- **SC-1404** Planted secrets are found in no page, page state, session, table that the panel can read, log, audit row or queue, also after each error we
  can cause (A6, A14).
- **SC-1405** While an app secret is replaced as a normal change under 5 deliveries a second, none is lost. After "It leaked", none signed with the old
  one is accepted after 30 seconds.
- **SC-1406** A revoked secret, a switched-off address and a withdrawn app stop working within 30 seconds.
- **SC-1407** The key rotation drill passes: every current secret works with the new key alone, and no delivery is lost (A6).
- **SC-1408** For every table, view and right, the public service's login is refused, except for adding a delivery and reading the open addresses. Its key
  opens no access token.
- **SC-1409** Every act leaves exactly one audit event, with a sentence in both languages. Every page and action refuses a member without the permission
  and a member of another organisation.
- **SC-1410** On the server, through the public address, before the first real secret: 99 of 100 deliveries are answered within 1 second and every one
  within 5, as in 021 SC-1301. The service stays under 192 MB.
- **SC-1411** Each state of User Story 5 is on the page within two minutes.
- **SC-1412** The moderation figures, the existing pages with their number of queries and the start time of Postgres are the same before and after.
- **SC-1413** `0021` can be applied, undone and applied again. One day after the deploy: `/health` is `ok`, no delivery is stored, no warning in the logs.
- **SC-1415** *(clarified 2026-12-28)* An unowned delivery older than 7 days is still there, is not touched by the automatic look, and reaches its
  owner after "Look for the owner again". In every order of confirm, suspend, resume, an attempt to confirm it for another organisation, look again
  and process, no message is ever stored for two organisations, and none is stored for an account while it is suspended.
- **SC-1414** Each row of the Embedded Signup table is stored in a test, through the same rules as the panel, without a change to a key or a rule.

## Assumptions

- Meta signs a delivery to a dedicated address with the same app's secret as any other. Its pages do not say so (F104). CM-M2 checks it with the test
  number before a dedicated address is offered for use.
- The app will be in Live mode; some deliveries do not come in development mode (F103).
- Meta's IDs for accounts and numbers stay as they are until its next steps in 2027 and 2028 (F91). Each later change is a new column or a CM-M2 change.
- An organisation has a handful of apps and accounts, not hundreds.
- WhatsApp's own reader of deliveries comes with CM-M2. Until then the sorting (FR-1429…FR-1433) is proven with the fake channel of CM-M1, extended by
  accounts and several organisations.
- `create_tenant()` still refuses a second real organisation until PF-M5. So everything with several organisations is tested with synthetic ones.

## Dependencies

- Live: CM-M1, PF-M3 with PF-M3.1, PF-M3.2, PF-M4a. PF-M4a is closed (2026-12-28).
- **From the operator:** the key script (O5), the nginx step (O6), the short drill (O7), and the values from Meta (O3 (b), CM-M0). To enter them
  is enough; CM-M2 uses them.
- **Recommended before the first real secret:** email codes in production and a higher sign-in minimum for super admins (T970, ISS-25). A stolen
  password would otherwise be enough to replace a secret.
- After it: CM-M2, which adds the calls to Meta: check a token and what it can reach, confirm accounts, connect an account's webhook, set a dedicated
  address, "Test connection", and unlock receiving and sending.

## Out of Scope

- Every call to Meta (CM-M2), and the inbox (CM-M3).
- Embedded Signup, Tech Provider status and App Review (PF-M9).
- Moving an account or number from one organisation to another. Its customers' history would have to move too.
- Messenger, Instagram and the Telegram support bot (CM-M5, CM-M6). Their secrets are new kinds in the same vault.
- The moderation bot's token (PF-M7), the mail password (EC-14) and database passwords. They stay where they are.
- Row-level security (PF-M5). The new tables are built for it.
- Mutual TLS (021 EC-10).
