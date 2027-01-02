# Tasks: CM-M3 — The unified inbox

**Input**: `specs/024-cm-m3-unified-inbox/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: only for the six reasons of constitution I (1.1.0, 2027-01-01): **(1)** security and separation, **(2)** message integrity, **(3)** data integrity, **(4)** contracts of others, **(5)** a real bug, **(6)** core workflows. From group 7 on each test names its reason. What was left out of these tasks,
and which test proves it already: "Review of the open test tasks" at the end of this file, approved by the operator on 2027-01-01. Tests come before implementation within each story.
**IDs**: T1701… Each task cites FR and SC numbers, decisions (D-CM-#) and contract clauses. "Page P, F, C, E, K, M, Q, H, W" is `contracts/inbox-page.md`; "Together H, S, T, G, Z, C, Q, O, R" is `contracts/working-together.md`;
"Files V, R, M, U" is `contracts/files.md`; "News Q, J, X, D, G" is `contracts/news-and-load.md`.
**Git**: every Git action is the operator's (constitution IV). The Spec Kit Git hooks are skipped.

Format: `- [ ] T#### [P?] [US#?] Description with file path`. `[P]` marks a task that touches different files and depends on no unfinished task.

**Paths and rules**
- PHP paths are under `apps/ai-control/`, and Python paths under `apps/ai-api/`, unless a task says otherwise.
- Database tests use `injaz_ai_test` only. PHP Feature tests use `DatabaseTransactions` as `ai_control`, never `RefreshDatabase`. Python tests of the messaging code commit, and empty the tables of `tests/communication/conftest.py::TABLES` afterwards.
- **No test calls Meta or another server** (FR-1649). What the worker writes is played by `SeedsMessages`, as in 023.
- Every name, number, text and file in tests is invented. Nothing of a real person goes into a fixture, the evidence or a log.
- **Amending a test** is allowed only where a contract says that a clause changed, with "Amended by CM-M3 (date)" and that clause.
- Every new text of the panel goes through `__()`, with its entry in `lang/ar.json` exactly as in Page W.
- **The operator approved the plan and these tasks on 2026-12-31.** They are built in the groups below. **Nothing is deployed before T1772,** which needs an approval of its own.

---

## Groups: what is built in one session

Approved by the operator on 2026-12-31 with the plan: the work is done group by group, so that a session's limit never ends it in the middle of something.

| Group | What is there afterwards | Tasks | From you |
|---|---|---|---|
| **1** Start | The numbers of before, the test tools, and how long one refresh takes. **Above 150 ms we stop here and talk** | T1701–T1703 | Whether CM-M2 has changed since `fb81701` |
| **2** Database, first half | Revision `0023` with its table, columns, rights, trigger, views and the six permissions | T1704, T1705, T1708, T1712 (a), T1713, T1715 | — |
| **3** Database, second half | Its functions: reply and take, cancel, stops, marks, "anything new?". Development goes to `0023` | T1706, T1707, T1709–T1711, T1712 (b), T1714 | — |
| **4** Base of the panel | The rules for every act, one way to reply, the history's words, the guards | T1716–T1720 | — |
| **5** The list | The page Inbox with its list, filters and "anything new?" | T1721, T1724, T1725, T1727, T1728 (a) | — |
| **6** The conversation | Messages, replies and the customer, to read | T1722, T1726, T1728 (b) | — |
| **7** Answering | One person answers and resolves; tried in a browser | T1723, T1729, T1730 | A look, if you like |
| **8** Two agents | Take, assign, "who has it" | T1731–T1734 | — |
| **9** What became of it | States, templates, waiting, cancelling | T1735–T1739 | — |
| **10** Files | Pictures, voice, documents, marks, uploads | T1740–T1746 | A phone, for T1746 |
| **11** Stops, notes, labels, quick replies | The two small pages too | T1747–T1751 | — |
| **12** Finding, menu, history | All seven stories work, every text in both languages | T1752–T1755 | — |
| **13** The release | The nginx step with its log of times, the test with ten agents in development, the search in the logs | T1757, T1759–T1761 | — |
| **14** The end | Notes, guide, faults on purpose, the whole smoke, the review | T1762–T1767 | — |
| **15** Yours | Walkthrough, approval, merge, deploy, the short look at the server | T1768–T1776 | All of it |

**(a) and (b)** are the two halves of a task. T1712: (a) data-model §1–§3, §5, §6, §8 without the functions; (b) §4, §7 and the rest of §10. T1728: (a) the page, its list, stylesheet and script; (b) the conversation and the customer. The box is ticked after (b).

**Every group**
1. begins with this file, `research.md` §8 and `git status`, and with nothing else to remember;
2. adds what its own pages and acts need to `AccessMap` and `lang/ar.json`, and from group 8 on each of its acts to the table of T1731, so that nothing is left red for T1754. While working it runs the tests of its area only;
3. ends with `make check` green, run once at the end, its boxes ticked, its evidence in `research.md` §8, and the line "Next: group N" in `CLAUDE.md`;
4. is a good place for a commit. That is the operator's.

**If a session gets short in the middle of a group:** finish the task that is open, tick it, write into `research.md` §8 what is still red and why, and stop. No new task is begun then. **To go on,** say "Build group N of CM-M3", in the same session or a new one.

---

## Phase 1: Setup

- [x] T1701 Take over what CM-M2 has changed since `fb81701`, if anything (the operator says so; Git is theirs). Record the baseline in `research.md` §8 before any change: `make check` with the Python and PHP test counts, and the queries per page of `PanelQueryBudgetTest`.
- [x] T1702 [P] Write `tests/Feature/Concerns/SeedsInbox.php` on top of `SeedsMessages.php`: conversations with an age, a state, a person, replies in each state, notes, labels, stops and files; and `tests/platform/inbox_rows.py` for Python.
- [x] T1703 Measure in development, with the production image and its four threads (F170): one refresh of a page that exists, one plain address of the panel, and both by ten callers at once. Record them in `research.md` §8. Above 150 ms for one refresh, stop and
  bring the plan up to date first (`research.md` §6).

---

## Phase 2: Foundational (revision `0023`, permissions, the services' base; blocks every story)

### Tests

- [x] T1704 [P] Write `tests/platform/test_migration_0023.py` (FR-1657, data-model §10): up, down and up, empty and with `0022`'s conversations; schema and rights after "down" equal `0022`'s; "down" is refused (`inbox_in_use`) for a marked document, a reply cancelled by a person and a cleared stop, one at a time,
  and is not refused for a question that the system took back; which existing roles get which of the six permissions, one that was made by hand included.
- [x] T1705 [P] Write `tests/platform/test_privileges_0023.py` through the three logins (FR-1650, data-model §5, §8, D-CM-98): each cell, column by column. As `ai_control`: from every state to every other one, only `queued` → `cancelled` is let through, and no other column with it; as every login: nothing leaves
  `cancelled`.
- [x] T1706 [P] Write `tests/communication/test_reply_to_conversation.py` (FR-1617, FR-1618, FR-1622, FR-1624, FR-1631, SC-1602, Together T): each step and each refusal of T2; nothing is left behind after an error; the same request again, also by two connections at once; **two people at once, 100 times, exactly one stored.**
- [x] T1707 [P] Write `tests/communication/test_cancel_outbound.py` (FR-1630, Together C): each state; cancel against the sender's claim at once, 50 times: it is sent or cancelled, never both; the next reply of the conversation is due; the event.
- [x] T1708 [P] Write `tests/platform/test_inbox_views.py` (FR-1606, FR-1611, FR-1620, EC-7, data-model §3, Together H2): a table of cases for `conversation_waiting` (each state of a reply, a reaction, the system's question, a message that came late); `conversation_holder` for a person who left, is suspended, lost the permission,
  is a super admin; the order of `conversation_timeline`, and no message twice.
- [x] T1709 [P] Write `tests/communication/test_take_stop_back.py` (FR-1643…FR-1645, Together O, D-CM-104): each row of O4; `cleared` on two numbers and two contacts of one person; after it a reply is free, an offer is refused, and a new "STOP" stops and asks again.
- [x] T1710 [P] Write `tests/communication/test_inbox_pulse.py` (FR-1607, FR-1608, SC-1604, News Q3, Together R): each row of Q3 changes its mark, and nothing else does; the position goes up only; a message of another conversation; new for one person and not for another; no outgoing row and no event.
- [x] T1711 [P] Write `tests/platform/test_marked_documents.py` (FR-1636, FR-1639, SC-1607, data-model §7): mark, change, clear, with their events; refused for a file that we sent; the two retention classes never count the same file, and remove nothing; both scopes are registered.

### Implementation

- [x] T1712 Write `alembic/versions/0023_unified_inbox.py` (data-model §1–§10), and let `app/application/communication/stops.py` treat `cleared` as "nothing was said" where it looks for the last question. Make T1704–T1711 green. *(a) group 2, (b) group 3, both 2027-01-01. (b) brought `messages.stored_at` into the revision, the view and `test_inbox_views.py` (D-CM-113), and `contact_consent_history` (D-CM-115).*
- [x] T1713 Update the shared test tools: `tests/support/conformance.py` with the reason for its entry (data-model §9), `schema.py`, `php_seed.py`, `tests/communication/conftest.py`.
- [x] T1714 [P] Take the figure snapshot `tests/platform/test_figure_snapshot_0023.py` (FR-1654, SC-1612), as for `0022`.
- [x] T1715 [P] Extend `app/Support/Permission.php` with the six permissions (none is a management one, D-CM-110; `reply`, `assign`, `agreements`, `marked_documents` bring `inbox.view` with them), `lang/ar.json` with Page W7, and `PermissionCatalogueTest`, `PermissionMatrixTest`.
- [x] T1716 [P] Extend `app/Support/Audit.php` with the actions of Page H2 and the kinds `document_kind` and `stop`, and `AuditMetadataTest` (FR-1647, FR-1648): a name, a number, a file name and a text are refused.
- [x] T1717 Write `app/Services/InboxRules.php` (Together S1, S2, H3: lock, ask again, look up), `app/Services/InboxRefused.php` and `app/Support/InboxWords.php` (S3), the models `app/Models/InboxLabel.php` and `QuickReply.php`; with `tests/Feature/InboxRulesTest.php`.
- [x] T1718 Take `app/Services/ReplyService.php` out of `TestMessageService.php` (Together T6, D-CM-107): text, file and template become one reply. `TestMessageServiceTest` stays green unchanged.
- [x] T1719 Extend `tests/Support/AccessWalk.php` and `AccessMap.php` with the parts of pages in `app/Livewire` (F183, Page P4): their public methods and actions are walked too. See it fail with a planted part.
- [x] T1720 [P] Extend `scripts/check_communication.sh` and `tests/communication/test_check6.py` with planted files (FR-1649, SC-1611, Together N2): only `ReplyService` calls the two functions that store a reply; no address of another server in the inbox's views, stylesheet and script; the private names in log calls.

**Checkpoint**: `make check` is green; the database can do everything, and no page exists yet.

---

## Phase 3: User Story 1 — read and answer a customer (P1)

**Goal**: from "new" to "resolved" on one page.
**Independent test**: one number, one customer, no other page.

### Tests

- [X] T1721 [P] [US1] Write `tests/Feature/InboxListTest.php` (FR-1601…FR-1605, SC-1613, Page P1–P3, F1–F5, F7): order, tabs with their numbers, filters, "Show more", each part of a row, names that are empty, long or have invisible characters; the feature off; the same number of queries with 10 and 1,000 conversations.
- [x] T1722 [P] [US1] Write `tests/Feature/InboxConversationTest.php` (FR-1611…FR-1616, SC-1605, Page C, K1): each kind of 023 Receive P3, an answer to another message, a template with its values, former conversations; a text with HTML, a script, a `javascript:` address, letters that turn the direction; no address of another server in the page.
- [x] T1723 [P] [US1] Write `tests/Feature/InboxReplyTest.php` (FR-1622…FR-1624, Page E1, E2, Together T, Z). **(2)** pressed twice, one reply is stored; a refused reply leaves nothing behind and says so to the browser, which keeps the text. **(2, 6)** resolving with a message that was not drawn is refused. **(6)** the customer has a newer open conversation: it opens, and the text comes along.
  *Smaller since 2027-01-01.*
- [X] T1724 [P] [US1] Write `tests/Feature/InboxNewsTest.php` (FR-1607, FR-1610, FR-1651, News Q): who may ask; another organisation's conversation; a hidden tab records nothing; `no-store`; the number of queries.

### Implementation

- [X] T1725 [US1] Write `app/Support/InboxList.php`: the order and the 30 rows in two questions, the three numbers in one.
- [x] T1726 [US1] Write `app/Support/InboxTimeline.php`, `InboxCustomer.php` and `ShownText.php` (Page C4, F5): the items of `conversation_timeline` with their contents in a fixed number of questions. *`ShownText` has its names, phone numbers and lines since T1725 (2027-01-01).*
- [X] T1727 [US1] Write `app/Http/Controllers/InboxNews.php` and its address in `app/Providers/Filament/AdminPanelProvider.php`. Make T1724 green.
- [x] T1728 [US1] Write `app/Filament/Pages/Inbox.php`, `app/Livewire/InboxConversation.php`, `resources/views/filament/inbox/`, `public/css/inbox.css` and `public/js/inbox.js` (Page P, F, C, K, M, News J, D-CM-94, D-CM-95, D-CM-101). Settle the width beside Filament's menu (`research.md` §6). Make T1721 and T1722 green. *The part asks for `inbox.view` and the feature itself at every call (Page P4), and stands in `AccessMap::PARTS`; a test replays one of its calls without the permission.* **(a) and (b) built 2027-01-01.**
- [x] T1729 [US1] Write `app/Services/InboxService.php` with reply and state, and the field with its texts kept in the browser (Page E1, E2, E4). Make T1723 green.
- [x] T1730 [US1] **(try, agent)** Quickstart §1, steps 1–3, and each clause of News J and Page M in a real browser (FR-1610, FR-1656). Record it in `research.md` §8.

**Checkpoint**: one person can work with it.

---

## Phase 4: User Story 2 — two agents, one inbox (P1)

**Goal**: one customer gets one answer.
**Independent test**: two agents and an admin on the same conversations.

### Tests

- [x] T1731 [P] [US2] Write `tests/Feature/InboxAccessTest.php` (FR-1618…FR-1620, FR-1630, FR-1646, FR-1651, SC-1603, Together H3, H4, C1). **(1)** One table with each act once: with its permission alone, without it, in a colleague's conversation, in another organisation. Each act is called directly, not through its button. Every later group adds its acts.
  **Who may cancel a reply is part of it: the database does not check that** (T1733).
- [x] T1732 [P] [US2] Add to `InboxReplyTest.php` (US2, Together T3, G): **(2, 6)** the slower colleague is refused, is told who has it, and keeps the text; **(1)** a chosen colleague who left meanwhile, or may no longer reply, is refused. *Was `WorkingTogetherTest.php`.*

### Implementation

- [x] T1733 [US2] Add take, assign and "who has it" to `InboxService.php`, the part and its views (Page C8, E5, W2). Make T1731 and T1732 green.
  **The boundary of cancelling (operator, 2027-01-01).** Who may cancel is decided in the panel's service only: `cancel_outbound` checks that the person is a member and that the reply still waits, not that it is theirs. Look at every way to it: the service, the function with the panel's login, and a plain `UPDATE` of its four columns.
  Close what a person without the permission could use, in the function if possible (`0023` is deployed nowhere, so it may still change), and write the result into `research.md` §8.
  *Done on 2027-01-02:* the function asks now (D-CM-136, Together C5; `research.md` §8.10). `cancel` stands in the service and in T1731's table.
- [x] T1734 [US2] **(try, agent)** Quickstart §1, step 4, with two browsers.

**Checkpoint**: a team can work with it. The smallest useful whole.

---

## Phase 5: User Story 3 — know what became of a reply (P1)

**Goal**: nobody writes twice because they did not know.
**Independent test**: one reply in each state.

### Tests

- [x] T1735 [P] [US3] Add to `InboxReplyTest.php` (FR-1629, SC-1605, Page E8): **(2)** a reply that is "not confirmed" cannot be sent again, in the page or by calling a method. *Was `ReplyStatesTest.php`; the sentences are looked at in quickstart §1, step 5.*
- [x] T1736 [P] [US3] Add to `InboxReplyTest.php` (FR-1626, FR-1627, Page E5, Together T7): **(4)** after the 24 hours the inbox takes a template only; **(2)** a template for offers needs an agreement, asked again by the service. *Was `InboxFieldTest.php`.*
- [x] T1737 [US3] *Left out on 2027-01-01:* who may cancel stands in T1731's table, and the rest is proved by `tests/communication/test_cancel_outbound.py`.

### Implementation

- [x] T1738 [US3] Extend `app/Support/TemplateValues.php` and `app/Models/MessageTemplate.php` with the finished text, and offer the templates that fit (Page E7, C6). Make T1736 green. *The finished text is there since T1726 (2027-01-01): `TemplateValues::finished()`.*
- [x] T1739 [US3] Show states, reasons, "Write again" and "Cancel" with `app/Support/ReplyResult.php`, for all replies of a page in one question. Make T1735 and the line of cancelling in T1731 green. Quickstart §1, step 5.
  *From group 8 (2027-01-02):* the act `cancel` exists and its line in T1731 is green; the button, its words and "Too late" on the page are left.
  *Left by group 7:* when only `inbox.reply` is taken away while somebody types, the field is gone at the next drawing and the text with it. What stands in its place keeps the text with "Copy text" (Page E5, News J6).

**Checkpoint**: every state has its sentence.

---

## Phase 6: User Story 4 — pictures, voice messages and documents (P2)

**Goal**: files are seen where they belong, and marked ones only by some.
**Independent test**: one file of each kind, both ways.

### Tests

- [x] T1740 [P] [US4] Amend `tests/Feature/AttachmentDownloadTest.php` where 021 R changed, and write `ShownFileTest.php` (FR-1633, FR-1634, SC-1606, Files V, R). **(1)** an SVG, an HTML page, a script and a PDF called and announced as a picture; each allowed type once; the headers; one table of harmful names; who gets a received and a sent file, and that
  another organisation's is not there.
- [x] T1741 [P] [US4] Write `tests/Feature/MarkedDocumentsTest.php` (FR-1636…FR-1638, SC-1607, Files M). **(1)** a copied address after the mark, and after the conversation was given away; an entry before the first byte, and no byte without one; a request for a part. Who marks and clears stands in T1731's table.
- [x] T1742 [P] [US4] Extend `tests/Feature/UploadGuardTest.php` (FR-1632, Files U): **(1)** `inbox.reply` may upload, a Telegram moderator may not.

### Implementation

- [x] T1743 [US4] Write `app/Support/ShownFile.php` and `app/Http/Controllers/DownloadSentFile.php`; change `DownloadAttachment.php`, `MessageAttachment.php`, `MessageAttachmentPolicy.php`. Make T1740 green.
- [x] T1744 [US4] Show pictures, players, downloads and placeholders (Files V, M2, M7, Page W4), mark and clear. Make T1741 green.
- [x] T1745 [US4] Change `app/Http/Middleware/GuardUploads.php` and add the file to the field, with the browser's check. Make T1742 green.
  *From group 9 (2027-01-02):* templates that need a file are not offered yet (`MessageTemplate::needsNoFile()`, used in `InboxService::templates()`). Offer them here, with the field for their file. "Write again" is at refused texts only: say what a refused reply with a file gets.
- [x] T1746 [US4] **(try, operator and agent)** Quickstart §1, steps 6 and 7, with a phone; settle F177 and F180. *Done on 2027-01-02 (`research.md` §8.12): every kind from the operator's phone, and a picture and a PDF back. There was no iPhone, so F177 and F180 stay open for an iPhone only (Files L3).*

**Checkpoint**: nothing of a stranger runs, and a marked document is closed.

---

## Phase 7: User Story 5 — what a customer stopped (P2)

**Goal**: a stop is seen, and can be recorded and corrected.
**Independent test**: one customer who wrote it, one for whom an agent records it.

- [ ] T1747 [P] [US5] Write `tests/Feature/ConsentServiceTest.php` (FR-1643…FR-1645, Together O2, O3, O5). **(2)** a recorded stop holds from the time of its message; nothing is stored if the customer agreed later; an agreement is refused while everything is stopped. Permissions stand in T1731's table.
- [ ] T1748 [US5] Write `app/Services/ConsentService.php`, the lines of the customer and the menu of a message. Make T1747 green. *What is stopped, since when and by what, is shown since T1726 (2027-01-01): `InboxCustomer`. The acts are missing.*

**Checkpoint**: what the page says is what the rules use.

---

## Phase 8: User Story 6 — notes, labels and quick replies (P2)

**Goal**: a team keeps order in its own words.
**Independent test**: an Admin makes one of each, an Agent uses them.

- [ ] T1749 [P] [US6] One test that a note can never reach a customer: nothing that sends reads `conversation_notes` (FR-1640, Together Q1). **(1)** The permissions of notes, labels and quick replies stand in T1731's table. *Were three files; the lists are looked at in the smoke.*
- [ ] T1750 [US6] Write `app/Services/InboxLabelService.php`, `QuickReplyService.php`, and the pages `app/Filament/Pages/InboxLabels.php` and `QuickReplies.php`.
- [ ] T1751 [US6] Add the note's side of the field, labels at the customer, and the quick replies with their field (Page E1, E3, K1). Make T1749 green.

**Checkpoint**: labels and quick replies need nothing from us, for any kind of organisation.

---

## Phase 9: User Story 7 — nothing is forgotten (P2)

**Goal**: what is new is seen from everywhere, and a customer is found.
**Independent test**: two agents, five customers, one of them silent since yesterday.

- [ ] T1752 [P] [US7] Write `tests/Feature/CustomerSearchTest.php` (FR-1609, Page F6): **(1, 6)** one table of the usual ways to write a number, which find the customer, and a former number, which does not. Another organisation stands in T1731's table, the searched word in T1761. *`InboxBadgeTest.php` is left out.*
- [ ] T1753 [US7] Write `app/Support/CustomerSearch.php`, the number in the menu and in the tab's title (Page K2 with its hint too). Make T1752 green.

**Checkpoint**: all seven stories work.

---

## Phase 10: History, access and words

- [ ] T1754 [P] Bring `AccessMap` and `LeakageApplicationTest` up to date with the three pages and every act **(1)**. The sentences of the history and the Arabic are found missing by the tests that exist (FR-1647, FR-1651, FR-1655, SC-1603, SC-1611, SC-1612).
- [ ] T1755 Add the sentences of Page H2 to `AuditSentence.php` and `AuditNames.php`, and what is missing in `lang/ar.json`. Make T1754 green.

**Checkpoint**: every act has a name and a time, and every text is in both languages.

---

## Phase 11: The release

- [x] T1756 *Left out on 2027-01-01:* the script runs once. It is tried by hand in T1757.
- [ ] T1757 Change `infra/nginx/ai-control.injazedu.co.conf` and `injazedu-ai-limits.conf`; write `scripts/prod/sudo/07-inbox.sh`, with the log of times (News X1 to X3, X6). Try it once by hand against copies of the installed files: twice, with a file that is different, and with a failing `nginx -t`, which has to put everything back. Record it in `research.md` §8.
- [x] T1758 *Left out on 2027-01-01:* there is no drill on the server, so no guard and no tests of one (D-CM-132).
- [ ] T1759 Write `scripts/dev/inbox_load.py`, small and for development only (News D). It refuses a production `.env`.
- [ ] T1760 Run it in development for 30 minutes with the production image (SC-1608, SC-1609); record it. If four threads do not do it, change their number and the memory here, and run it again.
- [ ] T1761 Extend `tests/communication/test_no_text_in_logs.py` and `scripts/check_ingress_logs.sh` by what is new, and write one PHP test (FR-1648, SC-1610): **(1)** planted names, numbers, texts, file names and searched words on every path of the inbox are in no log, no address and no history. See it fail once with a planted log call.

---

## Phase 12: Polish

- [ ] T1762 [P] Add the dated notes of the plan's table "What changes in earlier contracts" to 017, 018, 020, 021, 023, the multi-tenant plan and the communication plan.
- [ ] T1763 [P] Write `docs/runbooks/inbox-guide.md` for teams of any kind, in English and Arabic: first day, taking, notes, marks, stops, what each sentence means. Update `docs/runbooks/production-deployment.md` and `intelligence-platform-runbook.md`; tell PF-M6a, CM-M4 and CM-M7 in their plans what they find here.
- [ ] T1764 Run `make check`; compare the queries per page and the figures with T1701 (SC-1612); record the counts.
- [ ] T1765 Put five deliberate faults into the code, one at a time, and see a test fail for each: the holder is only checked by the button; a file's announced type is used; a marked document opens without an entry; an offer leaves without an agreement; the search finds another organisation's customer. Record it.
- [ ] T1766 The rest of the smoke, quickstart §1, steps 8–10; record it.
- [ ] T1767 An independent review of security, of the separation of organisations and of "one press, one message, one person", by somebody who did not write the code. Every finding is fixed or answered in `research.md` §8; then `make check` again.

---

## Phase 13: The operator's steps

- [ ] T1768 **(operator, O1, O2)** The walkthrough with two people (quickstart §2, SC-1601), and a look at the Arabic. What stopped them is decided and changed.
- [ ] T1769 **(operator)** Approve the result.
- [ ] T1770 **(operator)** CM-M2 is merged, live at `0022` and checked the next day (023 T1603–T1607).
- [ ] T1771 **(operator)** Commit, open the PR and merge.
- [ ] T1772 **(operator)** The deploy alone (quickstart §3). The agent runs the read-only checks of step 3.
- [ ] T1773 **(operator)** The nginx step (quickstart §3, step 4). The agent checks from outside that the other sites are as before.
- [ ] T1774 **(operator and agent, O3)** The short look at the server (quickstart §4, News S1). Hand the watching of the pilot (News S2 to S4) to CM-M4, whose plan has it since 2027-01-01.
- [ ] T1775 The next day, the agent reads production again.
- [ ] T1776 Update the status in `CLAUDE.md`, the runbook §2, the communication plan §15 and `spec.md`.

---

## Dependencies

- T1702 blocks the tests of Phase 2 and later. T1703 can stop the plan. T1712 needs T1704–T1711 and blocks everything after it. T1717 needs T1712 and T1715; T1718 needs T1712.
- **US1** needs Phase 2. **US2** needs T1728 and T1729. **US3, US4, US5, US6** need US2, because every act asks who has the conversation (T1733); they do not need each other. **US7** needs T1725 and T1728.
- T1754 needs all pages. T1759 needs T1728 and T1757; T1774 needs T1773. T1760 needs T1743. T1764–T1767 come after everything before them. T1768–T1776 in order.
- **From the operator while it is built:** a phone for T1746. Everything else can be built without it.

**In parallel:** all tests of Phase 2; the tests of each story; after T1733 the stories 3, 4, 5 and 6; the documents of Phase 12.

## What each step gives

1. **Phases 1–3:** one person reads and answers. The first thing that can be used.
2. **+ US2:** a team does it without two answers. The smallest useful whole.
3. **+ US3, US4:** they see what became of it, and pictures and voice messages.
4. **+ US5, US6, US7, history and the release:** what a team needs every day. One deploy, after all of them.

## Coverage

| Plan | Requirements | Tasks |
|---|---|---|
| E1 the pages | FR-1601…FR-1605, FR-1611…FR-1616, FR-1641, FR-1642 | T1721, T1722, T1725–T1728, T1749–T1751 |
| E1 replying | FR-1623…FR-1632 | T1706, T1718, T1723, T1729, T1731, T1735, T1736, T1738, T1739, T1742, T1745 |
| E2 through functions | FR-1650 | T1705, T1712, T1717, T1720 |
| E3 refreshing | FR-1610, FR-1652, FR-1653, SC-1613 | T1703, T1710, T1724, T1727, T1730, T1754 |
| E4 what is new | FR-1606…FR-1608 | T1708, T1710, T1724, T1752, T1753 |
| E5 both languages | FR-1614, FR-1655, FR-1656 | T1722, T1730, T1754, T1755, T1768 |
| E6 nginx | FR-1635, FR-1652 | T1757 |
| E7 tests | FR-1649, FR-1651 | T1720, T1731, T1754 |
| E8 marked documents | FR-1633, FR-1634, FR-1636…FR-1639 | T1711, T1740, T1741, T1743, T1744 |
| E9 stops | FR-1643…FR-1645 | T1709, T1747, T1748 |
| Together | FR-1617…FR-1622, FR-1640 | T1706, T1708, T1731–T1734, T1749, T1751 |
| Finding | FR-1609 | T1752, T1753 |
| Access, history, logs | FR-1646…FR-1648 | T1715, T1716, T1731, T1754, T1755, T1761 |
| Unchanged, way back | FR-1654, FR-1657 | T1704, T1714, T1764 |
| SC-1601, SC-1602, SC-1603 | A5; —; A1, A6 | T1768; T1706; T1731, T1754 |
| SC-1604, SC-1605, SC-1606, SC-1607 | A7; —; —; A8 | T1710; T1722, T1735; T1740, T1746; T1711, T1741 |
| SC-1608, SC-1609 | A4 | T1760, T1774 |
| SC-1610, SC-1611, SC-1612, SC-1613 | —; A2, A3; —; — | T1761; T1720, T1754; T1714, T1754, T1764; T1721 |
| O1, O2, O3 | | T1768, T1774 |

## Review of the open test tasks, groups 7 to 15 (approved 2027-01-01)

Read against constitution I 1.1.0 and against what the existing tests prove. The tasks above follow it. Why the suite grew, and the work on its speed: `docs/plan/side/test-issue.md`. **18 new test files become 7.**

| Group | Task | Proposal | What stays, with its reason | What goes, and why |
|---|---|---|---|---|
| 7 | T1723 `InboxReplyTest` | **Smaller** | Pressing twice stores one reply, and a text that was refused is still there (2). Resolving is refused when a message came that the page has not drawn (2, 6). When the customer has a newer conversation, it opens and the text comes along (6) | Resolved conversation, answer to another conversation's message: `test_reply_to_conversation.py`. 4,096 and 4,097 characters: `TestMessageServiceTest` and the constraint test |
| 8 | T1731 `InboxAccessTest` | **Keep, as one table** | Each act once: with its permission, without it, in a colleague's conversation, in another organisation (1). Who may cancel a reply stands here too: **the database does not check it, only the panel does** | Every combination of owner, permission and organisation. All acts run through `InboxRules`, whose test already has own, free, a colleague's and somebody's who left |
| 8 | T1732 `WorkingTogetherTest` | **Join with T1723** | The slower colleague is refused, sees who has it and keeps the text (2, 6). Somebody who left meanwhile cannot be chosen (1) | Take, assign, set free: tested in the database (`test_functions.py`) |
| 9 | T1735 `ReplyStatesTest` | **Join with T1723** | A reply that is "not confirmed" cannot be sent again, by the page or by calling a method (2) | Every state, rule and code in two languages: `MetaWordsTest` and `PanelTranslationCoverageTest`; seen in the smoke, step 5 |
| 9 | T1736 `InboxFieldTest` | **Join with T1723** | An offer needs an agreement (2). After 24 hours the inbox takes a template only (4); the test message checks this in its own code, so its test does not cover the inbox | Order of the reasons: wording. Finished text, missing values, a template that was replaced: `TemplateValuesTest` and `TestMessageServiceTest`, which run the same `ReplyService` |
| 9 | T1737 `CancelReplyTest` | **Remove** | Who may cancel: one line in T1731's table | Too late, twice, and cancelling against sending: `test_cancel_outbound.py` |
| 10 | T1740 files | **Keep, smaller** | An SVG, an HTML page, a script and a PDF that are called pictures; each allowed type once; the headers; one table of harmful names; another organisation's file, received and sent (1) | A file of its own for sent files, and the longer lists: `test_file_kinds.py` has 36 cases |
| 10 | T1741 `MarkedDocumentsTest` | **Keep** | A copied address after the mark and after the conversation was given away; the entry before the first byte, and no byte without it; a request for a part (1) | Who may mark and clear goes into T1731's table |
| 10 | T1742 uploads | **Smaller** | `inbox.reply` may upload, a Telegram moderator may not (1) | Caption, wrong kind, too large: `ReplyServiceTest`, `TestMessageServiceTest` |
| 11 | T1747 `ConsentServiceTest` | **Keep, smaller** | A recorded stop holds from the time of the message; nothing is stored if the customer agreed later; an agreement is refused while everything is stopped (2) | Taking a stop back: `test_take_stop_back.py`. What is shown: `InboxConversationTest`. Permissions: T1731's table |
| 11 | T1749 notes, labels, quick replies | **Remove the three files** | One test: a note can never reach the customer (1). Permissions: T1731's table | Archive, names, filter: simple lists, looked at in the smoke |
| 12 | T1752 search and badge | **Smaller** | One table: a customer is found by the usual ways to write a number, and not by a former number (1, 6). Another organisation: T1731's table | `InboxBadgeTest`: what is new for whom is in `test_inbox_pulse.py` |
| 12 | T1754 existing suites | **Keep the guards only** | `AccessMap`, `LeakageApplicationTest` (1). The sentences of the history and the Arabic are checked by tests that find new ones by themselves | New cases in `RowButtonsTest`, `PanelArabicScreensTest` and `PanelQueryBudgetTest` |
| 13 | T1756 nginx script | **Remove, try by hand** | Before production, tried once against copies of the installed files: twice, with a changed file, and with a failing `nginx -t`. Recorded in `research.md` | It runs once. The script keeps the former files and puts them back itself |
| 13 | T1758 drill | **Remove** | | The drill on the server is not built (below) |
| 13 | T1761 planted words in logs | **Keep** | One PHP test over all paths of the inbox, its history included, and one more case each in the two existing checks (1) | The searched word is tested here only, not in T1752 too |
| 14 | T1765 ten faults | **Five** | The holder is checked only by the button; the announced type of a file is believed; a marked document opens without an entry; an offer leaves without an agreement; the search finds another organisation's customer | The other five are in parts with tests of their own in groups 2 to 5, or are low-risk |

**Not automated tests, and unchanged:** the tries in a browser and with a phone (T1730, T1734, T1746, T1766), `make check` (T1764), the independent review (T1767)
and the walkthrough (T1768).

**The files afterwards:** `InboxReplyTest`, `InboxAccessTest`, `ShownFileTest`, `MarkedDocumentsTest`, `ConsentServiceTest`, `CustomerSearchTest` and one for the logs.

**What changes in the approved spec:** SC-1603 ("every act and every permission has a test") is met by one table. SC-1605 (each state's sentence in both languages) is met
by the translation checks and the smoke. Both get a dated note.

**Decided by the operator on 2027-01-01: the test with ten agents does not run on the production server** (T1758, T1759, T1774, SC-1608). It needs a guard, a clean-up and their tests only because it runs beside
real services. The first measurement (T1703) found room for 74 calls a second with one processor core; ten agents ask 2.5 times a second. It runs in development
only (T1760), with a small script and no tests. T1774 becomes a short smoke after the deploy, and the pilot is watched (CM-M4-E6). The risk: the server's
slower, shared processors are then seen first with real agents.
