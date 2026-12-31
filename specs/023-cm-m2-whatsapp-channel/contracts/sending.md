# Contract: sending to WhatsApp (CM-M2)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) §3 · **Extends**: 020's `contracts/messaging-core.md` (O) and `contracts/messaging-policy.md` (F, R, V)

The labels (O, U, M, E, R, D, N, L) are local to this contract. One caller, one recorded `allow`, and "unknown is never sent again" stay exactly as in 020.

## O — The order

```text
queued ──(file, not uploaded yet)──> ai-media: rules → upload → queued
   └──> ai-worker: rules → sending → Meta → accepted | rejected | unknown | queued again (waits, or a refusal that may be tried again)
```

- **O1** A reply with a file (its own or a template's header) goes to `upload_reply_file(tenant_id, outbound_id)` on `channel_media` first, and to `send_outbound` once `provider_media_id` is there.
- **O2** Both ask the rules in the step that takes the reply, and go on only after `allow` (D-CM-55).
- **O3** The order within a conversation stays (020 EC-10): the first open reply holds the later ones, also while it uploads or waits.
- **O4** For one call the worker opens the token **and** the app secret of the sending connection, and keeps neither (022 O5). If one is missing: `no_secret`, as today. An account that is suspended here is refused by P14 before that.
- **O5** *(added while building, 2026-12-30, D-CM-68)* **At most two replies and two uploads of an organisation are on their way at a time.** Whoever finishes one hands out the next due ones of the organisation at once. Without this, a
  Meta that stays silent would hold all workers for 30 seconds with the replies of one organisation (022 D-PF-157, Receive X6).

- **O6** *(Review, T1601)* A suspended organisation sends and uploads nothing, also what was handed out before. Its replies stay `queued`, and the rules are asked again when it is active.

## U — The file

- **U1** The panel checks kind and size, computes the SHA-256, and writes the file to `/uploads/{tenant}/{sha256}`. The reply gets the key that the media store will use (021 K1), the type, the name and the size.
  *(Review, T1601)* Livewire's address takes a file only from somebody who manages the channels of an organisation, 20 times a minute, and only while 5 GB and 10 % of the disk are free (Receive F7). nginx takes five at a time, three from
  one address, and ends one that has stopped coming for 20 seconds. No file is kept for a message that could not leave anyway.
- **U2** `ai-media` checks the file again by its content (D-CM-65), puts it into the media store, and compares the key. Then it removes it from `/uploads`. If the media store has it already, nothing is read from `/uploads`.
  *(Review, T1601)* No link is followed, neither the file nor its folder, and only a plain file is read. If the disk is nearly full, the file waits: `disk_full`, five tries, 5 minutes apart.
- **U3** Allowed, all from Meta (FR-1537):

  | Kind | By its first bytes | Up to |
  |---|---|---|
  | JPEG, PNG | their signature | 5 MB |
  | PDF | `%PDF-` | 100 MB |
  | Word, Excel, PowerPoint | ZIP or the older OLE signature, and the type fits the file's ending | 100 MB |
  | plain text | UTF-8 without a zero byte | 100 MB |

  Anything else: `rejected`, `file_not_allowed`, without a call. A missing or changed file: `file_missing`.
- **U4** The upload has 60 seconds and one more for each MB, at most 10 minutes. It is claimed for 11 minutes (`upload_claimed_at`), so nobody uploads it twice meanwhile. Twice would do no harm.
- **U5** **A failed upload proves that nothing was sent.** It follows 020's pauses and its five tries. After a good one the tries start again for the message itself.

## M — The message

- **M1** `POST /<PHONE_NUMBER_ID>/messages` with `messaging_product`, `recipient_type: individual`, the account's ID in `messaging_account_id` (E13), our reference in `biz_opaque_callback_data` (`injaz:<outbound id>`), the quoted
  message in `context`, and the content.
- **M2** To (D-CM-30): `to` with the phone number, if it is live and no older than the live WhatsApp ID by `last_seen_at`; otherwise `recipient` with the ID. Never both. No live address: `rejected`, `no_address`.
- **M3** Text up to 4,096 characters, a link preview is not asked for. A caption up to 1,024. An image, or a document with its name.
- **M4** A template: name, language, and a part only for what it needs: the header's file or value, the body's values (positional in order, or by name), the values of URL buttons.
- **M5** `template_params`: `{"header": [...], "body": [...] or {...}, "buttons": {"0": "..."}}`. `template_fits(components, params, has_file)` in the pure domain says whether nothing is missing and nothing is too much. P2 and the
  form use the same answer: the form reads the required values from the stored template.
- **M6** 30 seconds as today. The answer `messages[0].id` means `accepted`. A good answer without an ID is `unknown`.

## E — What each error means (FR-1541, FR-1542)

`errors.py` is one table: code → meaning. **E1** The code decides, never the text or the HTTP status. **E2** An answer that says "refused" with a code of Meta proves that nothing was sent; the two exceptions are 1 and 131000. **E3** No
connection could be made at all: nothing was sent, and it is tried again. No answer, a broken or unreadable one: `unknown`.

| Meaning | Codes | The reply | More |
|---|---|---|---|
| `access` | 0, 3, 10, 190, 200–299, 131005 | refused | the connection is asked about at once |
| `restricted` | 33, 368, 131031, 131064 | refused | the same |
| `not_registered` | 131045, 133010 | refused | the same; the step "Registered" opens again |
| `too_fast`, for this person | 131056 | waits 64 s, P6 | |
| `too_fast`, for the number or app | 4, 80007, 130429 | waits 30 s, P7 | |
| `limit`, because earlier messages were blocked or reported | 131048 | waits 1 h, P7 | the connection is asked about at once, for the quality |
| `temporary` | 2, 131016, 131057, 133004 | tried again (020 O4) | |
| `unknown` | 1, 131000 | unknown, never again | |
| `person` | 130403, 130472, 130497, 131021, 131026, 131030, 131049, 131050 | refused | |
| `window` | 131047 | refused, P1's sentence | |
| `template` | 131063, 132000, 132001, 132005, 132007, 132012, 132015, 132016, 132018, 132068, 132069, 134100–134102 | refused | the templates are read again |
| `content` | 100, 131008, 131009, 131037, 131051, 131053, 131055, 131062, 135000 | refused | |
| `payment` | 131042, 134011 | refused | `payment_needed_since` |
| *(any other)* | | refused, with its number | |

- **E4** An error that comes later as a status `failed` has the same meaning, sentence and "more". The reply is not sent again.
- **E5** Registering: 133005 wrong PIN; 133008, 133009 too many or too fast; 133016 blocked for 72 hours; 133006 the number is not verified at Meta; 133000, 133015, 2494100 try again later; everything else by the table above.
- **E6** Every code has a sentence in the panel, or shares one ([channels-panel.md](channels-panel.md) W4). A test compares both lists.
- **E7** Codes of Meta's page that no call of ours can cause (creating templates, moving numbers, synchronising, insights) are not in the table and fall under "any other". A test holds them as a list, so that "every documented code" can be proven (SC-1501).

## R — `policy_v2`

`policy_v1` stays in the code, pinned, for the decisions that name it. `policy_v2` is new, pinned by its own hash, and has everything of `v1` with these changes. It is as pure: the same facts, the same answer.

- **R1 Facts** in addition: `account_usable` (in use, confirmed by Meta), `meta_blocked`, `template_status`, `template_category`, `template_fits`, `quality`, `sent_270s`, `people_limit`, `people_24h`, `person_counted`, `waited_out`. No name, number or text (020 F2).
- **R2 Order,** the first is what a person reads: P14, P5, P13, P2, P3, P4, P9, P1, P8, P6.

  | Rule | Fails when | Answer |
  |---|---|---|
  | **P14** `ACCOUNT` | as in `v1`; or not `account_usable`; or `meta_blocked`. The decision says which, because the last one has a sentence of its own (Panel W3) | no |
  | **P2** `TEMPLATE_VALID` | a template whose status is not `APPROVED`, that was replaced by a newer version, or that does not fit its values | no |
  | **P3** `TEMPLATE_PURPOSE` | the category `marketing` for another purpose than marketing; the purpose marketing with another category; `authentication` or `other` for anything | no |
  | **P9** `QUALITY` | the purpose is marketing, and `quality` is `RED` | no |
  | **P8** `PORTFOLIO_LIMIT` | the 24 hours are over, the person is not `person_counted`, the limit is known, and `people_24h` has reached it | wait |
  | **P6** `PAIR_RATE` | `sent_270s` ≥ 45 | wait |

  P1, P4, P5 and P13 keep their words. P4 and P5 read S of [receiving.md](receiving.md).
- **R3** A failing rule with "no" beats one with "wait". Only `WINDOW` fails: `template_required`, as in `v1`. Only waiting rules fail: `defer`; if `waited_out`, `deny`.
- **R4** `free_service` counts as `utility` for P3 and P4. A purpose `service` may use a `utility` template.
- **R5 P7** has no fact and no count (D-CM-35). It is written as `waiting_rule` when Meta says `too_fast` for the number, and as the reason if the reply waits longer than 24 hours.
- **R6** An unknown limit or quality never refuses and never waits (FR-1546).

## D — Waiting (FR-1545)

- **D1** `defer`, `too_fast` and `limit` leave the reply `queued`: `waiting_rule`, `waiting_since` (the first time), `not_before`. The try is not counted, and `sending` is taken back. *(Review, T1601)* A good upload, or a refusal that is tried again, ends this waiting:
  the next one begins anew.
- **D2** How long: P6 until the 45th message leaves the 270 seconds; P8 10 minutes; Meta's answers as in E.
- **D3** After 24 hours since `waiting_since` it is `blocked`, with the rule's code and sentence. Usually P1 comes first.
- **D4** Every `allow` and every refusal is recorded. A "wait" is recorded when it differs from the last decision of this reply, so waiting does not fill the table.
- **D5** System health counts waiting replies apart from those that are late. Waiting is not a fault.
- **D6** When it leaves, `waiting_rule` and `waiting_since` are emptied.

- **D7** *(Review, T1601; changes 020 S3 and S5, D-CM-78.)* **Meta's word that it has our message beats a refusal.** If the answer to a try was "wait" or an error, and a status or an ID for our reference comes all the same, the reply is
  `accepted` from that moment, whatever it was, and is not sent again. Only for a reply that was tried (`claimed_at`), and a status `failed` proves nothing.

## N — Never

- **N1** No call before an `allow` in the step before it: neither a message nor an upload.
- **N2** No second try after an unknown outcome, whatever a person presses. A new message is a new reply.
- **N3** No text, name, address or file name in a log or a decision.

## L — Limitations

- **L1** P8 counts what this system wrote. Another tool on the same portfolio uses the same limit, and then Meta's answer makes the reply wait.
- **L2** Two replies that are taken at the same moment can pass P6 or P8 by one. Meta then answers, and one waits.
- **L3** A message that Meta held back for an experiment or for the reader's sake (130472, 131049) is refused here too. The sentence says that a new try is unlikely to help today.
