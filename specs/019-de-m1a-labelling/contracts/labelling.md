# Contract: the labelling screens (DE-M1a)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **The sample**: [sampling.md](sampling.md)

The labels (X, B, Q, V, D, E, N, L) are local to this contract. It extends 017's `contracts/panel-access.md` (X2, X4, F3) and
018's S.

## X — Who may open what

| Screen | Address | Permission |
|---|---|---|
| Labelling › Label messages | `/admin/{organisation}/labelling` | `labels.create` |
| Labelling › Label rounds | `/admin/{organisation}/label-rounds` | `label_rounds.manage` |
| One round (from its row) | `/admin/{organisation}/label-rounds/{number}` | `label_rounds.manage` |

- **X1** Everyone else is refused by address and by update, and the menu does not list the screen.
- **X2** `OrganisationAccess::availableTo()` refuses `labelling`, like `telegram_moderation`, to every organisation but InjazEdu,
  until PF-M7.
- **X3** The server checks the round's organisation and state again on every save. An id from another organisation or round is
  refused without saying whether it exists.

## B — Blind

- **B1** `LabelBurst` reads, for the ids of one sampled burst only: from `telegram_messages`, `id`, `telegram_user_id`, `sent_at`,
  `original_text`, `media_kind`, `is_from_moderator`, `text_purged_at`; from `telegram_users`, `is_bot`. The user's id serves to
  tell "Writer" from "Member" and leaves the class with neither.
- **B2** The page's public data is the sample's id, locked, and the four answers. No stratum, count per stratum, number of labels
  needed, or name.
- **B3** Roles: Writer (the burst's sender), Moderator, Bot, Member (anyone else, the group and its channel included).
- **B4** Time is shown as minutes before the burst, never as a date or a clock, and only for the earlier and replied-to messages.
- **B5** Text is escaped, keeps its line breaks, has `dir="auto"`, and its links are plain text.
- **B6** During a request of the page, no query names `attention_items`, `moderation_incidents`, `moderation_actions`,
  `message_classifications`, `message_attention_judgements`, `alerts`, `model_runs` or `label_strata` (tested on the query log).

## Q — The questions

- **Q1** The four of FR-1116, in that order. The second appears only after Yes, and is emptied when the answer changes.
- **Q2** All shown questions are required. Nothing is chosen in advance.
- **Q3** The guide's short form is on the page, closed after the first visit of a session. The definition of harm is always beside
  question 2.
- **Q4** The guide is one document in two languages, held whole in `LabellingGuide` and not in `ar.json`. `LabellingGuide::VERSION` is stored with a round when it starts. A test pins the hash of the guide's strings to the version.

## V — Which burst comes next

- **V1** From the `ready` round: not labelled by this person, not settled, and with fewer different labellers than `labels_needed`.
- **V2** Ordered by `md5(seed || ':' || sample id || ':' || user id)`, so it is stable for one person and different between people.
- **V3** A save inserts a row and moves on. It is refused when the round is no longer `ready`.
- **V4** "Correct my last label" opens the burst of this person's newest label in the round, with their answers, unless it was
  settled. Saving adds a row.
- **V4a** A save for an id outside the ready round is refused with the sentence for a closed round, and one for a settled burst with a
  neutral sentence (L). Neither says whether the burst exists.
- **V5** Two people who save the same burst at once both keep their label.

## D — Rounds, disagreements and counts

- **D1** Start checks FR-1101 on the server, takes the next number, and writes the audit event in the same transaction.
- **D2** The round's page has the settings, the bursts left out, the counts per stratum, "x of y agree", and the open disagreements.
- **D3** A disagreement opens the burst as B shows it, with "Label A" and "Label B" and their answers, in random order and without
  names. Saving adds a `settlement`. It is refused for a burst that is not `disagreed`.
- **D4** Close asks for confirmation, with the number of bursts that wait and of open disagreements. It is guarded by the status.
- **D5** Counts come from `decision_label_results` and `label_strata` in one grouped query. Nothing is computed per row. A burst is
  "labelled" when it no longer waits: labelled + waiting = drawn, and Yes + No + Not clear + disagreements = labelled.

## E — The export

- **E1** `label-round-{number}.csv`, one line per stratum and week. The columns, always in English:
  `round, group_id, first_day, last_day, stratum, week, population, sampled, labelled, yes, no, unclear, harm, waiting, disagreed,
  labelled_twice, agreed_twice`.
- **E2** Counts, days and codes only. The export writes nothing.

## N — Never

- **N1** No text, title, name or answer of a person in a log line, a notification, an audit event or the export.
- **N2** No percentage, average, score, ranking or count per labeller, on any screen (R of TG-M3's figures).
- **N3** No bulk labelling, no suggested answer, no skip button. "Not clear" is an answer.
- **N4** No label changes an item, an incident or a setting.

## L — The strings

Existing strings (Group, Status, Save, Cancel…) are reused. `:n`, `:x` and `:y` are numbers. In Arabic a label is
"وسم", because the panel already uses "تصنيف" for the model's classification.

| English | Arabic |
|---|---|
| Labelling | وسم الرسائل |
| Label messages | وسم رسائل المجموعة |
| Manage label rounds | إدارة جولات الوسم |
| Label rounds | جولات الوسم |
| Round | الجولة |
| Round :n | الجولة :n |
| **The Labelling page** | |
| What was said before | ما قيل قبلها |
| It replies to | ردٌّ على |
| The messages to label | الرسائل المطلوب وسمها |
| Writer | الكاتب |
| Member | عضو |
| Moderator (existing) | المشرف |
| Bot | بوت |
| :n min before | قبلها بـ :n دقيقة |
| Text removed (existing) | النص لم يعد محفوظاً |
| Photo (not shown) · Video (not shown) · Voice note (not shown) · File (not shown) · Sticker (not shown) · Attachment (not shown) | صورة (غير معروضة) · مقطع فيديو (غير معروض) · رسالة صوتية (غير معروضة) · ملف (غير معروض) · ملصق (غير معروض) · مرفق (غير معروض) |
| Does this need the team? | هل يحتاج هذا إلى الفريق؟ |
| Yes · No | نعم · لا |
| Not clear | غير واضح |
| Would missing it cause harm? | هل يسبب تفويتها ضررًا؟ |
| What is the writer doing? | ماذا يفعل الكاتب؟ |
| Asking or requesting | يسأل أو يطلب |
| Discussing with members | يناقش الأعضاء |
| Giving information or an answer | يقدّم معلومة أو إجابة |
| Greeting, thanks or chat | تحية أو شكر أو حديث ودّي |
| Offering or advertising | يعرض خدمة أو يعلن |
| Something else | شيء آخر |
| Who should answer? | من ينبغي أن يجيب؟ |
| The team | الفريق |
| Another member | عضو آخر |
| An outside institution | جهة خارجية |
| Save and next | حفظ والتالي |
| Correct my last label | تصحيح آخر وسم لي |
| You have labelled :n in this round. | وسمتَ :n في هذه الجولة. |
| Still waiting for a label: :n | ما زال ينتظر الوسم: :n |
| No round is open | لا توجد جولة مفتوحة |
| When a manager starts a round, the messages to label appear here. | عندما يبدأ أحد المديرين جولة، تظهر هنا الرسائل المطلوب وسمها. |
| Nothing is left for you | لم يبقَ لك شيء |
| Thank you. What still waits needs another person. | شكرًا لك. ما بقي يحتاج إلى شخص آخر. |
| The round was closed. Your label was not saved. | أُغلقت الجولة. لم يُحفظ وسمك. |
| These messages need no label any more. Your label was not saved. | لم تعد هذه الرسائل بحاجة إلى وسم. لم يُحفظ وسمك. |
| You cannot label messages here. | لا يمكنك وسم الرسائل هنا. |
| How to label | كيف تضع الوسم |
| **Label rounds** | |
| No rounds yet | لا توجد جولات بعد |
| A round is a fair sample of the messages of one group and period, for people to label. | الجولة عينة عادلة من رسائل مجموعة واحدة في فترة محددة، ليسمها أشخاص. |
| Period | الفترة |
| Start a round | بدء جولة |
| Last day | آخر يوم |
| Weeks | عدد الأسابيع |
| Bursts the rules open | رسائل تفتحها القواعد |
| Bursts the rules decline | رسائل لا تفتحها القواعد |
| Labelled twice, of each | يسمها شخصان، من كل نوع |
| The last day must be at least one full day ago, so that replies have had time. | يجب أن يكون قد مرّ يوم كامل على آخر يوم، حتى تكون الردود قد وصلت. |
| These settings are not allowed. | هذه الإعدادات غير مسموح بها. |
| You cannot manage label rounds here. | لا يمكنك إدارة جولات الوسم هنا. |
| A round is already open. Close it first. | توجد جولة مفتوحة. أغلقها أولًا. |
| The round will be drawn within about two minutes. | ستُسحب عينة الجولة خلال دقيقتين تقريبًا. |
| Waiting to be drawn | بانتظار السحب |
| Ready | جاهزة |
| Failed: nothing to label in this period | فشلت: لا يوجد ما يُوسم في هذه الفترة |
| Failed: an error. Start a new round. | فشلت: حدث خطأ. ابدأ جولة جديدة. |
| Closed | مغلقة |
| Stratum | الفئة |
| In the period | في الفترة |
| Drawn | المسحوبة |
| Labelled | الموسومة |
| Harm if missed | ضرر عند التفويت |
| No harm if missed | لا ضرر عند التفويت |
| Rules open: mentions a moderator | تفتحها القواعد: تذكر مشرفًا |
| Rules open: answers a moderator | تفتحها القواعد: تجيب مشرفًا |
| Rules open: other reply to a moderator | تفتحها القواعد: رد آخر على مشرف |
| Rules open: the rest | تفتحها القواعد: الباقي |
| Rules decline: acknowledgement to a moderator | لا تفتحها القواعد: شكر أو موافقة لمشرف |
| Rules decline: a moderator replied | لا تفتحها القواعد: رد عليها مشرف |
| Rules decline: the rest | لا تفتحها القواعد: الباقي |
| Left out: :x without text, :y acknowledgements | لم تدخل: :x بلا نص، و:y شكر أو موافقة |
| Labelled by two people: :x of :y agree | وسمها شخصان: اتفقا في :x من :y |
| Disagreements | الاختلافات |
| Settle | حسم |
| Another label | وسم آخر |
| Settled | حُسم |
| This disagreement is no longer open. Nothing was saved. | لم يعد هذا الاختلاف مفتوحًا. لم يُحفظ شيء. |
| Label A · Label B | الوسم أ · الوسم ب |
| No disagreement is open | لا توجد اختلافات مفتوحة |
| Close the round | إغلاق الجولة |
| This round is not open. | هذه الجولة ليست مفتوحة. |
| Round closed | أُغلقت الجولة |
| :x bursts still need a label, and :y disagreements are open. A closed round takes no more labels and cannot be reopened. | ما زالت :x رسائل تحتاج إلى وسم، و:y اختلافات مفتوحة. الجولة المغلقة لا تقبل وسمًا ولا يعاد فتحها. |
| Export the counts | تصدير الأعداد |
| **Audit history** | |
| Started label round :n | بدء جولة الوسم :n |
| Closed label round :n | إغلاق جولة الوسم :n |
| **System health** | |
| Label round check | فحص جولات الوسم |
