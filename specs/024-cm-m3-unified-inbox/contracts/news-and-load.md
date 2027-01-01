# Contract: "anything new?", nginx and the test with ten agents

**Requirements**: FR-1607, FR-1608, FR-1610, FR-1635, FR-1652, FR-1653, SC-1608, SC-1609 · **Decisions**: D-CM-85, D-CM-93, D-CM-96, D-CM-108, D-CM-112

## Q — The question

- **Q1** `POST /admin/{organisation}/inbox/news`, for `inbox.view`, with the same checks as every page. It carries: the open conversation or none, and the last message that the page has drawn, if the tab is visible.
- **Q2** It records what was shown (working-together R), then calls `inbox_pulse`, and answers:

  ```json
  {"list": "9f2c…", "conversation": "41ab…", "new": 3}
  ```

  Two marks and a number. The marks are hashes; nothing can be read from them. A conversation of another organisation has no mark and records nothing.
- **Q3 What changes a mark:**

  | Mark | Changes with |
  |---|---|
  | list | a new message, a new reply, an event of any conversation, a reply that was refused, blocked, cancelled, is not confirmed or begins to wait, a delivery that failed, the person's number |
  | conversation | a message, an event or a note in it; the state of each of its replies; the state and mark of each of its files; whether its number can send; what the customer has stopped; *who has it (added 2027-01-01, D-CM-116)* |

- **Q4** It draws nothing, and starts no Livewire part. Its answer is `no-store`.

## J — What the browser does

- **J1** It asks every 4 seconds. In a hidden tab every 30, and at once when the tab comes back. After an own act at once.
  **Settled (2027-01-01, D-CM-134):** then the list is drawn at once too, and does not wait for J3's 10 seconds.
- **J2** One question at a time. The next one is planned when the last one is answered.
- **J3** A changed conversation mark draws the conversation again. A changed list mark draws the list again, at most every 10 seconds. The list is drawn at least every minute (D-CM-112).
- **J4** Drawing again never touches: what is typed or chosen, an open window, the place in the text, a player that plays. If somebody has scrolled up, a line says how many new messages there are.
- **J5 No answer, or an error:** a line says "Not up to date", and it asks again after 4, 8, 16 and then every 30 seconds.
- **J6 Signed out, or the permission is gone:** it stops asking and says so. The typed text stays, with "Copy text".
- **J7** The tab's title and the number beside the heading show `new`. The clocks ("waits 12 min", "23 h left") run in the browser, from times that the server gave.

## X — nginx

- **X1** Two zones, by internet address, and two locations in the panel's site:

  | Location | Limit |
  |---|---|
  | `/admin/<organisation>/inbox/news` | 10 a second, 20 more at once; more: 429 |
  | `/admin/<organisation>/(attachments\|sent-files)/<number>` | 10 a second; up to 100 more **wait** and are not refused |

- **X2** Uploads: 8 and 10 in place of 3 and 5 (files U2). Everything else stays under the panel's 10 a second.
- **X3** `scripts/prod/sudo/07-inbox.sh`, in the way of `06-panel-uploads.sh`: it changes only these places, keeps the former files, tests, and puts them back if anything is not as it should be. A second run changes nothing. The other sites'
  files are never read or written.
- **X4** Without this step the inbox works, but all of it shares the 10 calls a second.
- **X5** nginx's log has addresses with an ID in them, and never a name, a number or a searched word.
- **X6** (added 2027-01-01, D-CM-132) The panel's site writes one line for each call into a log of its own: time, method, path without what follows `?`, status, how long the call took, and how long the panel took. That is how the pilot is watched.
  A format like that of `injazedu-ai-hooks.conf`; no new service and no new tool.

## D — The test with ten agents

**Amended (operator, 2027-01-01, D-CM-132): in development only.** The drill on the server, its guard (G) and their tests are not built.

- **D1** One small script, `scripts/dev/inbox_load.py`, 30 minutes, or 5 with `--short`. It refuses to run where `.env` says production.
- **D2** It makes, for itself only: the database `injaz_ai_inbox_test`, with every table and right and **not one row of ours**; 20,000 invented conversations with 300,000 messages, 1,000 of them open; twelve invented accounts; a panel from the
  production image, with its own key, 512 MB, and four threads; an nginx with our real files, so that its limits are the real ones. At the end they are removed.
- **D3** Ten agents from one internet address. Each signs in, asks every 4 seconds, draws the list and the conversation when a mark changes, opens another conversation every 30 seconds, and writes a reply every 2 minutes. Meanwhile a new message
  arrives every 2 seconds. No worker runs there, so nothing leaves.
- **D4** For 2 minutes, two more people open a conversation with 30 pictures of 3 MB each, again and again (SC-1609).
- **D5** It prints: 95 % of the list's and conversation's refreshes, and the same in the 2 minutes of D4 (wanted: under 300 ms); 5xx and 429 (none); busy threads (under 70 %); every reply stored once; memory.

## S — The server (added 2027-01-01)

- **S1 After the deploy and the nginx step,** about 10 minutes (quickstart §4): the pages open, "anything new?" answers, the other sites answer as before. No invented customer, no number connected.
- **S2 During the pilot (CM-M4),** the agent reads once a day in the first week, then once a week: X6's times of "anything new?" and of the page's refreshes (half, 95 %, longest), 429 and 5xx, each beside the processor, the memory and whether the
  model was working in that minute.
- **S3 What is known of this server:** its host pauses all six processors for 30 to 143 ms in the first seconds of a minute, and **no graph on the server shows it** (021 F90). The model fills processors 1 to 5 while it works (021 F87). So the times of the
  calls are what counts, not the processor's graph.
- **S4 When to act:** 95 % of the refreshes above 300 ms over an hour of work, or any 5xx or 429 of an agent. First see whether the slow calls fall into the model's minutes or into the first seconds of a minute. Then, in this order: fewer processors for the
  model (`OLLAMA_CPUSET`, with `OLLAMA_THREADS`, runbook §8), more threads for the panel, a server with processors of its own.

## N — Never

- **N1** The load test never runs on the production server, and never against development's or production's data.
- **N2** No change of a real nginx, panel or Postgres setting for it.
- **N3** No question to another server, from the page or the panel.

## L — Limitations

- **L1** On other pages the number in the menu is the one of when the page was loaded.
- **L2** A tab that stays open keeps its person signed in, as the attention queue does today (F171).
- **L3** The load test says nothing of the server's slower, shared processors. That is first seen with real agents, in the pilot (S2).
- **L4** Browsers slow down hidden tabs. The title may be up to a minute late there.
