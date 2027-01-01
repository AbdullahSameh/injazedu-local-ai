# Feature Specification: CM-M3 — The unified inbox

**Feature Branch**: `cm-m3/unified-inbox` (created on 2026-12-31 from `cm-m2/whatsapp-channel`, which is not merged yet)
**Created**: 2026-12-31
**Status**: Approved by the operator on 2026-12-31, with its seven points. [The plan](plan.md) and [the tasks](tasks.md) were approved the same day, to be built [group by group](tasks.md). The state of the work stands in the tasks.
**Input**: the operator, 2026-12-31: "Start CM-M3, Unified Inbox". The sources are:
- the plan of record, `docs/plan/communication/omnichannel-communication-plan.md` §8 and §15 CM-M3 (E1–E9, A1–A8, O1–O2, "What CM-M3 finds in CM-M2"), OCD-20…OCD-22;
- `docs/plan/platform/multi-tenant-architecture.md` §7.2 (who may do what) and §10.1 row 7a (marked documents); master plan §4.9 and ISS-19, ISS-20, ISS-30;
- `specs/020-cm-m1-messaging-core/`, `specs/021-pf-m4a-public-ingress/contracts/media-store.md` and `specs/023-cm-m2-whatsapp-channel/`, which this milestone shows on a screen;
- the code, read on 2026-12-31 ([research.md](research.md) F166–F178).

## Overview

WhatsApp messages arrive, are stored, and can be answered since CM-M2, but nobody can read them. This milestone gives a team one page for that:
- **See** who wrote, who waits longest, and what is new for me.
- **Answer** with a text, a picture, a document or an approved template, and see what became of it.
- **Work together:** one person has a conversation at a time; it can be handed over; colleagues leave notes for each other.
- **Keep order:** open, pending, resolved; labels; ready-made answers.
- **Respect the customer:** what they stopped is shown, and their documents can be closed to most of the team.

It makes no new call to Meta. Every reply takes the way that CM-M2 built, with the same rules and the same single sender.

**For any organisation.** Nothing in it is made for one branch. The same page serves, for example:

| | Training | Shop | Clinic |
|---|---|---|---|
| Labels | Sign-in, Payment | Order, Return | Appointment, Results |
| A quick reply | "Which email did you register with?" | "Please send us the order number." | "Please bring your card." |
| A marked document | A payment receipt | A payment receipt | An identity card |

## Approved by the operator on 2026-12-31

| | What | Why it needs you | Where |
|---|---|---|---|
| **1** | **One page in three parts:** the list, the conversation, and who the customer is. On a phone one part at a time | The plan draws a list and a conversation as two pages. With one page nobody loses the list while answering | the sketch below, EC-1 |
| **2** | **Your first reply takes the conversation.** A colleague who was typing at the same moment is told, and keeps their text | The plan has a separate button "Take". With the button alone two people can answer the same customer | EC-2 |
| **3** | **Pictures are shown and voice messages are played in the page.** Everything else is still only downloaded | Since PF-M4a no file of a customer is ever shown in the panel. An agent who must download every voice message will not work with this | EC-3 |
| **4** | **Two small additions: cancel a reply that still waits, and answer a certain message** | Added scope. A reply can wait for hours (CM-M2), and today nobody can take it back. Answering a certain message works already, without a button | EC-4 |
| **5** | **Finding a customer by name or phone number comes now.** Searching in what was written stays in CM-M7 | The plan has all searching in CM-M7. Without this one, an agent cannot find a customer who calls | EC-5 |
| **6** | **Six permissions.** The role Agent gets "see" and "reply" in every organisation; Owner and Admin get all; Telegram moderators get nothing | Who sees customers' phone numbers and messages from the first day | [Access](#who-may-do-what) |
| **7** | **The test with ten agents runs on the real server too,** once, in a quiet hour after the deploy, with a temporary panel and a temporary database | It touches the production server. Only there the number means something; a Mac is much faster | EC-6 |

**Point 7 was taken back by the operator on 2027-01-01:** the test runs in development only. After the deploy there is a short look at the server, and the pilot is watched (SC-1608, [quickstart](quickstart.md) §4).

### What Meta requires, and what is our choice

| Limit an agent meets | Whose |
|---|---|
| 24 hours for free replies, then only approved templates | Meta |
| After "stop everything": a reply only once the customer writes again. Offers need an agreement | Meta |
| Kinds and sizes of files; 4,096 characters | Meta |
| Only the person who has a conversation answers in it | **Ours,** approved on 2026-12-10. An organisation can lift it: one tick in the role ("Assign to others") |
| A marked document opens only for some | **Ours,** approved on 2026-12-10 |
| A note cannot be changed or deleted | **Ours** (EC-9) |

No approval step and no consent step is added for agents.

### The page, in text

```text
 INBOX (3)                                                                          InjazEdu ▾   العربية
┌ Find a name or number      ⌕ ┬──────────────────────────────────────────────┬─────────────────────────────┐
│ Mine 2 │ Unassigned 5 │ All   │ Contact A            [Assign ▾] [Pending] [Resolve] │ Contact A                   │
│ Open ▾   All labels ▾        ├──────────────────────────────────────────────┤ +966 5• ••• ••••   [copy]   │
├──────────────────────────────┤ ─────── Resolved by Sara, 3 December ─────── │ Wrote to: InjazEdu          │
│ ● Contact A     waits 12 min │ عندي مشكلة في الدخول                  10:02  │ Customer since 3 December   │
│   عندي مشكلة في الدخول…       │ [picture]                             10:02  │                             │
│   Sign-in                    │ ▶ voice message 0:14                  10:03  │ Labels                      │
│ ○ Contact B     waits 5 min  │ · Sara took the conversation ·               │ Sign-in ×   + add           │
│   "When do you open?"        │        أهلاً، ما البريد المسجّل؟  10:05 ✓✓ Read │                             │
│ ⚠ Contact D     not confirmed│ ┌ Note · Sara ─ only your team sees this ┐   │ Offers stopped              │
│   You: "Your order is…"      │ │ The account looks fine                 │   │ 2 December, by the customer │
│ ○ Contact C     answered     │ └────────────────────────────────────────┘   │ [Record a stop ▾]           │
│   "Thanks!"                  ├──────────────────────────────────────────────┤                             │
│                              │ (•) Reply  ( ) Note        23 h 41 min left  │ 2 earlier conversations     │
│            Show more         │ [ Write a reply…                ] 📎 ⚡ [Send] │                             │
└──────────────────────────────┴──────────────────────────────────────────────┴─────────────────────────────┘
 After the 24 hours the text field gives way to:   [ Choose a template ▾ ]   "The customer wrote more than 24 hours ago."
```

## Provenance: what this milestone changes, and what it keeps

- **New:** the page Inbox, the pages Quick replies and Labels, the feature "Inbox", six permissions, each person's own reading position, marks on documents and their class of retention,
  cancelling a waiting reply; revision `0023`.
- **Not new, and not built again:** the plan's pages for accounts and templates (E1). They exist since CM-M2, under Channels.
- **Amended, each with a dated note, when it is built:**

  | Clause | It says | The note |
  |---|---|---|
  | 021 media-store R2–R4, N4, EC-4 | Nobody may download a file; a file is never shown in a page | Whoever sees the inbox may. Pictures, voice messages and videos are shown (EC-3) |
  | 023 sending U1 | Only who manages channels may upload a file | Also who may reply. Otherwise no agent could send a picture (F166) |
  | 020 `take_conversation` | Refused if somebody has it | Not if that person has left or may no longer reply (F168) |
  | 020 data-model, `outbound_messages` | "`cancelled` has no way in yet" | Cancel, as long as nobody has begun to send it |
  | Multi-tenant §7.2 | Owner, admin, agent | The same table, as permissions that an organisation gives to its roles |
  | Plan CM-M3-E6 | An nginx zone for `/inbox` | Every page of the panel refreshes through one address, so it cannot be told apart there. The question "anything new?" gets an address of its own (F169) |
  | Plan §8.1 | A filter "Waiting > 15 min" | Left out: the longest waiting stand at the top anyway |
  | Plan CM-M7-E3 | Search comes with CM-M7 | By name and number now (approval 5) |

- **Kept exactly:** one way to write (`enqueue_outbound`) and one sender; `policy_v2` and the words of stops; "not confirmed" is never sent again; the panel never calls Meta or a model (R-3); every change of a
  conversation is an SQL function; no text, name or number in a log; nothing is purged; Channels with its test message; all of moderation, its figures, labelling and the bot.

## Clarifications

### Decided by the operator on 2026-12-31

- The spec is approved with its seven points, unchanged.
- The plan and the tasks are approved, with five details: the state "Pending customer" (D-CM-106), a resolved conversation has nobody (D-CM-100), how a stop is taken back (D-CM-104), the panel can only cancel a waiting reply
  (D-CM-98), and 8 uploads from one address, 10 in all (D-CM-109).
- It is built in groups of tasks, one after the other, so that a session's limit never ends it in the middle.

### Decided by the operator earlier

- Everybody who sees the inbox sees phone numbers (2026-12-10). Hiding them with a recorded reveal comes with CM-M7.
- "New for me" is each person's own; the customer never learns that a message was read (2026-12-10, OCD-21).
- Identity documents and payment receipts are marked by people, never by a model. How long they are kept stays open (OCD-22, G21).
- What a person stopped is shown, and an agent can record it (2026-12-31, E9).
- No restriction beyond Meta and the law without a reason; every feature has its controls in the panel (R-12); nothing for one branch only.

### Engineering calls made while writing this spec

- **EC-1: one page.** The list keeps its place, filters and scroll while conversations are opened beside it. Each conversation has its own address, so it can be sent to a colleague.
- **EC-2: a reply takes.** Replying in a conversation that nobody has makes it yours, in the same step as the reply. "Take" stays for reading into something first. A person who may assign can answer in a
  colleague's conversation; it stays the colleague's. Notes, labels and states never take a conversation.
- **EC-3: what a page may show.** Only pictures (JPEG, PNG, WebP), voice and audio, and MP4 video, and only if the file's first bytes say the same as its type. A browser cannot run anything out of these. SVG, HTML,
  PDF and everything else stay downloads. Opened by its address, every file is still a download.
- **EC-4: cancel means "not begun".** A reply can be cancelled while it waits. Once somebody has begun to send it, the page says so and nothing is cancelled.
- **EC-5: finding.** A part of the name, or at least four digits of the number, however it is written: with spaces, with `+966` or `05`, in Arabic digits.
- **EC-6: ten agents.** The same script runs in development first, with the production image and its four threads. On the server it gets its own container and a database that it creates and drops, with invented customers, like
  the drill of PF-M4a, and stops by itself at fixed limits. Production's data and panel are not touched.
  **Amended (operator, 2027-01-01): in development only.** The server gets no drill.
- **EC-7: "waits".** A customer waits since their first message that no person has answered. A reply that is on its way or sent ends the waiting; one that was refused does not; a greeting or our question after a stop does not
  either. A reaction starts none. Only open conversations wait.
- **EC-8: the first tab.** "All" for who may assign, "Mine" for everybody else. Roles have free names, so the page asks for the permission and not for the role.
- **EC-9: a note stays as it was written.** Others may have acted on it. Erasing on a customer's request comes with PF-M6a.
- **EC-10: the whole history with a customer in one column.** Earlier conversations on the same number are loaded above the current one, with a line between them. They are not a separate page.
- **EC-11: Enter starts a new line; Ctrl or ⌘ with Enter sends.** WhatsApp gives a business no way to take a message back.
- **EC-12: a customer with two entries.** WhatsApp gives a new ID to somebody who registers again (023 EC-6). The page says that another customer had the same phone number, with a link, and that it may be a different
  person. Nothing is joined.
- **EC-13: taking a stop back** needs its own permission and names the customer's message in which they asked for it. The reason may be a mistake of a colleague; then the message that was misread is named.
- **EC-14: the inbox is in the menu of InjazEdu from the deploy on.** It is empty there until a number is connected.

## User Scenarios & Testing *(mandatory)*

### User Story 1: read and answer a customer (P1)

An agent opens the inbox, sees who waits longest, opens that conversation, reads it, answers, and resolves it.

**Why this priority**: It is what the inbox is for.

**Independent Test**: With one number and one customer, take a message from "new" to "resolved" without another page.

**Acceptance Scenarios**:

1. **Given** three open conversations, **When** the inbox opens, **Then** the one that waits longest is at the top, with the customer's name, the beginning of their last message and how long they wait.
2. **Given** an open conversation, **When** the customer writes again, **Then** the message appears by itself, and what the agent is typing stays as it is.
3. **Given** a text, **When** Send is pressed twice, **Then** the customer gets it once, and the page shows it at once as "Waiting to be sent", then Sent, Delivered, Read.
4. **Given** a message arrived that the page does not show yet, **When** Resolve is pressed, **Then** the page shows it first, and nothing is resolved.
5. **Given** a resolved conversation, **When** the agent writes in it, **Then** it is open again in their name. If the customer has a newer open conversation, the page leads there and keeps the text.
6. **Given** a pending or recently resolved conversation, **When** the customer writes, **Then** it is open again and waits (020 EC-5).
7. **Given** a phone 390 points wide, in Arabic, **When** the same is done, **Then** every step works with one part at a time.

### User Story 2: two agents, one inbox (P1)

**Why this priority**: Two answers to one customer, or none, is the first thing that goes wrong in a team.

**Independent Test**: Two accounts with the role Agent and one with the role Admin, on the same conversations.

**Acceptance Scenarios**:

1. **Given** a conversation that nobody has, **When** two agents send at the same moment, **Then** one reply is stored and takes the conversation. The other agent reads who has it, and keeps their text.
2. **Given** a conversation of a colleague, **When** an agent opens it, **Then** they can read it, but cannot reply, note, label or change its state. The page says who has it.
3. **Given** the permission to assign, **When** somebody hands it over or takes it from a person, **Then** both see the change without loading the page again.
4. **Given** the person who has a conversation leaves the organisation or loses the right to reply, **When** a colleague looks at Unassigned, **Then** it is there and can be taken.
5. **Given** agent A has read a message, **When** agent B looks, **Then** it is still new for B.
6. **Given** an address of another organisation's conversation, file, label or quick reply, **When** it is opened or acted on, **Then** the answer is "not found".

### User Story 3: know what became of a reply (P1)

**Why this priority**: WhatsApp refuses, delays and loses messages, and an agent who does not know writes again or not at all.

**Independent Test**: With the scripted Meta of 023, bring one reply into each state and read the page.

**Acceptance Scenarios**:

1. **Given** the 24 hours end while the page is open, **When** they are over, **Then** the text field gives way to the templates by itself, and a text that was typed is not lost.
2. **Given** a template with values and a picture, **When** it is chosen, **Then** the page shows its text with the values where they will stand, and sends only when nothing is missing.
3. **Given** a refused reply, **When** the agent looks, **Then** they read why in everyday words, and can take the text into the field again.
4. **Given** a reply that is "not confirmed", **When** the agent looks, **Then** the page offers no way to send it again.
5. **Given** a reply that waits for a rule, **When** the agent looks, **Then** they read what it waits for, and can cancel it. The next ones of the conversation then leave.
6. **Given** sending is switched off, the number is blocked, or the customer stopped everything, **When** the conversation opens, **Then** the reason stands where one would write, before anybody types.

### User Story 4: pictures, voice messages and documents (P2)

**Independent Test**: Send one file of each kind from a phone, and one picture and one PDF back.

**Acceptance Scenarios**:

1. **Given** a picture, a voice message and a PDF, **When** the conversation opens, **Then** the picture is seen, the voice message plays, and the PDF downloads under a cleaned name.
2. **Given** a file called `.jpg` that is something else, **When** the conversation opens, **Then** it is not shown, only offered as a download.
3. **Given** a file that is not fetched yet, is gone, or was rejected, **When** the conversation opens, **Then** the page says which, in words.
4. **Given** a picture of an identity card, **When** an agent marks it, **Then** it disappears behind a placeholder for everybody at once. Only the person who has the conversation and who holds the permission can open it, and each opening
   is in the history.
5. **Given** a marked document, **When** an agent tries to clear the mark, or to open it by its address without the right, **Then** both are refused.
6. **Given** a file that WhatsApp does not take, **When** it is chosen, **Then** the page says so before anything is sent.
7. **Given** a customer sends 30 pictures at once, **When** two agents open the conversation, **Then** the page of a third agent stays as quick as before.

### User Story 5: what a customer stopped (P2)

**Independent Test**: One customer who wrote "stop offers", one for whom an agent records it.

**Acceptance Scenarios**:

1. **Given** a customer who stopped offers, **When** any of their conversations opens, on any number, **Then** the page says "Offers stopped", since when, and whether the customer or a colleague did it.
2. **Given** a sentence like "please don't send me ads", **When** an agent records it on that message, **Then** it counts from the time of the message, for the whole organisation.
3. **Given** a stop that was recorded by mistake, **When** somebody with the permission takes it back, **Then** the history shows both, with names.

### User Story 6: notes, labels and quick replies (P2)

**Independent Test**: An Admin makes one label and one quick reply; an Agent uses both and leaves a note.

**Acceptance Scenarios**:

1. **Given** the field stands on Note, **When** something is written and stored, **Then** it looks different from a message, and no way leads from there to the customer.
2. **Given** a quick reply, **When** it is chosen, **Then** its text stands in the field and can be changed before it is sent.
3. **Given** a label in use, **When** an Admin archives it, **Then** it stays on its conversations and cannot be put on new ones.
4. **Given** a label, **When** it is chosen above the list, **Then** only its conversations are shown.

### User Story 7: nothing is forgotten (P2)

**Independent Test**: Two agents, five customers, one of them silent since yesterday.

**Acceptance Scenarios**:

1. **Given** an agent works on another page of the panel, **When** they look at the menu, **Then** Inbox shows how many conversations have something new for them, among theirs and those that nobody has.
2. **Given** the inbox is in another tab of the browser, **When** something new arrives, **Then** the tab's title shows the number.
3. **Given** a customer who calls, **When** the agent types four digits of the number or a part of the name, **Then** the customer is found, also in resolved conversations.

### Edge Cases

- **A customer without a phone number** (023 FR-1529): the page shows the name, or "Customer 812", and that WhatsApp gave no number.
- **A customer without a name:** the phone number stands in its place.
- **An empty name, one of 200 characters, or one with invisible characters** breaks no line and turns no letters around.
- **Text from strangers** is text. Nothing in it is run. A web address is a link that shows its whole address, opens elsewhere, and does not tell where it was opened. No preview is fetched.
- **The connection breaks:** the page says that it is not up to date, keeps the typed text, and catches up by itself.
- **The person is signed out or loses the permission** while typing: the next step is refused, and the text can still be copied.
- **An inbox that stays open** keeps its person signed in, like the pages that refresh today. While its tab is hidden it asks seldom.
- **A suspended organisation:** nothing can be sent, and the page says so.
- **The number was disconnected or its account blocked:** conversations stay readable.
- **Two numbers of one organisation:** one customer has one conversation on each. The list shows which number, once there is more than one.
- **A message that WhatsApp does not hand over** or that was edited: the words of 023 Panel W6.
- **A super admin** sees the inbox of every organisation they open, and the opening is in the history, as everywhere (017 D8).

## Requirements *(mandatory)*

### Functional Requirements

**The page**
- **FR-1601** The menu has a group "Inbox" with the pages Inbox, Quick replies and Labels. The feature "Inbox" can be switched per organisation and for the whole system. It is on for InjazEdu from the start, and off for others.
- **FR-1602** The page has three parts: the list, the conversation, the customer. On a narrow screen one is shown at a time, with a way back. A conversation has its own address.
- **FR-1603** The list has the tabs Mine, Unassigned and All, each with its number, and filters for the state (Open at first; Pending; Resolved), a label, and the number once there is more than one.
- **FR-1604** Open conversations: those that wait first, the longest waiting at the top; then the others, the latest first. Pending and resolved ones: the latest first. 30 at a time, then "Show more".
- **FR-1605** A row shows the name, the beginning of the last message or its kind, who has the conversation, how long the customer waits, the labels, the mark for new messages, and a sign if the last reply was refused, is not
  confirmed, or waits.
- **FR-1606** "Waits since" follows EC-7 and is defined once, in the database.
- **FR-1607** A conversation is new for a person while it has a customer's message after the last one that they were shown. Being shown means: the conversation is open and the tab is visible. A reaction counts as no message. Resolved
  ones carry no mark. Nothing about it goes to the customer.
- **FR-1608** The menu shows how many open conversations are new for the person, among theirs and those that nobody has. The title of the inbox's tab shows the same number.
- **FR-1609** A customer is found by name or phone number (EC-5), in every state.
- **FR-1610** A new message is on the open conversation within 5 seconds after it was stored, and in the list within 15. A refresh never changes what was typed or chosen, the place in the text, or an open form.

**The conversation**
- **FR-1611** One column, in the order of time: messages of the customer, replies with their author, messages that the system wrote (named as such), notes, and what happened (taken, assigned, opened, resolved, labelled, stopped).
- **FR-1612** Earlier conversations of the same customer on the same number can be loaded above, up to the first one.
- **FR-1613** Every kind that CM-M2 stores has a form: text; picture; voice and audio; video; document; sticker; place, with a link to a map; contact cards; a pressed button; a reaction, on its message; a template, with the text that
  was sent; and the words of 023 Panel W6 for the rest. A message that answers another one shows which.
- **FR-1614** Each text decides for itself whether it runs from right to left. Names, file names and numbers are kept apart from the text around them.
- **FR-1615** The part "customer" shows the name, the phone number with a way to copy it, which number they wrote to, since when they are known, labels, stops, how many earlier conversations there are, and EC-12's hint.
- **FR-1616** Everybody who sees the inbox sees phone numbers.

**Working together**
- **FR-1617** Take makes a free conversation mine. A first reply does the same, in the step that stores the reply (EC-2). If somebody else was faster, nothing is stored, and the page says who.
- **FR-1618** Without the permission to assign, a person replies, notes, labels and changes the state only in conversations that are theirs or nobody's. The rule is checked again in the step that acts.
- **FR-1619** With it, a conversation can be given to any active member who may reply, or to nobody.
- **FR-1620** A conversation of somebody who has left, or may no longer reply, counts as nobody's, everywhere.
- **FR-1621** Open, Pending ("the customer has to answer") and Resolved are set by hand. A message of the customer opens a conversation again as in 020. Resolving is refused while there is a message that the page has not shown.
- **FR-1622** Writing in a resolved conversation opens it again, in the name of who writes.

**Replying**
- **FR-1623** A text of up to 4,096 characters; a picture or a document with a caption; an approved template. Kinds and sizes are those of 023 FR-1537, and are checked in the page before the upload and again by the sender.
- **FR-1624** One press of Send is one message, however often it is pressed, repeated by the browser, or answered late.
- **FR-1625** The page shows how long free replies are possible. Afterwards it offers templates instead of the field.
- **FR-1626** Only templates that the rules would accept are offered: approved, of this account, of a kind that fits, and offers only to who agreed. The page shows the finished text before it is sent.
- **FR-1627** What prevents every reply now stands in place of the field: sending is off, the number is paused or blocked, the customer stopped everything, or the conversation is a colleague's.
- **FR-1628** Below each reply stands its state with its time, and the reason of a refusal or of waiting, in the words that exist since CM-M2.
- **FR-1629** A refused reply can be taken into the field again. One that is not confirmed cannot.
- **FR-1630** A reply that waits can be cancelled by its author, and by who may assign, until somebody has begun to send it. The database decides which was first.
- **FR-1631** A reply can answer a certain message of the conversation. The customer sees which.
- **FR-1632** Whoever may reply may upload a file for it. Nobody else may, except who manages channels (as today).

**Files**
- **FR-1633** Whoever sees the inbox can open the files of its conversations, those of customers and those that were sent, except marked ones (FR-1637).
- **FR-1634** Pictures, voice, audio and MP4 video are shown and played in the page under the conditions of EC-3. Everything else is a download, with a cleaned name.
- **FR-1635** A picture is loaded when it comes into view. Many files in one conversation do not slow down other people (SC-1609).
- **FR-1636** Whoever may reply can mark a customer's file as an identity document or a payment receipt, in any conversation. A mark changes no file.
- **FR-1637** A marked file is a placeholder for everybody. It opens for the person who has the conversation and for who holds the permission for marked documents. Each opening is in the history, with the person and the file's
  number. No copy stays in the browser's store.
- **FR-1638** Only the permission for marked documents clears a mark or changes its kind.
- **FR-1639** Marked files are a class of retention of their own, and no longer part of the ordinary one. It counts and removes nothing. Its periods stay open (G21).

**Notes, labels, quick replies**
- **FR-1640** A note has its own place to write and its own look. Nothing that sends can read it.
- **FR-1641** Labels have a name and one of a few fixed colours, in both languages of the panel the same. They are made, renamed and archived on their own page.
- **FR-1642** Quick replies have a title and a text. They are found by either, put into the field and can be changed there. They are made, changed and archived on their own page. An archived one is gone from the list.

**Stops**
- **FR-1643** The page says "Offers stopped" or "Everything stopped", since when, and how: written by the customer, a pressed button, a setting in WhatsApp, or a colleague with their name. It asks the one definition of 023 (Receive S).
- **FR-1644** Whoever may reply can record a stop of offers or of everything, on the customer's message that asks for it. It counts from the time of that message.
- **FR-1645** With the permission for agreements, a stop can be taken back, and an agreement to offers recorded, again on a message (EC-13). The page says in one sentence what will be sent afterwards.

**Access, privacy, history**

<a id="who-may-do-what"></a>

- **FR-1646** Six permissions:

  | Permission | It allows | Owner, Admin | Agent |
  |---|---|---|---|
  | `inbox.view` | See conversations, phone numbers and files | ✓ | ✓ |
  | `inbox.reply` | Reply, take, note, label, set the state, mark a document, record a stop | ✓ | ✓ |
  | `inbox.assign` | Give conversations to others; act in a colleague's | ✓ | — |
  | `inbox.agreements` | Take a stop back; record an agreement | ✓ | — |
  | `inbox.marked_documents` | Open every marked document; clear a mark | ✓ | — |
  | `inbox.manage` | Make labels and quick replies | ✓ | — |

  The existing roles Admin and Agent of every organisation get them with the deploy. Telegram moderator and roles that an organisation made itself get none. An organisation changes its roles as always (017).
- **FR-1647** Every act in a conversation is in its history, with the person. Marks, openings of marked documents, stops and agreements by hand, and changes to labels and quick replies are in the organisation's history too.
- **FR-1648** No text, name, phone number, file name or searched word is in a log, a history entry, or the address of a page.
- **FR-1649** The panel makes no call to Meta, to a model or to another server for any of this, and the page loads nothing from other servers.
- **FR-1650** Every change goes through the functions of the database. A new one names its organisation like the others.
- **FR-1651** Nobody reaches a conversation, customer, file, label or quick reply of another organisation, by no address and no forged number.

**Fit**
- **FR-1652** Ten people with an open conversation each, behind one internet address, work without a refused or slow page (SC-1608).
- **FR-1653** The other pages of the panel cost at most one question more to the database, for the number in the menu, and nobody without `inbox.view` pays it.
- **FR-1654** Moderation, its figures, labelling, the bot and Channels do not change.
- **FR-1655** Every word of the panel is in English and Arabic, in everyday language, and the page works from right to left.
- **FR-1656** Everything can be done with the keyboard, and each sign has a word beside it or for a screen reader. Colour alone says nothing.
- **FR-1657** Revision `0023` can be undone while no document is marked and no reply was cancelled. Otherwise the way back is the switch of the feature.

### Controls (R-12)

| | In the panel | Left out, and why |
|---|---|---|
| **Switch** | The feature "Inbox", per organisation and for the system | — |
| **Settings** | Labels; quick replies; permissions in Roles | How often the page asks for news is fixed in the code. The hours after which a conversation is no longer reopened (72) have no field yet: CM-M7, with the hours of a team |
| **Status** | What became of each reply; System health for messages and files, as since CM-M2 | — |
| **Test** | "Send a test message" on Channels, and writing from one's own phone | — |
| **Access** | Six permissions | — |
| **History** | In the conversation; in the organisation's history | — |

### Key Entities

- **Conversation:** as in 020. New are only "waits since" and "nobody's", both worked out from what is stored.
- **Reading position:** per person and conversation, the last message they were shown.
- **Mark:** on a customer's file: identity document or payment receipt, by whom and when.
- **Label, quick reply, note:** the tables of 020, used for the first time.

## Success Criteria *(mandatory)*

- **SC-1601** Two agents who have never seen it finish a written walkthrough of US1 to US6 without help, in Arabic, with a real phone and the test number (A5).
- **SC-1602** In a race of two replies for a free conversation, repeated 100 times, exactly one is stored each time.
- **SC-1603** Every act and every permission has a test for the role that has it and for one that does not, for the open organisation and for a foreign one (A1, A6).
  *Note (operator, 2027-01-01, constitution I 1.1.0): one table in `InboxAccessTest` proves it, with each act once per case. Pages and their buttons are held by `AccessMap` and the walks that read it.*
- **SC-1604** Opening a conversation changes what is new for that person only, and causes no outgoing row and no call (A7).
- **SC-1605** Each state of a reply (023 Panel W3), each rule and each refusal of Meta shows its sentence in both languages. For "not confirmed" no page offers to send again.
  *Note (operator, 2027-01-01, constitution I 1.1.0): a test proves that "not confirmed" can never be sent again. That each sentence exists in both languages is held by the translation checks and `MetaWordsTest`; how they look is seen in the smoke, step 5.*
- **SC-1606** An SVG, an HTML page and a script, each called and announced as a picture, are never shown, and nothing in them runs.
- **SC-1607** A marked document cannot be opened by an agent who does not have the conversation, by no address, also one that they had copied before. Every opening is in the history. Marking and clearing change no file (A8).
- **SC-1608** Ten simulated agents for 30 minutes on the server, with 20,000 conversations and 300,000 messages stored: 95 % of the refreshes under 300 ms, no server error, none refused by nginx, less than 70 % of the panel's threads
  in use (A4).
  *Amended (operator, 2027-01-01): the 30 minutes run in development, with the production image. On the server: a short smoke after the deploy, and the real times of the pilot, read from nginx's log beside the processor and Ollama (T1774, News X6).*
- **SC-1609** While two people open a conversation with 30 pictures, SC-1608's 300 ms hold for the others.
- **SC-1610** Planted names, numbers, texts, file names and searched words are found in no log of the panel, of nginx or of the services, and in no history entry.
- **SC-1611** No request leaves the panel for another server, and the page asks none (A3). Every string has its Arabic (A2).
- **SC-1612** The figures of moderation are the same before and after. Other pages cost at most one question more.
- **SC-1613** With 1,000 conversations in the list, opening the inbox costs as many questions to the database as with 10.

## Assumptions

- Ten people at once are the size to build for now. Your real numbers were postponed on 2026-12-10 (WL-3, WL-7). 20,000 conversations and 300,000 messages are our own assumption, for about a year.
- The four threads of the panel are enough with small refreshes. If SC-1608 says otherwise, more threads come before another technique.
- The walkthrough runs in development with Meta's test number, before the deploy.
- Voice messages play in today's browsers. For iPhones we have only a secondary source: from iOS 18.4 on. It is tried in the walkthrough; an older one gets the download.

## Dependencies

- **CM-M2** must be merged and deployed first: revision `0023` stands on `0022`. If its open phone tests change something there, this branch takes it over.
- For the operator: **O1** two people for the walkthrough; **O2** a look at the Arabic screens; **O3** ten minutes after the deploy for the short look (T1774); it was the hour for the drill until 2027-01-01.
- After it: PF-M6a, then CM-M4 (the pilot).

**Way back:** switch the feature off. Messages still arrive, are stored and wait. Nothing is lost.

## Out of Scope

- Greeting and away messages, and the reports of the pilot (CM-M4).
- Teams, automatic assignment, snooze, response-time targets, analytics, searching in texts, hidden phone numbers, sending voice or video, buttons and lists, and "read" for the customer (CM-M7).
- Writing first to people who never wrote, lists and campaigns; an organisation's own stop words (CM-M8a).
- Notices of the browser or by email, and sounds. The number in the menu and in the tab is what there is.
- Archiving, deleting, exporting and joining customers; changing a customer's name (PF-M6a, CM-M7).
- Suggested answers and anything with a model. Messenger, Instagram and Telegram (CM-M5, CM-M6).
