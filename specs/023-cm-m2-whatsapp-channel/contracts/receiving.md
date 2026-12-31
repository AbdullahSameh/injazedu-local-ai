# Contract: receiving from WhatsApp (CM-M2)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Extends**: 020's `contracts/messaging-core.md` (A, C, S), 022's `contracts/deliveries.md` and
`contracts/webhook-addresses.md`, 021's `contracts/media-store.md`

The labels (P, I, S, W, F, X, N, L) are local to this contract. What is not named here stays as those contracts say.

## P — Reading a delivery

`whatsapp_cloud/parse.py` is pure: no clock, no database, no call. Every value is checked for its type and length before it is used.

- **P1** `places()` gives for each `entry` its ID with each `metadata.phone_number_id` in it, or with none. It reads nothing else, and is as fast for 1,000 changes as FR-1520 wants.
- **P2** A body that is not `{"object": "whatsapp_business_account", "entry": […]}` is `UnreadableBody`. One bad entry, change or message inside a good body is not: it becomes nothing, or `unsupported`, and the delivery
  is not fully read.
- **P3** Messages:

  | Meta's type | Kind | Text | More |
  |---|---|---|---|
  | `text` | `text` | the text | |
  | `image`, `video`, `document` | the same | the caption | a file; the document's name |
  | `audio`, voice included | `audio` | — | a file |
  | `sticker` | `sticker` | — | a file |
  | `location` | `location` | name, address and coordinates, one line each | |
  | `contacts` | `contacts` | one line for each card: name and numbers | |
  | `button`; `interactive` with a button or list answer | `button` | the title that was pressed | the message it answers |
  | `reaction` | `reaction` | the emoji, or none when it was taken back | the message it belongs to |
  | `system` with a change of number | no message | | I4 |
  | every other one, `edit` and `order` included | `unsupported` | — | `unsupported_type`: Meta's word as a code |
  | any with `group_id` | no message | | EC-13 |

  A text is kept up to 10,000 characters. One that was cut makes the delivery not fully read. `unsupported_type` is the inner word where Meta gives one (`unsupported`, `interactive`). A `system` notice of another kind and Meta's own
  `errors` are no message.

- **P4** The delivery is **not** fully read (`parse_complete` false) with: an unknown type, a message of a group, a `referral` from an advertisement, a quoted message that we do not have, or anything of P2.
- **P5** Statuses: `sent`, `delivered`, `read`, `failed`; `played` is `read`. With the price data, the first error's code, and our reference from `biz_opaque_callback_data` if it has the form that we write.
- **P6** Addresses of a writer: `wa_bsuid` from `from_user_id`, `wa_id` from `from`. One of the two is enough. The profile's name if there is one.
- **P7** Times are Meta's, in seconds. One in the future counts as now (020 C5).
- **P8** Bodies with Meta's documented examples of every type are the test's fixtures (FR-1559).
- **P9** *(Review, T1601.)* A message without what every message has (its ID, its time, a writer) cannot be stored, because it belongs to nobody. It is counted at its part (`unreadable_messages`), the log says how many, and System health
  shows them for 7 days. The delivery is kept, so the runbook (§7) can have it read again once the code knows the form.

- **P10** *(2026-12-31, FR-1566.)* The field `user_preferences`: for each item of `marketing_messages`, `stop` or `resume` with its time and one of the two addresses becomes `OffersChoice`. Anything else in it is nothing, and the
  delivery is not fully read. Applying it writes one row of `contact_consents` for `marketing`, source `channel_setting`, evidence `delivery:<id>`; the same choice again writes none. A stop of somebody we do not know makes the
  contact, without a conversation. `resume` counts only while marketing is stopped. It never ends a stop of everything.

## I — Who wrote (replaces 020 C2)

Under the lock of the number, as before. "Live" means not retired.

| | The WhatsApp ID is | The phone number is | Then |
|---|---|---|---|
| **I1** | known, contact A | missing, new, or A's | A. A new phone number is added to A |
| **I2** | known, contact A | live at another contact B | A. B's row is retired as `taken`, and the number is added to A |
| **I3** | new | live at B, **who has a WhatsApp ID of their own** | a **new** contact. B's row is retired as `taken` (D-CM-29) |
| | new | live at B, who has no WhatsApp ID | B. The ID is added |
| | new | missing or new | a new contact |
| | missing | live at B | B |

- **Late messages** (I2, I3): a phone number is not taken from somebody who wrote with it later than this message. The message was only late, and a reply to its writer must not go to the number's new owner.
- **I4 An announced change** (`system`, with the former and the new ID): if the former ID is live at A, it and A's phone numbers are retired as `changed`, and the new ID and number are added to A. If the new ID is
  already somebody's, nothing changes: contacts are never merged (020 N6), and the delivery is not fully read. An announcement about somebody we do not know, or a repeated one, changes nothing and is fully read. The announced phone
  number is taken from another holder, as in I2.
- **I5** A thread stays with the contact that has it, also when its address is retired (D-CM-51). A new contact always gets a thread of their own.
- **I6** `last_seen_at` of each address is the time of the last message that came with it. From this follows where a reply goes ([sending.md](sending.md) M2).
- **I7** Two deliveries that arrive at once give one contact, because of the lock (020 D-CM-16).

## S — Stop and start, for the organisation (replaces 020 Policy L2)

- **S1** The words, the comparison and the rows that are written are 020's (Policy K, amended on 2026-12-31: what a stop stops). What changes here is **who a row counts for.**
- **S2** Two contacts of one organisation are the same person if they share a WhatsApp ID that either has or had (`changed`), or a phone number that is live at both. A `taken` address joins nobody.
- **S3** `contact_consent_state` gives for a contact and a number:

  | Purpose | The answer |
  |---|---|
  | `service`, `utility` | the latest row of the same person, on any number of the organisation |
  | `marketing` | the latest row of this contact on this number; but `opt_out` if the same person said stop later, on any number |

- **S4** "Latest" is by the customer's own time, as in 020 FR-1228.
- **S5** `policy_v2` and CM-M3's pages read this function. Nothing else decides about a stop.
- **S6** The one confirmation of a stop (020 R2) is counted in the thread where the stop came. In every other thread it counts as already sent.

## W — News (replaces 022 C4)

- **W1** Changes of the fields `message_template_*`, `phone_number_*`, `account_*`, `business_*` and `template_category_update` become `AccountNews(account, about)`, with `about` = `connection` or `templates`.
- **W2** Applying one reopens the job's question for each open connection of that account to **the app that signed** (asking-meta Q5), if that connection has a token. It changes nothing else, and the delivery is fully read.
- **W3** It needs no number (022 F3). What the news says in detail is not used, so an unknown kind of news in a known field is treated the same.
- **W4** An unknown field is recognised as such: nothing happens, and the delivery is not fully read.

## F — Files

- **F1** Each file is a row of `message_attachments`, written with its message: ID, type, size, hash, name. Meta's hash is accepted as hex or Base64; another form counts as missing.
- **F2** The dispatcher hands out due files, `fetch_file(tenant_id, attachment_id)` on `channel_media`: `pending`, `not_before` over, not claimed in the last 15 minutes, **at most two of an organisation at a time**, the oldest
  first. A finished one hands out the next of its organisation at once.
- **F3** For each file: ask Meta by its ID for address, type, size and hash; check the server of the address (D-CM-58); fetch it in pieces into the media store, with at most the announced size, never more than 100 MB; compare
  the hash; store the key. The time limit is 60 seconds and one more for each MB, from the beginning. Our number is named in the question, so Meta gives nothing that was sent to another one. The hashes compared are the delivery's
  and the answer's. A file that ends before its announced size did not come.
- **F4** The access token goes only to `graph.facebook.com` and the servers on the list. An address in a delivery is never used (FR-1534).
- **F5** The result:

  | What happened | `download_state` | Again |
  |---|---|---|
  | stored | `stored` | — |
  | 7 days are over since the message arrived, or Meta has said six times that it does not have it, the last two in a row | `expired` | — |
  | too large, another hash than announced | `rejected` | — |
  | no answer, refused, too slow, no token, disk nearly full, an unknown server | stays `pending` | after 10 s, 30 s, 2 min, 10 min, 1 h, then every 6 h |

  *(Review, T1601)* A server that is not on the list gets nothing, and the file waits: Meta may have a new server, and the next version of the list knows it. System health says so at once, and the log names the server, never the rest
  of the address.
  Meta's "no such thing" (100) can also mean that our access has no right to it. So it counts only after the five short pauses, over an hour. A refusal because of our access asks about the connection at once (asking-meta Q5), and
  then F6 holds. The full disk is no try of the file: it is looked at again after 10 minutes.
- **F6** When a token is new, or an account is released, its waiting files are due at once (asking-meta B5). Files of a blocked connection, or one without a token, are not handed out.
- **F7** While less than 5 GB or 10 % of the disk are free, no file is fetched. Messages go on. System health says so.
- **F8** The type is what Meta says, and only a label. No file is opened, converted or looked into. The download is as in 021 R, with a name from `file_name` only after it was cleaned (CM-M3).
- **F9** `tidy_files`, once a day on the same queue, removes `.incoming-*` in `/media` that is older than a day (021 L1), and everything in the folders of `/uploads` that is older than two, what Livewire keeps there between choosing and sending included: a reply may wait a day before its file leaves (Send D3).
- **F10** Files of a suspended organisation are fetched, because Meta deletes them after 7 days.

## X — One organisation cannot stop the others (022 L7)

- **X1 Limit per app** (FR-1521). `channel_upkeep`, every 30 seconds, counts each app's stored deliveries and bytes of 24 hours. From 50,000 or 1 GB on, `over_since` is set, and the public service answers the app's addresses with 503 **before
  it reads the body**. Meta sends again for up to 7 days. Below the limit it is removed by the same count.
  *(Review, T1601)* All own apps of one organisation count together, so more apps bring no higher limit. A platform app counts alone.
- **X2** A count older than 5 minutes limits nobody (data-model §5).
- **X3 Large deliveries** (FR-1522). Of the four places (022 D5), one organisation holds at most two with all its own apps, and so does one platform app. The third gets 503.
- **X4** A super admin sees the app, its count and since when, on its page and in System health. The organisation sees a banner.
- **X5** The tests of 022 (`test_nobody_stops_the_others.py`) run with the real adapter and its largest bodies: 1,000 changes, the same person 1,000 times, deep and wrong content (FR-1520, FR-1523).

- **X6 Two at a time** (FR-1523, D-CM-66; replaces "at most 100 of each organisation" of 022 D6). A delivery of 1,000 messages takes 2 to 17 seconds, and those of one number wait for each other. The worker has four threads
  for all organisations, replies and moderation. So at most two parts of an organisation are handed out at a time, and who finishes one hands out the next. One that failed waits a minute for its next try and does not count
  meanwhile. *(Review, T1601)* The dispatcher takes turns between organisations, and not between apps.

## N — Never

- **N1** No message of one person in the contact of another. In doubt a new contact.
- **N2** No address, name or type from a delivery is used as a path, a server or a command.
- **N3** No news changes a state by itself.

## L — Limitations

- **L1** If the announcement of a changed number comes after the first message with the new ID, there are two contacts.
- **L2** Somebody who registers WhatsApp again with the same number may appear twice (EC-6).
- **L3** Between two counts of X1 an app can go over its limit by what nginx lets through in 30 seconds.
- **L4** Two numbers of one organisation in different business portfolios at Meta see different IDs for one person. If the phone number is hidden too, a stop on one is not known on the other.
- **L5** *(Changed 2026-12-31: P10.)* If an app does not subscribe `user_preferences`, a stop of offers in WhatsApp's own setting reaches us only as a refusal of the next offer (131050). Meta sends none, and we store no stop: that comes with CM-M8a.
- **L6** Two of `ai-worker`'s four threads, and two of `ai-media`'s six, can be one organisation's for a while. With two such organisations at once the others wait until one part, reply or file is done.
- **L7** A platform app over its limit is closed for all its organisations, because its deliveries come to one address. A super admin sees it (X4). Whoever has an own app is not touched.
- **L8** Meta can move a number to another business, and says so to nobody here. Until its former organisation disconnects it, the new one reads "already registered". Its list no longer has the number, so nothing is sent from it.
- **L9** Files that customers send share one disk. An organisation's part of it has no limit of its own, so one could fill it up to F7 for all. *(Accepted by the operator on 2026-12-31 for the pilot; a share for each organisation comes before Labbik.)*
