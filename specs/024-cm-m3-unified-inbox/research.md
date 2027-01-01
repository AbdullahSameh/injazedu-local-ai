# Research: CM-M3 — The unified inbox

**Date**: 2026-12-31 · **Spec**: [spec.md](spec.md) · **Findings**: F166…F197, continuing 023's F129–F165 · **Decisions**: D-CM-83…D-CM-135, continuing 023's D-CM-23…D-CM-82

§1 to §3 were written with the spec, §4 and §5 with [the plan](plan.md). The evidence comes into §8 while it is built.

## 1. What our code does (read on 2026-12-31)

**F166 — No agent can upload a file.** `GuardUploads` lets only somebody with `channels.manage` send one (`apps/ai-control/app/Http/Middleware/GuardUploads.php`). An agent with `inbox.reply` would get 403. nginx takes three
uploads at a time from one internet address, and five in all: with ten agents in one office the fourth is refused. → FR-1632; the plan sets both numbers again

**F167 — The file of a reply cannot be opened.** The one download route reads `message_attachments`, which has customers' files only. What we sent is on `outbound_messages.media_storage_key`, and no page asks for it. → FR-1633

**F168 — A conversation can be stuck with somebody who left.** `ensure_open_conversation` frees it when a resolved one is reopened, but one that is open stays with them, `take_conversation` refuses everybody else
(`already_assigned`), and nothing frees it when a membership ends. → FR-1620

**F169 — nginx cannot tell the inbox apart.** The plan wants a zone of its own for `/inbox` (E6). All pages of the panel refresh through one address, `/livewire-<8 letters>/update`, under 10 calls a second for one internet
address, with 40 more at once. → D-CM-85

**F170 — What a refresh costs.** Every call of the panel makes about twelve questions to the database before the page's own (`PanelQueryBudgetTest`): organisation, membership, sign-in level, permissions, features. The production
panel has four threads (`docker/prod/Caddyfile`). Ten agents who ask every 3 seconds for a conversation and every 10 for the list make 4.3 calls a second. At 300 ms each that is 1.3 of the 4 threads, and nearly half of nginx's
10 a second, before anybody opens a page or a picture.

**F171 — A page that asks keeps its person signed in.** The session ends after 120 minutes without a call. The attention queue and System health behave so today. → an edge case in the spec; asked seldom while the tab is hidden

**F172 — The panel has no design of its own.** It uses Filament's ready stylesheet, which holds only the classes that Filament itself uses. A page in three parts with message bubbles needs a stylesheet. The production image has a
build step for one already (`Dockerfile.prod`, stage `assets`), used only by Laravel's welcome page; development has none. → the plan

**F173 — nginx writes the whole address of a page into its log.** A searched name in the address would be there. → FR-1648

**F174 — The proof of a stop is a number, not a text:** `evidence_ref` takes only a form like `message:812` (`0019`). So a stop by hand names the message that asks for it. → FR-1644, FR-1645

**F175 — Nothing says since when a customer waits.** `conversation_timing` knows the first answer only. → FR-1606

**F176 — "Always a download" does not stand in the way of showing a picture.** `Content-Disposition: attachment` counts when somebody opens the address, and not for a picture inside a page ([W3C list, 2019][w1]). So the header stays,
and a file that is opened by its address is still a download. What has to change is the type, which is `application/octet-stream` for all today.

**F177 — Voice messages of WhatsApp are Ogg with Opus.** Safari plays Ogg since 18.4, by a secondary source ([Gadget Hacks][w2]). Apple's own notes, as far as we saw them, do not mention it. → tried with a phone

**F178 — The panel may not change a reply** (`outbound_messages`: read and add only). Cancelling needs one narrow right more, or a request that the worker answers. → the plan

## 2. The ways that were compared

### 2.1 The page

| Way | For | Against |
|---|---|---|
| **One page in three parts** (recommended) | The list stays while one answers. What people know from WhatsApp on a computer and from other inboxes | A page of our own instead of Filament's ready table; two things to refresh |
| A list page and a conversation page, as the plan draws them | Filament's table does half of the work | Back and forth for every customer; what is new is not seen while answering |
| An existing inbox beside our panel (Chatwoot) | Ready-made | Left out on 2026-12-07 (OCD-01): second login, second database, second place for the rules |

### 2.2 How the page learns that something is new

| Way | For | Against |
|---|---|---|
| **A small question every few seconds; the page loads a part only when the answer changes** (recommended) | An address of its own, so nginx can count it apart (F169); most answers are "nothing"; a slow part is not drawn again for nothing | One more thing to build and to keep right |
| The whole part again every 3 and 10 seconds, as the plan says | Nothing to build | F170: all of it for each agent, also when nothing happened |
| The server tells the page (Reverb, or a connection that stays open) | At once | One more service on a server with little memory. A connection that stays open holds one of four threads. The plan keeps it for when it is measured to be necessary (OCD-12) |

### 2.3 Two people, one customer

| Way | For | Against |
|---|---|---|
| **The first reply takes the conversation** (recommended) | Nobody has to think of it. The database decides who was first | An answer "for a colleague" makes it mine; giving it back is one press |
| Take first, then reply | Clear | One press more for every customer. 020 EC-11 promised that the agent notices nothing |
| Anybody may answer anywhere; show who is typing | No limit at all | Two answers still happen. Needs a live connection (2.2) |

### 2.4 Pictures

| Way | For | Against |
|---|---|---|
| **The original, only for a short list of types, checked by its first bytes, when it comes into view** (recommended) | No program of ours opens a stranger's file (023 receiving F8) | Up to 5 MB each, through the panel's threads. → FR-1635, SC-1609 |
| Small copies made by `ai-media` | Fast | The server would open strangers' pictures; decoders are where such attacks happen |
| Download only, as today | Nothing new | An agent downloads every voice message and every picture |

## 3. Decisions

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-CM-83 | One page in three parts, inside `/admin/{organisation}` | 2.1 |
| D-CM-84 | The first reply takes a free conversation, in one step of the database | 2.3 |
| D-CM-85 | A small question at an address of its own, with its own zone in nginx | 2.2, F169 |
| D-CM-86 | Pictures, voice, audio and MP4 are shown; the rest stays a download | 2.4, F176 |
| D-CM-87 | "Waits since" is one definition in the database | The list, the order and later the reports must not differ; nothing of it is worked out in PHP |
| D-CM-88 | Whoever left, or may no longer reply, has no conversations | F168. *Left out:* freeing them when a membership ends, because a role can lose the permission too |
| D-CM-89 | Six permissions, along §7.2's rows | One for each real choice of an organisation (017 D10). *Left out:* one for each button |
| D-CM-90 | A stop is recorded on a message | F174. It has a time and a proof then |
| D-CM-91 | Marked documents are a class of their own from the start | The ordinary class must not count them, or a later period would hit them (G21) |
| D-CM-92 | Searching by name and number only | It is one question to two tables. Searching in texts needs the Arabic normaliser and an index: CM-M7 |
| D-CM-93 | The measurement on the server uses a temporary panel and a temporary database | As PF-M4a's drill (021 EC-5). Real tables would keep invented customers for good, because no login may delete there |

## 4. What the plan found (2026-12-31)

**F179 — The questions to the database are cheap.** Measured on the Mac in a throwaway database with 20,000 conversations and 299,500 messages, 1,000 of the conversations open. It is dropped again. Times are of the database alone:

| Question | Time |
|---|---|
| The order of the list: since when each of 1,000 open conversations waits | 25 ms |
| The 30 rows with name, last message, last reply and labels, the order included | 15 ms, once the data was in memory |
| Who has each conversation, by the permission | 2 ms |
| How many are new for one person | 6 ms |
| "Anything new?", without that number | 2 ms, and about 10 ms more for planning, because the panel opens a new connection for every call |
| The last 50 messages of a conversation | under 1 ms |
| Four digits of a phone number among 40,000 addresses | 10 ms |

So nothing has to be stored twice, and no search index is needed at this size. The server is slower than a Mac; step 1 and SC-1608 measure the whole page. → D-CM-99

**F180 — Safari plays sound and video only from a server that answers for a part of a file** (`Range`), by a secondary source ([Phil Nash][w3]); we did not find Apple's own page. Our download route answers with a stream that knows no parts
(`Storage::download`). Symfony's `BinaryFileResponse` does. → D-CM-102

**F181 — Nobody has checked what a customer's file is.** The type in `message_attachments.mime_type` is the one that Meta announced. Only files that we send are checked by their first bytes. So the route that shows a file has to look itself. → files V2

**F182 — The narrow right alone is not narrow enough.** A login that may change `outbound_messages.send_state` could also turn "not confirmed" into "waiting", and the message would be sent twice. → D-CM-98

**F183 — The access test does not see parts of a page.** Livewire checks sign-in and organisation for a part as for its page. But `AccessWalk` reads only the classes that the panel lists as pages. → T1719

**F184 — A stylesheet needs no build step.** Filament's own published files are in the repository, and both images install without running scripts. A file of ours in `public/` is served as it is. → D-CM-101

**F185 — A super admin holds every permission in every organisation** (`tenant_member_capabilities`). They may reply, and what they take is theirs. But they are not in the list of colleagues to whom something is assigned, unless they are a member.

**F186 — "Pending" is taken.** `lang/ar.json` has one Arabic text for each English one, and "Pending" means "waiting to be sent" there, for alerts. → D-CM-106

**F187 — Taking back a mistaken stop of offers could invent an agreement.** `contact_consents` knows only `opt_in` and `opt_out`. Writing `opt_in` would say that the customer agreed to offers. They never did, and Meta requires it. → D-CM-104

**F188 — A period of retention cannot be left empty** (`period_days` is required). → D-CM-105

**F189 — A refused, cancelled or waiting reply leaves no event.** So "anything new?" cannot look at the history of conversations alone. → news Q3

*Found while building:*

**F190 — Wrong statistics can make the facts query of a reply take minutes** (2027-01-01, CM-M2's `rules.py`, `_FACTS`). `test_an_emptied_redis_loses_nothing_and_doubles_nothing` failed in two of about eleven runs: a table that was analysed just after an earlier test had
emptied it counts as empty, until autovacuum looks again within a minute. Tried with 200 rows: 20 ms with right statistics; 480 to 2,100 ms when two or three of `conversations`, `channel_threads`, `contact_identities` and `outbound_messages` count as empty. In
the failed run the query was still busy after 80 seconds. The test now brings the statistics up to date before it starts. **The program is not changed.** In production these tables never go from full to empty, and nothing is lost meanwhile: a reply waits.
It matters again when many replies are made at once, so CM-M8a (campaigns) measures it.

**F191 — A message can count as answered although nobody could see it** (2027-01-01, `conversation_waiting`). The approved rule compares when Meta's delivery **arrived** with when the reply was stored. The worker shows a delivery up to about 5 seconds later,
and later still when it was down. A message that arrives in between, before somebody answers an older one, does not wait. It is still "new" for each person (FR-1607), so it is seen, but it is not counted in "waits since". Built as approved, with a
test that says so. Possible: one more empty column, `messages.stored_at`, that the view uses instead. **Approved by the operator on 2027-01-01, for group 3** → D-CM-113

**F192 — Taking back a colleague's mistake could have ended a stop that the customer made** (2027-01-01, Together O4). `cleared` is the last word on every number, and the contract wrote it with the time of today. Two cases: the customer had stopped
everything before, and a colleague recorded the same again by mistake; or the customer's "stop" was written before the mistake was taken back, and Meta delivered it after. Both times the customer's own stop would have been gone. → D-CM-115

**F193 — "Anything new?" can miss a row if it looks at the highest number only** (2027-01-01, News Q3). Two workers store messages at once. The one that began first ends last, and its number is lower than the one that is there already. → D-CM-117

**F194 — When somebody leaves the organisation, no event says that their conversations are free** (2027-01-01, News Q3). An open page would go on saying "Sara has this conversation", without a field to write in. → D-CM-116

**F195 — A question to the database that fails would have put a customer's words into the log** (2027-01-01, Together S3). Laravel writes the values into the text of the error, and Postgres adds the row that it refused. An error that nobody
catches is logged with both, for example a search for a phone number. → D-CM-118

**F196 — Every page of the panel asked another server for the picture with a person's initials** (2027-01-01, Page N1, SC-1611). Filament has it drawn by `ui-avatars.com`, which so learns the initials of the person and the organisation, and the address of
whoever opens the page. That is so in production today. → D-CM-122

**F197 — The list's query is 300 times slower when Postgres believes that the tables are empty** (2027-01-01, Page P5). The PHP tests roll everything back, so Postgres' own cleaning counts 0 rows, and a test with 1,000 conversations then gets a plan for none:
1,443 ms instead of 4.6 in a copy, and no end in a test run. It depends on when the cleaning comes, so `make check` would have failed now and then. In production the rows stay, and Postgres counts them itself. → The tests count what they planted
(`test_count` in `tests/support/php_seed.py`). The query stays: one that looks up each row by itself would be slow with many conversations. T1760 measures it under load.

## 5. Decisions of the plan

| ID | Decision | Why, and what was left out |
|---|---|---|
| D-CM-94 | Two Livewire parts: the page with its list, and in it the conversation with its customer. What is typed lives in the browser until Send | Each is drawn again alone. *Left out:* one part for everything: every new message would draw 30 rows again; a part for each message: more calls |
| D-CM-95 | The address is `/inbox?conversation=812`, with tab, state, label and number. The searched word is never in it | An ID says nothing about a person. Back and forward work by themselves |
| D-CM-96 | "Anything new?" every 4 seconds, 30 in a hidden tab. The same call says what this person was shown | One call instead of two. It is a POST, so nothing of it is in nginx's log |
| D-CM-97 | One function `reply_to_conversation`: checks who has it, opens it again, takes it, stores the reply | The four belong together or not at all (FR-1617, FR-1622). It ends in `enqueue_outbound`, which stays the only writer |
| D-CM-98 | Cancel: a right on four columns, and a trigger that lets the panel's login do only "waiting → cancelled" | F182. *Left out:* a request that the worker answers: the person would wait for up to 5 seconds, and it may be sent meanwhile |
| D-CM-99 | "Waits since", who has it, and the timeline are views | F179. *Left out:* columns kept up to date by triggers: a second truth |
| D-CM-100 | A resolved conversation has nobody | Whoever writes in it opens it in their own name (FR-1622). The page still says who resolved it |
| D-CM-101 | One stylesheet and one script, written by hand in `public/`, loaded only by the inbox | F184. Filament's colours come from its own variables, so dark mode works. *Left out:* a Tailwind theme: Node for every change in development |
| D-CM-102 | Every file `no-store`, as today. Parts of a file are answered for shown ones. nginx lets files wait instead of refusing them | A marked document can then be in no browser's store, also if it was opened before it was marked. The price: a picture is loaded again when a conversation is opened again |
| D-CM-103 | The address of a marked document writes the opening into the history before the first byte | There is then no way to open one that is not recorded. *Left out:* signed addresses for a minute: more to build, and they could be passed on |
| D-CM-104 | A mistaken stop is taken back with a third word, `cleared`: "as if nothing was said". An agreement needs a message that is later than the stop | F187. Afterwards offers need a new agreement |
| D-CM-105 | The mark is `sensitive_kind`, as the multi-tenant plan names it. The new class counts with 365 days, like the ordinary files, and removes nothing | F188. The number decides nothing: an archive class deletes nothing, and G21 stays open |
| D-CM-106 | On the page the second state is called "Pending customer" «بانتظار العميل» | F186. It also says whose turn it is |
| D-CM-107 | One `ReplyService` for the inbox and for the test message | The test message has to go the way of every reply (023 A6) |
| D-CM-108 | The test with ten agents goes through a temporary nginx with our real files, beside the real one | SC-1608 wants "none refused by nginx", and the real nginx serves other sites |
| D-CM-109 | Uploads at a time: 8 from one internet address (was 3), 10 in all (was 5) | F166. A picture has at most 5 MB. The free disk is checked first, as before |
| D-CM-110 | None of the six permissions is a "management" one | An organisation may give each of them to any role. Such permissions are for members, roles, security, history and channels |
| D-CM-111 | The script of the page has no test of its own in `make check` | It would need Node or a browser there. It stays small, holds no rule, and is tried by a list in a real browser. Every rule is asked again by the server |
| D-CM-112 | The list is drawn again at most every 10 seconds, and at least every minute | FR-1610. The minute covers what no mark shows, for example a role that changed |
| D-CM-113 | `messages.stored_at` says when a message could be seen, and `conversation_waiting` uses it instead of `received_at` (operator, 2027-01-01) | F191. Cheap while `0023` is deployed nowhere. Empty for older messages, so that none of them is taken for one that nobody has answered |
| D-CM-114 | `stored_at` is the clock at the moment of storing (`clock_timestamp()`), not the beginning of the step (`now()`) | One delivery with many messages is one step of the database, and may take a while. *Left out:* `now()`, as the plan had it |
| D-CM-115 | A mistake is taken back only for what no other stop holds, and `cleared` has the time **of the misread message**. A function `contact_consent_history` gives every word that counts, and `contact_consent_state` is its last line | F192. A stop that the customer made ends only by a later message of theirs. The page needs the history too, to say who stopped and how (FR-1643) |
| D-CM-116 | Who has the conversation is part of the conversation's mark | F194. The page then changes within 5 seconds. The list follows within its minute (D-CM-112) |
| D-CM-117 | The list's mark is made of the last twenty numbers of each kind, not of the highest one | F193. It costs nothing more: each is one look into an index |
| D-CM-118 | Of an error of the database, only the name of our rule is ever read (`app/Support/DatabaseError.php`). The log gets that, its kind and the place in our code, for the whole panel | F195. *Left out:* only for the inbox: the same error can come from any page |
| D-CM-119 | Somebody who has a conversation and was never a member of the organisation is called "Platform" | As in the organisation's history (018 W2): it does not learn who works for the platform |
| D-CM-120 | A tab's number counts what the tab shows, with the state, the label and the number that are chosen | Otherwise "All 46" stands above three rows. F1 had named only the state |
| D-CM-121 | The sign of a row is that of the last reply **of a person**. "Waiting" only if a rule holds it back. A cancelled reply is neither the last message nor a sign | F4. A reply on its way needs nobody, and an automatic message has no one who would look after it |
| D-CM-122 | The picture with the initials is drawn by us (`app/Support/InitialsAvatar.php`), for the whole panel | F196. It looks the same |
| D-CM-123 | What an address names and this organisation does not have counts as not chosen: tab, state, label, number. An archived label stays in the filter while it is chosen | P3. An old address still opens, and a foreign number says nothing. Only for a conversation the page says that it is not here |
| D-CM-124 | The marks are read before the rows, and only by the first drawing. The words of the clocks are written by the browser alone | J3, J7. What comes in between is then new to the browser, and not missed. Two writers of one text would take turns |
| D-CM-125 | The page gives the part the number out of the address and reads nothing of the conversation itself. Whether it is here, the part says. Its name on the page has the number in it, so another conversation is a new part | D-CM-94. One place decides what is foreign, and the list is drawn without the conversation |
| D-CM-126 | A place opens in Google Maps, only on a press, without telling where the press came from. The address is made in PHP, from coordinates that are numbers within the world's limits | Page C5. Nothing is fetched by our page (N1). Google learns the coordinates and nothing of the customer. Another map is one line in `InboxTimeline` |
| D-CM-127 | One act of a customer is one line: the stop of everything is stored for three purposes, and only `service` is shown. In the customer's part a stop of everything stands for the stop of offers too | Three lines with the same time would look like three acts |
| D-CM-128 | In a message, letters that override the direction and control characters are left out. The marks that only help the order of a mixed text stay. An address is its own text, letter for letter | Page C4, US4. `https://a.example/` with such a letter behind it can look like another address |
| D-CM-129 | "Another customer had the same phone number" counts only on the same number of ours | Page K2. One person who writes to two of our numbers is a contact of each, and would be warned about themselves |
| D-CM-130 | The inbox shows days and times in the organisation's own time zone. Replies are blue and notes are amber | The other pages have Riyadh's time written in; an organisation elsewhere needs its own. The panel's own colour is amber too, so replies in it looked like notes |
| D-CM-131 | From group 7 on a test needs one of the six reasons of constitution I 1.1.0 (operator, 2027-01-01) | The suite had doubled in two weeks. What was left out, and which test proves it already, stands at the end of `tasks.md` |
| D-CM-132 | The test with ten agents runs in development only. On the server: a short smoke, and the pilot is watched through nginx's times (operator, 2027-01-01) | The drill needed a guard, a clean-up and their tests only because it ran beside real services. T1703 left much room. *Left out:* a tool for watching; nginx's own log is enough. The processor's graph is not, because it does not show the host's pauses (021 F90) |
| D-CM-133 | A request that is stored already, but with another text or another answered message, is refused with `sent_before` | The same request gives the stored reply (T2). If its answer got lost and the person changed the text, the page would have said yes to a text that nobody gets. *Left out:* a new request at every change, because then a lost answer and a second press send two messages |
| D-CM-134 | The state is set with three buttons beside each other. After an own act the list is drawn at once | A list to choose from changes at every arrow key in some browsers, and two of its three entries would be acts. Ten seconds without one's own change look like a fault |
| D-CM-135 | "Answer this message" is a button, seen at once on a phone and elsewhere at the message that one points at or reaches by keyboard | A menu with one entry is one press more. T1744 and T1748 bring the others |

## 6. Not settled yet, and who does

| Question | Then |
|---|---|
| Do four threads carry ten agents (F170)? | T1703 measures one refresh with the production image, before the pages are built. If one takes more than 150 ms there, the plan says so before it goes on. SC-1608 measures all. **Measured on 2026-12-31: 20 to 32 ms, worst 58 (§8.3).** |
| Which width is left for the conversation beside Filament's menu? | T1728, in the browser; the menu can be folded. **Measured on 2027-01-01** with the menu open (320 points), list and conversation: 272 and 366 at 1,024, 286 and 608 at 1,280, 324 and 690 at 1,400. **Settled on 2027-01-01 (T1728 (b)):** from 1,400 on the customer has 256 beside the conversation, which keeps 434 (460 at 1,440). From 1,024 to 1,399 the customer stands over the conversation's side with 288, on a press |
| Does a voice message play on the operator's iPhone (F177, F180)? | The walkthrough |
| How long may identity documents and receipts be kept? | You, after the legal review (G21). Not needed for this milestone |

## 7. Risks

| Risk | What is done |
|---|---|
| A large pull request on top of one that is not merged | The branch starts from CM-M2's commit. A fix there is taken over before the first code here |
| A page of our own breaks with an update of Filament | It uses Filament's buttons, fields and windows, and only the frame is ours |
| A stranger's text or file does something in the panel | US4, SC-1606; text is never run; independent reviews as in 023 |
| An agent marks nothing, and identity cards stay open to all | The mark is one press on the picture. Who sees the inbox is a choice of the organisation. No model decides (OCD-22) |
| Two people act on one conversation at the same moment | Every act locks the conversation first, and asks again who has it. SC-1602 repeats the race 100 times |
| The test on the server harms production | Its own database, panel and nginx, limits for processor and memory, and a guard that stops it (news G) |

## 8. Evidence

### 8.1 Group 1: before any change (T1701, 2026-12-31)

- **CM-M2 has not changed** since `fb81701`: the operator says so, and `origin/cm-m2/whatsapp-channel` is still there. Nothing to take over.
- **`make check`:** all passed. 4,914 Python tests (9 skipped, 2 left out), 1,168 PHP tests with 53,868 assertions.
- **Queries of one page load,** as a super admin in InjazEdu, with the test database's few rows, counted as `PanelQueryBudgetTest` does. T1764 compares with them:

  | Page | Queries | Page | Queries | Page | Queries |
  |---|---|---|---|---|---|
  | alert-rules | 14 | model-profiles | 14 | system-health | 15 |
  | alerts | 16 | moderators | 14 | system-audit-history | 18 |
  | classification-accuracy | 32 | possible-violations | 14 | audit-history | 17 |
  | incidents | 24 | telegram-chats | 14 | channels, without an account | 23 |
  | live-attention-queue | 18 | users | 16 | meta-apps, without an app | 14 |

### 8.2 Group 1: the test tools (T1702)

`SeedsInbox.php` and `inbox_rows.py` write conversations as the worker or a former act left them. Each has a small test of its own (`SeedsInboxTest`, `test_inbox_rows.py`), so that a wrong row is found there and not in a test of the inbox.

### 8.3 Group 1: what one refresh costs (T1703)

The production image (`Dockerfile.prod`, four threads, 512 MB), a throwaway database copied from `injaz_ai_test` with 5,000 events of history, one super admin. Container and database are gone again. Milliseconds, measured at the caller on the operator's Mac:

| | One after the other: median, 95 %, worst | Ten at once, 4 cores: median, 95 % | Ten at once, 1 core: median, 95 % |
|---|---|---|---|
| A plain address of the panel (organisation, sign-in level, permissions; then 404) | 14, 18, 19 | 49, 71 | 114, 194 |
| Refresh of Audit history | 32, 37, 37 | 88, 117 | 294, 384 |
| Refresh of Channels | 28, 32, 32 | 84, 133 | 198, 279 |
| Refresh of System audit history | 31, 38, 58 | | |
| Refresh of Live attention queue; System health | 25, 32, 36; 20, 24, 25 | | |

- **As ten agents would do it** (each asks every 4 seconds and draws something about every 10): the question 45, 95 % 58, worst 80; a refresh 44, 95 % 57, worst 57. With one core nearly the same, worst 122.
- **What it can carry:** 191 plain calls a second with four cores, 74 with one. Ten agents ask 2.5 times a second.
- **Memory:** about 100 MB of 512 at the end.

**One refresh stays far under 150 ms, so the plan goes on unchanged.** F170 had reckoned with 300 ms.

**The last check of group 1 was not green** (2026-12-31, 4,913 passed, 1 failed, 9 errors): F190, a weakness of an older test, and nine tests that found what it had left behind. It is repaired in group 2, whose check covers group 1 as well.

What this does not say: the inbox's own queries come on top (§4: 25 ms for the list's order and 15 ms for its rows, with 20,000 conversations), and the server's processors are slower and shared. T1760 measures the inbox itself, and T1774 the server.

### 8.4 Group 2: the first half of `0023` (T1704, T1705, T1708, T1712 (a), T1713, T1715; 2027-01-01)

- **Built:** `0023_unified_inbox.py` with data-model §1–§3, §5, §6 and §8, without the functions, the retention class and `stops.py`. Those are group 3's.
- **Up and down** (`test_migration_0023.py`, 5 tests): schema and rights after "down" equal `0022`'s, empty and with rows; no row that existed changes. Four reasons to refuse "down", one at a time. A question that the system took back is none.
- **Rights** (`test_privileges_0023.py`): each cell through the three logins. Of the 49 ways from one state of a reply to another or to itself, the panel has one: "waiting" → "cancelled", and only with its three other columns. No login brings a cancelled reply back.
- **Views** (`test_inbox_views.py`): 23 cases of waiting, who has a conversation in nine situations, and one conversation with everything in it.
- **Values** (`test_inbox_constraints.py`): half a mark, a second reading position, an unknown colour and a text that is too long are refused, whoever writes them.
- **Permissions:** 31 in all. The Admin role has all six, the Agent role `inbox.view` and `inbox.reply`. `PermissionMatrixTest` needs no change yet: it goes by screens, and the first one comes in group 5.
- **What changes for an organisation:** the Agent role is no longer empty. Somebody who may manage members, but does not hold these two permissions, can no longer give the Agent role or change an Agent (PF-M3.1 R4). Owners and Admins can. Eleven PHP tests had an empty Agent role in them and say so now.
- **Older tests changed, each with a dated note:** `test_privileges_0019.py`, `test_privileges_0021.py` (the list of views), `test_catalogue.py`, `test_tenant_triggers.py`, `test_member_capabilities_view.py`, `test_recovery.py` (F190), `MembershipServiceTest`, `MembersResourceTest`, `RoleServiceTest`, `RolesResourceTest`, `PermissionCatalogueTest`,
  `PermissionsScreenTest`, `FeaturesPageTest`.
- **`make check`:** all passed. 4,986 Python tests (9 skipped, 2 left out), 1,169 PHP tests with 55,481 assertions. The secret scan was also run with the new files in it.
- **For group 3:** development stays at `0022` until `0023` is whole, so no `make migrate` before. The test database stands at the first half. `make test-db-reset` cannot empty it (it drops two tables only); `pytest tests/integration/test_migrations.py` can, and the next run then builds the whole.
- **Seen on the way:** one PHP test of times failed once, because the Mac slept for four minutes in the middle of the run. Long runs start with `caffeinate -i` now.

### 8.5 Group 3: the second half of `0023` (T1706, T1707, T1709–T1711, T1712 (b), T1714; 2027-01-01)

- **Built:** data-model §4 and §7, `messages.stored_at` (D-CM-113, D-CM-114), and `stops.py`, which asks again after a stop that was taken back. Four things came up on the way: F192 to F194, D-CM-114 to D-CM-117. No function is `SECURITY DEFINER`.
- **Replying** (`test_reply_to_conversation.py`, 17 tests, through the panel's own login): each step and each refusal of T2. Two people at once, 100 times: one reply is stored, and its author has the conversation. The same request over two connections, 50 times: one
  reply, and both get its number. A reply that only the last step refuses leaves a resolved conversation resolved.
- **Cancelling** (`test_cancel_outbound.py`, 10 tests): against the sender 50 times. It was cancelled and nothing left, or it left once and the panel was told "too late". Both happened. The panel holds the conversation meanwhile, and the two never wait for each other.
- **Stops** (`test_take_stop_back.py`, 19 tests): each row of O4, two numbers and two contacts of one person, and what the customer stopped themselves (F192).
- **"Anything new?"** (`test_inbox_pulse.py`, 38 tests): 28 changes with the mark that each of them changes; five of them change none. Two workers that end in the other order (F193).
- **Marks and retention** (`test_marked_documents.py`, 10 tests): no file is in both classes. Neither can purge.
- **Moderation** (`test_figure_snapshot_0023.py`): every figure is the same before and after.
- **Do the tests notice?** Nine faults were put into the functions of the test database, one at a time, for example without the lock or with the highest number only. Eight were found. For the ninth, `cleared` on one number only, a test was made stricter, and finds it now.
- **What the question costs,** in a throwaway database that is gone again: 20,000 conversations (1,500 not resolved), 300,000 messages, ten agents. 7 ms, or 12 ms when 750 conversations are new for the person, and 15 ms with a conversation of 2,000 messages open. What was
  shown is written in 1 to 6 ms. On the operator's Mac, inside the database.
- **Older tests changed, each with its reason:** `test_migration_0014.py` (the two classes), `test_inbox_views.py` and the shared tools (`stored_at`), `tests/communication/conftest.py` (the login of the panel beside the worker's).
- **`make check`:** all passed. 5,085 Python tests (9 skipped, 2 left out), 1,169 PHP tests with 55,481 assertions. The secret scan was also run with the new files in it.
- **Development is at `0023`** (2027-01-01). No row changed but the roles: eight permissions more in each of its two organisations. The 55 messages have no `stored_at`, as intended. `ai-worker` was built anew for `stops.py`. `/health` is `ok`; its queues say "degraded" because of old failed tasks that the Python tests leave in development's Redis (018 `research.md` §4.3).

### 8.6 Group 4: the base of the panel (T1716–T1720; 2027-01-01)

- **Built:** `InboxRules` with `LockedConversation`, `InboxRefused` and `InboxWords`; `ReplyService`, taken out of `TestMessageService`; the models `InboxLabel` and `QuickReply`; 14 actions of the history in a group "Inbox", with 19 sentences in both languages;
  `DatabaseError`. No page yet, so nobody sees a difference but the new group in the history's filter. On the way: F195, D-CM-118, D-CM-119.
- **Every act** (`InboxRulesTest`, 10 tests): the order of S1 is read from the questions to the database. Own, free, a colleague's, of somebody who left; the permission that was taken away in the same request; another organisation's conversation, label and quick reply.
- **One way to reply** (`ReplyServiceTest`, 5 tests): a text, a file and a template through `reply_to_conversation`. `TestMessageServiceTest` is green and unchanged: a test message still goes through `enqueue_outbound` and takes no conversation.
- **The log** (`DatabaseErrorTest`, 4 tests): a failing search for a phone number leaves the kind of error and the line of our code. Tried in development's panel too: the error held the searched word, the log did not.
- **The access walk** reads the whole of `app/` now, and finds a Livewire part by itself. A planted part is named with its method and its action. It also found the language button in the user's menu, which is everybody's and now stands in the list.
- **Check 6** has B11 (who stores a reply), B12 (no other server) and B13 (the log calls of the panel), with 43 planted files. Before the rules, the 34 forbidden ones passed unnoticed.
- **Do the tests notice?** Twelve faults, one at a time, after a control run without any: all found. For example without the lock, with the permissions of the beginning of the request, or with "may assign" for everybody.
- **Older tests changed, each with a dated note:** `AuditMetadataTest`, `AuditSentenceTest` and `AuditHistoryTest` (the new actions), `AccessWalkTest` and `PermissionMatrixTest` (the whole of `app/`), `PanelTranslationCoverageTest` (the refusals).
- **`make check`:** all passed. 5,128 Python tests (9 skipped, 2 left out), 1,190 PHP tests with 56,445 assertions. The secret scan was also run with the new files in it. Development's panel was built anew; its sign-in page opens, and `/health` is `ok`.

### 8.7 Group 5: the list (T1721, T1724, T1725, T1727, T1728 (a); 2027-01-01)

- **Built:** the page `Inbox` with its tabs, filters, rows and "Show more" (`InboxList`, `InboxRow`, `ShownText`), the address `POST /inbox/news` (`InboxNews`, `InboxPulse`), `inbox.css` and `inbox.js`, and our own picture of initials (`InitialsAvatar`).
  Where the conversation will stand, the page shows its name only (group 6). On the way: F196, F197, D-CM-120…D-CM-124.
- **The list** (`InboxListTest`, 20 tests): who may open it, the order in each state, the tabs with their numbers, filters, another organisation, forged and broken addresses, each part of a row, strange names, and the same number of questions with 10 and with 1,000 conversations.
- **"Anything new?"** (`InboxNewsTest`, 6 tests): 12 questions to the database, 9 of them the panel's own checks. Without a message it records nothing. Another organisation's conversation answers like one that does not exist.
- **In a real browser** (Chrome, a throwaway copy of the test database with 50 invented conversations; both are gone again):

| Clause | Measured |
|---|---|
| J1, J2 | Asks after 4.06 to 4.09 s. In a hidden tab not once in 9 s, and at once when it is seen again |
| J3 | With news all the time, drawn after 12.3, 12.3 and 12.4 s. A new message was in the list after 12.4 s at worst (limit 15). Without any mark, drawn after 61 s |
| J4 | The focus, the place in the list and the chosen filter stay |
| J5 | "Not up to date", then asked again after 4.0, 8.0 and 16.0 s. The line goes when it is answered |
| J6 | Signed out: it says so, stops asking, and no window of Livewire opens |
| J7 | The number stands in the title and beside the heading, and the clocks keep their words after a drawing |
| M1, M4 | 320 to 1,440 points, English and Arabic: nothing is cut, and the page itself does not scroll. Dark mode looked at |
| M2 | Arrows, Enter, and the browser's Back and Forward |
| N1 | No question to another server, once F196 was repaired |

  Not tried yet: what belongs to the conversation (the rest of J3 and J4, "Copy text"), which comes with groups 6 and 7 (T1730).
- **Do the tests notice?** Seventeen faults, one at a time, after a control run. Twelve were found at once. Four showed gaps, which two new tests and two new checks closed: foreign conversations in the tabs' numbers, the number of rows said by the browser,
  the marks read after the rows, a number sent as text. The last one changes nothing: a hidden tab that asks to record, because `mark_conversation_read` does nothing without a message.
- **Older tests changed, each with a dated note:** `LeakageApplicationTest`, `OldAddressesTest`, `PanelArabicScreensTest`, `PanelQueryBudgetTest`, `PanelTranslationCoverageTest`; the helpers `AccessMap` and `SeedsInbox`, and `test_count` in `php_seed.py` (F197).
- **`make check`:** the first run ended with one failure, 5,127 passed: `test_lanes.py::test_waiting_is_fifo`, a test of the model's queue that nothing here touches. It gives each waiter 0.1 s to stand in line. One that is 130 ms late gives exactly that wrong order,
  and alone the test passed 15 times out of 15. It was left as it is. **The second run, without a change, was green:** 5,128 Python tests (9 skipped, 2 left out), 1,221 PHP tests with 57,087 assertions. The secret scan was also run with the new files in it.
  Development's panel was built anew: without a sign-in the inbox leads to the sign-in page, and `/inbox/news` answers 401.

### 8.8 Group 6: the conversation (T1722, T1726, T1728 (b); 2027-01-01)

- **Built:** the part `App\Livewire\InboxConversation` with its items (`InboxTimeline`, `InboxItem`) and the customer beside it (`InboxCustomer`), the rest of `ShownText`, the finished text of a template, and the words of events and stops. All of it only reads.
  Files show their kind, name and caption only (group 10). Taking, assigning, the state and the field come with groups 7 and 8, the reason of a refusal with group 9. Decisions: D-CM-125…D-CM-130.
- **What stands in it** (`InboxConversationTest`, 20 tests): the order, each state of a reply, each kind of message, reactions, answers, templates, events, stops, earlier and former conversations, strange texts, the customer, another organisation's conversation, and each call
  without the permission, with the feature off and after the membership ended.
- **Questions to the database:** twelve for a conversation that has everything, the same with one and with eight of each item. The whole page: 20 without a conversation, 32 with one (`PanelQueryBudgetTest`).
- **In a real browser** (Chrome, a throwaway copy of the test database with an invented conversation of about 70 messages; both are gone again):

| Clause | Measured |
|---|---|
| J3 | A new message stood in the open conversation after 3.3 s (limit 5) |
| J4 | At the end the page stays at the end. Further up the place stays to the point, and a line says "New messages: 2" and leads down. "Show earlier" keeps the place. The customer's part stays open, with the focus in it |
| R1 (Together) | What is shown is said at once and stored. In a hidden tab nothing is drawn or counts as shown; both happen at once when somebody comes back |
| J6 | Signed out on a phone: the sentence is seen there too. It stood in the list's head before, which a phone hides |
| M1 | 390, 1,024, 1,399 and 1,440 points, English and Arabic, light and dark: nothing is cut. Widths in §6 |
| M2 | Escape closes the customer and the focus returns. On a phone the focus goes into the conversation, and "Back" leads to its row. Nothing behind the customer can be reached there |
| M3 | Only the new message is written into the part that is read out. No screen reader was used |
| C3, K1 | An answer leads to its message. "Copy" puts the number into the clipboard |
| N1 | No question to another server |

- **Do the tests notice?** Twenty-three faults, one at a time, after a control run. Eighteen were found at once. Three more showed gaps, which were closed: an address in a link that is not escaped, the last message taken from a former conversation, a retired phone number.
  Two change nothing, because each is guarded twice: other schemes as links, and the twin without its organisation.
- **Older tests changed:** `PanelQueryBudgetTest`, with a dated note, because an open conversation costs 32 in place of 22; `LeakageApplicationTest`, `PanelTranslationCoverageTest` and the helper `AccessMap` got lines for what is new. `InboxList::one()` is gone, because nobody uses it any more.
- **`make check`:** green at the first run: 5,128 Python tests (9 skipped, 2 left out), 1,241 PHP tests with 57,595 assertions. The secret scan was also run with the new files in it (1,547 files). Development's panel was built anew: without a sign-in the inbox leads to the sign-in page, and `/inbox/news` answers 401.

### 8.9 Group 7: answering (T1723, T1729, T1730; 2027-01-01)

- **Built:** `InboxService` with reply and state, the two acts `send` and `setState` of `InboxConversation`, the field (`field.blade.php`), the three states above the conversation, "Answer this message", and in `inbox.js` the unsent texts of each conversation with the number of
  their request. Decisions: D-CM-133…D-CM-135. Who may not reply has none of it. Who has the conversation, and a colleague who was faster, come with group 8; what stands in place of the field with group 9.
- **What the tests hold** (`InboxReplyTest`, 4 tests, 2 s): one request is one reply, and a text that was changed after a lost answer is not taken for sent; a refused reply leaves no row, no assignment and no opened conversation; nobody resolves a message that the page has not
  drawn; the customer's newer conversation is named, and the same request is stored there.
- **In a real browser** (Chrome, a throwaway copy of the test database with 49 invented conversations; server, browser and database are gone again):

| Clause | Measured |
|---|---|
| E1, E2 | Enter is a new line; ⌘ and Ctrl with Enter send. The count begins at 3,900. A text of 4,097 characters is refused with its sentence, and stays |
| T4, FR-1624 | Three presses at once: one reply, in the page after 0.22 s as "Waiting to be sent". An answer that got lost: the text stays, the next press stores nothing new. Changed in between: the page says so, and the next press sends the new text |
| T5 | The page goes to the newer conversation, the text stands in its field with the focus, and its request is stored there once |
| Z1, Z2 | "Resolved" is refused for a message that was not drawn, and the page shows that message. Each state was set from the other two |
| E4 | Two conversations keep their own texts. What is not sent is in no request |
| J1, J3 | After an own act it asks at once, and the list shows it after 0.93 s |
| J4 | While somebody types, a new message leaves the text, the chosen part of it and the focus alone. The field grows, and the last message is still seen. The open customer stays open |
| J5 | Cut off: the text stays, the page says so, and goes on by itself when the line is back. Sent while the page draws itself, with 0.9 s of delay: stored once |
| J6 | Signed out: the text stays, "Copy text" puts it into the clipboard, Send is off, and no window of Livewire opens |
| M1, M4 | 320, 390, 1,024, 1,200, 1,400 and 1,440 points, nothing is cut. Looked at in English (dark) and Arabic (light and dark). At 320 by 600 points the messages keep 294 points in height |
| M2 | Tab: the states, Customer, the messages, the field, Send. Escape closes the customer |
| P4, N5 | Without `inbox.reply` there is no field and no button, and a call made by hand is refused |

  Found and repaired on the way: two new lines within one frame left the last message behind the field; signed out, the field still said "Press Send again". No real phone and no screen reader was used.
- **Do the tests notice?** Only what could lose, double or hide a message (constitution I 1.1.0): five faults, one at a time, after a control run. All found.
- **Older tests changed:** four places in `InboxConversationTest`, because the page has a field now: they look at the messages, or leave the field out. `AccessMap` got the two acts.
- **`make check`:** green at the first run: 5,128 Python tests (9 skipped, 2 left out) in 13:23, 1,245 PHP tests with 57,681 assertions. The secret scan was also run with the new files in it (1,550 files). Development's panel was built anew: without a
  sign-in the inbox leads to the sign-in page, and `/inbox/news` answers 401.

[w1]: https://lists.w3.org/Archives/Public/public-webapps-github/2019Mar/0987.html
[w2]: https://apple.gadgethacks.com/how-to/safari-18-4-hidden-web-features
[w3]: https://dev.to/philnash/service-workers-beware-safaris-range-request-38i7
