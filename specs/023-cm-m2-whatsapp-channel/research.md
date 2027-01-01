# Research: CM-M2 — WhatsApp, for real

**Date**: 2026-12-29 · **Spec**: [spec.md](spec.md) · **Findings**: F129…F165, continuing 022's F91–F128 · **Decisions**: D-CM-23…D-CM-65, continuing
020's D-CM-01…D-CM-22

§1–§5 were written with the spec: what Meta says today, what our code does, the ways that were compared, and the decisions. §6–§8 came with the plan. The evidence
comes into §10 while it is built.

## 1. What Meta says (read on 2026-12-29)

All pages are on `developers.facebook.com`; the links are at the end. **Not stated** means that the page was read and does not answer. 022's F91–F104 and
F119–F128 still hold and are not repeated.

### Who the customer is

**F129 — WhatsApp's own user ID is always there; the phone number is not.** A message carries `from_user_id`, and its contact `user_id`. "`wa_id` and `from` are
omitted when the user has adopted a username and their phone number is unavailable" ([messages][m1]). The number is there if we exchanged messages in the last 30
days, or if the person is in the business's contact book ([user IDs][m2]). An ID is "unique to each business portfolio-user pair". It looks like
`US.13491208655302741918`.

**F130 — The ID changes with the phone number.** It is "regenerated if a user changes their phone number". A message of the type `system` announces it, with the new ID and
`previous_user_id` ([system][m3], [user IDs][m2]). *Not stated:* what happens when somebody else gets the old phone number, and whether the ID stays when a person
registers again with the same number.

**F131 — Writing to an ID.** The field is `recipient` in place of `to`; if both are there, `to` counts. It works for every kind but authentication templates (error
131062) ([send][s1]). For marketing Meta recommends the phone number, "primarily so you can continue to receive phone numbers in webhooks" ([user IDs][m2]).
*Not stated:* whether it works from a test number.

### What arrives

**F132 — The kinds of message.** text, image, audio, video, document, sticker, location, contacts, button, interactive, order, reaction, system, unsupported, group, edit,
revoke ([messages][m1] and its pages).
- **Edit and revoke (deleted by the customer) come only to users of the WhatsApp Business app** ("Coexistence"). We get an edit as `unsupported` (131051).
- A message from a group carries `group_id`.
- A person who comes from an advertisement brings a `referral` with the ad's ID and headline.
- A reaction that is taken back has no `emoji`.

**F133 — Files.** ([media][s2], [message pages][m1])
- A file's ID in a delivery is valid for 7 days, one that we upload for 30. The address behind it is valid for 5 minutes, and needs the access token.
- Since November 2025 a delivery may hold the address directly; it "may not be available to you immediately".
- What a business may send: JPEG and PNG, 5 MB; PDF, Word, Excel, PowerPoint and plain text, 100 MB. Audio and video, 16 MB. From customers at most 100 MB arrive.
- The answer about a file gives its type, size and SHA-256.

### Sending

**F134 — A message.** ([send][s1], [reference][s3])
- Text at most 4,096 characters, a caption 1,024, a template's body 1,024.
- The answer "only indicates that the API successfully accepted your request". What becomes of it comes as a status.
- `messaging_account_id` stands beside `messaging_product`. Optional now; from 2027 required in the newest version if the token reaches several accounts on the number. Its
  former name is given up on 2026-12-31 ([evolution][a3]).
- `biz_opaque_callback_data` comes back in the statuses ([status][m4]); at most 512 characters, by the changelog of 2024-01-26.
- A key against sending twice: *not stated anywhere.* So "at most once" stays our own work.

**F135 — A number must be registered by a call, and nothing else can do it.** "You cannot register a number through WhatsApp Manager (WAM) or the App Dashboard."
`POST /<PHONE_NUMBER_ID>/register` with a 6-digit PIN: the existing one if two-step verification is on, otherwise a new one. At most 10 tries in 72 hours; then the number
is blocked for 72 hours (133016). The test number is "generated and registered for you automatically" ([registration][s4], [numbers][s5]). **Our plan did not have this step.**

**F136 — Speed to one person.** "1 message every 6 seconds to the same WhatsApp user", and "up to 45 messages in a 6-second burst", borrowed from later. Above it: error
131056, and "retry after 4^X seconds" ([platform][s6]). In all, 80 messages a second for each number, incoming ones included ([throughput][s7]).

**F137 — The limit of new conversations.** The number of different people written to outside the 24 hours, in 24 moving hours, for the whole business portfolio: 250, 2,000, 10,000,
100,000 or unlimited. The field is `whatsapp_business_manager_messaging_limit`; a change comes as `business_capability_update` ([limits][s8]).

**F138 — Errors.** The current table is in [errors][s9]. It has no column that says whether to try again; that is only in the text of some rows. New since our plan: 131062, 131063,
131064, 130403, 130497. Not there any more: 132002–132004, 132006.

**F139 — Money.** Since 2026-10-01 a number has 1,000 service messages a month free and pays for the rest. Without a payment method they stop after the free ones
([pricing][s10]). The test number needs none ([platform][s6]).

### Tokens, accounts, news

**F140 — Asking about a token.** `debug_token` gives `is_valid`, `app_id`, `expires_at`, `scopes`, `granular_scopes`. The caller needs "an app access token", for example made of
App ID and app secret. So the same call also shows whether our app secret is right. Whether the WhatsApp accounts are named in it: not stated ([debug token][t1]).

**F141 — Renewing.** `GET /oauth/access_token` with `grant_type=fb_exchange_token`, App ID, app secret, the token and `set_token_expires_in_60_days=true`. The answer holds the new
token and `expires_in`. "The old access token can still work until it expires" ([system users][t2]).

**F142 — Connecting an account's webhook.** `POST /<WABA_ID>/subscribed_apps`; `DELETE` ends it; `GET` lists the apps, so ours can be found ([subscribed apps][t3]). For an address
of its own: `override_callback_uri` and the verify token in plain text. Which app secret signs then: still not stated ([override][t4]).

**F143 — News about an account** ([account update][n1]):
- `DISABLED_UPDATE` (disabled, reinstated, planned), `ACCOUNT_DELETED`, `ACCOUNT_RESTRICTION` with kinds and an end, `ACCOUNT_VIOLATION`, `PARTNER_REMOVED`,
  `PARTNER_APP_UNINSTALLED`; new: `ACCOUNT_OFFBOARDED` and `ACCOUNT_RECONNECTED`.
- A restriction can concern starting conversations, answering, calls, utility templates or adding numbers. **No news says that it is over.**
- What each means for sending and receiving: not stated.

**F144 — Meta can be asked directly whether we may send.** `GET /<ID>?fields=health_status` for a number, an account or a template: `AVAILABLE`, `LIMITED` or `BLOCKED`, for the number, the
account, the business and the app, with codes ([health][n2]).

**F145 — An account's own data:** name, `ownership_type` (`SELF`, `CLIENT_OWNED`, `ON_BEHALF_OF`), the state of its review and of the business's verification ([account][n3]).
Who owns it by name: not in the reference.

**F146 — Templates** ([management][n4], [reference][n5], [components][n6]):
- They belong to the account, not to a number.
- States: approved, archived, deleted, disabled, in appeal, limit exceeded, paused, pending, pending deletion, rejected. Categories: utility, marketing, authentication, and the new
  `FREE_SERVICE`.
- Values are positional or named. How a header image or document and the payload of a button are sent: not on the pages that were read. The plan looks it up.
- Requests: 200 an hour for each app and account, 5,000 if the account has a registered number ([rate limits][n7]).

**F147 — Several apps on one number.** Without a routing set up in Meta's Business Suite "all connected responders receive every inbound message", and nobody is a standby
([routing][n8]). This answers the open question of F104. Two apps during a move both get everything; a message is stored once.

**F148 — Versions.** The latest is v27.0, of 2026-11-04. v26.0 has no end date, v25.0 ends on 2028-07-29 ([changelog][t5]).

**F149 — `appsecret_proof`** is a hash of the token with the app secret. It is demanded only if the app's setting "Require App Secret" is on. Then a stolen token alone is worth
nothing ([secure requests][t6]).

## 2. What our code does (read on 2026-12-29)

**F150 — CM-M1 would join two people who had the same phone number one after the other.** `contacts.py` takes the contact of the first known address, and adds unknown ones. A new
person comes with a new WhatsApp ID (unknown) and a phone number that is known from its former holder, and is taken for that contact. An agent would see the former holder's
conversation, and answer the new one with it. → D-CM-29

**F151 — `message_templates` hangs on a number,** and Meta's templates on the account (F146). With two numbers each would be stored twice. The table is empty everywhere. A reply by
template keeps only its values, so a template that is changed later would change the history. → D-CM-33

**F152 — The 30 seconds for a call** (`sending.py`) would include the upload of a file. An upload that takes too long would then count as "unknown", although nothing was sent.
→ D-CM-34

**F153 — A secret's end date cannot be corrected.** The trigger `vault_secret_rules` lets a secret only end. So Meta's date needs a place of its own. → D-CM-27

**F154 — `ai-worker` also does moderation's work** (`default`), with 8 threads in development. A file of 100 MB, or Meta not answering for 30 seconds, holds a thread. → D-CM-31

**F155 — A stop holds for one number only** (020 `contracts/messaging-policy.md` L2). Meta wants "all requests" to a business respected (020 F61), and 020 left the change for the time before
a second number. The test number and the dedicated number are two. → D-CM-42

## 3. The ways that were compared

### 3.1 One release, or two

| Way | For | Against |
|---|---|---|
| **One release, built in three steps: connect, receive, reply** (recommended) | One spec, one approval, one deploy. After each step it is tried with the test number | A large pull request at the end |
| Two releases: connect and receive, then reply | Each is smaller to read | One more spec, deploy and check. The first alone helps nobody: there is no inbox before CM-M3, and both wait for the same drill |
| CM-M2 and CM-M3 together | Agents see something at once | Far too large to check |

### 3.2 How to know the state of an account

| Way | For | Against |
|---|---|---|
| **News is a reason to ask; Meta's answer decides** (chosen) | One rule for all news. Right after lost, late, doubled and forged news. Also finds what Meta never reports (022 F104: a token that became invalid) | Some calls every hour |
| Translate each kind of news into a state | No calls | Meta does not say what the kinds mean for sending, and sends none when a restriction ends (F143) |
| Learn it from failing replies | Nothing to build | The first customer who waits for an answer is the alarm |

### 3.3 How the panel asks Meta

It never does (R-3). It writes a request as a row, the worker does it within seconds, and the page shows the answer. The page of DE-M1a works the same way. The other way, a call from the
panel, would need the key of the access tokens there.

### 3.4 Where to try it first

| Way | For | Against |
|---|---|---|
| **Development with a temporary public address, then production** (recommended) | Real deliveries before the deploy | A tunnel for some hours, and the address is entered in Meta twice |
| Production at once | No tunnel | The first real delivery meets the code after the deploy; every fault is a new release |

## 4. Decisions

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-CM-23 | One release in three steps | §3.1 |
| D-CM-24 | Graph version v27.0, written in one place | F148 |
| D-CM-25 | News is a reason to ask; the answer decides. Asked at the news, at a failed call that concerns the access, after a new token, by hand, and every hour | §3.2 |
| D-CM-26 | What Meta blocks and what a person paused are two facts. Neither changes the other | Otherwise Meta's "reinstated" would start a number that a person had paused |
| D-CM-27 | The end date of a token comes from Meta and is kept beside the token, not on the secret. The field for typing it goes | F153, F141 |
| D-CM-28 | Numbers are chosen from Meta's list, and none is typed. One that Meta has shown for the organisation's token is confirmed, and exists once in the whole system | 022 D-PF-168. *Left out:* a limit on typed numbers |
| D-CM-29 | A phone number that comes with another WhatsApp ID belongs to somebody else from then on, unless WhatsApp announced the change. Announced: the new ID joins the same contact | F130, F150. The cost: a person who registers again might appear as a new contact. To mix two people would show one's messages to the other |
| D-CM-30 | We write to the phone number if the customer's latest message came with it, and otherwise to the ID | F131. With D-CM-29 a former holder's contact no longer has the number |
| D-CM-31 | Files are fetched in a place of their own, not on the threads of replies and moderation. Each organisation has a small share at a time | F154 |
| D-CM-32 | We use a file's ID, never an address from a delivery, and give the token only to Meta's own servers | Whoever has an app can sign any address |
| D-CM-33 | Templates are kept once for each WhatsApp account. A changed one is a new row, and the old one stays for the messages that used it | F146, F151 |
| D-CM-34 | The upload of a file is a step before the message, with its own time. If it fails, nothing was sent, and it may be tried again | F152 |
| D-CM-35 | `policy_v2`: P2, P3, P6, P8, P9 join, and P14 also asks what Meta blocks. P7 has no count of ours: Meta's answer makes the reply wait | The worker cannot reach 80 a second. A rule that never acts is a rule nobody tests |
| D-CM-36 | A single message may use the whole limit of P8. The 20 % that the plan keeps free are for broadcasts (CM-M8) | The operator's rule of 2026-12-26: nothing beyond Meta without a need |
| D-CM-37 | An error from Meta that says "refused" proves that nothing was sent. No answer, an answer that cannot be read, and "unknown error" (1, 131000) prove nothing: unknown, never again | 020 O4 |
| D-CM-38 | `appsecret_proof` in every call | F149. Then "Require App Secret" can be switched on at Meta. The cost: with a wrong app secret, replies stop too. The hourly question finds that |
| D-CM-39 | The PIN of a registration is sealed for the worker, used once and erased | F135; 022 EC-13 stands: it is not kept |
| D-CM-40 | The worker may store an access token in the place of one, and nothing else. The database holds it to that | 022 D-PF-169 |
| D-CM-41 | The button for a dedicated address moves to PF-M9 | Only organisations on a shared app can use one. There is none before PF-M9: InjazEdu and Labbik have their own. The worker would need the verify token in plain text (F142) |
| D-CM-42 | A stop and a start hold for the whole organisation, matched by WhatsApp ID or phone number | F155 |
| D-CM-43 | The test message is a normal reply through the one sender, and not a call of its own | A test that takes another way tests nothing. *Left out:* waiting for CM-M3 |
| D-CM-44 | The adapter lives in `app/providers/channels/whatsapp_cloud` | Check 6 (B3) allows Meta's address only there. The plan had named another folder |
| D-CM-45 | A wrong app secret is found by the hourly question. Counting wrong signatures is the second way | F140. Counting needs traffic, and strangers can disturb it |
| D-CM-46 | Meta's answer is shown and accepted by a person before the account is locked | The lock is for ever. A super admin with the wrong organisation open would otherwise lock an account to it |

## 5. What could not be settled, and who does

| Question | Then |
|---|---|
| Does a reply to an ID work from the test number (F131)? | The try with the test number, step "reply" |
| What does `health_status` say in each kind of restriction (F143, F144)? | It cannot be caused on purpose. Blocked blocks; limited lets the reply go, and Meta's refusal is shown |
| Does the renewal call take its values in the body, so that no secret is in an address? | Not stated (F158). The documented way is used, and no address of a call reaches a log (D-CM-57) |
| Does a deleted and registered-again WhatsApp keep its ID (F130)? | Nobody but Meta. D-CM-29 is the safe side |

## 6. What the plan found (2026-12-29)

**F156 — The panel takes no file over 2 MB.** nginx says `client_max_body_size 2m`, `docker/prod/php.ini` 2 MB, and Livewire's own rule for uploads 12 MB. FR-1537 needs 100 MB. Livewire
4 uploads to `/livewire-<8 letters from APP_KEY>/upload-file`, so nginx can allow more there and nowhere else. → D-CM-61, one more nginx step for the operator

**F157 — How to read an error** ([errors][s9], read whole on 2026-12-29). "build your app's error handling logic around `code` values and `details`"; the titles will go, and
`error_subcode` is "Deprecated". An error comes in the answer, as a status, or both: "The API can accept a message that later fails." The page gives no HTTP status outside marketing
messages. All codes are in [contracts/sending.md](contracts/sending.md) E.

**F158 — Two calls are documented with secrets in the address only:** `debug_token` (`input_token`) and the renewal (`client_secret`, `fb_exchange_token`), both `GET`. A `POST` with the values
in the body: *not stated*. An app access token is written `{app-id}|{app-secret}` ([access tokens][t7]). This answers §5's third row. → D-CM-57

**F159 — An expired token cannot be renewed.** A token for 60 days must be refreshed "within 60 days. Failing to do so would result in forfeiting the access token" ([system users][t2]). How
early it may be done: *not stated*.

**F160 — An account's numbers** ([numbers of an account][n9]): `GET /<WABA_ID>/phone_numbers` with `id`, `display_phone_number`, `verified_name`, `status` (CONNECTED, PENDING, FLAGGED, RESTRICTED,
RATE_LIMITED, BANNED, DISCONNECTED, DELETED, MIGRATED), `quality_rating` (GREEN, YELLOW, RED, UNKNOWN), `code_verification_status`, `account_mode`, `host_platform` (CLOUD_API, ON_PREMISE,
NOT_APPLICABLE). *Not stated:* which value means "not registered yet", and whether F137's limit field can be asked here. → T1529 looks at the test number

**F161 — Files.** Upload: `POST /<PHONE_NUMBER_ID>/media` with `messaging_product` and `file`; the answer is `{"id": …}`. *Not stated:* the names of the servers that a download's address points to.
→ D-CM-58

**F162 — A template with a file or a button.** The header's file goes as `{"type": "header", "parameters": [{"type": "image", "image": {"id": …}}]}`, `document` and `video` alike. A URL button's value:
`{"type": "button", "sub_type": "url", "index": "0", …}`. Header and body parts are "only required if" the template has a file or values there. Named values carry `parameter_name`. *Not stated:* a document's
file name in a header, the payload of a quick reply, and where exactly `biz_opaque_callback_data` stands. → tried with the test number (T1557)

**F163 — `ai_app` may already add to `audit_events`** (`0015` takes only UPDATE, DELETE and TRUNCATE away), and `actor_kind` knows `system`. So the worker can write the history without a new right.

**F164 — A thread hangs on one address of a contact** (`channel_threads.contact_identity_id`). If a phone number were moved to another contact, the former holder's conversation would move with it, which is
exactly F150's fault. → D-CM-51

**F165 — A reply with a file holds the later ones of its conversation** (020 EC-10), so an upload of some minutes delays that one conversation and nothing else, as long as it does not run on the threads of the
replies. → D-CM-54

## 7. Decisions of the plan

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-CM-47 | A question to Meta is a row, whoever asks. A person's question is a row of its own; a job uses one row per connection and kind again and again | One way for all, the database hands it out like all other work, and hourly questions do not pile up. *Left out:* a purge of old rows |
| D-CM-48 | What Meta says about an account is kept per connection, its numbers per account. `channel_accounts` loses `quality_rating`, `messaging_tier` and `waba_id`, and its state `restricted` is not used | During a move two apps have two tokens, and one can be dead while the other works. The three columns were made for this milestone, are empty everywhere, and would be a second home for the same facts |
| D-CM-49 | The sealed PIN is on the question's row, not in the vault's tables. It is erased in the step that takes the question, before the call | The vault knows apps, addresses and tokens, each with a life of its own. A crash after that step costs one try, and the PIN is gone all the same |
| D-CM-50 | A token's end stands on `channel_tokens`, with the value it was asked for. `vault_secrets.expires_on` goes | D-CM-27. Production has no token |
| D-CM-51 | An address is retired, never moved: `changed` (announced) or `taken` (now somebody else's). A person has only one live row for each address | F164 |
| D-CM-52 | One SQL function says what a contact has agreed to and stopped, for the whole organisation. It joins contacts by any WhatsApp ID they had, and by a phone number only while it is live on both sides | A WhatsApp ID is never somebody else's. A phone number can be |
| D-CM-53 | The file of a reply goes through a volume of its own, `uploads`: the panel writes it there, the file service checks it and puts it into the media store | The panel stays read-only on customers' files (021 K2). *Left out:* files in Postgres; a door into the worker |
| D-CM-54 | One service, `ai-media`, does downloads and uploads, on the queue `channel_media`. Only it can write `/media`; `ai-worker` gives that up | F154, F165. `ai-worker` never used it |
| D-CM-55 | The rules are asked before the upload, and again before the message | SC-1505: nothing that is refused causes a call. Between the two, minutes can pass |
| D-CM-56 | P6: at most 45 messages to one person from one number in any 270 seconds, counted from our own rows. Not in Redis, as the plan of record says | 45 at once, then one in 6 seconds, is the same thing (F136). The rows are there, survive a restart, and are the proof |
| D-CM-57 | The two calls of F158 are made as documented. No address of a call is ever logged, shown or put into an error, and a test plants secrets to prove it | An undocumented way could stop working without notice, and this one renews the tokens |
| D-CM-58 | A download goes only to a short list of Meta's servers, and follows no redirect. An unknown server: the file is marked, with that reason | F161. The list starts with `lookaside.fbsbx.com` and is checked in step "receive" |
| D-CM-59 | P8 counts different people written to outside the 24 hours in the last 24 hours, over all numbers of the organisation | Meta counts for its business portfolio, which we cannot see from here. Too strict for an organisation with two portfolios: it waits earlier than it must |
| D-CM-60 | The limits per app are counted by the worker every 30 seconds, and stand in the view that the public service reads | The public service stays without a counter of its own and without a new right. In 30 seconds an app can go over by what nginx lets through |
| D-CM-61 | 100 MB are allowed for uploads to the panel at Livewire's one address, elsewhere 2 MB as before | F156. CM-M3 needs the same |
| D-CM-62 | The worker's new right to store a token is narrowed by the vault's own triggers, by login | D-CM-40. A right on a table cannot say "only in the place of one that is in use" |
| D-CM-63 | "Waiting" is not a new state of a reply. It stays `queued`, with the rule and the time since when | The outbox, its index and its dispatcher stay as they are (020 O) |
| D-CM-64 | A number has a page of its own; the Channels page keeps its four sections | The number's state, templates and test would make the one page too long |
| D-CM-65 | No new Python package. The kind of a file is found by its first bytes, and text by being UTF-8 without a zero byte | Seven kinds. A library knows hundreds, and reads strangers' files in C |

## 8. Risks

| Risk | What we do |
|---|---|
| Meta answers differently than documented | Each step is tried with the test number before the next one is built (plan, implementation order). §5, F160–F162 name what to look at |
| A wrong refusal blocks a healthy account | Only a clear answer blocks. No answer, a too fast answer and an unknown code change nothing. "Test connection" asks at once |
| Meta itself is down for hours | Questions fail and change nothing; replies become "unknown" or wait; files wait up to 7 days |
| A renewed token is stored, and is worse than the former one | It is asked about first, and must reach the same account with the same rights |
| The large pull request | Three steps, each complete and tested on its own; an independent review before the end (T1601) |

## 9. The operator's decisions

- **2026-12-29:** the spec, with its nine points.
- **2026-12-30:** the plan and the tasks, with the new file service `ai-media` and the extra nginx step. Building in development starts. The Meta app "Communication Lab Dev" is real and is used for the tries (T1529).

## 10. Evidence

### 10.1 Before the first change (T1501, 2026-12-30)

- `make check`: exit 0 in 11:28. Python 3637 passed, 9 skipped, 2 deselected (475.92 s). PHP 1002 tests, 48206 assertions (3:25). Secret scan OK.
- Memory in development: ai-worker 165.2 MiB of 1 GiB, ai-ingress 18.95 of 192 MiB, ai-control 68.25 of 640 MiB, ai-api 82.53 of 768 MiB.
- Queries of a page: `channels` 24, `meta-apps` 14, `meta-apps/{app}` 19 (022 T1449).

### 10.2 Decisions made while building

- **Tests write what only the worker may write** through two functions, `test_put` and `test_change`, that exist in the test database alone: `php_seed` adds them as the migrator, and pytest takes them away before it starts. So
  PHP's tests use the real tables with their triggers instead of temporary copies.
- **A question is dropped as "changed" for a replaced app secret too** (Q3), because the proof and `debug_token` were made with the former one.
- **An unlisted number counts as blocked,** and gets `channel_number.blocked` and `.released` in the history like one that Meta banned.
- **A job's question is not "on its way" for the page** until the worker has taken it: it may wait for an hour, and the page would look again every 3 seconds.
- **Queries of a page now:** `channels` 27 (questions, answers, Meta's numbers), `meta-apps` 12, `channels/numbers/{number}` 27, `channels/accounts/{account}` 26. The same with one and with seven rows.
- **D-CM-66 Two parts of an organisation at a time** (Receive X6). Found by the test of SC-1511: 100 parts of one organisation in one pass, each up to 17 seconds and all for one number, would have held all four threads of the
  worker, and with them replies and moderation. The same rule as for files (F2). 1,000 messages take 2 seconds from one person or from people that are known, and up to 17 from new people while the database's statistics are still
  those of a nearly empty table.
- **D-CM-67 One app holds two of the four places for large deliveries** in the public service, counted per app (Receive X3). `body_bytes` is the size as it arrived.
- **D-CM-68 Two replies and two uploads of an organisation at a time** (Send O5). A call to a silent Meta takes 30 seconds, and all organisations share the threads. Who finishes one hands out the next.
- **D-CM-69 One place asks the rules,** `rules.py`: the sender and the upload call the same function in the step that takes the reply. It records, refuses or lets wait.
- **D-CM-70 A template is stored without Meta's examples.** Some are addresses of pictures that change with every reading, and each reading would have made a new version.
- **D-CM-71 The value of a URL button is percent-encoded by us.** Meta does not do it. What somebody has already written so, stays.
- **D-CM-72 An account that was lost before does not stop the renewal of its token.** A token may serve several accounts. If Meta restricts one of them for 30 days, "each answer is `ok`" would let the token of the
  others end. So the new value may miss what the former one already missed, for the same reason, and nothing more. A new value that would end no later than the former is not stored either.
- **D-CM-73 The day's try is written before Meta is asked** (`renewal_tried_at`, `interrupted`). A worker that dies in between has had its try, so nothing repeats an exchange every minute.
- **D-CM-74 One view says which app secrets the signatures speak against,** `doubted_app_secrets`. System health (worker's side) and the organisation's warning (panel) read the same rule. It asks only addresses that receive, and no
  report of the public service that is older than 5 minutes.
- **D-CM-75 A file that will not come any more keeps the moment in `not_before`,** so "in the last 7 days" (Panel S3) needs no column more.
- **A file is late only while its account has an access.** Of a blocked or suspended account nobody here could fetch it, and the account has its own warning.
- **The red number in the menu costs one query on every page** of who may manage channels. The query budget now builds the menu for each page, as a browser does: before, a test kept the first one, and three queries of the Platform
  pages were never counted.
- **The service `ai-media` has the worker's key as well** (022 K2, N2): it needs the token for each file.
- **D-CM-76 No test can reach another computer** (`tests/support/no_network.py`). While T1576 was written, the task `ask_meta` built its own connection in a test and reached the real Meta: about 40 calls on 2026-12-30, with an invented token,
  invented IDs and an invented PIN. Meta refused the token each time, and nothing of a person or an organisation was in them. Since then every name and address but this computer's is refused below all clients, and the test that tried fails,
  also when the code swallows the error. This holds for the whole Python suite.
- **To check with the test number (T1529):** the fields `status`, `health_status` and `whatsapp_business_manager_messaging_limit` on `phone_numbers`; `limit` on `subscribed_apps`; the payment code 141006, which Meta's list of codes
  does not have; F160; and whether an app in development mode gets the messages of a phone. Meta's overview of webhooks says only that "some webhooks will not be sent if your app is in Dev mode" (read on 2026-12-30).

### 10.3 Files through the panel (T1556, 2026-12-30)

Tried against the production image of the panel with its 512 MB, and nginx with the site file of this repository in front. The database was the test one.

- 100 MB: 200 in 0.4 s. 102 MB: 413, by nginx. 100 MB at any other address of the panel: 413. Four files of 100 MB at once: all 200. No process was killed and nothing restarted.
- Keeping a file of 100 MB as an attachment: 0.8 s, with a peak of 40 MB of PHP's 256 MB. An Arabic file name stayed as it was.

### 10.4 The nginx step and the deploy (T1573–T1575, 2026-12-30)

- `06-panel-uploads.sh` was tried in nginx 1.24 with the site file of `093f527`, certbot's lines and a self-made certificate. Before: 413 for 100 MB. After: 100 MB passes at `/livewire-…/upload-file`, 107 MB gets 413; 3 MB at `/update` and
  at the sign-in page get 413; 1 MB passes. A second run changed nothing. The rest of the file was the same, character by character.
- The step asks both limits afterwards, from the server itself. If one is wrong, the file goes back and nginx is reloaded.
- `deploy.sh` looks at `ai-media` for twelve seconds after everything else has answered. If it does not stay up, the script ends with an error that names it. The other services run on.

### 10.5 No private word in a log (T1576, 2026-12-30)

- **Worker and file service:** every task, with the real channel, every address of Meta that we call, and nine answers each (good, two refusals, a broken server, no JSON, silence, no line, a redirect, an error of our own). Planted: tokens,
  app secret, PIN, a name, a number, texts, a file name, IDs of Meta and addresses. None is in a line. With a planted line for each call, 9 of 15 tests failed; with an error's text in the line about files, 1; with a traceback, 3.
- **The public service:** `make check-ingress-logs` with the new image, and a new case for an app over its limit (503). 0 words in 1,590 lines of nginx, 52 of the service and 102 of Postgres. Without the two protections the search found 3 and 2.
- **The panel:** a test message as text and as a file, with a refusal by the database and an error of our own at both steps. Neither the words, nor the file's name, nor the person's name is in its log.

### 10.6 Ten deliberate faults (T1595, 2026-12-30)

One at a time, in the code itself, each taken out again afterwards. A test failed for every one.

| Fault | Failed |
|---|---|
| An account is confirmed with an old answer | 1: the old answer passes the trigger |
| A phone number joins two WhatsApp IDs | 4: a new ID with somebody's number, a late message, a number that comes back, two strangers at once |
| A stop holds for one number | 15 |
| The rules are not asked before the upload | 4 |
| 131000 is tried again | 3 |
| "Wait" counts as a try | 3 |
| The token goes to any address | 8, and 8 errors of the net under the tests (D-CM-76) |
| The PIN is erased after the call | 4: the database refuses it as well |
| A renewed token is stored unasked | 10 |
| A block by Meta ends a person's pause | 1: the worker's login has no right to change the state of a number |

### 10.7 The whole check, and the new version in development (T1594, 2026-12-30)

- `make check`: exit 0 in 15:44. Python 4762 passed, 9 skipped, 2 deselected (709.71 s; T1501: 3637). PHP 1164 tests, 53803 assertions (3:47; T1501: 1002 and 48206). Secret scan OK.
- **Moderation is unchanged (SC-1516):** the snapshots of the figures pass at every revision from `0015` to `0022`, and the limits of queries of the moderation pages in `PanelQueryBudgetTest` are the ones of before. The pages of Channels
  are in 10.2.
- **Development is at `0022`** since 2026-12-30, after a dump (70 tables). The counts of messages, updates, questions, incidents, classifications, alerts, users and organisations were the same before and after, and so was the app of the
  operator with its two secrets. No question to Meta was asked. All parts of `/health` are `ok` but `queues`, which is `degraded` by the old failed tasks of the Python suite (018 `research.md` §4.3).
- **Memory, one to three minutes after the start** (T1501 was read after days without work, when the system had put much of it away): ai-worker 155.9 MiB of 1 GiB (165.2), ai-api 83.5 of 768 (82.53), ai-ingress 51.1 of 192 (18.95),
  ai-control 107.7 of 640 (68.25), `ai-media` 76.2 of 384 (new). To read again after a day.

### 10.8 The first try with the test number (T1529, 2026-12-30)

- The operator entered a token, the test account and the test number in about 6 minutes. Meta answered `account_restricted` twice, so "Connect this account" was not offered. Every switch is off.
- **What Meta said** (read again by hand with the same calls, words and codes only): the number is `CONNECTED`, `CLOUD_API`, `GREEN`, `TIER_250`, and its own entity `AVAILABLE`. The account is `BLOCKED` with 141006 alone (payment), which
  does not block here (A6). **The business is `BLOCKED` with 141010 (not verified) and 131000: "Your business profile is incomplete. The following fields are required: Legal Name, Country, and Website."** The app is `AVAILABLE`.
- So all fields that we ask for exist, 141006 is real, and the number counts as registered as G5 says. How a number looks that is not registered (F160) is still not seen.
- **Meta sends in this state.** The operator sent `hello_world` from Meta's own API Setup page, and it left. Read again right after, the health was the same: the business `BLOCKED`, the account `BLOCKED` for 141006. So our rule was stricter than
  Meta, and stopped even the connecting.
- **D-CM-77 A business that is only not verified, or whose information is incomplete, blocks nothing** (Meta A7, `account.py`): 141010 and 131000 at the entity `BUSINESS`, alone or with the codes of payment. Everything else blocks as before, so
  "Meta has restricted this account or its business" is said only for a real restriction. If Meta does refuse a message for it one day, the refusal is shown at the message (Send E).
- **Connected at 21:13 UTC,** 6 seconds after a good test. Our app was subscribed 4 seconds later and listed by Meta 6 seconds after that; five templates were read within 25 seconds. The token's end was stored (60 days). The number needed no
  registering. Only the warning about a payment method stays, because Meta keeps saying 141006.
- **An app must be published before messages arrive.** The App Dashboard says: "Apps will only be able to receive test webhooks sent from the app dashboard while the app is unpublished. No production data, including from app admins, developers or
  testers, will be delivered unless the app has been published." That settles the open point of 10.2; InjazEdu's app in production needs it as well.
- **Wrong values, asked of Meta itself (SC-1508):** a wrong character in the token `token_invalid`, a wrong account ID `no_access`, a wrong app secret `wrong_app_secret`, the right ones `ok`. A token of another app, and one without a
  right, were tried with the scripted answers only.
- **Confirming without Meta's answer (SC-1509),** tried in development and rolled back: `ai_control`, `ai_migrator` and the superuser are refused by the trigger (`not_confirmed_by_meta`), `ai_app` has no right to the table.
- **The other half of F160 stays open:** a test number is registered from the start. How Meta describes one that is not, the first real number shows (CM-M4). G5 stays as it is until then.

### 10.9 The first messages from a phone (T1543, 2026-12-30)

- Webhook verified by Meta at 21:28 UTC through a tunnel, app published, receiving on, sending off.
- **The first text:** 1.9 seconds from the phone's time to our database, and 0.5 seconds more until it was a message in a conversation. Signature good, one part, one try, nothing without an owner. One person with both IDs, the WhatsApp ID
  (`wa_bsuid`) and the phone number (`wa_id`), as F131 expects.
- **Fourteen more deliveries** (23:24 to 23:33 UTC): each signed, one part, one try, none without an owner. From the phone's time to us 0.8 to 4.3 seconds; the slowest was a message 4.65 seconds after it came (SC-1515).
- **Files:** a picture, a voice message, a video of 3.5 MB and a PDF with its name, each stored at the first try, 10 to 12 seconds after it came (SC-1503, 4 of 30 files). All four addresses are at `lookaside.fbsbx.com`, so the list of D-CM-58
  stays as it is.
- **Location and contact card** became text as P3 says. **"stop"** (written twice) was recorded for all three purposes, and **"start"** ended it for service and utility. Marketing stays stopped, because it needs a consent of its own (020 F74).
- **A reaction and an answer to `hello_world`** could not be joined: that message left from Meta's page and not from here. The reaction is not kept, the answer is a text without its link, and both deliveries count as not fully read (P4, C7).
- **One message was `unsupported`** with 131051, and Meta gave no kind (`raw_type` is "unknown"). It stands where the sticker was asked for. No message of the type `sticker` came, and no news of an edited message.
- **Tried again (23:36 to 23:37):** a sticker that does not move is a `sticker` with its file. A 👍 on the photo and an answer to the photo are both joined to it. WhatsApp offers no "Edit" in the chat with this number, so there is nothing
  to receive; F132 says the same.
- **25 photos at once:** all stored at the first try, 11.0 to 26.4 seconds after they came, the middle one after 17.8. So **30 of 30 files within 60 seconds (SC-1503)**. All 30 addresses are at `lookaside.fbsbx.com`.
- **All 65 deliveries of the evening (SC-1515):** half within 2.8 seconds, 95 of 100 within 4.8, the slowest 5.2. Nearly all of it is waiting for the dispatcher's pass, which comes every 5 seconds.

### 10.10 The first replies to a phone (T1557, 2026-12-30)

- **A text, a picture and a document from the panel:** taken after 3.3 to 5.1 seconds (the dispatcher's pass), accepted by Meta 0.9 to 1.4 seconds later, each at the first try, each `delivered` within 7 seconds. `delivered` came before `sent`
  twice, and the state stayed right.
- **Read:** nothing came while the phone had read receipts off, and the state stayed at `delivered`. With them on, all five replies became `read`: the four old ones when the chat was opened, a new one 5 seconds after its delivery. Two more
  `read` belonged to `hello_world` from Meta's page. They name no reply of ours and changed nothing.
- **An answer to a certain message** (a row of `enqueue_outbound` with `reply_to_message_id`, origin `system`): accepted and delivered.
- **F162 settled in part:** our reference comes back in `biz_opaque_callback_data` with every status. The statuses also have `recipient_user_id`, and the price data say `free_customer_service`, not billable. A template with a document in its header
  is not there to try.
- **F131 cannot be settled with a test number.** A text to the WhatsApp ID was refused with 131030: a test number writes to the phone numbers on its list only. Nothing was sent. The first real number has to show it (CM-M4). Until then the
  phone number is used whenever we have it (D-CM-30), as in all replies here.
- **`hello_world` from the panel:** taken after 4.7 seconds and accepted by Meta after 5.5. Meta itself sent it 50 seconds later. Its price data say `regular`, billable, although the 24 hours were open.
- Quickstart §2 step 10, a phone that has been silent for a day: §10.15.

### 10.11 The token (T1567, 2026-12-31)

- **Renewed at once (SC-1510),** asked for as the daily job does it, with a reply before it, one beside it and one after it. 3.7 seconds from the taking to the storing; the new end is 60 days later than that moment, the former value ended as
  `replaced`, and the account was asked about again 2 seconds later: `ok`. All three replies were delivered at the first try.
- **Revoked in Meta (SC-1506):** the next reply was refused with 190, 2 seconds after it was written, and was not tried again. The connection was asked about at once and stood as blocked 5 seconds later, `token_invalid`. After the
  operator entered a new token it was released 6 seconds later, and the next reply was delivered without another click. The history has both, by the system, and the replaced secret, by the person.

### 10.12 The rest of the smoke (T1596, 2026-12-31)

- 42 values of the evening (the phone's number and ID, the name, texts, file names, Meta's IDs of files, the address's key) were searched in all logs of development's nine services, and in Laravel's: none in 152,000 lines. No token and no
  address of Meta either.
- `make check-ingress-logs`: exit 0. 0 words in 1,625 lines of nginx, 52 and 4 of the service, 102 of Postgres; without the two protections 3 and 2.
- **Step 15:** the operator looked at the pages of Channels in Arabic and in a narrow window, and at the queue, the incidents and the alerts: all good.

### 10.13 The independent review (T1601, 2026-12-31)

Three reviewers who had not written the code looked at security, at the separation of organisations and at "at most once". Every finding was checked in the code first. Fixed ones have a test that failed before.

| Found | Answer |
|---|---|
| **Sending** | |
| Meta answers "wait" or an error, and then says that it has the message. The reply was sent again | Fixed: D-CM-78, sending D7 |
| A reply that was handed out before its organisation was suspended still left | Fixed: sending O6 |
| The outcome of an upload was stored with one try only | Fixed: three tries, as for a message |
| A fault while a message is written down for Meta counted as "unknown", though nothing had left | Fixed: it is a refusal |
| Meta's code 2 should be "unknown" | Not taken: Meta documents it as "wait and try again" (sending E), and with D-CM-78 a message that arrived all the same is not repeated |
| **Receiving** | |
| A message that cannot be read vanished without a word | Fixed: receiving P9, counted, logged and in System health; the runbook reads it again |
| A new server of Meta for files would have refused every file for good | Fixed: such a file waits, and System health says so (F5) |
| Six different troubles, and one "no such thing" among them, ended a file | Fixed: only the last two in a row (F5) |
| A pressed button "Stop" is no stop | Open: the operator decides |
| **Organisations** | |
| Whoever has any token for somebody else's account could take its number with an account that nobody had confirmed | Fixed: D-CM-79 |
| A second app that sees fewer numbers could mark ours as gone | Fixed: only the sending connection writes the list (asking-meta A5) |
| A refusal at a side list blocked the account | Fixed: asking-meta A8 |
| An organisation with many accounts could hold all workers with questions, and with several apps it had several limits | Fixed: asking-meta G7, receiving X1, X3, X6 |
| All of an organisation's work together can still hold half of the threads; a platform app closes for all; a former holder keeps a moved number; the disk has no share per organisation | Written down: receiving L6…L9. `ai-media` has six threads instead of four |
| Meta answers with an empty list of numbers | Not taken: nothing shows that Meta does so by mistake, and a real empty list has to count |
| **Files and the panel** | |
| Every page, the sign-in page too, gives out a signature for uploads of 100 MB | Fixed: `GuardUploads` asks who it is; few at a time in nginx (sending U1) |
| What was chosen and never sent stayed on the disk | Fixed: it lies where `ai-media` tidies up |
| A file was kept before the message was allowed, and on a full disk | Fixed: sending U1, U2 |
| A linked folder or a pipe in the panel's folder | Fixed: neither is followed nor waited for. `ai-media` keeps the panel's user for now: both write that one folder |
| A customer's name could hold invisible characters that turn the letters around | Fixed: removed, as from names typed in the panel. Those that Arabic and emojis need stay |
| **Running it** | |
| A deploy killed a worker after 10 seconds, so a reply in hand became "unknown" | Fixed: 100 seconds, and 3 minutes for files |
| Nobody could read a failed message or file again | Fixed: the runbook §7, with the statements that a test runs |

- **D-CM-78 Meta's word that it has a message beats a refusal.** `0019` believed our reference only while a reply was being sent. Since CM-M2 a refusal can bring it back into the queue. So `0022` replaces a piece of `accept_outbound` and of
  `apply_status`, and stops if it does not find that piece. The downgrade puts it back, and the test of the downgrade compares both functions.
- **D-CM-79 Only an account that Meta confirmed takes a number.** The number's ID is unique among all organisations, so an account that is only claimed may not hold one. The form offers connected accounts alone.
- **D-CM-80 The log names the server of a file that we do not know,** and nothing else of its address. Without it nobody could tell a new server of Meta from a wrong address, and Meta deletes a file after 7 days.
- **nginx 1.24, tried with both files:** 60 MB pass; a fourth upload from one address gets 429 while three come in, and other pages answer; one that stops coming is closed after 20 seconds; 107 MB get 413.
- **Two weak checks of our own, found on the way.** Alembic turns every logger off, so tests that say "nothing was logged" could pass without looking; now all loggers are on before each test (`tests/conftest.py`), and three tests set the
  level so that a logger does not remember what it skipped. And the secret scan reads tracked files only: with the 113 new files in it, two names of variables would have failed `make check` right after the commit. They have other names now.
- **Development** got the changes of `0022` by hand, in one transaction, because its data must stay: three functions, one view, one column with its index and right. All services were built again; `/health` is `ok`.
- **`make check` over the final state (2026-12-31):** all passed. 4,823 Python tests (9 skipped), 1,168 PHP tests with 53,868 assertions, in 19 minutes 40. The secret scan, with the new files too: 1,486 files, nothing found.
- **Decided by the operator (2026-12-31):** a share of the disk per organisation comes before Labbik, not now (receiving L9). What a stop stops: §10.14.

### 10.14 What a stop stops (T1610, 2026-12-31)

**What was there.** Every stop word wrote three rows, for service, utility and marketing. The rules (P5) had asked for one purpose at a time all along, so only the words and the rows had to change. No rule did.

**What Meta says** (read 2026-12-31):
- Every request to stop must be respected, on or off WhatsApp ([policy][o1], of 1 January 2026). It names no word and no button, and does not say that a stop of offers must stop everything.
- Offers can be switched off for one business in WhatsApp itself. A refused offer has the code 131050 ([marketing templates][o2]), and the webhook field [`user_preferences`][o3] says `stop` or `resume` at the time of the choice, with either address
  of the person. The page shows one example, `resume`; it is our fixture, and the test makes `stop` out of it.
- An announcement is marketing also when people asked for it ([categories][o4]).

- **D-CM-81 Offers and everything are two stops, and an unclear one is asked about** (operator, EC-14). *Left out:* a bare "STOP" as a stop of everything, as before, because it also ended payment and order messages that the customer needs;
  a bare "STOP" as a stop of offers without a question, because then a part of what may have been asked is ignored; buttons under the question, because no button that stops everything is to be offered; an answer to the question
  read by a model.
- **D-CM-82 The question is found by its request ID,** which is made of the message that asked for the stop. *Found while building:* development had four messages of the origin `system` from the first tries, and "the last system message" would
  have taken one of them for our question, so that a first unclear stop had ended everything.
- **The question that waits is taken back** when everything is stopped, with an update that only touches a waiting one: the sender may take it in the same moment.
- **Not stored: 131050.** Nothing sends offers before CM-M8a, and a subscribed `user_preferences` says it earlier (receiving L5).
- **The text says "orders" and not "courses",** because it goes to the customers of every organisation.
- **`make check` (2026-12-31):** all passed. 4,914 Python tests (9 skipped), 1,168 PHP tests with 53,868 assertions. The secret scan, with the new files too: 1,488 files, nothing found. Three older tests had used a bare "STOP" for a
  stop of everything; they say "stop all" now. Development has the new source value, added by hand in one transaction, and runs `keywords_v2`; `/health` is `ok`. The try with a phone is T1611.

### 10.15 After a silent day, and the stops with a phone (T1557, T1611, 2027-01-01)

Development stood at revision `0023` of CM-M3 and ran `keywords_v2`; the code of sending and of the stops is that of CM-M2. Times are Cairo's.

- **A phone that was silent for 24 hours (quickstart step 10, SC-1505).** Its last message came at 01:59:46 the day before. Before 02:11 the panel offered nobody for a text and one person for a template.
  `hello_world` was written at 02:11:09, outside the 24 hours, accepted after 4.4 seconds at the first try, and delivered 52 seconds later. Its price data say `regular`, `utility`, billable.
  *Not tried with the phone:* a text that reaches the worker after the 24 hours ended. The panel lets nobody write one; the automated tests cover it.
- **The stops (quickstart step 8).** The phone wrote, in this order:

  | Written | What was recorded | Our answer |
  |---|---|---|
  | `stop offers`, twice | marketing stopped | none |
  | `إيقاف` | marketing stopped | the question, once: written 5 seconds later, delivered 6 seconds after that; not billable |
  | `ايقاف`, without the hamza | service, utility and marketing stopped | none |
  | `Start` | service and utility again; marketing stays stopped (EC-4) | none |
  | `Start offers` | marketing again | none |

- **WhatsApp's own setting could not be tried.** The operator found no "Offers and announcements" for the test number, and no delivery with `user_preferences` has ever arrived in development. Why it is missing is not known; this number
  has never sent an offer. The code for it is proven by tests only, with Meta's documented example. The first real number has to show it (CM-M4-O8).

[m1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages
[o1]: https://whatsappbusiness.com/policy/
[o2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/marketing-templates
[o3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/user_preferences
[o4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-categorization
[m2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids/
[m3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/system
[m4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/status
[s1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages
[s2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/media
[s3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-phone-number/message-api
[s4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/registration
[s5]: https://developers.facebook.com/documentation/business-messaging/whatsapp/business-phone-numbers/phone-numbers
[s6]: https://developers.facebook.com/documentation/business-messaging/whatsapp/about-the-platform
[s7]: https://developers.facebook.com/documentation/business-messaging/whatsapp/throughput
[s8]: https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits
[s9]: https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes
[s10]: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing
[a3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/account-model-evolution/messaging/
[t1]: https://developers.facebook.com/docs/graph-api/reference/debug_token
[t2]: https://developers.facebook.com/docs/marketing-api/system-users/install-apps-and-generate-tokens
[t3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-account/subscribed-apps-api
[t4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/override
[t5]: https://developers.facebook.com/docs/graph-api/changelog
[t6]: https://developers.facebook.com/docs/graph-api/guides/secure-requests
[n1]: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/account_update
[n2]: https://developers.facebook.com/documentation/business-messaging/whatsapp/support/health-status
[n3]: https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-account/whatsapp-business-account-api
[n4]: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/template-management
[n5]: https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-account/message-template-api
[n6]: https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/components
[n7]: https://developers.facebook.com/docs/graph-api/overview/rate-limiting
[n8]: https://developers.facebook.com/documentation/business-messaging/whatsapp/conversation-routing/entry-points-and-routing/
[n9]: https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-account/phone-number-management-api
[t7]: https://developers.facebook.com/docs/facebook-login/guides/access-tokens/
