# Research: PF-M4b — Channels, Meta apps and encrypted secrets

**Date**: 2026-12-27, continued on 2026-12-28 · **Spec**: [spec.md](spec.md) · **Findings**: F91…F128, continuing 021's F75–F90 ·
**Decisions**: D-PF-118…D-PF-169

§9 was added on 2026-12-28 with the approval of the plan. §1–§4 were written with the spec: what Meta's documentation says today, what our code does, and which ways were compared. §5–§7 were added with the
plan, after the approval of 2026-12-28. §8 is for the evidence while it is built.

## 1. What Meta says (read on 2026-12-27)

All pages are on `developers.facebook.com`. They show no "last updated" date, except where one is given. **Not stated** means that the page was
read and does not answer.

**F91 — The account model has changed.** ([accounts][a1], [evolution][a2], released 2026-05-01, last addition 2026-09-22)
- The old WhatsApp Business Account is split. The **Messaging account** is "a container for your templates, billing, and webhook
  subscriptions". The **WhatsApp account** is "a container to hold a single business phone number".
- "The ID value and the `waba_id` field name are unchanged"; the WABA ID "now identifies your Messaging account".
- General availability: "from September 23, 2026, reaching all businesses by mid-October 2026".
- **First half of 2027:** a new API version, IDs for WhatsApp accounts, a new webhook topic `whatsapp_account`. Phone number IDs keep working.
- **First half of 2028:** calls that name a phone number ID must name the WhatsApp account ID instead. The two are 1:1, with different values.
- An account "must belong to only one business portfolio". A Messaging account cannot move between businesses.

**F92 — One number can have several Messaging accounts.** "A business phone number can be associated with multiple Messaging accounts." A send must
name the `messaging_account_id` when the token reaches more than one of them on that number; otherwise it "may be billed and attributed to a
Messaging account you did not intend". Optional now, required in the newest version from 2027, in all from 2028. ([evolution][a2], [messaging][a3])
→ An account and a number are not "one has many" for ever. Our plan had `waba_id` as a text on the number.

**F93 — Webhook addresses exist on three levels.** ([override][w5])
- The app's own, the Messaging account's, and the number's. The number's wins, then the account's, then the app's.
- The other two are set by API calls: `POST /<WABA_ID>/subscribed_apps` or `POST /<PHONE_NUMBER_ID>`, with `override_callback_uri` ("Maximum 200
  characters") and `verify_token`. No page describes a screen for it.
- **They apply to message-like fields only.** Template news (`message_template_status_update` and others) and account news (`account_update`,
  `account_alerts`, `account_review_update`) always go "to your app's default callback URL".

**F94 — One delivery can hold several accounts.** "Multiple changes from different objects that are of the same type may be batched together", up to
1,000 ([Graph webhooks][w4]). For WhatsApp: "aggregated and sent in a batch with a maximum of 1000 updates" ([overview][w2]). No WhatsApp page
says whether two Messaging accounts are ever in one call. So it must be handled.

**F95 — Several apps can be subscribed to one account,** each by its own call, and an app must subscribe to every account ([subscribed apps][w6]).
Whether each of them gets every message: not stated. The older page on shared numbers says that all parties "receive incoming webhooks"
([shared numbers][w7]).

**F96 — An own business needs no App Review; another's does.** "If you are using the API for yourself as a Direct Developer, you do not need Advanced
access or app review." For accounts "not owned by your business, you must have Advanced access. Without it, API calls return error code 200."
Advanced Access needs App Review and Business Verification. ([app review][p1], [access levels][p2])

**F97 — Access tokens.** ([tokens][t1], [system users][t2])
- A token is made for one app. It reaches the accounts that its system user was given; several are possible.
- A system user's token never ends, or ends after 60 days.
- Changing it without a gap is foreseen: make the new one, use it, then revoke the old one. Revoking works "immediately".
- What a token is good for can be asked at `debug_token` (app, end date, rights and for which accounts). The call needs a token of the same app, for
  example "app ID | app secret" ([debug token][t3], [app tokens][t4]).

**F98 — The app secret.**
- It signs deliveries, it is needed to exchange an Embedded Signup code, and it makes `appsecret_proof`, which an app can demand for every call
  ([secure requests][t5]).
- "It is not possible to programmatically rotate the app secret" ([app settings][t6]).
- Whether the old one still works for a while after a reset, and with which one a waiting delivery is signed: **not stated anywhere.**

**F99 — How long Meta repeats a delivery:** "for up to 7 days" on the WhatsApp page ([overview][w2]); "over the next 36 hours" on the general page
([Graph webhooks][w4]). The WhatsApp page is the specific one. CM-M4's runbook should aim for hours, not days.

**F100 — Embedded Signup.** ([versions][e1], [version 5][e2], [implementation][e3], [Tech Provider][e4])
- Version 5 is the latest (2026-10-20). Versions 2 and 3 ended on 2026-10-15. Our plan said version 4.
- It returns a code with "a time-to-live of 5 minutes", the account ID, the phone number ID and the business ID. Version 5 returns
  `messaging_account_ids` and `primary_waac_ids`.
- The code becomes a "customer-scoped business token" through a server call with the App ID and app secret. Its lifetime: not stated.
- Then: subscribe the app to the account, register the number.
- Only for Tech Providers and Solution Partners, with Advanced Access. 10 new customers in 7 days at first, 200 after verification.

**F101 — The two-step PIN is being retired** for "eligible Cloud API phone numbers", step by step. Registering a number still sends a 6-digit value,
which is then no longer checked ([evolution][a2]).

**F102 — News about an account names no number.** `account_update` and the template fields carry the account ID in `entry[].id`. Messages carry
the number in `metadata.phone_number_id` as well ([account update][w8], [messages][w9]).

**F103 — The app must be in Live mode;** "some webhooks will not be sent if your app is in Dev mode" ([overview][w2]).

**F104 — What could not be settled,** and who does:

| Question | Then |
|---|---|
| With which secret a delivery to an override address is signed | Assumed: the app's. CM-M2 tests it before one is offered |
| Whether a number under two accounts gives two deliveries per message | Handled either way: a message is stored once per number |
| How several apps share the answering of one number | Meta's page on conversation routing gave no text. CM-M2 reads it again; we use one sending app per account |
| Whether a phone number ID survives a move between accounts | Out of scope |

**Also for CM-M2** (noted in the omnichannel plan): send `messaging_account_id`; the messaging limit is per business portfolio, and
`messaging_limit_tier` is deprecated in favour of `whatsapp_business_manager_messaging_limit` ([limits][p3]); a new, unverified business has 2 numbers,
a verified one 20 ([accounts][a1]).

## 2. What our code does (read on 2026-12-27)

**F105 — The signature is not tied to an account.** `ingress_main.py` checks one secret per channel, and the dispatcher then trusts the number that
the content names (`accounts.py`, `routes()`). With one app that is right. With two, the owner of one could sign a delivery for a number of the
other. → EC-5, FR-1430

**F106 — A repeat is recognised by channel and content only** (`uq_inbound_event_body (provider, body_sha256)`). If the same content came first
through the wrong app, the right copy would be dropped as a repeat. → FR-1429

**F107 — A delivery for two organisations is refused** (`dispatch.py`, `several_organisations`; 020 L4: "To be solved before two real organisations
share one Meta app"). By F94 it can happen. → FR-1431

**F108 — The parts for encryption.** The panel's PHP has libsodium with `sodium_crypto_box_seal`; checked in the development container. Production
uses another base image; the plan checks it there. The Python image has no library for it yet: PyNaCl is new. The panel's login has no right on
`inbound_events`, so an address's last delivery must be written for it, as System health is.

**F109 — `02-nginx-certbot.sh` never overwrites a file** (021 F84). A changed file for the hostname needs a step of its own. → FR-1442

## 3. The ways that were compared

### 3.1 Where the secrets live

| Way | For | Against |
|---|---|---|
| **Sealed boxes: the panel has the public half of a key, the reader the private half** (chosen; MTD-09) | A break-in at the panel or a stolen database reveals nothing that is stored. No new service | A key file per reader on the server |
| Files and scripts per organisation, as in 021 | Exists | A server command for each secret; not what you want |
| Laravel's own encryption | Simple | The panel holds the key, so whoever breaks in reads all of them |
| A secrets server (Vault, a cloud service) | Made for this | One more service on a full server, or a paid one, that everything then depends on |

**What it does not protect against:** someone who controls the panel can read what is typed **from then on**, and can put a secret of their own in
its place. That is visible in the history, and why the sign-in minimum matters (T970, ISS-25).

### 3.2 How the public service gets the app secrets

| Way | For | Against |
|---|---|---|
| **It reads the sealed values, with a key of its own** (chosen) | One path; nothing in plain text on the disk; a change counts at once | The service gets one right to read |
| The worker writes files for it | It still reads no table | Plain text on the disk; the worker holds both keys; one more thing that can lag behind |
| Store everything unchecked and verify later | The service needs no secret | Strangers could fill our database |

If someone takes over this service, they get the app secrets, as they would have before. They cannot read a customer's message or send one.

### 3.3 How it knows which app is calling

| Way | For | Against |
|---|---|---|
| **An address per app** (chosen) | One secret to check; its own switch and counters; Meta's override fits | Longer addresses |
| One address, trying every secret | One address for all | Work grows with each app, for strangers too; a wrong signature belongs to no app, so no counter |
| Reading the account from the content first | One address | It would trust content before its signature |

### 3.4 Who proves that an account is yours

| Way | For | Against |
|---|---|---|
| **A super admin now, Meta from CM-M2 on** (chosen) | Safe from the first day | One click per account |
| Whoever types it first | Nothing to do | An organisation on the shared app could get another's messages by typing its number first |
| Wait for CM-M2 | — | The page would be useless until then |

## 4. Decisions

| ID | Decision | Why |
|---|---|---|
| D-PF-118 | Two key pairs, one per reader. A value is sealed once for each reader that needs it | EC-1 |
| D-PF-119 | The public service reads the sealed values through one narrow right | §3.2 |
| D-PF-120 | An address per app, with a random key in it | §3.3 |
| D-PF-121 | A delivery records its app; repeats are recognised within one app | F105, F106 |
| D-PF-122 | Account, app and token are joined by a connection. Neither the number nor the organisation points at an app | F92, F95; no one-to-one link |
| D-PF-123 | Only confirmed accounts and numbers count, and only their IDs are unique. Amends MTD-03 | §3.4 |
| D-PF-124 | A delivery is split per organisation, with a state for each part | F94, F107 |
| D-PF-125 | The former app secret is valid for 7 more days, or not at all | F98, F99 |
| D-PF-126 | A sealed value that is over is erased; the history row stays. Amends the "append-only" of multi-tenant §9 | Data that nobody needs is only a risk |
| D-PF-127 | The app secret is sealed for the worker too, from the first day | F97, F98. Otherwise everyone would have to enter it again for CM-M2 |
| D-PF-128 | The verify token is generated, shown once and stored sealed like the rest | One way to keep a secret |
| D-PF-129 | The recorder in `ai-api` writes the state of each address and secret for the panel | As 018: the panel calls no service |
| D-PF-130 | The mail password is not moved | EC-14 |
| D-PF-131 | The files of 021 are removed, not kept as a second way | No secret is in them |
| D-PF-132 | *(replaced by D-PF-163, 2026-12-29)* InjazEdu's app is registered as a platform app | It can be given to Labbik later without moving it. If Labbik has its own, nothing is lost |

## 5. Found while planning (2026-12-28)

F110–F115 were tried in throwaway containers with the versions we run (Postgres 16, nginx 1.24, the panel's image and its production base image).
Nothing of it is in the repository, and no database of ours was touched.

**F110 — The two languages open each other's boxes.** What PHP seals, PyNaCl 1.6.2 opens, and the reverse, Arabic included. A wrong key and one changed byte
both fail. Loading the library costs 2.3 MB, opening a value 0.5 ms. Production's base image (`frankenphp:1.13.3-php8.4.27-bookworm`) has libsodium 1.0.18
with `sodium_crypto_box_seal`. This answers F108.

**F111 — The public login can add the two new columns without reading anything.** A unique rule with `NULLS NOT DISTINCT` over channel, app and
hash, and foreign keys to tables that it may not read, both work with `INSERT … ON CONFLICT DO NOTHING`. The same content through another app is a
second row.

**F112 — A view with its owner's rights is a narrow right.** The login reads the view, and is refused on every table behind it. `security_barrier`
is needed as well: without it, a function in the caller's condition could see the rows that the view leaves out.

**F113 — Rotation needs one lock, and stops nobody.** The panel's login cannot lock a row that it may not change (`FOR SHARE` asks for the right to
update). So the rotation locks the table of sealed values (`SHARE ROW EXCLUSIVE`): reading goes on, a secret that is saved in that moment waits,
then meets the retired key and is refused, and the panel seals it again for the new one.

**F114 — "Confirmed" can follow the account without a trigger.** A number refers to its account *and* the account's `confirmed` (a generated column)
with `ON UPDATE CASCADE`. Confirming the account confirms its numbers in the same step, and is refused as a whole if one of them is confirmed
elsewhere. A number that is added while the account changes is refused and tried again.

**F115 — nginx takes the longer address as a pattern:** `location ~ "^/webhooks/whatsapp_cloud/[A-Za-z0-9]{32}$"`. The address without a key, a
longer path and `..` get 404. The log still names no query.

**F116 — Two places that would keep a secret on the disk or in the page.**
- Filament's notifications pass through Laravel's cache, which is files here. So the verify token may never be in a notification.
- What is typed into a form comes back in the page's state after every server call while the form is open. Livewire has a last step before it writes
  that state (`dehydrate`, after the page is drawn). Emptying the secret fields there means that no answer of the server ever holds one.
- PHP leaves arguments out of error traces in production (`zend.exception_ignore_args`).

**F117 — The dispatcher looks at replies of active organisations only,** and hands a delivery out by its state alone. Once a delivery has a part per
organisation, the parts of a suspended organisation must be handed out too, because its customers' messages keep arriving (spec, edge cases).

**F118 — certbot has edited the installed site file** (`hooks.injazedu.co`): the TLS listener and the certificate are only there. So the new nginx
step may not replace it. It changes the one `location` line in place. The file in `conf.d` is ours alone and is replaced.

## 6. Decisions of the plan

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-PF-133 | **The organisation's right to an app is a row** (`meta_app_access`), also for its own app. Tokens, connections and dedicated addresses refer to that row by organisation and app | Then plain foreign keys make "only an app you may use" and "a token of the same organisation and app" impossible to break. A check in the code alone would have to be repeated in the panel, in CM-M2 and in Embedded Signup |
| D-PF-134 | One row per organisation and app, for ever. Withdrawing ends it, giving it again reopens it | Its accounts work again without being entered again |
| D-PF-135 | `meta_apps`, the addresses, the keys and the sealed values are platform tables, like `users`. Accounts, tokens, connections, numbers and parts belong to an organisation | An app without an organisation fits no `tenant_id` rule. What PF-M5 needs is in data-model §8 |
| D-PF-136 | A secret and its sealed values are two tables. The panel may add a sealed value, and has no other right on that table | Erasing is deleting a row. With one table, the panel's login would need rights per column, and every query would have to name them |
| D-PF-137 | The database refuses a sealed value for the wrong reader | An access token can never be stored for the public service, whatever the panel does |
| D-PF-138 | "Confirmed" reaches the numbers through a foreign key (F114) | No trigger, no second place that could be wrong |
| D-PF-139 | The ID of a confirmed account cannot change (a trigger). A super admin can take a confirmation back *(the second part is replaced by D-PF-161)* | Otherwise somebody could have their own account confirmed and then type another's ID. And one wrong click would block the real owner for good |
| D-PF-140 | The public service reads one view with its owner's rights (`open_webhook_addresses`), the only such view | F112. A `SECURITY DEFINER` function would do the same with more to check |
| D-PF-141 | It keeps the list of open addresses for 10 seconds, and never uses one older than 30 | A stranger who guesses addresses causes one query in 10 seconds. A change counts within 30 (FR-1417) |
| D-PF-142 | The panel's login gets no right to switch receiving or sending on. CM-M2 grants it | A lock in the database, not a hidden button (FR-1411, FR-1426) |
| D-PF-143 | A delivery gets a part per organisation; the delivery's own state is worked out from its parts by one SQL function | Counting up and down in the row was the other way. A recount cannot drift |
| D-PF-144 | `resolve_channel_account` gives way to `resolve_delivery_part`, which also asks for the app and the account | An answer without the app would break FR-1430, so the old one is dropped, not kept beside it |
| D-PF-145 | A delivery with an unowned part is looked at again every hour, for 7 days | "When it is added, they can be processed" (spec) then needs nobody. 7 days is how long Meta itself repeats |
| D-PF-146 | Each service reports whether it can open its secrets: the public one when it is asked, the worker in a job every 30 seconds. The same job erases what is over | FR-1435, FR-1419. The job works without an organisation, so check 5 gets its second named exception |
| D-PF-147 | The recorder of `ai-api` asks the public service at an address of its own, `/status` | `/health` keeps its answers, and nothing about an address is added to them |
| D-PF-148 | The keys are created and rotated by one script with the migrator's login, as retention approvals are | The panel's and the services' logins can only read the list of keys |
| D-PF-149 | A key file is named after its public half. During a rotation both files are there | The services need no restart, and a wrong pair is noticed |
| D-PF-150 | The worker opens the access token for each message and keeps nothing | It costs 0.5 ms (F110), and a revoked token stops at once. Multi-tenant §9 had foreseen 5 minutes |
| D-PF-151 | The Channels page is one page with four sections, not four tables | One component, one guard. An organisation has a handful of rows |
| D-PF-152 | A dedicated address: its data, receiving and sorting now; its button with CM-M2 | Only a call to Meta can enter one (F93). A button now would make addresses that do nothing *Amended by CM-M2 (2026-12-30): the button comes with PF-M9 (023 D-CM-41).* |

## 7. Risks

| Risk | What is done |
|---|---|
| One organisation gets another's messages | The rule is in one SQL function; every combination of own, shared, ended and unconfirmed is a test (SC-1402, SC-1403) |
| A secret leaves through a way nobody thought of | Planted values, and a search of everything that comes out: pages, state, session, cache, logs, tables, queue (SC-1404) |
| Moderation or System health suffers | No table of moderation changes. Its figures and the pages' query counts are compared before and after (SC-1412) |
| The public service gets slower | It checks a signature in memory as before. One more query in 10 seconds. The short drill measures it (SC-1410) |
| The nginx step breaks the address | It keeps a copy, tests the result and puts the copy back. The channel is closed at that time, so nothing is lost |
| A key is lost | The secrets are entered again (EC-12). `scripts/prod/vault-keys.sh new` makes a new pair without the old one |
| The operator deploys before the keys exist | The panel refuses to save a secret and says why (FR-1416). Nothing else depends on them |

## 8. Evidence

All in development, with invented values. Nothing was deployed, and no call went to Meta.

### 8.1 Before (T1401, T1402)

`make check`: 3,270 Python tests passed (9 skipped, 2 deselected), 879 PHP tests with 15,681 assertions, 1,287 files in the secret scan. The queries per
page are the constants of `PanelQueryBudgetTest`, and none of the old ones changed. `ai-ingress` used 49 MiB of its 192. PyNaCl 1.6.2 comes as a wheel and
adds 20 MB to the image (710 → 730 MB).

### 8.2 Eight planted faults (T1471)

Each was put into a copy of the code, or of the test database, one at a time. A test failed for each, and passed again without it.

| Fault | Failed | First test that fails |
|---|---|---|
| 1. The app is not asked when sorting | 5 of 21 | `test_resolve_delivery_part.py::test_nobody` |
| 2. The former app secret is never compared | 1 of 48 | `test_ingress.py::test_the_former_app_secret_counts_until_it_ends` |
| 3. The list of addresses is used without an end | 1 of 61 | `test_a_list_is_used_for_ten_seconds_and_in_need_for_thirty` |
| 4. A typed secret is not emptied after an error | 5 of 9 | `SecretsNeverLeaveTest::test_when_the_value_is_wrong` |
| 5. An access token is sealed for the public service too | 3 of 19 | `VaultTest::test_each_kind_is_sealed_for_exactly_its_readers` |
| 6. A service does not check the organisation | 1 of 19 | `ChannelServiceTest::test_nobody_else_acts_on_an_organisations_things` |
| 7. An ended value is not erased | 1 of 5 | `test_vault_upkeep.py::test_what_is_over_loses_its_value_and_keeps_its_row` |
| 8. The confirmation is not asked | 2 of 21 | `test_resolve_delivery_part.py::test_an_unconfirmed_twin_changes_nothing` |

### 8.3 The smoke (T1472, `quickstart.md` §1, steps 3 to 6)

- **`0020 → 0021`** on the development database, the key folders and both keys: without an error; `/health` stayed `ok`, with the new job in it.
- **Receiving is locked:** a correctly signed delivery to the new address got 404 until the migrator's login unlocked that one address.
- **Changing secrets and keys under 5 signed deliveries a second (SC-1405, SC-1407):** 870 deliveries in 174 seconds. Between them the app secret was
  replaced as a normal change (15 more seconds signed with the former one: all accepted), both keys were rotated (51 and 56 seconds), and the secret was
  replaced as leaked. **Every delivery that was answered 200 is stored: 821, and 3 of the test's own.** Half of the answers came within 11 ms, 99 % within
  72 ms, the longest took 687 ms.
- **The other 49 were answered 401,** all in the first 10 seconds after "It leaked", signed with the *new* secret: the service reads the list every 10
  seconds. Meta sends such a delivery again, so nothing is lost. The leaked secret was refused in all of 8 tries after 31 seconds (SC-1406).
- **After the rotations** only the two new key files were there, and each service opened every value sealed for it.
- **A lost key** (`new worker`): the panel said "Cannot be opened" for the access token and the app secret. **Here the smoke found a fault that no test had:**
  the same value was refused as "already in use", so a lost key could not be repaired with the values at hand. It is accepted now when a service has
  said that it cannot open the current one (Panel A8, `test_a_value_that_cannot_be_opened_is_entered_again`). Repeated with the same two values:
  "In use" 30 seconds later.
- **The drill refuses** while deliveries are stored (seen: status 2, "Nothing was changed").
- The invented rows were removed afterwards with an administrator's login.
- **The short drill** against the container: passed. 2,400 of 2,400 deliveries stored at 20 a second for 2 minutes, 99 % answered within 24 ms, the longest
  93 ms; 40 calls at once with 4 MB and a wrong signature were all refused (31 times 401, 9 times 503), and the next good one was stored; the service
  used at most 106 MB of its 192.

### 8.4 The independent review (T1483), and what it changed

Two reviewers who had not written the code: one for the receiving side, one for the panel. Nothing could be reached in production, because PF-M4b is not
deployed and receiving is locked.

Sound, with evidence: all rights of the three logins, the vault, typed secrets, the races on one delivery, the address list, logs, XSS, open pages after a
role was taken away.

Each finding has tests that failed before its fix: 43 in Python against the code of before, 13 in PHP.

| # | Finding | Fix | Tests |
|---|---|---|---|
| P1 high | A member with `channels.manage` could draw a super admin's question by a forged request, and read another organisation's WABA ID, organisation, account and number names | No answer leaves with an action open that the person may not do (`HoldsRowActions`); the questions ask for the right first | `ChannelsPageTest::test_a_member_cannot_draw_a_super_admins_question` |
| P2 = R5 high | The WABA ID that was compared was not the one confirmed, if its owner changed it meanwhile | The button and the question carry the ID; the service refuses under the lock if it differs (D-PF-160) | `MetaAppsPagesTest::test_only_the_id_that_was_compared_is_confirmed`, `ChannelServiceTest` |
| R1 high | One signed body of 4 MB (`[[],[],…]`) needed 361 MB; the service has 192 | At most 100,000 values, counted before it is read; at most four large bodies inside at once (D-PF-157) | `test_nobody_stops_the_others.py`, `test_ingress.py`, `test_ingress_failure.py` |
| R2 high | One organisation's deliveries could stop the dispatcher for all, and moderation with it: a fault rolled back the pass, 100 bodies at once, no turns | Each delivery is its own step with a counted try; ids first; the apps take turns; at most 1,000 places (D-PF-157) | `test_nobody_stops_the_others.py` |
| R3 medium | B could be given the copy, through another app, of a message that A had received | `earlier_owner`: it stays with nobody (D-PF-158) | `test_unowned_deliveries.py::test_the_copy_for_another_app_is_not_given_away` |
| R4 medium | A failed part of A hid B's messages for good | A failed delivery with a place without an owner is looked at again, and counted as kept | `…::test_a_failed_part_does_not_hide_what_belonged_to_nobody` |
| P3 = R6 medium | A phone number ID that somebody typed first blocked its owner | No rule across organisations for WhatsApp numbers: the confirmed account decides (D-PF-159) | `test_channel_constraints.py`, `ChannelServiceTest` |
| P4 medium | Nobody could free an App ID that was typed first (L5 was wrong) | An App ID is taken only while its app is on (D-PF-159) | `MetaAppServiceTest::test_an_app_that_is_off_frees_its_id` |
| P5 low | Only the oldest 100 waiting accounts were shown, without saying so | The page says how many there are | `MetaAppsPagesTest::test_a_long_list_of_waiting_accounts_says_so` |
| P6 low | "Add token" returned the platform app's row to the member's browser | The acts of the pages return nothing | `ChannelsPageTest::test_an_act_returns_nothing_to_the_browser` |
| P7 low | "Did it leak?" could be skipped on an old page | The service refuses a replacement without the answer | `SecretServiceTest`, `ChannelsPageTest` |
| P8 low | Invisible or reversing characters in names | They are taken out; one line per organisation in the question | `ChannelServiceTest`, `MetaAppsPagesTest` |
| R7 low | One message in progress could still be stored after a connection ended or an app was withdrawn | Those acts wait for the organisation's numbers before they commit | `ChannelServiceTest::test_what_stops_receiving_waits_for_the_messages_on_their_way` |
| R8 low | A lost answer to the commit of a rotation deleted the new key's file | `fsync`; the file stays if the database has the key, or cannot be asked | `test_vault_keys_cli.py` |
| R9 low | One odd delivery kept System health on "Needs attention" for ever | Only the last 7 days | `test_messaging_health.py` |

**The second look** (the same reviewers, at the fixed code). The panel's reviewer found P1–P8 fixed, and no leak in 252 forged requests. The other one found
R3–R6 and R9 fixed, no deadlock with two dispatchers, four workers and the panel at once, and gaps in the rest. New:

| # | Finding | Fix | Tests |
|---|---|---|---|
| N-1 high | **No button of a row worked in a browser,** "Confirm the account" included: the drawn button did not carry its row. The tests had given the row themselves | The button is made by calling the action, which writes the row into it | `RowButtonsTest` presses what the drawn pages hold, every action at least once |
| N-2 low | While a shared app was off, any organisation could take its App ID, and it could not be switched on again | A platform app keeps its ID while it is off (D-PF-159) | `MetaAppServiceTest::test_a_platform_app_that_is_off_keeps_its_id`, `test_channel_constraints.py` |
| N-3 low | With "Channels" off for an organisation, the super admin cannot open its page either, to switch its app off | Said in the panel contract, L5: switch the feature on, act, switch it off | — |
| N-4 low | After a lost key the page advised revoking the token that is in use | The advice comes only if the former token was another one | `ChannelsPageTest::test_the_same_token_entered_again_is_no_former_one` |
| M-1 high | A body in UTF-16 was counted wrongly: 4 MB with millions of values were taken, and needed 245 MB | Only UTF-8 is read. And a text is sent to the database as it came, not up to three times as long | `test_a_body_is_read_as_it_was_counted`, `test_a_text_is_not_sent_longer_than_it_came` |
| M-2 high, once receiving is unlocked | An organisation with 100 invented numbers made another one's reply wait 21 seconds with 600 KB. A pass handed out up to 3,000 parts instead of 100, because Postgres may run a subquery with a limit again for every row | `MATERIALIZED`, and one statement for all parts | `test_the_parts_of_one_organisation` |
| M-3 low | R7 was fixed for the account's own numbers only; a message can come through a second account | The acts wait for all numbers of the organisation, and first, so they cannot block each other | `ChannelServiceTest::test_what_stops_receiving_waits_for_the_messages_on_their_way` |
| M-4 low | A delivery whose part was given back, and that then failed five times, was not kept in sight | It counts as kept, and is found by hand | `test_one_that_was_given_back_and_then_given_up` |
| M-5 low | A confirmation that began before the former one ended had too early a time, so a copy could go to the new owner | It waits for the former one, and takes the time of the change | `test_the_account_moves_while_a_message_is_on_its_way`, `ChannelServiceTest::test_a_confirmation_begins_after_the_earlier_one_has_ended` |
| M-6 decision | A message had come for A and was not stored yet when the account moved: B got it if A had been quiet for a week, and otherwise nobody did | It is kept, and only A can still get it, if it has the account back before another one had a part for it. **This changes C3 of the approved contract** in the direction of the operator's second question: no message that came for one organisation reaches another | `test_a_confirmation_taken_back_before_the_part_is_processed`, `test_what_came_for_a_quiet_earlier_owner` |
| M-7 low | A key could be lost if the connection broke while its commit was still going on | The question waits for that commit | `test_the_connection_breaks_while_the_commit_is_finished` |

**The third look** (the receiving side only, at the fixes of M-1 to M-7): all seven fixed. No deadlock in 8,600 acts of two dispatchers, four workers and
three people at once; every one of 900 uncontested messages was stored exactly once. New:

| | Found | Now | Test |
|---|---|---|---|
| T-1 high, once receiving is unlocked | A refused body stayed in memory until Python looked for circles: 200 of 4 MB needed 235 to 420 MB | Its error holds nothing that holds it | `test_nothing_is_left_of_a_refused_delivery` |
| T-2 low | A confirmation for the wrong organisation, taken back at once, leaves the messages that waited for the right one with nobody | Kept so: they cannot be told from the wrong one's own. L4 says it, and so does the question before a confirmation | `MetaAppsPagesTest` |
| T-3 low | C3 promised too much for an account that comes back | The sentence says the exception | — |

**In a real browser** (2026-12-28, headless Chrome with real clicks and keys, on a copy of the code and a database of its own, as an owner and as a super admin):
an own app with its secret, a verify token, an access token, two accounts, two numbers, the steps, pause, edit; confirm, take back and confirm again;
a shared app given, withdrawn and given again; the organisation's history; Arabic, and a phone's width. All worked, without an error in the browser. It showed one more thing:
Livewire keeps the last answer's events in the page, so the verify token stayed there after its box was closed. Closing takes it out now (S5). The
operator still does steps 7 to 10 of the quickstart.

**Found while fixing them:** the first way of counting the values needed 186 MB itself; two dispatchers at the same moment could make a delivery a minute
late; and large bodies that wait while Postgres is frozen would have piled up. Each has a test.

**Against the real container** (192 MB): 200 rightly signed bodies of 4 MB that are refused, by four callers, twice; then rounds of 260 bodies, 40 at a time:
4 MB of `[]`, of UTF-16, of faces, of Arabic and just inside the limit of values, and 210 KB full of objects; 5 good deliveries a second meanwhile. The first
tries touched the limit, and the memory in use did not go down again (186 MB; nothing was killed). Five measures, each measured: at most four large bodies
inside, what was read is let go before the database works, a connection is closed after a large body, the C library gives large blocks back, and a refused
body leaves nothing (T-1). **Now 65 MB at rest after six rounds, at most 99 MB in use, 146 MB with the cached files, and the limit is never met.** Of 707 good
deliveries 694 got 200 and 13 got 503, which Meta sends again; all 694 are stored; the longest took 0.9 seconds. The worker's key was rotated under such
bodies too.

**The short drill again:** passed. 2,400 of 2,400 stored, 99 % answered within 27 ms, the longest 119 ms; 40 calls at once with 4 MB and a wrong signature
all refused (8 times 401, 32 times 503); the service used at most 57 MB (106 before the review).

**The proof about the logs** (`make check-ingress-logs`) had failed once at "3 MB without a signature": 502 instead of 401, and no planted word in any log. The
service answers without reading the body, and nginx is sometimes still sending. Meta always signs. Both answers are accepted now; the proof passes.

**What stays open:** the limits per app that must come before receiving is unlocked (deliveries L7; communication plan, "What CM-M2 finds in PF-M4b"). *A copy that
Meta sends for the first time after an account has moved was open too (deliveries L6). Since D-PF-161 no account moves, so R3, M-5, M-6 and T-2 above cannot happen
any more, and the tests of the rule went with it.*

### 8.5 After (T1470)

`make check` at the final code: **ALL CHECKS PASSED.** 3,621 Python tests passed (9 skipped, 2 deselected; 3,270 before), 998 PHP tests with 47,998
assertions (879 and 15,681 before), and the checks of tenant context, communication and secrets. The secret scan reads 1,287 tracked files; a second
run with the new, untracked ones read 1,374. No constant of `PanelQueryBudgetTest` changed: the old screens make as many queries as before, and the
three new ones make no more with more rows (24, 14 and 19). `test_figure_snapshot_0021.py` shows the moderation figures unchanged. The proof about the
logs passed again on the final image, and development runs it at `0021`.

## 9. Clarified with the approval of the plan (2026-12-28)

**F119 — What Meta asks of Labbik's own app** (read on 2026-12-28; the pages show no date, the terms are of 2026-09-23).

*Not needed, as long as the app, the WhatsApp account, the number and the System User are all in Labbik's own Meta business and no other business uses
the app:*

| | What Meta says |
|---|---|
| App Review, Advanced Access | "If you are using the API for yourself as a Direct Developer, you do not need Advanced access or app review." It is needed for accounts "not owned by your business"; without it, calls "return error code 200" ([app review][p1]) |
| Standard Access | Comes by itself: "Business apps are automatically approved for Standard Access for all Permissions and Features available to the Business app type" ([app review][p1]) |
| Business Verification, to start | "Required to get Advanced Access" ([access levels][p2]); "not required to Go Live" ([app settings][t6]). Without it: 2 numbers and 250 people in 24 hours at first. With it, or after reaching the limit of 2,000: 20 numbers ([limits][p3], [numbers][p4]) |
| The yearly Data Use Checkup | For apps with Advanced Access only ([access levels][p2]) |

*Needed:*

1. **The app in Live mode.** "Some webhooks will not be sent if your app is in Dev mode" ([overview][w2]). For that the app's settings need: display
   name, contact email, terms of service, icon, category, purpose. The privacy policy is described and not marked as required; enter it anyway
   ([app settings][t6]).
2. **A System User** in Labbik's business, with "Manage app" on the app and partial or full access to **both** the WhatsApp account and the
   Messaging account: "Access to the Messaging account alone is not sufficient" ([tokens][t1]).
3. **Three permissions on its token:** `whatsapp_business_messaging`, `whatsapp_business_management`, `business_management` ([tokens][t1]).
4. **A display name** for the number; Meta may review it ([numbers][p4]).

*Not answered by Meta's pages:* whether a company that runs the software for such a business, with that business's own app and token, must itself
become a Tech Provider. The docs ask for App Review from whoever builds "an app that other businesses will be using", and Labbik's app is
not one. The terms let a business work "through a third party authorized to use these APIs on such business' behalf", make the business
"responsible for all activities occurring under its accounts", and allow sharing its data with such a party ([terms][p5], 1.1, 2.3, 4.1 b).
So: if Labbik is a different company from the one that runs this platform, it authorises that company in writing, and asks Meta's support once,
before it goes live. If the answer were "Tech Provider", the shared-app row of the spec applies, and nothing here changes.
*(2026-12-29)* Meta's Platform Terms answer most of it: F122.
**The order of the checks is in `quickstart.md` §7.**

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-PF-153 | What belongs to nobody is kept without an end date. A super admin asks for another look per address; the panel writes only the time, and the dispatcher does the work | FR-1445. The panel has no right on deliveries and gets none. A button per delivery would show things about messages that belong to nobody |
| D-PF-154 | **A part is one place (account and number) of a delivery, and a place has one part in the whole system.** It replaces "one part per organisation" of D-PF-143 | With one part per organisation, a later look could give B what A had received, once the account had moved; and a second number of A, added later, found A's part already done and was left out. A unique rule in the database excludes both |
| D-PF-155 | The worker locks the number before it asks whose it is. Suspending the account changes the same row (F114), so one waits for the other | "At once" is then exact, without a lock of our own. A part that lost its owner is given back, not thrown away |
| D-PF-156 | No App Review for Labbik; the checks of F119 before its activation | F119 |
| D-PF-157 | **Each delivery is sorted in a step of its own, the apps take turns, and a body has limits:** 100,000 values, 1,000 places, four large ones in the service at once | Until now only Meta could sign a delivery. An organisation with its own app can sign anything, so its fault, its size or its number must cost only itself (review R1, R2). A queue per organisation was left out: turns do the same with less |
| D-PF-158 | What arrived before an organisation's confirmation is not its own if something for the same account was another one's around that time or later, also if that one had not stored it: `earlier_owner` *(replaced by D-PF-161: no account has an earlier owner)* | It completes D-PF-154: Meta sends a copy to every app of an account, and the copy is another delivery (review R3). Comparing the messages themselves was left out: the dispatcher does not read them |
| D-PF-159 | An App ID is unique among the apps that are on and those of the platform. The ID of a WhatsApp number is unique only within its organisation | Nobody checks either ID before CM-M2. Whoever typed one first, or typed it wrongly, blocked its owner for ever (review P3, P4). The signature decides about the app, and the confirmed account about the message, so no security rests on them *Amended by CM-M2 (2026-12-30): a number that Meta has confirmed is unique in the whole system (D-PF-168).* |
| D-PF-160 | A super admin confirms the ID that was shown to them | Otherwise its owner could exchange it during the comparison and receive somebody else's messages (review P2) |

## 10. An account belongs to one organisation for ever (2026-12-28, later)

The operator asked why an account could move at all, wanted it locked, and asked for each case before any change. The review found no real need: an account
"must belong to only one business portfolio", and a Messaging account cannot move between businesses (F91).

| Case | What happens |
|---|---|
| A customer's message, a delivery receipt, news about a template or the account | They all name the account they came for, and that account has one owner. Before it is confirmed: nobody. While it is suspended: it waits |
| Two at the same moment confirm the same ID | One waits for the other's commit and is refused (`uq_whatsapp_account_confirmed`) |
| A reply | It leaves with the token of the account's own organisation, and only while the account is confirmed and not suspended (`access_token_for`) |
| A mistaken confirmation with a separate own app each | Nothing arrives: the app that signed is not connected to that account in the wrong organisation (`not_connected`) |
| A mistaken confirmation on a shared app | The only way to a wrong inbox. Hence the question before it, Meta's own check before receiving opens (CM-M2), and quickstart §8 |
| A number moves at Meta to another account | Meta lets the new account start it, and message IDs go on working. The number is added under the new account; the former one's history stays where it is. *Not said by the pages that were read:* which account a late read receipt names, and whether the phone number's ID changes. A receipt that finds no message stores only an ID, a state, a time and codes |
| A company is sold | A new WhatsApp account in the new owner's business. The number can move to it |

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-PF-161 | **A confirmation is for ever.** Two triggers refuse any change of a confirmed account's organisation, ID and confirmation, and its deletion, for every login. `suspended_at` takes the place of taking the confirmation back. The rule about an earlier owner, its index and its reason are removed; D-PF-139's second part and D-PF-158 are replaced | With one owner for ever, no order of acts can lead a message to a second organisation, so nothing has to be compared afterwards. *Left out:* to lock at the first stored message. It needs a second rule and a race to win, and a message that waits belongs to somebody as well. *Left out:* to keep the earlier-owner rule beside the lock. It compared times, had two known gaps (L6), and could only matter if somebody changes the database by hand; for that the recovery has its own check |
| D-PF-162 | An organisation's own app can be given to no other one, and whose an app is never changes: three triggers | Until now only `MetaAppService` refused it. With an app of another organisation a connection could have been made, and then its signature would have counted |

**Evidence.** The new tests failed against the code of before: 23 failed and 57 could not start. Every login is covered, because the migrator is refused as well
(`test_channel_constraints.py::test_a_confirmation_is_for_ever`: six changes, suspended and not). The recovery of quickstart §8 is run word for word by
`test_unowned_deliveries.py::test_a_mistaken_confirmation_is_undone_by_hand`.

**The review of this change** (2026-12-28, by the same independent reviewer, on a copy). No order of acts led anything to a second organisation: 720 orders of suspend,
resume, look again, sort, process and move the number, 180 more with two apps, and three runs under load with 120 messages. 24 forbidden statements with each of the
three logins were refused. It found one medium and six low points; none can happen before CM-M2 opens receiving:

| Nr | Found | Done |
|---|---|---|
| S1 medium | A customer's "stop" that came while the account was suspended was read up to an hour after Resume, or never after 7 days. Replies could go out before | The acts that let an organisation receive ask for the next look themselves (deliveries U3, panel A18) |
| S2 low | Replies written while it is suspended are lost, and nothing said so | The question before Suspend says so. A code of its own comes with CM-M2 (L8) |
| S3 low | A reply already on its way still leaves | Said in the question and in A17. Nothing may be locked during a call to Meta |
| S4 low | With the panel's login and raw SQL, a temporary table could deceive three triggers. The panel itself cannot do it | A fixed `search_path` |
| S5 low | An app that was not visible yet could be given to anybody | The rule asks the other way round: an app that cannot be seen is refused |
| S6 low | Confirming one account while another is suspended could end in a deadlock, and one of the two acts was refused | Confirming takes the numbers in the same order (A13) |
| S7 low | A number whose ID appeared between the lock and the question could store a message after a suspension | The part is given back if the number is not the one that was locked |

**The end (2026-12-28):** `make check` passed: 3,637 Python tests and 1,001 of the panel, the checks and the secret scan. Development runs the final `0021`; there a super
admin's Suspend and Resume were tried in the container, and the database refused to take a confirmation back. The webhook service and its role did not change, so
`make check-ingress-logs` and the drill were not run again.

S1 and S4 to S7 have tests that failed before; S2 and S3 are words. For PF-M6a: the recovery's check rests on the rows of `inbound_event_parts`, so whatever cleans them up must keep the ones
of an account that somebody may still have to undo. It also looks at conversations, for that reason.

## 11. The design against Meta's documentation, for many businesses (2026-12-28, decided 2026-12-29)

The operator asked for a review of the whole model: a shared app of the platform, registration as a Tech Provider, one webhook service, a token per organisation,
and own apps where justified. **It fits, and PF-M4b needs no change of its code.** What was found beyond F91–F119:

**F120 — Access Verification is gone.** It is "no longer required" for Tech Providers ([post of 2026-10-09][r1]). Business Verification, App Review and the yearly Data
Use Checkup stay. The page on Embedded Signup still names it for the limit of 200 new accounts in 7 days ([overview][r2]); Meta has not aligned the two.

**F121 — Embedded Signup.** Version 5 is the latest (2026-10-20). Version 4 still works, without an end date ([versions][e1]). Customers "own all of their WhatsApp assets"
and pay Meta themselves ([overview][r2]). Each partner of a customer gets a Messaging account of its own, and templates are "not shared across Messaging accounts"
([evolution][a2]). So an organisation that moves from its own app to the platform's may get a new account and starts with new templates.
A customer's token "defaults to never expire", or ends after 60 days, as the configuration says ([login for business][r3]).

**F122 — Who runs whose app.** From the [Platform Terms][r4] (2026-02-03) and the [Developer Policies][r5] (2026-12-01):
- A **Service Provider** is "an entity you use to provide you services in connection with Platform or any Platform Data". It must first agree in writing to use the data
  only for that business and at its direction. App secrets and tokens may be shared with it. This is most likely what the platform is for Labbik, whose app is its own.
- A **Tech Provider** is the "Developer of an App whose primary purpose is to enable Users thereof to access and use Platform". This is what the platform is with an app for
  others. It keeps each client's data separate, keeps a list of its clients, uses the data only for them, and deletes it when asked. Its customers must accept Meta's WhatsApp
  terms, "for example, via embedded signup", and it "may not create a WhatsApp Business Account or Messaging Account for any customer".

**F123 — One business can harm another.** Meta may suspend access when "you or your Clients" break the terms ([WhatsApp terms][p5], 5.3). For the tokens of customers the app's
business must be "separate from the business portfolio owned by your business client" ([login for business][r3]). InjazEdu's earlier numbers were restricted (omnichannel §1.3).

**F124 — Instagram's Unified Login** is "the recommended setup for new integrations" ([Unified Login][r6]). No Facebook Page is needed, and it uses the Meta app's ID and secret, so
the vault needs no new kind of app secret. The token belongs to the customer's business. *Not said:* whether an organisation can connect its **own** account through its **own** app
this way (F123 speaks against it), and whether the human-agent permission exists there.

**F125 — Coexistence** (the Business app and the API on one number) is for Solution Partners and Tech Providers ([page][r7]). So not for InjazEdu or Labbik with an own app. The
speed is fixed at 20 messages a second; if the phone's app is not used for about 14 days, the connection ends. A list of countries was not found.

**F126 — AI.** Meta forbids AI providers to offer AI on WhatsApp when it is "the primary (rather than incidental or ancillary) functionality", "as determined by Meta in its sole
discretion". WhatsApp data, "anonymous, aggregate, or derived" included, may not train or improve AI models, except one for the exclusive use of that business
([WhatsApp terms][p5], 4.7). An inbox with AI help seems allowed; Meta decides.

**F127 — Four gaps, none of which can matter before CM-M2:**
- A number can stand under several Messaging accounts (F92). If one Meta business linked it to the accounts of two of our organisations, both could get its messages.
- Nothing acts on the news that a customer removed the app or that Meta disabled the account ([account update][w8]). The panel would still show it as connected.
- Only the panel can store a token. A signup and a token that is renewed need a Python service to do it.
- The apps take turns (D-PF-157), but the organisations on one app do not: 100 deliveries every 5 seconds are for all of them together.

**F128 — A System User's token can end, and can be renewed** (read on 2026-12-29, [system users][t2]; it completes F97). Meta offers tokens without an end and tokens for 60 days,
recommends the second for all integrations, and some businesses can make no other. A 60-day token is renewed with a call that needs the App ID, the app secret and the
token itself, and only while it is still valid; the former one works until its own end. The first token of an own app is made in Meta and entered by a person: an API for
it exists, and needs the token of an admin, which is worth more than the one it makes. The page on WhatsApp's tokens recommends neither kind.

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-PF-163 | InjazEdu's app is registered as its **own** app. Replaces D-PF-132 | An own app that is switched off frees its App ID, so it can become the platform's (`MetaAppServiceTest::test_an_app_that_is_off_frees_its_id`). A platform app keeps its ID for ever and never gets an owner |
| D-PF-164 | The platform app lives in a Meta business that is not InjazEdu's, and is made before the first external customer | F123. *Left out:* one app for InjazEdu and the customers. It saves a verification, and ties every customer to InjazEdu's conduct |
| D-PF-165 | The lock of D-PF-161 stays. From CM-M2 on only Meta's answer confirms. Until then no real account is added in production | Nothing can arrive before CM-M2, so a confirmation by hand has no use yet, and a typing error in it would stay for ever |
| D-PF-166 | With PF-M9 an organisation can **release** an account. Its history stays, and nobody can connect the account for 8 days | Customers connect a trial first, or come back under another organisation. Meta repeats for up to 7 days (F99), so no old delivery can reach the new owner. *Left out:* a transfer. *Left out:* the release now; with two organisations that are set up by hand, quickstart §8 is enough |
| D-PF-167 | Embedded Signup version 5; Unified Login for Instagram; Facebook Login for Business for Messenger | F121, F124. For an organisation's own Instagram account through its own app, CM-M5 asks first; the way through a linked Page stays open |
| D-PF-168 | From CM-M2 on a number that Meta has confirmed belongs to one organisation | F127. D-PF-159 took the global rule away only because nobody could check an ID |
| D-PF-169 | Tokens with an end date are renewed by the worker, and this comes with **CM-M2** | F128. It had been planned for CM-M5 or PF-M9. A token that somebody forgets stops the replies, and a person would have to enter one every 60 days |

**After the operator's smoke (2026-12-29, steps 7 to 10).** The panel said that a System User's token "has no end date"; now it asks for the one that Meta gives (test first). The steps
now name **Choose the token**: a token that is added after the account is not chosen for it by itself. The invented rows were removed. `make check` passed: 3,637 Python tests and
1,002 of the panel.

**Not settled:** whether one app may serve its owner's business and customers; whether one company can verify a second Meta business; where Coexistence is available.

## 12. Production (T1475–T1478, read on 2026-12-31)

Deployed by the operator on 2026-12-29 as `093f527` (`0020 → 0021`, after the dump). Read by the agent on 2026-12-31 at 00:50 UTC, without writing anything:

- Revision `0021`; one key for each reader, created on 2026-12-29. No app, no account, no number, no delivery, nothing receives.
- `/health` and every part of System health: good. The webhook service can store, with no channel open.
- The nginx step is done: the site knows the address with a key of 32 characters. From outside the new form, the old one, `/health` and `/` give 404.
- Moderation works: 171 updates, 35 messages, 4 incidents and 4 alerts in 24 hours.
- **The start time of Postgres could not be compared with the one before the deploy,** because the server started anew on 2026-12-30 at 17:44 UTC with a new kernel. Everything came back by itself.
- **The short drill passed (T1477, SC-1410),** run by the operator on 2026-12-31 at about 01:00 UTC: every line `pass`, exit 0. 2,400 of 2,400 deliveries without a second try; half of the answers within 17 ms, 99 % within 559 ms, the
  longest 955 ms; 2,402 rows for 2,402 good deliveries. The service used 69 MB at most, and the server kept 9.0 GB. Afterwards the service had its normal settings, with no row and no database left (read by the agent).
- **Its token is in no log of nginx:** 34 files, about 65,000 lines, the ones of 14 days included: 0 times the token, 0 times `hub.verify_token`.

[a1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/whatsapp-business-accounts
[a2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/account-model-evolution
[a3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/account-model-evolution/messaging/
[w2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview
[w4]: https://developers.facebook.com/docs/graph-api/webhooks/getting-started
[w5]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/override
[w6]: https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/manage-webhooks
[w7]: https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/multi-solution-conversations
[w8]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/account_update
[w9]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages
[p1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/app-review
[p2]: https://developers.facebook.com/docs/graph-api/overview/access-levels
[p3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits
[p4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/phone-numbers
[p5]: https://www.facebook.com/legal/Meta-Terms-for-WhatsApp-Business-Platform
[t1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/access-tokens
[t2]: https://developers.facebook.com/docs/marketing-api/system-users/install-apps-and-generate-tokens
[t3]: https://developers.facebook.com/docs/graph-api/reference/debug_token
[t4]: https://developers.facebook.com/docs/facebook-login/guides/access-tokens
[t5]: https://developers.facebook.com/docs/graph-api/guides/secure-requests
[t6]: https://developers.facebook.com/docs/development/create-an-app/app-dashboard/basic-settings
[e1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/versions
[e2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/version-5
[e3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/implementation
[e4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-customers-as-a-tech-provider
[r1]: https://developers.facebook.com/blog/post/2026/10/09/retiring-access-verification-for-tech-provider-apps
[r2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/overview
[r3]: https://developers.facebook.com/documentation/facebook-login/facebook-login-for-business
[r4]: https://developers.facebook.com/terms/
[r5]: https://developers.facebook.com/devpolicy/
[r6]: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-unified-login
[r7]: https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-business-app-users
