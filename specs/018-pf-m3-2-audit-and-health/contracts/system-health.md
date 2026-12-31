# Contract: system health (PF-M3.2)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **History**:
[audit-history.md](audit-history.md)

The labels (H, R, W, V, N, L) are local to this contract. `/health` stays under 001's and 014's contracts.

## H — Parts, words and notes

- **H1** The parts, in the order of the screen: `database`, `redis`, `worker`, `classifier`, `scheduler`, `queues`,
  `model`, `telegram`.
  *Amended by CM-M1 (2026-12-26): a ninth part, `messaging`, last. Its rule and words are 020 `contracts/messaging-core.md` H.*
  *Amended by PF-M4a (2026-12-27): a tenth part, `ingress`, before `messaging`. Its rule (H3), its notes (H4) and its words are 021
  `contracts/ingress.md` H.*
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` S1: an eleventh part, `files`.*
- **H2** The words, from best to worst: `working`, `unknown`, `attention`, `stopped`. The top line is the worst word of all
  parts. `unknown` means that the part could not be checked, and says nothing about whether it runs (EC-2).
- **H3** One rule per part, first match wins. "Limit" is `HEALTH_QUEUE_OLDEST_DEGRADED_S` (15 minutes by default).

  | Part | Condition | Word | Note |
  |---|---|---|---|
  | `database` | probe `ok` | working | — |
  | | otherwise | stopped | `not_ready` |
  | `redis` | probe `ok` | working | — |
  | | otherwise | stopped | `no_answer` |
  | `worker`, `classifier`, `scheduler`, `queues` | the `redis` rule gives stopped | unknown | `redis_unreachable` |
  | `worker`, `classifier` | Redis answers, but the heartbeats could not be read | unknown | `check_failed` |
  | `worker` (serves `default`) | a live process serves it | working | `processes {count}` |
  | | none | stopped | `worker_gone` |
  | `classifier` (serves `moderation_attention` and `moderation_classify`) | a live process serves each | working | `processes {count}` |
  | | one of them has none | stopped | `classifier_gone` |
  | `scheduler` | the probe gave no report of its own | unknown | `check_failed` |
  | | probe `down` | stopped | `scheduler_gone` |
  | | probe `degraded` | attention | `job_late`, then a note per job |
  | | otherwise | working | a note per job: `job_started {job, age_s}` or `job_waiting {job}` |
  | `queues` | the probe gave no report of its own | unknown | `check_failed` |
  | | probe `degraded` | attention | per queue: `tasks_failed {queue, count}`, `tasks_waiting {queue, count, oldest_s}` |
  | | otherwise | working | `tasks_waiting` for each queue with tasks |
  | `model` | runtime probe not `ok` | stopped | `model_silent` |
  | | a breaker is open | attention | `calls_paused {count}` |
  | | the gateway probe is `degraded` for a lane | attention | `call_stuck {age_s}` |
  | | otherwise | working | — |
  | `telegram` | the probe gave no report of its own | unknown | `check_failed` |
  | | no token | stopped | `no_token` |
  | | token refused | stopped | `token_refused` |
  | | Telegram does not answer | attention | `telegram_silent` |
  | | the bot stood down | stopped | `stood_down` |
  | | it never asked Telegram | stopped | `never_polled` |
  | | last asked more than 120 s ago | stopped | `last_poll {age_s}` |
  | | not an administrator in a monitored group, or an update waited longer than the limit | attention | `not_admin {count}`, `updates_waiting {count, oldest_s}`, `last_poll {age_s}` |
  | | otherwise | working | `last_poll {age_s}`, and `updates_waiting` if any wait |

- **H4** A note is an object with `code`, plus whole numbers, and at most `queue` or `job` with a fixed name. Anything
  else is refused before it is written.
  *Amended by DE-M1a (2026-12-25): `label_rounds` is a second fixed job name.*
  *Amended by CM-M1 (2026-12-26): a third job, `channel_dispatch`, two more queues, `channel_inbound` and `channel_outbound`, and
  five more codes. The `worker` part answers for three queues, and is stopped when one of them has no process.*
  *Amended by PF-M4b (2026-12-28): a fourth job, `vault_upkeep`, and two more codes, `secrets_unreadable` and `tokens_ending` (022 `contracts/webhook-addresses.md` H).*
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` S2, S3: one more queue, `channel_media`, two more jobs, `channel_upkeep` and
  `channel_tidy`, and the notes that stand there.*

## R — The recorder

*Amended by PF-M4b (2026-12-28): after each round, `ai-api` also asks the public webhook service for its report and writes it down for the pages of the
channels. It is a step of its own: a failure of one does not touch the other (022 `contracts/webhook-addresses.md` T).*

- **R1** It runs in `ai-api` only, from the app's start to its stop. With the interval at 0 it does not start.
- **R2** A round: run the shared probes, each capped at 5 s; read which queues live workers serve; judge (H3); settle
  (R3); write all parts in one statement.
- **R3** A part is shown worse only if the previous round was worse too, and then as the milder of the two. It is shown
  better at once, with one exception: a part turns `unknown` only if the previous round was `unknown` too, or worse than
  what is shown. A part held back keeps its earlier word and notes. The first round after a start is shown as it is.
- **R4** The first round runs one interval after start, and the next ones an interval after the last ended.
- **R5** Any error ends the round, not the loop. The log line holds the kind of error and nothing else.
- **R6** `fresh_until` is three intervals after the check.
- **R7** `/health` does not read the table, and the recorder does not call `/health` over HTTP.

## W — Worker heartbeat

- **W1** The payload gains `queues`, a list of queue names, from the first beat after the worker has booted. All else is
  unchanged.
- **W2** A payload without `queues` counts for `/health` and for no part.

## V — The screen

- **V1** Platform › System health, super admins only: refused by address and by update to everyone else, and absent from
  their menu.
- **V2** Top line: the worst word, and "checked … ago".
- **V3** One row per part: name, word with a colour (`unknown` is grey), "since", and its notes as sentences.
- **V4** No fresh report: the top line says "No report since …", and no part is listed. With no row at all: "No report
  yet". The page then says that the API writes the report, and that `HEALTH_RECORD_INTERVAL_S` at 0 turns it off.
- **V5** It refreshes itself every 15 seconds.
- **V6** `not_admin` links to Groups when the person may open it there. Otherwise it is plain text (017 X8).
- **V7** The AI model row also names the active moderation profile, read by the panel.
- **V8** The panel computes no word and calls neither the API, Redis, Telegram nor the model.

**The words**

| | English | Arabic |
|---|---|---|
| `working` | Working | يعمل |
| `unknown` | Unknown | غير معروف |
| `attention` | Needs attention | يحتاج إلى متابعة |
| `stopped` | Stopped | متوقف |
| no fresh report | No report since :time | لا يوجد تقرير منذ :time |
| no report at all | No report yet | لا يوجد تقرير بعد |
| V4, no part listed | No part is listed without a fresh report | لا يُعرض أي جزء من دون تقرير حديث |
| V4, why | ai-api writes the report. If it is running, check that HEALTH_RECORD_INTERVAL_S in the server settings is not 0, which turns the report off. | خدمة ai-api هي التي تكتب التقرير. إذا كانت تعمل، فتأكد من أن قيمة HEALTH_RECORD_INTERVAL_S في إعدادات الخادم ليست 0، لأن الصفر يوقف التقرير. |
| V7 | Active moderation model: :name | نموذج الإشراف النشط: :name |
| V7, none | No moderation model is active. | لا يوجد نموذج إشراف نشط. |
| top line | checked :ago | آخر فحص :ago |
| `database` | Database | قاعدة البيانات |
| `redis` | Redis | Redis |
| `worker` | Worker | عامل المهام |
| `classifier` | AI classifier | عامل التصنيف |
| `scheduler` | Scheduler | المجدول |
| `queues` | Queues | قوائم الانتظار |
| `model` | AI model | نموذج الذكاء الاصطناعي |
| `telegram` | Telegram bot | بوت تيليجرام |
| queue `default` | Main queue | القائمة الرئيسية |
| queue `moderation_attention` | Question detection | رصد الأسئلة |
| queue `moderation_classify` | Classification | التصنيف |
| job `retention_daily` | Daily retention count | العد اليومي للاحتفاظ بالبيانات |
| job `label_rounds` (DE-M1a) | Label round check | فحص جولات الوسم |

**The sentences**

| Code | English | Arabic |
|---|---|---|
| `check_failed` | This part could not be checked. | تعذّر فحص هذا الجزء. |
| `not_ready` | It does not answer, or is not ready. | لا تستجيب، أو ليست جاهزة. |
| `no_answer` | It does not answer. | لا يستجيب. |
| `redis_unreachable` | Cannot be checked while Redis is not answering. | لا يمكن فحصه ما دام Redis لا يستجيب. |
| `processes` | Processes running: :count | العمليات العاملة: :count |
| `worker_gone` | No process is running. Alerts, question checks and daily jobs are waiting. | لا توجد عملية عاملة. التنبيهات وفحص الأسئلة والمهام اليومية في الانتظار. |
| `classifier_gone` | No process is running. New messages are not being classified. | لا توجد عملية عاملة. الرسائل الجديدة لا تُصنَّف. |
| `scheduler_gone` | It is not running. Daily jobs are not being started. | لا يعمل. المهام اليومية لا تبدأ. |
| `job_late` | A job is late. | توجد مهمة متأخرة. |
| `job_started` | :job: last started :ago | :job: آخر بدء :ago |
| `job_waiting` | :job: not started yet | :job: لم تبدأ بعد |
| `tasks_failed` | :queue: failed tasks kept for review: :count | :queue: مهام فشلت ومحفوظة للمراجعة: :count |
| `tasks_waiting` | :queue: waiting: :count, oldest :duration | :queue: في الانتظار: :count، أقدمها :duration |
| `model_silent` | The model does not answer. New messages wait to be classified. | النموذج لا يستجيب. الرسائل الجديدة تنتظر التصنيف. |
| `calls_paused` | Calls to the model kept failing and are paused for a moment. | تكرر فشل الاتصال بالنموذج، وتوقفت المحاولات مؤقتًا. |
| `call_stuck` | One call has been running for :duration. | يوجد طلب واحد مستمر منذ :duration. |
| `no_token` | No bot token is set. | لم يُضبط رمز البوت. |
| `token_refused` | Telegram refused the bot's token. | رفض تيليجرام رمز البوت. |
| `telegram_silent` | Telegram does not answer. The bot may still be fine. | تيليجرام لا يستجيب. قد يكون البوت سليمًا. |
| `stood_down` | The bot stopped itself, because another copy uses its token. | أوقف البوت نفسه لأن نسخة أخرى تستخدم رمزه. |
| `never_polled` | The bot has never asked Telegram for messages. | لم يطلب البوت أي رسائل من تيليجرام بعد. |
| `last_poll` | Last asked Telegram :ago | آخر طلب من تيليجرام :ago |
| `not_admin` | Groups where the bot is not an administrator: :count | مجموعات ليس البوت مسؤولاً فيها: :count |
| `updates_waiting` | Messages waiting to be processed: :count, oldest :duration | رسائل تنتظر المعالجة: :count، أقدمها :duration |

## N — Never

- **N1** No group title, person, message, address, credential or error text in `system_health`, its log lines or the screen.
- **N2** No change to what `/health` or `/health/live` answers, or to their status codes.
- **N3** No model call, no Telegram message, and no restart or repair from the screen.
- **N4** No stored history: a row holds the present only.

## L — Limitations

- **L1** The screen is down when the server, the database or the panel is. PF-M0's outside monitor covers that.
- **L2** "Last started" means the job was sent to a worker, not that it finished.
- **L3** The three moderation jobs inside the Telegram poller have no line until PF-M1b moves them to the scheduler.
- **L4** After a time without reports, "since" keeps the earlier time if the word is the same.
- **L5** Failed tasks stay seven days in the queue, so Queues needs attention for that long. The panel cannot clear them.
- **L6** The AI model line checks the address in `OLLAMA_BASE_URL`, as `/health` does. If a model profile points
  elsewhere, only `calls_paused` speaks for it.
- **L7** Disk, memory and backups have no line. PF-M0 can add parts: a rule, two names and its sentences, and no revision.
