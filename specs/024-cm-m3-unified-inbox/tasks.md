# Tasks: CM-M3 — The unified inbox

**Input**: `specs/024-cm-m3-unified-inbox/` (spec, plan, research, data-model, contracts, quickstart)
**Tests**: required (constitution I; spec SC-1602…SC-1613). Tests come before implementation within each story.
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
| **13** The release | The nginx step, the test with ten agents in development, the search in the logs | T1756–T1761 | — |
| **14** The end | Notes, guide, faults on purpose, the whole smoke, the review | T1762–T1767 | — |
| **15** Yours | Walkthrough, approval, merge, deploy, the test on the server | T1768–T1776 | All of it |

**(a) and (b)** are the two halves of a task. T1712: (a) data-model §1–§3, §5, §6, §8 without the functions; (b) §4, §7 and the rest of §10. T1728: (a) the page, its list, stylesheet and script; (b) the conversation and the customer. The box is ticked after (b).

**Every group**
1. begins with this file, `research.md` §8 and `git status`, and with nothing else to remember;
2. adds what its own pages and acts need to `AccessMap`, `lang/ar.json`, `PanelQueryBudgetTest` and, from group 9 on, to the table of T1731, so that nothing is left red for T1754;
3. ends with `make check` green, its boxes ticked, its evidence in `research.md` §8, and the line "Next: group N" in `CLAUDE.md`;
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
- [ ] T1723 [P] [US1] Write `tests/Feature/InboxReplyTest.php` (FR-1621…FR-1624, Page E1, E2, Together T, Z): sent twice; a resolved conversation; a newer open one; resolving with a message that was not drawn; 4,096 and 4,097 characters; an answer to a message of another conversation.
- [X] T1724 [P] [US1] Write `tests/Feature/InboxNewsTest.php` (FR-1607, FR-1610, FR-1651, News Q): who may ask; another organisation's conversation; a hidden tab records nothing; `no-store`; the number of queries.

### Implementation

- [X] T1725 [US1] Write `app/Support/InboxList.php`: the order and the 30 rows in two questions, the three numbers in one.
- [x] T1726 [US1] Write `app/Support/InboxTimeline.php`, `InboxCustomer.php` and `ShownText.php` (Page C4, F5): the items of `conversation_timeline` with their contents in a fixed number of questions. *`ShownText` has its names, phone numbers and lines since T1725 (2027-01-01).*
- [X] T1727 [US1] Write `app/Http/Controllers/InboxNews.php` and its address in `app/Providers/Filament/AdminPanelProvider.php`. Make T1724 green.
- [x] T1728 [US1] Write `app/Filament/Pages/Inbox.php`, `app/Livewire/InboxConversation.php`, `resources/views/filament/inbox/`, `public/css/inbox.css` and `public/js/inbox.js` (Page P, F, C, K, M, News J, D-CM-94, D-CM-95, D-CM-101). Settle the width beside Filament's menu (`research.md` §6). Make T1721 and T1722 green. *The part asks for `inbox.view` and the feature itself at every call (Page P4), and stands in `AccessMap::PARTS`; a test replays one of its calls without the permission.* **(a) and (b) built 2027-01-01.**
- [ ] T1729 [US1] Write `app/Services/InboxService.php` with reply and state, and the field with its texts kept in the browser (Page E1, E2, E4). Make T1723 green.
- [ ] T1730 [US1] **(try, agent)** Quickstart §1, steps 1–3, and each clause of News J and Page M in a real browser (FR-1610, FR-1656). Record it in `research.md` §8.

**Checkpoint**: one person can work with it.

---

## Phase 4: User Story 2 — two agents, one inbox (P1)

**Goal**: one customer gets one answer.
**Independent test**: two agents and an admin on the same conversations.

### Tests

- [ ] T1731 [P] [US2] Write `tests/Feature/InboxAccessTest.php` (FR-1618…FR-1620, FR-1646, FR-1651, SC-1603, Together H3, H4): a table of every act × own, free, a colleague's, of somebody who left × each permission, a super admin and none × this and another organisation. Every act is called directly, not through its button.
- [ ] T1732 [P] [US2] Write `tests/Feature/WorkingTogetherTest.php` (US2, Together T1–T5, G): take, first reply, slower colleague with their text, assign, set free; who is in the list of colleagues, and that a chosen one who left meanwhile is refused.

### Implementation

- [ ] T1733 [US2] Add take, assign and "who has it" to `InboxService.php`, the part and its views (Page C8, E5, W2). Make T1731 and T1732 green.
- [ ] T1734 [US2] **(try, agent)** Quickstart §1, step 4, with two browsers.

**Checkpoint**: a team can work with it. The smallest useful whole.

---

## Phase 5: User Story 3 — know what became of a reply (P1)

**Goal**: nobody writes twice because they did not know.
**Independent test**: one reply in each state.

### Tests

- [ ] T1735 [P] [US3] Write `tests/Feature/ReplyStatesTest.php` (FR-1628, FR-1629, SC-1605, Page E8, E9): each state of 023 W3, each rule, each code of W4, in both languages; "Write again" for a refused one only; no way to send again for "not confirmed", in the page or by calling a method.
- [ ] T1736 [P] [US3] Write `tests/Feature/InboxFieldTest.php` (FR-1625…FR-1627, Page E5–E7, Together T7): each reason in its order; the end of the 24 hours; which templates are offered, with and without an agreement; the finished text; a missing value; a template that changed meanwhile.
- [ ] T1737 [P] [US3] Write `tests/Feature/CancelReplyTest.php` (FR-1630, Together C): the author, a colleague, who may assign; too late; twice.

### Implementation

- [ ] T1738 [US3] Extend `app/Support/TemplateValues.php` and `app/Models/MessageTemplate.php` with the finished text, and offer the templates that fit (Page E7, C6). Make T1736 green. *The finished text is there since T1726 (2027-01-01): `TemplateValues::finished()`.*
- [ ] T1739 [US3] Show states, reasons, "Write again" and "Cancel" with `app/Support/ReplyResult.php`, for all replies of a page in one question. Make T1735 and T1737 green. Quickstart §1, step 5.

**Checkpoint**: every state has its sentence.

---

## Phase 6: User Story 4 — pictures, voice messages and documents (P2)

**Goal**: files are seen where they belong, and marked ones only by some.
**Independent test**: one file of each kind, both ways.

### Tests

- [ ] T1740 [P] [US4] Amend `tests/Feature/AttachmentDownloadTest.php` where 021 R changed, and write `ShownFileTest.php`, `DownloadSentFileTest.php` (FR-1633, FR-1634, SC-1606, Files V, R): each row of R2; each type by its first bytes; an SVG, an HTML page, a script and a PDF called and announced as a picture; names with paths,
  invisible characters and without an ending; a part of a file; the headers.
- [ ] T1741 [P] [US4] Write `tests/Feature/MarkedDocumentsTest.php` (FR-1636…FR-1638, SC-1607, Files M): who marks, opens, clears; a copied address after the mark, and after the conversation was given away; an entry before the first byte, and no byte without one; a request for a part.
- [ ] T1742 [P] [US4] Extend `tests/Feature/UploadGuardTest.php` and `InboxReplyTest.php` (FR-1623, FR-1632, Files U): `inbox.reply` may, Telegram moderators may not; a picture and a PDF with a caption; a wrong kind and one that is too large, before and after the upload.

### Implementation

- [ ] T1743 [US4] Write `app/Support/ShownFile.php` and `app/Http/Controllers/DownloadSentFile.php`; change `DownloadAttachment.php`, `MessageAttachment.php`, `MessageAttachmentPolicy.php`. Make T1740 green.
- [ ] T1744 [US4] Show pictures, players, downloads and placeholders (Files V, M2, M7, Page W4), mark and clear. Make T1741 green.
- [ ] T1745 [US4] Change `app/Http/Middleware/GuardUploads.php` and add the file to the field, with the browser's check. Make T1742 green.
- [ ] T1746 [US4] **(try, operator and agent)** Quickstart §1, steps 6 and 7, with a phone; settle F177 and F180.

**Checkpoint**: nothing of a stranger runs, and a marked document is closed.

---

## Phase 7: User Story 5 — what a customer stopped (P2)

**Goal**: a stop is seen, and can be recorded and corrected.
**Independent test**: one customer who wrote it, one for whom an agent records it.

- [ ] T1747 [P] [US5] Write `tests/Feature/ConsentServiceTest.php` (FR-1643…FR-1645, Together O, Page C7, W6): what is shown for each source, on two numbers; each act with its permission; O2 to O5 with their refusals; the time of the message counts.
- [ ] T1748 [US5] Write `app/Services/ConsentService.php`, the lines of the customer and the menu of a message. Make T1747 green. *What is stopped, since when and by what, is shown since T1726 (2027-01-01): `InboxCustomer`. The acts are missing.*

**Checkpoint**: what the page says is what the rules use.

---

## Phase 8: User Story 6 — notes, labels and quick replies (P2)

**Goal**: a team keeps order in its own words.
**Independent test**: an Admin makes one of each, an Agent uses them.

- [ ] T1749 [P] [US6] Write `tests/Feature/InboxNotesTest.php`, `InboxLabelsTest.php` and `QuickRepliesTest.php` (FR-1640…FR-1642, Together Q, Page Q): a note cannot leave; an archived label stays and cannot be put on; a name that exists in the archive; the filter; both pages with and without the permission.
- [ ] T1750 [US6] Write `app/Services/InboxLabelService.php`, `QuickReplyService.php`, and the pages `app/Filament/Pages/InboxLabels.php` and `QuickReplies.php`.
- [ ] T1751 [US6] Add the note's side of the field, labels at the customer, and the quick replies with their field (Page E1, E3, K1). Make T1749 green.

**Checkpoint**: labels and quick replies need nothing from us, for any kind of organisation.

---

## Phase 9: User Story 7 — nothing is forgotten (P2)

**Goal**: what is new is seen from everywhere, and a customer is found.
**Independent test**: two agents, five customers, one of them silent since yesterday.

- [ ] T1752 [P] [US7] Write `tests/Feature/CustomerSearchTest.php` (FR-1609, FR-1648, Page F6): `+966 5…`, `05…`, `00966…`, spaces, Arabic digits, four digits that begin with a zero, a part of a name; a former number does not find; another organisation; the word is in no address, session or log. And `InboxBadgeTest.php` (FR-1608, FR-1653):
  the number for two people, and one query more on other pages, none without the permission.
- [ ] T1753 [US7] Write `app/Support/CustomerSearch.php`, the number in the menu and in the tab's title (Page K2 with its hint too). Make T1752 green.

**Checkpoint**: all seven stories work.

---

## Phase 10: History, access and words

- [ ] T1754 [P] Extend `AuditSentenceTest`, `AuditHistoryTest`, `AccessWalkTest`, `LeakageApplicationTest`, `RowButtonsTest`, `PanelArabicScreensTest`, `PanelTranslationCoverageTest`, `PanelQueryBudgetTest` with the three pages and every act (FR-1647, FR-1651, FR-1655, SC-1603, SC-1611, SC-1612).
- [ ] T1755 Add the sentences of Page H2 to `AuditSentence.php` and `AuditNames.php`, and what is missing in `lang/ar.json`. Make T1754 green.

**Checkpoint**: every act has a name and a time, and every text is in both languages.

---

## Phase 11: The release

- [ ] T1756 [P] Write `tests/unit/test_inbox_nginx_script.py` (FR-1635, FR-1652, News X), in the way of `test_panel_uploads_script.py`: against copies of the installed files; twice changes nothing; a file that is different is refused; a failing `nginx -t` puts everything back. With nginx 1.24 in a container: 100 files wait and none is
  refused, "anything new?" is counted apart, 8 and 10 uploads.
- [ ] T1757 Change `infra/nginx/ai-control.injazedu.co.conf` and `injazedu-ai-limits.conf`; write `scripts/prod/sudo/07-inbox.sh`. Make T1756 green.
- [ ] T1758 [P] Write `tests/unit/test_inbox_drill.py` (News D, G): what each line needs to say "pass"; each limit of the guard, crossed once; limits can only be made stricter; the ending after an error, Ctrl-C and a closed terminal.
- [ ] T1759 Write `app/scripts/inbox_drill.py`, `inbox_drill_setup.py` and `scripts/prod/inbox-drill.sh`. Make T1758 green.
- [ ] T1760 Run the drill in development for 30 minutes with the production image (SC-1608, SC-1609); record it. If four threads do not do it, change their number and the memory here, and run it again.
- [ ] T1761 Extend `tests/communication/test_no_text_in_logs.py`, `scripts/check_ingress_logs.sh` and a PHP test of the same kind (FR-1648, SC-1610): planted names, numbers, texts, file names and searched words on every path of the inbox, its nginx and the history. See it fail once with a planted log call.

---

## Phase 12: Polish

- [ ] T1762 [P] Add the dated notes of the plan's table "What changes in earlier contracts" to 017, 018, 020, 021, 023, the multi-tenant plan and the communication plan.
- [ ] T1763 [P] Write `docs/runbooks/inbox-guide.md` for teams of any kind, in English and Arabic: first day, taking, notes, marks, stops, what each sentence means. Update `docs/runbooks/production-deployment.md` and `intelligence-platform-runbook.md`; tell PF-M6a, CM-M4 and CM-M7 in their plans what they find here.
- [ ] T1764 Run `make check`; compare the queries per page and the figures with T1701 (SC-1612); record the counts.
- [ ] T1765 Put ten deliberate faults into the code, one at a time, and see a test fail for each: the reply does not lock; the holder is only checked by the button; `queued` can come back; a late message counts as answered; a file's announced type is used; a marked document opens without an entry; a stop is taken back with an
  older message; `cleared` counts as an agreement; the news of another organisation; the searched word in the address. Record it.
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
- [ ] T1774 **(operator, O3)** The test with ten agents on the server (quickstart §4, SC-1608). The agent reads its lines.
- [ ] T1775 The next day, the agent reads production again.
- [ ] T1776 Update the status in `CLAUDE.md`, the runbook §2, the communication plan §15 and `spec.md`.

---

## Dependencies

- T1702 blocks the tests of Phase 2 and later. T1703 can stop the plan. T1712 needs T1704–T1711 and blocks everything after it. T1717 needs T1712 and T1715; T1718 needs T1712.
- **US1** needs Phase 2. **US2** needs T1728 and T1729. **US3, US4, US5, US6** need US2, because every act asks who has the conversation (T1733); they do not need each other. **US7** needs T1725 and T1728.
- T1754 needs all pages. T1759 needs T1728 and T1757. T1760 needs T1743. T1764–T1767 come after everything before them. T1768–T1776 in order.
- **From the operator while it is built:** a phone for T1746. Everything else can be built without it.

**In parallel:** all tests of Phase 2; the tests of each story; after T1733 the stories 3, 4, 5 and 6; T1756 and T1758; the documents of Phase 12.

## What each step gives

1. **Phases 1–3:** one person reads and answers. The first thing that can be used.
2. **+ US2:** a team does it without two answers. The smallest useful whole.
3. **+ US3, US4:** they see what became of it, and pictures and voice messages.
4. **+ US5, US6, US7, history and the release:** what a team needs every day. One deploy, after all of them.

## Coverage

| Plan | Requirements | Tasks |
|---|---|---|
| E1 the pages | FR-1601…FR-1605, FR-1611…FR-1616, FR-1641, FR-1642 | T1721, T1722, T1725–T1728, T1749–T1751 |
| E1 replying | FR-1623…FR-1632 | T1706, T1718, T1723, T1729, T1735–T1739, T1742, T1745 |
| E2 through functions | FR-1650 | T1705, T1712, T1717, T1720 |
| E3 refreshing | FR-1610, FR-1652, FR-1653, SC-1613 | T1703, T1710, T1724, T1727, T1730, T1754 |
| E4 what is new | FR-1606…FR-1608 | T1708, T1710, T1724, T1752, T1753 |
| E5 both languages | FR-1614, FR-1655, FR-1656 | T1722, T1730, T1754, T1755, T1768 |
| E6 nginx | FR-1635, FR-1652 | T1756, T1757 |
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
