# Quickstart: CM-M2 — WhatsApp, for real

**Spec**: [spec.md](spec.md) · **Contracts**: [asking Meta](contracts/asking-meta.md), [receiving](contracts/receiving.md), [sending](contracts/sending.md), [the panel](contracts/channels-panel.md)

## 0. Before you start (development)

```sh
docker compose --env-file .env -f infra/docker-compose.yml --profile tools build migrate   # it may be stale
make migrate                                                                               # 0021 → 0022
make up                                                                                    # builds the panel and starts ai-media
```

Invented apps, accounts and numbers from PF-M4b's smoke are removed by the agent first, with the migrator's login (022 quickstart §1). Meta does not know them, so nothing could be done with them.

## 1. The test number (operator, once; about 30 minutes)

You need these from CM-M0. None of them goes into a file, a chat or the repository.

1. In Meta's App Dashboard, an app of InjazEdu's own business with WhatsApp added. It has a **test number** and a **test account** for free.
2. Under WhatsApp › API Setup: add your own phones as recipients (O1). A test number writes to nobody else.
3. A **System User** token for this app, with `whatsapp_business_management` and `whatsapp_business_messaging`, and the test account assigned to that user. Once with 60 days: the renewal is tried with it.
4. In WhatsApp Manager: at least one approved template. `hello_world` is there already. One with an image and a value would be useful.

**The temporary address** (EC-3). For a few hours, a tunnel of your choice leads to the webhook service only:

```sh
# The tool is your choice; ngrok is installed on this Mac. The port is INGRESS_HOST_PORT, by default 18090.
# --inspect=false: otherwise ngrok keeps every message readable at 127.0.0.1:4040.
ngrok http 18090 --inspect=false
```

Set `WEBHOOK_BASE_URL` in `.env` to the address that it prints, start the panel again, and copy the address and the verify token from **Channels** into Meta: WhatsApp › Configuration. Subscribe the fields `messages`,
`message_template_status_update`, `message_template_quality_update`, `message_template_components_update`, `template_category_update`, `phone_number_quality_update`, `phone_number_name_update`, `account_update`,
`account_alerts`, `account_review_update`, `business_capability_update` and `user_preferences` (O2). Where each value stands in Meta: `docs/runbooks/whatsapp-connecting.md`.

Never open the tunnel to the panel's port. Close it when you stop for the day: Meta keeps trying for 7 days.

## 2. Development smoke

Recorded in `research.md` §10. **No name, number, token or text of a real person goes into the evidence.**

**After step 2, connect**
1. **(operator)** With a stopwatch: from an empty Channels page to a number whose steps are done up to "Registered". (SC-1508)
2. **(operator)** Test connection with: a wrong character in the token; a token of another app; a token without one of the rights; a wrong account ID; a wrong app secret. Each has its own sentence.
3. **(agent)** Try to confirm an account without Meta's answer, as each of the logins, the migrator's too. (SC-1509)
4. **(agent)** Read what Meta sent back about the test number, and settle F160: which field says "not registered". Correct G5 if needed.

**After step 3, receive**

5. **(operator)** From a phone: a text, an image with a caption, a voice message, a video, a document, a sticker, a location, a contact, a reaction, an answer to a message, an edited message. (SC-1502)
6. **(agent)** Each is in the database with its kind; the files are stored, and 95 of 100 within 60 seconds (30 files; SC-1503). A delivery takes under 5 seconds. (SC-1515)
7. **(agent)** The server's name in a file's address, for the list of D-CM-58.
8. **(operator)** What a stop stops (T1611; FR-1563…FR-1566). Subscribe `user_preferences` first. Then from the phone, with a look at the answer each time:
   write "stop offers", then "start offers"; write "stop": one question arrives; write "stop" again; write "start"; switch the offers off in WhatsApp's own setting, and on again.

**After step 4, reply**

9. **(operator)** Test message: a text, an image, a PDF; answer a certain message. Watch "delivered" and "read". (SC-1502)
10. **(operator)** `hello_world` to a phone that has not written for a day; and a text to it, which must be refused without a call. (SC-1505)
11. **(agent)** To a WhatsApp ID instead of a phone number (F131); our reference in the status (F162); a document's name in a template's header.
12. **(operator)** Revoke the token in Meta. Within a minute after the next test message: blocked, banner, badge. Enter a new one: it sends again without another click. (SC-1506)
13. **(agent)** Ask for a renewal of the 60-day token at once, while test messages go out. (SC-1510)

**At the end**

14. **(agent)** `make check`, `make check-ingress-logs`, and the search for planted values in all logs. (SC-1514)
15. **(operator)** The pages in Arabic, and on a phone. The queue, incidents, alerts and figures look as before. (SC-1516)

## 3. Production: deploy

**First:** PF-M4b is live (`0021`), and its next-day check is good. The drill does not have to have passed for this deploy; it has to for §4. A quiet hour on a working day; this release alone.

1. **Commit, open the PR and merge.**
2. **On the server:**
   ```sh
   cd /var/www/injazedu-ai/repo
   git fetch origin && git checkout --detach <merged-commit-sha>
   scripts/prod/deploy.sh <merged-commit-sha>     # dump, 0021 → 0022, the new service ai-media
   ```
   **Do not use the rollback line that the deploy prints;** use §5.
3. **The agent checks, read-only:** revision `0022`; the rights of data-model §7; `ai-media` runs and has its memory limit; Postgres was not restarted; `/health` and every part of System health; the logs; no question to Meta was
   asked; every switch is off; moderation and its figures as before.
4. **The nginx step,** for uploads to the panel (F156):
   ```sh
   ssh -t sambo@84.46.248.13 'cd /var/www/injazedu-ai/repo && sudo bash scripts/prod/sudo/06-panel-uploads.sh'
   ```
   It adds one location to the panel's site and two zones to our limits file, tests them, and puts both former files back if anything is wrong. Until then everything works but files over 2 MB.
5. **Look at it:** Channels is empty, as before, and has no "Confirm" any more.
6. **The next day,** the agent reads again.

**Nothing is switched on.** No call to Meta is made before somebody enters a token and presses "Test connection".

## 4. The real values

**Only after the drill of PF-M4b has passed** (our own rule). Everything in the panel, no command:

1. Channels › Add own app; the address and the verify token into Meta, as in §1; the fields too.
2. Add the token of a System User, then the account's ID, and press **Test connection**. Compare the name and the numbers. **Connect this account** is for ever.
3. Choose the number. Register it if the page says so, and **write the PIN down** (EC-1). A number that a phone uses in the WhatsApp or WhatsApp Business app today leaves that app when it is registered: decide that first
   (CM-M0).
4. **Receiving** on. Write to the number from a phone, and look at "Last 24 hours".
5. **Sending** on. A test message to that phone.
6. In Meta: App settings › Advanced › "Require App Secret" may be switched on now (D-CM-38).

Before CM-M3 nobody can read messages in the panel. So a number that customers use is connected for the pilot (CM-M4), not earlier.

## 5. Rollback

- **At once, without a deploy:** switch off sending, then receiving. Meta keeps new deliveries for up to 7 days.
- **The nginx step only:** the script prints the folder with the former file and the command to put it back.
- **The whole release,** while Meta has confirmed no account and no message exists. Downgrade with the **current** image first:
  1. take a dump;
  2. `scripts/prod/dc --profile tools run --rm migrate alembic downgrade 0021`;
  3. `scripts/prod/deploy.sh <the commit that ran before>`; then remove `ai-media`: `scripts/prod/dc up -d --remove-orphans`.
- **Afterwards** the downgrade is refused (`channel_in_use`). Switch off, and repair forward.

## 6. When something is wrong

| The page says | Do |
|---|---|
| Meta does not accept this access token any more | A new token in Meta, then Channels › the token › Replace |
| Meta does not accept the app secret | Copy it again: App settings › Basic. Then Replace |
| Restricted, or disabled | Business Support Home in Meta. When Meta ends it, the page notices within an hour, or at once with Test connection |
| Meta does not deliver to us any more | Ask who removed the app in Meta. Then **Subscribe again** |
| The app gets more messages than allowed | A super admin looks at Platform › Meta apps: a flood, or a real need. The limit is a constant (D-CM-60) |
| Files wait | System health › Channel files: the service, or the disk |
| "Not confirmed" at a reply | It may have arrived. Look at the phone, and write a new message if needed. It is never sent again by itself |

## 7. What comes next

- **CM-M3:** the inbox. It reads what is stored here, shows files, and uses the same sender and rules.
- **PF-M6a,** then **CM-M4:** the pilot with InjazEdu's number.
- **PF-M5,** then Labbik.
