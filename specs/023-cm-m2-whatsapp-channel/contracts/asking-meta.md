# Contract: asking Meta (CM-M2)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) §1–§3 · **Extends**: 022's `contracts/vault.md`

The labels (G, Q, A, B, C, R, T, M, N, L) are local to this contract. It covers everything that we ask or tell Meta about an account. Messages and files are in [sending.md](sending.md) and
[receiving.md](receiving.md).

## G — A call to Meta

- **G1** Only `app/providers/channels/whatsapp_cloud/` calls Meta: `https://graph.facebook.com/v27.0/`, both parts written once, in `graph.py` (D-CM-24, D-CM-44).
- **G2** Every call with an organisation's token has it in the header `Authorization`, and `appsecret_proof`, the hash of the token with the app secret (D-CM-38).
- **G3** Two calls carry a secret in the address, because Meta documents no other way (F158): `debug_token` and the renewal. **No address, header, body or answer of any call is logged, stored, shown or put into an
  error.** An error of the HTTP library is replaced by its class (D-CM-57).
- **G4** Redirects are not followed. A call has 5 seconds, and a question 10 in all; renewing a token has 60 and reading templates 90. Uploads and downloads have their own times.
- **G5** The calls:

  | What | Call |
  |---|---|
  | the token | `GET /debug_token`, asked with the app's own token `{app-id}\|{app-secret}` |
  | the account | `GET /<WABA_ID>`: name, ownership, review, verification, `health_status` |
  | its numbers | `GET /<WABA_ID>/phone_numbers`, page by page, at most 500 |
  | is our app there | `GET /<WABA_ID>/subscribed_apps` |
  | subscribe our app | `POST /<WABA_ID>/subscribed_apps` |
  | register a number | `POST /<PHONE_NUMBER_ID>/register` with the PIN |
  | templates | `GET /<WABA_ID>/message_templates`, page by page, at most 2,000 |
  | renew a token | `GET /oauth/access_token` with `fb_exchange_token` and `set_token_expires_in_60_days` |

  A number counts as **registered** if `host_platform` is `CLOUD_API` and `status` is none of `PENDING`, `DISCONNECTED`, `DELETED`, `MIGRATED`. *(To be checked with the test number and a new one, F160.)*
- **G6** What comes back is input from outside: every field is checked for its form and length, and an unknown word is kept as `other`.
- **G7** *(added by the review, T1601)* **At most two questions of an organisation are on their way at a time,** and one of a connection. A person's question comes before a job's, and whoever finishes one hands out the next. So an
  organisation with many accounts holds up nobody else's question.

## Q — A question

- **Q1** The panel, a job or a piece of news adds or reopens a row of `meta_questions`. The dispatcher's pass, every 5 seconds, hands it out: `ask_meta(tenant_id, question_id)`, on the queue
  `channel_outbound`.
- **Q2** The worker takes it in a step of its own (`taken_at`), asks without an open transaction, and stores the answer in one step. It never tries again by itself.
- **Q3** An answer is stored only if the app secret, the token and the account ID are still those that were asked with. Otherwise the code is `changed`, and the question is asked again.
- **Q4** A question that was taken over 2 minutes ago, or waits for over 15, is closed: `interrupted`. A PIN is erased with it.
- **Q5** When a job asks:

  | Reason | Kind | When |
  |---|---|---|
  | time | `connection` for every open connection with a token; `templates` for every account that sends | an hour after the last answer |
  | news about an account, a number's quality or a limit | `connection` | at once |
  | news about a template | `templates` | at once |
  | a reply or a file is refused because of the access, the account or the payment ([sending.md](sending.md) E) | `connection` | at once |
  | a person changed what Meta would answer: a new token, another token chosen, a replaced app secret, a connection added, another ID of an account that is not connected yet | `connection`, as that person's | at once |
  | an account was connected, or a connection was added to a connected one | `subscribe`, then `connection` and `templates` | at once |
  | our app was subscribed, a number was registered, an answer was dropped (Q3) | `connection` | at once |
  | a token ends within 20 days | `renew` | once a day |

  "At once" is not more often than once a minute for each connection, so that a flood of news causes no flood of calls. What a person has just done has no such pause.
  Each connection has one question at a time. A second one waits, and news that comes during a question makes the next one.
- **Q6** A person can ask again 10 seconds after the last answer (FR-1501).
- **Q7** A suspended organisation is not asked about. Neither is an account that is suspended, an ended connection, an app that is off or withdrawn.

## A — What Meta answers

The first that applies, in this order. The whole answer is one code:

| Code | When | Blocks |
|---|---|---|
| `no_secret` | our app secret or the token is missing, or cannot be opened | — *(P14 refuses anyway: `no_secret`)* |
| `wrong_app_secret` | Meta refuses the app's own token | ✓ |
| `token_invalid` | `is_valid` is false: ended, revoked, or its user is gone | ✓ |
| `wrong_app` | the token is another app's | ✓ |
| `missing_permission` | `whatsapp_business_management` or `whatsapp_business_messaging` is missing; `details` says which | ✓ |
| `no_access` | Meta does not show this account to this token, or it was deleted | ✓ |
| `account_disabled` | `health_status` says `BLOCKED` for the account, the business or the app, and the account's `status` is `DISABLED` or `BANNED` | ✓ |
| `account_restricted` | the same with any other `status` | ✓ |
| `ok` | none of these | releases |
| `no_answer`, `too_fast`, `other` | no answer in time; Meta asks us to slow down; an error that is not in this list | changes nothing |

- **A1** `no_answer`, `too_fast` and `other` are written as the last try only. The last clear answer stays, with its time. Nothing is blocked because of them (spec, Edge Cases).
  `no_secret` is written in the same way.
- **A1b** Which error means what: at `debug_token`, Graph's error 100 is `wrong_app`, and 0, 101 and 190 are `wrong_app_secret`. At the account, 100 is asked once more with the ID alone: refused again it is `no_access`,
  otherwise `other`, because then only a field was wrong. The overall `can_send_message` is not used: the entities say which part is blocked.
- **A2** Once the account answers, its numbers and the subscription are stored too, also if the account itself is blocked.
- **A3** `LIMITED` blocks nothing. The replies go, and Meta's refusal is shown.
- **A4** With `ok`, the end of the token is stored beside it: a time, or "never" (FR-1554).
- **A5** A number that Meta's list no longer has gets `listed = false`. A number with the status `BANNED`, `DELETED`, `DISCONNECTED` or `MIGRATED`, or whose own `health_status` is `BLOCKED`, is blocked:
  `number_blocked`. The account and its other numbers are not. One that is only **not registered yet** is not blocked, although its `health_status` says so. A number that is not on the list any more counts as blocked too.
  *(Review, T1601)* Once an account is connected, only its sending connection writes this list. Another app may see fewer numbers, and says nothing about ours.
- **A6** Meta wants a payment method: `payment_needed_since` is set, at a reply that was refused for it or at such an entry in `health_status`. It goes away with the next `ok` without such an entry. It does not block, and neither does an entity whose only
  errors are about payment (141006, 131042, 134011).
- **A7** *(Added on 2026-12-30, T1529.)* The entity `BUSINESS` does not block either if its only errors are 141010 (the business is not verified), 131000 (its information is incomplete) or those of A6. Meta calls it `BLOCKED` and sends all the
  same. At any other entity, or with any other error beside them, it blocks.

- **A8** *(Review, T1601.)* If Meta shows the account but refuses its list of numbers or of apps, the code is `other`: nobody is blocked for it. Only the account's own answer can say `no_access`.

## B — Blocked by Meta

- **B1** `blocked_reason` is set and removed by A alone. The panel has no right to it (FR-1549).
- **B2** What a person paused is another fact, in `channel_accounts.status`. Neither changes the other (D-CM-26).
- **B3** While it is blocked, P14 refuses every reply before any call. Receiving goes on, and files wait.
- **B4** Setting and removing it is one entry in the organisation's history, by the system, with the reason as a code (FR-1556). A repeated answer is none.
- **B5** When it is released, waiting files are due at once. Nothing else is needed, and no reply that was refused is sent later.
- **B6** The sending connection decides about an account. A connection that only receives has its own state and warning, and blocks no reply.

## C — Connecting an account

- **C1** An account, its app and its token are entered as before. It is not confirmed, and a super admin's is not either (EC-9).
- **C2** **Test connection** asks. With `ok`, the page shows the name, the ID and the numbers from Meta, and offers **Connect this account**.
- **C3** Pressing it confirms the account in the panel's transaction. The trigger `whatsapp_account_confirmed` demands a good answer that is at most 15 minutes old (data-model §3). If it is older, the page asks again.
- **C4** In the same step a `subscribe` question is added. Until Meta lists our app the step "Account connected" is not done.
- **C5** If Meta stops listing our app later, the account shows "Meta does not deliver to us any more", a warning, and the button **Subscribe again**. The system does not do it by itself: somebody at the
  customer may have removed the app on purpose (F143).
- **C6** The ID stays locked for ever after C3 (022 D-PF-161).

## R — Registering a number

- **R1** Offered for a number of a connected account that is not registered. The form takes 6 digits, and says which PIN is meant.
- **R2** The PIN is sealed for the worker in the browser's request, like every secret (022 `vault.md` S), on the question's row. The worker opens it and erases it **in the step that takes the question**, before the
  call (D-CM-49).
- **R3** The tries of 72 hours are the taken questions `register` of this number, whatever became of them. At 10 the panel and the worker both refuse.
- **R4** The answer is a code of [sending.md](sending.md) E5. After `ok` the connection is asked at once, so the step is done within seconds.
- **R5** The PIN is never shown, stored or logged. Whoever loses it sets a new one in Meta's WhatsApp Manager.

## T — Renewing a token

- **T1** From 20 days before its end, once a day until it worked, for a token that an open connection uses. One question for each token, through its oldest connection.
- **T2** In this order: exchange it; ask about the new one (A), for every account that uses the token and is not suspended here; only if each answer is `ok`, and its end is later than the former's, store it.
  Otherwise nothing changes, and `renewal_code` says why. One exception (D-CM-72): an account that the former token had already lost, for the same reason of its own (`no_access`, `account_disabled`,
  `account_restricted`), does not stop the renewal. All of it has 60 seconds.
- **T3** Storing is one step: the former value ends as `replaced`, the new one is sealed and added in the same place, its end is stored, and the history says "renewed". The triggers of the vault hold the worker to
  exactly this (data-model §3, FR-1555).
- **T4** A reply that already has the former value in its hands still works: Meta keeps it valid until its end (F141).
- **T5** A token that never ends, that is over, or that the person marked as leaked is not renewed.
- **T6** From 14 days before the end the warning appears, whatever the reason (FR-1551).

## M — Templates, quality, limits

- **M1** All templates of the account are read in one question. One that is new or has another `content_hash` is a new row, and the former gets `replaced_at`. One that Meta's list no longer has gets the status `DELETED`.
  States and quality change in place.
- **M2** If the reading stops in the middle, nothing of it is stored.
- **M3** Quality, limit and state of the numbers come with every `connection` question (A2).
- **M4** News never changes a template or a number by itself (FR-1529). It is a reason to ask, and says for which account.

## N — Never

- **N1** No call to Meta by the panel, by `ai-api` or by the public service.
- **N2** No confirmation, no release and no block without a clear answer.
- **N3** No secret, PIN, phone number, name or text in a log, an error, the history or `details`.
- **N4** No question on behalf of one organisation with the token of another: a question reads its secrets by its own connection.

## L — Limitations

- **L1** Without news and without a reply, a dead connection is found within about an hour.
- **L2** What `health_status` says in each kind of restriction could not be tried (research §5).
- **L3** The app secret of a shared app that is wrong blocks every organisation that sends through it. That is true, and the platform's warning says it.
