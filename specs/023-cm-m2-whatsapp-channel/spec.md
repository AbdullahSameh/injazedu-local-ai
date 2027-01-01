# Feature Specification: CM-M2 — WhatsApp, for real

**Feature Branch**: `cm-m2/whatsapp-channel` (suggested; the operator creates it)
**Created**: 2026-12-29
**Status**: Approved by the operator on 2026-12-29, with its nine points; the plan and the tasks on 2026-12-30. Being built in development.
**Input**: the operator, 2026-12-29: "let's start CM-M2". The sources are:
- the plan of record, `docs/plan/communication/omnichannel-communication-plan.md` §15 CM-M2 (E1–E16, A1–A12, O1–O4, "What CM-M2 finds in PF-M4b"), §6, §7;
- `docs/plan/platform/intelligence-platform-master-plan.md` §4.7, §4.8;
- `specs/020-cm-m1-messaging-core/`, `specs/021-pf-m4a-public-ingress/` and `specs/022-pf-m4b-channels-and-secrets/`, which this milestone extends;
- Meta's documentation, read on 2026-12-29 ([research.md](research.md) F129–F149).

## Overview

The messaging core works with a fake channel, and the Channels page stores accounts and secrets that nobody has checked. This milestone connects both to
WhatsApp:
- **Connect:** Meta itself says whether a token, an account and a number are right. A number can be registered, received from and sent from, by switches in the panel.
- **Receive:** text, images, voice messages, videos, documents and the other kinds become messages in a conversation. Files are fetched and stored.
- **Reply:** text, images, documents and approved templates, with "delivered" and "read". WhatsApp's rules are checked before each send.
- **Stay connected:** tokens are renewed by themselves, and a blocked account stops sending by itself and says why.

Agents see no conversations yet: the inbox is CM-M3. Until then a small test on the Channels page sends and shows the result.

## For your approval

| | What | Why it needs you | Where |
|---|---|---|---|
| **1** | **A new step: "Register this number".** Meta allows it only by a call, and our plan did not have it. You type a 6-digit PIN; it is used once and erased | Added scope. Without it the dedicated number cannot work. The test number does not need it | EC-1 |
| **2** | **A "Send a test message" form on the Channels page,** only to people who wrote to that number in the last 24 hours, or with a template | Added scope. Otherwise nothing can be tried before CM-M3 | EC-2 |
| **3** | **The first real try is in development,** with Meta's test number and a temporary public address for a few hours | Your computer is reachable from outside meanwhile, at the webhook service only, and the messages of your test phones pass through the tunnel's provider | EC-3 |
| **4** | **What Meta blocks stops by itself, and starts again by itself** when Meta says that it is fine. What a person paused stays paused | Sending can start again without a click | EC-4 |
| **5** | **Warnings appear only in the panel:** a red badge and a banner on Channels, and System health | The plan says "alerts". There is no email or Telegram for this today, and 017 allows no other email | EC-5 |
| **6** | **A known phone number with a new WhatsApp ID is a new contact,** unless WhatsApp announced the change | Today two people who had the same number one after the other would share one conversation. The cost: somebody who registers again may appear twice | EC-6 |
| **7** | **A stop counts for all numbers of the organisation** | Meta requires it: the request is to the business, not to a number. Today it holds for one number | EC-7 |
| **8** | **The button for a dedicated webhook address moves to PF-M9** | It is in the plan's E11. Only organisations on a shared app can use it, and there is none before PF-M9 | EC-8 |
| **9** | **One release, built and tried in three steps:** connect, receive, reply | The alternative is two releases, with one more deploy, and no use before CM-M3 | [research.md](research.md) §3.1 |

### What Meta requires, and what is our choice

| Limit | Whose |
|---|---|
| 24 hours for free replies; after that only approved templates | Meta |
| Marketing needs an agreement; a stop is respected by the whole business | Meta |
| Text up to 4,096 characters, captions up to 1,024; file kinds and sizes (FR-1537) | Meta |
| To one person: bursts of up to 45, then 1 message in 6 seconds | Meta. We wait instead of being refused |
| The number of people we may write to first in 24 hours (250 at the start) | Meta. We wait instead of being refused |
| Marketing pauses while Meta rates the number's quality as low | **Ours,** approved with 020 (P9) |
| Real app secrets enter production only after the drill has passed | **Ours** |
| The limits for each Meta app on what it may deliver (FR-1521, FR-1522) | **Ours,** so that one organisation cannot stop the others |

No rule beyond these is added for agents.

## Provenance: what this milestone changes, and what it keeps

- **New:** the WhatsApp adapter; the questions to Meta and their answers; registration; the switches for receiving and sending; file downloads; templates, quality and
  limits read from Meta; `policy_v2`; the renewal of tokens; the test message; the queue `channel_media`; revision `0022`.
- **Removed:** the super admin's button "Confirm", the field for a token's end date, and typing a number's ID.
- **Amended, each with a dated note, when it is built:**

  | Clause | It says | The note |
  |---|---|---|
  | 022 FR-1406, EC-4 | A super admin confirms an account, and what they add is confirmed at once | Only Meta's answer does (D-PF-165) |
  | 022 D-PF-159 | A number's ID is unique only within its organisation | Once Meta has confirmed it, in the whole system (D-PF-168) |
  | 022, the vault's rights | Only the panel may add a sealed value | The worker may too: an access token in the place of one, nothing else (D-PF-169) |
  | 022 FR-1423, D-PF-152 | The button for a dedicated address comes with CM-M2 | With PF-M9 |
  | 020 FR-1207, Core C2 | A person is found by any known address | A phone number does not join two WhatsApp IDs (EC-6) |
  | 020 FR-1228, Policy L2 | A stop holds for one account | For the organisation (EC-7) |
  | 020 FR-1222 | `policy_v1` | `policy_v2`; `policy_v1` stays as it is, for the decisions that name it |
  | 020 data-model, `message_templates` | A template belongs to a number | To a WhatsApp account (F151) |
  | Plan CM-M2-E1 | `app/providers/whatsapp_cloud` | `app/providers/channels/whatsapp_cloud`: check 6 allows Meta's address only there |

- **Kept exactly:** 200 only after the commit; the check of the signature; a message is stored once and a reply leaves at most once; an unknown outcome is never sent again;
  the panel never calls Meta (R-3); a confirmed account belongs to its organisation for ever; no secret and no message text in any log; retention, where nothing is purged;
  all of moderation, its figures and the bot.

## Clarifications

### Decided by the operator on 2026-12-29

- **The spec is approved,** with its nine points and the changes to earlier contracts. The plan and the tasks come next, still without code.

### Decided by the operator on 2026-12-31

- **What a stop stops (EC-14).** "Stop offers", the opt-out button of an offer, and WhatsApp's own setting stop marketing only. "Stop all" stops everything. An unclear "STOP" stops the offers at once,
  and we ask once whether everything is meant. A stop of offers never touches payment, order, sign-in or support messages.
- **No stop button is ever added to a template by us,** and no button that stops everything is offered. What a customer asks for is respected, however they say it.
- **A share of the disk for each organisation** comes before Labbik, not in this milestone.

### Engineering calls made while writing this spec

- **EC-1: registration is a step of a number.** The page asks for a 6-digit PIN: the existing one if the number has two-step verification, otherwise a new one. It is
  sealed for the worker, used once and erased. The page says to write it down, because we cannot show it again. Meta allows 10 tries in 72 hours, and the page counts them.
- **EC-2: the test message is a normal reply.** It takes the same way as every later one: the same rules, the same single sender, the same record in the conversation, under
  the name of the person who sent it. It stays after CM-M3, as the Test row of R-12.
- **EC-3: development first.** The test number's app gets the temporary address, and afterwards the production address. Only the webhook service is reachable through it, not
  the panel. Which tunnel is used is the operator's choice.
- **EC-4: two facts, not one.** "Paused by a person" and "blocked by Meta" are stored apart, and neither changes the other. Meta's news is only a reason to ask; its answer
  decides. This is because Meta sends no news when a restriction ends (F143). We ask when news arrives, when a call fails because of the access, after a new token, by hand, and every
  hour.
- **EC-5: who is told.** Members with `channels.manage` see the badge and the banner of their organisation. A super admin sees all of them under System health. When
  notifications are built, these warnings can use them.
- **EC-6: whose phone number it is.** WhatsApp gives each person an ID, and a new one when they change their number; then it announces the change. Announced: the new ID joins
  the same contact. Not announced: the phone number belongs to the new person from then on, and the old contact keeps its history without it. To show one person's messages to
  another is worse than a contact that appears twice.
- **EC-7: a stop for the organisation.** It covers every contact of the organisation with the same WhatsApp ID or phone number, on any of its numbers. A start does the same. An
  agreement to marketing stays for the number where it was given.
- **EC-8: no dedicated address now.** InjazEdu and Labbik each have an app of their own, so each has an address of its own already. The question which secret signs there (F142) is
  answered in PF-M9, before the first use.
- **EC-9: Meta's answer is shown before the account is locked.** The confirmation is for ever. So the page first shows what Meta says: the account's name, its ID and its
  numbers. A person then presses **Connect this account**. Without Meta's answer there is no such button, for a super admin neither.
- **EC-10: a wrong app secret is found by asking.** Meta answers the question about a token only if our app secret is right (F140). So the hourly question finds it directly. The
  warning of E9, by counting wrong signatures, stays as the second way.
- **EC-11: files are fetched for all kinds that Meta delivers,** up to Meta's 100 MB. They are only stored and downloaded, never opened by the server.
- **EC-12: an edited or deleted message.** Meta tells numbers like ours only that a customer edited something, without the new text, and says nothing about a deletion (F132). The
  conversation shows "The customer edited a message. WhatsApp does not send us the new text."
- **EC-13: messages from groups are not put into conversations.** They would appear as a private message of their writer. The delivery is kept and counted as not read.

- **EC-14: the question after an unclear stop** *(2026-12-31)*. One plain text, Arabic and English together, without buttons: «أوقفنا العروض. ستستمر الرسائل المهمة فقط، مثل الدفع والطلبات. لإيقاف كل الرسائل اكتب:
  إيقاف الكل» · "We have stopped the offers. Only important messages will continue, such as payments and orders. To stop all messages, write: stop all". The approved example said "courses"; it says
  "orders" so that it fits every organisation. The question and the scoped stop come together: without the question, a part of an unclear request would be ignored.

## User Scenarios & Testing *(mandatory)*

### User Story 1: connect a number, and know that it is right (P1)

An owner enters a token and a WhatsApp account ID, presses **Test connection**, sees what Meta says, connects the account, picks a number from Meta's list, registers it if needed,
and switches on receiving and sending.

**Why this priority**: Everything else needs it, and a wrong connection is permanent.

**Independent Test**: With the test number, go from an empty Channels page to a number whose steps are all done, without a server command.

**Acceptance Scenarios**:

1. **Given** a token, **When** Test connection is pressed, **Then** within 15 seconds the page says one of: valid, until when and for which accounts; of another app; without a
   needed right, and which; without access to this account; ended or revoked; the app secret is wrong; Meta did not answer.
2. **Given** a good answer, **When** the page shows the account's name, ID and numbers, **Then** "Connect this account" is offered, and says that it is for ever.
3. **Given** no good answer, **When** anyone tries to connect the account, a super admin included, **Then** the panel offers no way and the database refuses.
4. **Given** a connected account, **When** a number is added, **Then** it is picked from Meta's list, with its phone number, name and quality.
5. **Given** a number that is not registered, **When** a PIN is entered, **Then** it is registered, and the PIN is found nowhere afterwards. A wrong PIN says so, with the tries left.
6. **Given** an account that Meta has not confirmed, **When** somebody switches on receiving or sending, **Then** the database refuses.
7. **Given** a number that Meta confirmed for one organisation, **When** a second one tries to add it, **Then** it is refused, without saying who has it.

---

### User Story 2: customers' messages arrive (P1)

**Why this priority**: It is what the milestone is for, and the pilot depends on it.

**Independent Test**: Write to the test number with each kind of message, and compare with what is stored.

**Acceptance Scenarios**:

1. **Given** a receiving number, **When** a customer sends a text, an image, a voice message or a document, **Then** each is one message in their conversation, and its file is stored.
2. **Given** a customer without a visible phone number, **When** they write, **Then** they have a contact and a conversation, and can be answered.
3. **Given** a customer who changed their number and was announced by WhatsApp, **When** they write again, **Then** it is the same contact.
4. **Given** a phone number that now belongs to somebody else, **When** that person writes, **Then** they get their own contact, and nothing of the former holder is in it.
5. **Given** a kind of message that we do not know, **When** it arrives, **Then** the conversation shows that something came, and the delivery is kept.
6. **Given** an organisation whose app sends far more than its share, **When** others receive meanwhile, **Then** their messages are processed as usual.

---

### User Story 3: a reply reaches the customer, or says why not (P1)

**Why this priority**: The second half of a conversation.

**Independent Test**: The test message form, with the test phones.

**Acceptance Scenarios**:

1. **Given** a customer who wrote an hour ago, **When** a text, an image or a document is sent, **Then** it arrives, and the page shows sent, delivered and read.
2. **Given** a customer who wrote two days ago, **When** a free text is sent, **Then** it is refused before any call to Meta, with the sentence of P1.
3. **Given** the same customer, **When** an approved template with its values is sent, **Then** it arrives.
4. **Given** a paused template, a missing value, or a marketing template for another purpose, **When** it is sent, **Then** P2 or P3 refuses it before any call.
5. **Given** many messages to one person in a row, **When** Meta's pace is reached, **Then** the next ones wait and leave by themselves, in order.
6. **Given** a file of a kind or size that Meta does not take, **When** it is chosen, **Then** the form refuses it, and so does the sender, before any call.
7. **Given** a refusal by Meta, **When** it arrives, **Then** the page shows in plain words what happened and what to do.
8. **Given** a customer who said stop on one number, **When** another number of the same organisation wants to write first, **Then** it is refused.

---

### User Story 4: the connection looks after itself (P1)

**Why this priority**: Otherwise the first sign of a dead connection is a customer without an answer.

**Independent Test**: Revoke the test token, remove the app, and shorten a token's end in tests with a scripted Meta.

**Acceptance Scenarios**:

1. **Given** a token that Meta no longer accepts, **When** the next call fails, **Then** within a minute the account shows "Blocked by Meta", its replies are refused before any call, and
   the warnings are there.
2. **Given** that account, **When** a new valid token is entered, **Then** it sends again without another click, and files that waited are fetched.
3. **Given** a number that a person paused, **When** Meta reports the account as fine, **Then** it stays paused.
4. **Given** a 60-day token, **When** it has 20 days left, **Then** it is renewed, no reply fails, and the history shows it.
5. **Given** that Meta refuses the renewal, **When** 14 days are left, **Then** the former token is still used, and the warning appears.
6. **Given** the app removed at Meta, **When** the news arrives or the hourly question is asked, **Then** the account is no longer shown as connected.

---

### User Story 5: templates, quality and limits are visible (P2)

**Why this priority**: The rules use them from the first day; reading them on a page helps, but nobody waits for it.

**Independent Test**: Compare the page with Meta's own.

**Acceptance Scenarios**:

1. **Given** a connected account, **When** its page is opened, **Then** its templates are listed with language, category, state and the time they were read.
2. **Given** a template that Meta pauses, **When** the news arrives, **Then** it is refused from then on.
3. **Given** a number, **When** its page is opened, **Then** its quality, its limit and how much of it is used in 24 hours are shown.

### Edge Cases

- **Meta does not answer a test:** the last answer stays, with its time, and the page says that this try failed. Nothing is blocked because of it.
- **A question about an account is answered after its token was replaced:** the answer is dropped, and it is asked again.
- **A file is too old:** Meta keeps it for 7 days. After that the message shows "The file is no longer available."
- **A file differs from its announced hash, or is larger than allowed:** it is not stored, and the message says so.
- **The disk is nearly full:** files wait, messages do not. System health says so.
- **The upload of our file fails:** nothing was sent, and it is tried again like any refusal of that kind.
- **A reply waits because of a limit, and the 24 hours end meanwhile:** it is refused with P1. Nothing waits longer than 24 hours.
- **Several waiting replies to one person:** they keep their order; the first one holds the others.
- **A status arrives for a message that somebody sent with another tool on the same number:** kept, unmatched, as in 020.
- **A template is changed at Meta after it was used:** the old message still shows what was sent.
- **Two apps on one number while moving:** both deliver, one sends, and each message is stored once.
- **The news names an account that nobody has:** kept and counted, like any delivery without an owner.
- **The app requires a proof with each call** ("Require App Secret"): it works, because the proof is always sent.
- **Somebody comes from an advertisement:** the message is stored like any other. The ad is not shown yet; its delivery is kept, so that it can be read later.
- **A customer changes their number twice, or the announcement is lost:** the last known ID counts; without an announcement it is a new contact.

## Requirements *(mandatory)*

### Functional Requirements

**Connecting (E10, E13, E14; EC-9, EC-10)**
- **FR-1501** "Test connection" asks Meta about a token and answers with one of the results of story 1, scenario 1. It can be pressed again after 10 seconds.
- **FR-1502** The panel stores the question, and the worker asks Meta. No code of the panel can call Meta.
- **FR-1503** An account is confirmed only by a good answer of Meta to the organisation's own token: valid, of the app that the account is connected to, with the rights to manage and to
  message, and with this account and its numbers in reach. The database refuses every other way, for every login.
- **FR-1504** Before the confirmation the page shows the account's name, ID and numbers from Meta, and a person accepts them. If the answer is older than 15 minutes, it is asked again.
- **FR-1505** Numbers are chosen from Meta's list and cannot be typed. The page shows the phone number, the display name, the state and the quality from Meta.
- **FR-1506** A number that Meta confirmed exists once in the whole system.
- **FR-1507** The app is subscribed to an account when the account is connected, and the page shows whether Meta still lists it.
- **FR-1508** Each send names the WhatsApp account it belongs to (`messaging_account_id`).

**Registering (new; EC-1)**
- **FR-1509** A number that Meta reports as not registered offers "Register this number" with a 6-digit PIN.
- **FR-1510** The PIN is sealed for the worker, used for one call and erased, whatever the result. It appears in no answer, log or history.
- **FR-1511** The page shows how many of Meta's 10 tries in 72 hours are left, and refuses the eleventh.

**Switching on (E12)**
- **FR-1512** Receiving is switched per webhook address, sending per number, both on the Channels page. Both are off at the start and after the deploy.
- **FR-1513** The database allows receiving only for an app with a working secret, and routes only to accounts that Meta confirmed. It allows sending only for a number of such an account.
- **FR-1514** The steps of a number show what is done and what is missing: app secret, address, token, account, number, registration, receiving, sending.
- **FR-1515** Switching off works at once: a reply that was not handed to Meta yet is refused with P14.

**Protecting the others, before receiving is unlocked (022 L7)**
- **FR-1520** Reading a delivery of 1,000 changes takes less than half a second, and content of the wrong form is refused without an error in the service.
- **FR-1521** Each app has a limit on the deliveries kept in 24 hours, by number and by size (start: 50,000 and 1 GB). Above it the service answers 503, so that Meta sends again later, and a
  super admin is warned.
- **FR-1522** One app can hold at most two of the four places for large deliveries.
- **FR-1523** The tests that nobody stops the others pass with the real adapter's deliveries.

**Receiving (E1; EC-6, EC-7, EC-12, EC-13)**
- **FR-1524** Text, image, voice and audio, video, document, sticker, location, contact card, button answer, list answer and reaction become messages of their kind. A caption and a file's name
  are kept, and so is the message that was answered.
- **FR-1525** Every other kind becomes a message "This kind of message cannot be shown", and its delivery is not marked as fully read. Group messages become no message.
- **FR-1526** A person is known by their WhatsApp ID; the phone number is optional.
- **FR-1527** An announced change of number adds the new ID and number to the same contact. Without one, a phone number that arrives with another WhatsApp ID moves to a new contact.
- **FR-1528** Statuses are applied with their price data and errors, as in 020. "Played" counts as read.
- **FR-1529** News about templates, quality, limits and accounts are recognised, and lead to a question to Meta. They change nothing by themselves.
- **FR-1530** A stop or a start holds for every contact of the organisation with the same WhatsApp ID or phone number.

**What a stop stops (EC-14; 2026-12-31)**
- **FR-1563** "Stop offers", «إيقاف العروض» and their other forms stop marketing only. "Stop all", «إيقاف الكل» and «إيقاف الرسائل» stop everything.
- **FR-1564** An unclear stop ("STOP", «إيقاف», "unsubscribe") stops marketing at once and asks one question. "Stop all", or an unclear stop after the question, stops everything. Without an answer it stays as it is.
- **FR-1565** A pressed button with one of these labels counts like the written words. An unclear label on a marketing template means marketing, and nothing is asked.
- **FR-1566** Offers that somebody switches off or on in WhatsApp itself are stored as a stop or an agreement to marketing, also for somebody who never wrote to us.

**Files (E3; EC-11)**
- **FR-1531** Each incoming file is fetched by its ID, checked against its size and hash, and stored in its organisation's part of the media store.
- **FR-1532** Files have their own queue and process. A slow or large file delays neither messages nor replies nor moderation, and each organisation has at most two at a time.
- **FR-1533** A failed download is tried again for up to 7 days, with growing pauses, and also after a new token. Then it is marked as no longer available.
- **FR-1534** The access token is sent only to Meta's own servers. An address in a delivery is never called.
- **FR-1535** Media files and all new columns with personal data are registered with the retention engine. Nothing is purged. Temporary files older than a day are removed.

**Sending (E2, E5)**
- **FR-1536** A reply can be a text, an image or a document with an optional caption, or a template with its values. It can answer a certain message.
- **FR-1537** Allowed files: JPEG and PNG up to 5 MB; PDF, Word, Excel, PowerPoint and plain text up to 100 MB. The form and the sender both check it, the sender by the file's content too.
- **FR-1538** A file is uploaded first, in a step of its own with its own time limit. A failed upload proves that nothing was sent.
- **FR-1539** Each send carries our own reference, so that a status can settle an unknown outcome.
- **FR-1540** The reply goes to the phone number if the customer's latest message came with one, and otherwise to the WhatsApp ID.
- **FR-1541** Every error of Meta's current list has one meaning of these, and an unknown code is shown with its number:

  | Meaning | What happens |
  |---|---|
  | Access: token, rights, app | The account is asked about at once and blocked if Meta confirms it. The reply is refused with the reason |
  | The account or number is restricted | The same |
  | Too fast, or the limit is reached | It waits and leaves later |
  | A temporary fault that says "refused" | Tried again, at most five times |
  | No answer, an unreadable answer, "unknown error" | Unknown. Never sent again |
  | This person cannot be reached, or stopped marketing | Refused, with the reason |
  | The 24 hours are over | Refused, with P1's sentence |
  | Template or content | Refused, with what to correct |
  | Payment | Refused; the account shows that Meta wants a payment method |

- **FR-1542** An answer is "refused" only if Meta says so. Anything else is unknown (020 FR-1215, FR-1216).
- **FR-1543** The test message: a recipient from those who wrote to this number in the last 24 hours, or a template to any contact of the number; a text, a file or a template; the result with its
  states. It shows names, and no text of a customer.

**The rules (E6)**
- **FR-1544** `policy_v2` is `policy_v1` with P2, P3, P6, P7, P8 and P9, in the words approved in 020. The same facts always give the same answer.
- **FR-1545** "Wait" is a real answer: the reply stays, says why, and is asked about again. It does not count as a try. After 24 hours it is refused with the rule's sentence.
- **FR-1546** P7 and, where Meta's numbers are not known, P6 and P8 follow Meta's answer. P14 also refuses what Meta blocks.

**Templates, quality and limits (E4)**
- **FR-1547** Templates are read from Meta every hour, at news, and by a button. They cannot be created or changed here. A changed template is a new version, and sent messages keep theirs.
- **FR-1548** Quality, limit and state of each number are read every hour and at news, and shown with their time.

**Staying connected (E9, E15, E16; EC-4, EC-5)**
- **FR-1549** "Blocked by Meta" is set and removed only by Meta's answer, "paused" only by a person. Sending needs both to be clear. Receiving continues while an account is blocked.
- **FR-1550** An invalid token, a missing right, a removed app, and a deleted, disabled or restricted account block within a minute of the failed call or the news, and within about an hour without
  either.
- **FR-1551** The warnings of EC-5 appear for: a blocked account; a wrong app secret; a token that ends within 14 days; an app over its limit; and an address with at least 10 wrong signatures and no valid
  delivery in an hour, if it had a valid one in the 24 hours before. The numbers are in one place, and CM-M4 sets them by real traffic. Deliveries that cannot be read count beside them.
- **FR-1552** No token, app secret, PIN, phone number, name, text or address of a call to Meta reaches a log, an error or the history.
- **FR-1553** A token that ends is renewed from 20 days before its end, once a day until it works. The new one is tested before it takes the place of the former.
- **FR-1554** The end date comes from Meta. A token without an end is shown as such and is not renewed.
- **FR-1555** The worker may store a sealed value only for an access token, in the place of one that is in use, for the same organisation and app. The database refuses everything else.
- **FR-1556** Each renewal, block and release is in the organisation's history, in the name of the system.

**Access and compatibility**
- **FR-1557** Everything here needs `channels.manage` in the open organisation, and the feature "Channels". A super admin has the same, and no more.
- **FR-1558** Every act of a person here is in the history, without values.
- **FR-1559** The adapter is tested with the documented examples of every kind and error, and with a scripted Meta. No automatic test calls Meta.
- **FR-1560** Revision `0022` can be undone while no account is confirmed by Meta and no message exists. Otherwise the way back is to switch off receiving and sending.
- **FR-1561** Moderation, its figures, the bot, labelling and the existing pages do not change, and neither does their number of queries.
- **FR-1562** Every new text is in English and Arabic.

*(FR-1516 to FR-1519 are not used.)*

### The number's page, in text

```text
Channels › +966 5•• ••• 123  "InjazEdu"                    [Test connection]  [Pause]

  ✓ App secret          ✓ Webhook address     ✓ Access token (renews by itself, ends 27 Feb)
  ✓ Account connected   ✓ Number              ✓ Registered
  Receiving  [ on ]     Sending  [ on ]

  Meta says (12 min ago):  Connected · Quality high · Limit 250 people a day, 3 used
  Last 24 hours:           14 messages in (9 text, 3 images, 2 documents) · 5 files stored · 6 replies

  Send a test message
    To        [ Sara A. — wrote 20 minutes ago    v ]
    Message   ( ) Text   ( ) Image or document   ( ) Template
    [ Send ]          Sent 14:02:10 → Delivered 14:02:12 → Read 14:03:40
```

### Controls (R-12)

| | In the panel | Left out, and why |
|---|---|---|
| **Switch** | Receiving per address; sending per number; pause; the feature "Channels" | — |
| **Settings** | Token, account, numbers, registration | The limits per app and the Graph version are fixed in the code: a wrong value would lose messages |
| **Status** | Steps, Meta's last answer, quality, limit, token end, templates, warnings; System health | — |
| **Test** | Test connection; the test message | — |
| **Access** | `channels.manage` | — |
| **History** | The organisation's history, with the system's own acts | — |
| **Stops** | The customer's own words, and why a message was not sent | The words and the question are the same for every organisation, and there is no switch: a stop is an obligation. An organisation's own words: with CM-M8a |

### Key Entities

- **Question to Meta:** what was asked, by whom or by which job, the answer as a code, and when.
- **State at Meta:** per account and number, what Meta last said. Apart from what a person switched.
- **Template:** one version of a template of a WhatsApp account, in one language.
- **Attachment:** a file of a message, with its state from waiting to stored or no longer available.
- **Decision:** as in 020, with "wait" as a new answer in use.

## Success Criteria *(mandatory)*

- **SC-1501** Every documented kind of message, status, news and error has a passing test (A1).
- **SC-1502** On the test number, with evidence: text, image, voice and document arrive; a text, an image and a document leave; a template outside the 24 hours; delivered and read; one failure in plain
  words (A2).
- **SC-1503** 95 % of at least 30 files are stored within 60 seconds of their delivery (A3).
- **SC-1504** A customer without a phone number has a contact and a conversation, and gets an answer (A4).
- **SC-1505** A free text after the 24 hours, a file that is not allowed, and a reply from a blocked account cause no call to Meta (A5, A7, A11).
- **SC-1506** After a token is revoked, its account is blocked and the warnings appear within 1 minute of the next call. After a new token, it sends again without another click (A6).
- **SC-1507** The warning about signatures appears with a wrong app secret, and does not with strangers' calls beside normal deliveries (A8).
- **SC-1508** Test connection tells the results of FR-1501 apart (A9).
- **SC-1509** No login and no role can confirm an account without Meta's answer, or take a number that Meta confirmed for another organisation (A10).
- **SC-1510** A token near its end is renewed without a person and without a failed reply. The worker cannot store an app secret, or a token for another organisation or app (A12).
- **SC-1511** With one app at its limit, the messages of another are processed within 15 seconds.
- **SC-1512** Two people who had the same phone number one after the other never share a contact or a conversation.
- **SC-1513** After a stop on one number, no other number of the organisation can write first.
- **SC-1514** Planted tokens, secrets, PINs, names, numbers and texts are found in no log line, error or history entry.
- **SC-1515** On the test number, a delivery is processed within 5 seconds as a rule and 15 at most, and a reply leaves within the same time (020 EC-6).
- **SC-1516** Moderation's figures and the queries of existing pages are the same before and after.
- **SC-1517** After a stop of offers, in each of its four ways, a utility template and an agent's answer still leave, and a marketing template does not. After an unclear stop there is one question, however often its delivery is repeated.

## Assumptions

- The test number and an app of InjazEdu exist (CM-M0-A1), and at least one approved template.
- What Meta does not state is tried with the test number, and the result is written down (research.md §5): sending to a WhatsApp ID, and the form of a template with an image.
- InjazEdu stays the only real organisation until PF-M5.

## Dependencies

- PF-M4b, merged on 2026-12-29. Its revision `0021` must be live in production before this milestone is deployed.
- **The drill of PF-M4b must pass before a real app secret is entered in production,** and so before real messages arrive there. Writing, testing and deploying CM-M2 do not wait for it. *It passed on 2026-12-31.*
- For the operator: O1 test recipients; O2 the address, the verify token and the fields at Meta; O3 app secret and token in the panel; O4 the end-to-end checklist. Each for development, and later for
  production.
- After it: CM-M3 (the inbox), PF-M6a, CM-M4 (the pilot).

**Way back:** switch off receiving and sending; remove the fields at Meta. The data stays.

## Out of Scope

- The inbox, quick replies, and downloading a file in the panel (CM-M3).
- Buttons and lists, audio and video as replies, and read receipts to customers (CM-M7).
- Creating templates here, broadcasts (CM-M8a), automatic messages other than the question of EC-14, one-time passwords (CM-M9), AI.
- A dedicated webhook address and Embedded Signup (PF-M9).
- Groups, calls, the WhatsApp Business app beside our system ("Coexistence"), orders and payments.
- Any purge or erasure (PF-M6a). Merging contacts by hand.
