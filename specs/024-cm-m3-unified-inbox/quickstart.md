# Quickstart: CM-M3 — The unified inbox

**Spec**: [spec.md](spec.md) · **Contracts**: [the page](contracts/inbox-page.md), [working together](contracts/working-together.md), [files](contracts/files.md), [news and load](contracts/news-and-load.md)

## 0. Before you start (development)

```sh
docker compose --env-file .env -f infra/docker-compose.yml --profile tools build migrate   # it may be stale
make migrate                                                                               # 0022 → 0023
make up
```

The test number of CM-M2 stays connected. For a message from a phone, the ngrok window of 023 quickstart §1 has to be open.

## 1. Development smoke

Recorded in `research.md` §8. **No name, number or text of a real person goes into the evidence.** (agent) unless it says otherwise.

**After step 2, reading**
1. With 1,000 invented conversations: the list, its order, filters, "Show more"; one refresh with the production image, in ms.
2. In a browser, wide and 390 points, English and Arabic, light and dark: one part at a time, back and forward, the keyboard, long names, a text with HTML in it.
3. A message arrives while something is typed, a window is open, and one has scrolled up: nothing moves. The connection is cut and comes back.

**After step 3, together**

4. Two browsers, two agents and an admin: US2's six scenarios. The race of SC-1602 runs in the tests.

**After step 4, what became of it**

5. With the scripted Meta: each state, each rule, each refusal; a reply that waits, cancelled; the 24 hours end while something is typed.

**After step 5, files**

6. **(operator)** From a phone: a picture, a voice message, a video, a PDF, a sticker, a place, a contact card, a reaction. From the panel: a picture and a PDF back. On your iPhone: does the voice message play? (F177)
7. An SVG, an HTML page and a script, each called `.jpg` (SC-1606). A marked document as each role, by its copied address too (SC-1607).

**At the end**

8. `make check`, `make check-ingress-logs`, and the search for planted names, numbers, texts, file names and searched words in all logs and the history (SC-1610).
9. `scripts/dev/inbox_load.py` with the production image, 30 minutes (SC-1608, SC-1609).
10. The queue, incidents, alerts and figures look as before (SC-1612).

## 2. The walkthrough (operator, O1 and O2)

Two people who have never seen the inbox, in Arabic, with a real phone and the test number. You read them one line at a time and do not help:

1. A customer has written. Find who waits longest, and answer.
2. Send them a picture. Then say how you know that it was read.
3. Your colleague should take over. Give them the conversation.
4. Leave a note for your colleague that the customer does not see.
5. The customer sent an identity card. See to it that not everybody can open it.
6. The customer writes that they want no more advertising. Record it.
7. The matter is done. Close it.
8. A customer calls whose number ends with 4567. Find what they wrote.
9. Write to somebody whose last message is two days old.

**Good:** both finish without help (SC-1601). Each place where somebody stops for longer than half a minute is written down, and we decide together what changes.

You (O2) also look at every Arabic text of the page's contract, W1 to W8.

## 3. Production: deploy

**First:** CM-M2 is merged and live at `0022`, and its next-day check was good. A quiet hour on a working day; this release alone.

1. **Commit, open the PR and merge.**
2. **On the server:**
   ```sh
   cd /var/www/injazedu-ai/repo
   git fetch origin && git checkout --detach <merged-commit-sha>
   scripts/prod/deploy.sh <merged-commit-sha>     # dump, 0022 → 0023
   ```
   **Do not use the rollback line that the deploy prints;** use §5.
3. **The agent checks, read-only:** revision `0023`; the rights of data-model §8; the feature is on for InjazEdu only; which roles got which permission; the logs; `/health`; moderation and its figures as before.
4. **The nginx step:**
   ```sh
   ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && sudo bash scripts/prod/sudo/07-inbox.sh'
   ```
5. **Look at it:** the menu has "Inbox", and it says that no number is connected yet. Telegram moderators do not see it.
6. **The next day,** the agent reads again.

## 4. A short look at the server (operator and agent, O3)

*Amended on 2027-01-01: it replaces the drill with ten agents.* After §3, about 10 minutes. No customer can be there yet: no number is connected before the pilot.

1. **(operator)** Open Inbox, Quick replies and Labels, in Arabic and on a phone. Leave the inbox open for five minutes: no "Not up to date", no sign-out.
2. **(operator)** Make a label and a quick reply, and archive them.
3. **(agent, read-only)** Of these minutes, from nginx's log of the panel (News X6): every call 200; how long "anything new?" and the pages took (half, 95 %, longest); no 429 and no 5xx. Beside it: `docker stats`, free memory, and whether the model worked.
4. **(agent)** `/health`, the other sites and the moderation figures are as before.

**The pilot is watched with the same numbers** (News S2 to S4). If agents find it slow, their times are compared with the model's minutes first.

## 5. Rollback

- **At once, without a deploy:** Platform › Features › Inbox, off. Messages still arrive and are stored. Replies that wait still leave; cancel them first, or switch off sending in Channels.
- **The nginx step only:** the script prints the folder with the former files and the command to put them back.
- **The whole release,** while no document is marked, no reply was cancelled by a person and no stop was cleared. Downgrade with the **current** image first:
  1. take a dump;
  2. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0022`;
  3. `scripts/prod/deploy.sh <the commit that ran before>`.
- **Afterwards** the downgrade is refused (`inbox_in_use`). Switch the feature off, and repair forward.

## 6. When something is wrong

| The page says or does | Look at |
|---|---|
| "Not up to date" stays | The connection; then nginx's log for 429 at `/inbox/news` |
| A colleague is not in "Assign to" | Members: active? Roles: "Reply"? |
| A file "is on its way" for long | System health › Channel files |
| No field to write in | The sentence in its place says why |
| A conversation cannot be resolved | A message arrived that was not shown yet. It appears within seconds |

## 7. What comes next

- **PF-M6a,** then **CM-M4:** the pilot with InjazEdu's number, with greeting and away messages.
- **CM-M8a:** campaigns, and an organisation's own stop words. **CM-M7:** teams, searching in texts, hidden numbers.
