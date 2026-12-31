# Contract: WhatsApp in the panel (CM-M2)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Extends**: 022's `contracts/channels-panel.md`, 018's `contracts/audit-history.md` and
`contracts/system-health.md`, 017's `contracts/panel-access.md`

The labels (P, A, C, D, R, H, S, W, N, L) are local to this contract. What is not named here stays as in 022: who may do what, secrets in a form (S), the history's rules.

## P — The pages

- **P1 Channels** keeps its address and its four sections. New: a badge in the menu and a banner (R4), what Meta says about each account and number, "Test connection", and a link to the page of each number and account.
- **P2 One number:** `/admin/{organisation}/channels/numbers/{number}`. As in the spec's sketch: the steps, the two switches, what Meta says, the last 24 hours, the test message.
- **P3 One WhatsApp account:** `/admin/{organisation}/channels/accounts/{account}`. What Meta says; Meta's list of numbers, with "Add" beside each that is not here yet; the templates.
- **P4 Platform › Meta apps:** the list "Waiting for confirmation" goes, because only Meta confirms. New on the page of a platform app: the switch for receiving, and the app's load (R6).
- **P5** All need `channels.manage` and the feature "Channels", like Channels (FR-1557). A number or account of another organisation answers 404. The pages read the database only.
- **P6** They refresh every 30 seconds, and every 3 seconds while an answer of Meta or a test message is on its way. Never while a form is open.
- **P7** Queries: a fixed number for each page, none per row (`PanelQueryBudgetTest`).

## A — The acts

| Act | On | Who |
|---|---|---|
| Test connection; connect this account; subscribe again; read the templates now | Channels, the account | `channels.manage` |
| Add a number from Meta's list; register it | the account, the number | `channels.manage` |
| Switch sending of a number | the number | `channels.manage` |
| Switch receiving of an own app's address | Channels, the number | `channels.manage` |
| Switch receiving of a platform app's address | Platform › Meta apps | super admin |
| Send a test message | the number | `channels.manage` |

- **A1** Each is one method of a service, one transaction and one entry in the history, as in 022. A question to Meta is added in the same transaction. A question that is only asked says "Asking Meta…" instead of "Saved".
- **A2 "Confirm" is gone** for everybody, with the service's method. So is "What a super admin adds is confirmed at once".
- **A3 A number is chosen:** the form of 022 A4 asks for the account, then for one of the numbers that Meta lists and that are not here yet, a name (Meta's at first) and the time zone. An ID cannot be typed. Changing a number changes
  its name and time zone, and its account only to one that lists it too. *(Review, T1601, D-CM-79)* Only a connected account is offered, and the database takes a number for no other. Beside the numbers of one that is not connected yet
  stands "Connect the account first."
- **A4 The end date of a token** is not asked for any more.
- **A5 The test message** goes through `enqueue_outbound`, with the person as its author and a request ID from the opened form, so pressing twice sends once. It picks:
  - **To:** at most 50 people whose conversation on this number is within the 24 hours, the latest first; with a template, any contact of the number, found by name. Their name and when they wrote, never a text. Without a name:
    "Customer :number", with our own number of the contact.
  - **Message:** a text; an image or document with a caption; or a template that P2 and P3 would accept, with a field for each value that it needs.
  - **Purpose:** a marketing template as marketing, everything else as service.
  - If the last conversation is resolved, it is opened again in the name of that person.
- **A6** The file: chosen in the form, at most as large as Meta allows for its kind (sending U3). Livewire's temporary copy is removed when the form is sent, and otherwise by `tidy_files` after two days.
- **A7** A disconnected or paused number, one that does not send yet, and one of a blocked account, offer no test message, and say why.
- **A8** The service asks again for everything that the page showed. A refusal of the database is one of D's sentences.

## C — Questions before an act

| Act | Question | Text |
|---|---|---|
| Connect this account | Connect ":name" to :organisation for ever?<br>ربط «:name» بـ:organisation نهائياً؟ | Its messages go to this organisation from now on. This cannot be undone here; the account can only be suspended.<br>تصل رسائله إلى هذه المنظمة من الآن. لا يمكن التراجع عن ذلك هنا، ويمكن إيقاف الحساب فقط. |
| Register this number | Register this number with WhatsApp?<br>تسجيل هذا الرقم في واتساب؟ | If the number has two-step verification, enter its PIN. Otherwise choose a new one. Write it down: we use it once and cannot show it again.<br>إذا كان التحقق بخطوتين مفعّلاً للرقم فأدخل رمزه، وإلا فاختر رمزاً جديداً. اكتبه عندك: نستخدمه مرة واحدة ولا يمكننا عرضه مرة أخرى. |
| Switch receiving on | Receive messages at this address?<br>استقبال الرسائل على هذا العنوان؟ | Messages of customers are stored from now on, for every connected number of this app.<br>تُحفظ رسائل العملاء من الآن لكل رقم مرتبط بهذا التطبيق. |
| Switch receiving off | Stop receiving?<br>إيقاف الاستقبال؟ | Meta tries again for up to 7 days. After that the messages are lost. This stops: :list<br>تعيد Meta المحاولة لمدة تصل إلى 7 أيام، ثم تضيع الرسائل. سيتوقف: :list |
| Switch sending on | Send from this number?<br>الإرسال من هذا الرقم؟ | Replies leave from now on, if WhatsApp's rules allow them.<br>تُرسل الردود من الآن إذا سمحت بها قواعد واتساب. |
| Switch sending off | Stop sending from this number?<br>إيقاف الإرسال من هذا الرقم؟ | Waiting replies are refused and not sent later. Customers' messages keep arriving.<br>تُرفض الردود المنتظرة ولا تُرسل لاحقاً. تستمر رسائل العملاء في الوصول. |
| Subscribe again | Ask Meta to deliver to us again?<br>طلب التوصيل إلينا من Meta من جديد؟ | Somebody may have removed the app in Meta on purpose. Ask first if you are not sure.<br>ربما أزال أحدهم التطبيق في Meta عمداً. اسأل أولاً إن لم تكن متأكداً. |

## D — Refusals

| English | Arabic |
|---|---|
| Test the connection first. Meta must confirm the account, at most 15 minutes ago. | اختبر الاتصال أولاً. يجب أن تكون Meta قد أكدت الحساب خلال آخر 15 دقيقة. |
| Meta does not list this number for the account. Test the connection to read the list again. | لا تعرض Meta هذا الرقم ضمن الحساب. اختبر الاتصال لقراءة القائمة من جديد. |
| Connect the account and the number first. | اربط الحساب والرقم أولاً. |
| Connect the account first. | اربط الحساب أولاً. |
| The app secret and the verify token must be in use first. | يجب أن يكون سر التطبيق ورمز التحقق قيد الاستخدام أولاً. |
| The PIN has 6 digits. | رمز PIN مكوّن من 6 أرقام. |
| Meta allows 10 tries in 72 hours, and they are used up. Try again :time. | تسمح Meta بـ10 محاولات خلال 72 ساعة، وقد استُنفدت. حاول مرة أخرى :time. |
| Wait 10 seconds before the next question. | انتظر 10 ثوانٍ قبل السؤال التالي. |
| Choose who gets the message. | اختر من يستلم الرسالة. |
| WhatsApp does not take this kind of file. | لا يقبل واتساب هذا النوع من الملفات. |
| The file is too large. Images may have 5 MB, documents 100 MB. | الملف كبير جداً. الحد 5 ميغابايت للصور و100 ميغابايت للمستندات. |
| There is no room for files at the moment. Tell the operator. | لا توجد مساحة للملفات في الوقت الحالي. أبلغ مشغّل النظام. |
| This template needs a value for every field. | يحتاج هذا القالب إلى قيمة لكل حقل. |

"This number is already registered." and "You cannot manage channels here." stay as in 022, also for a number that another organisation has.

## R — What is shown

- **R1 The steps,** in this order; the first missing one says what to do. They replace 022 R1:

  | Step | Done when | English | Arabic |
  |---|---|---|---|
  | `secret` | as in 022 | Set the app secret | اضبط سر التطبيق |
  | `address` | as in 022 | Enter the webhook address in Meta | أدخل عنوان الاستقبال في Meta |
  | `token` | as in 022 | Choose an access token | اختر رمز وصول |
  | `account` | confirmed by Meta, not suspended, and Meta lists our app | Test the connection, then connect the account | اختبر الاتصال ثم اربط الحساب |
  | `number` | confirmed | Choose the number from Meta's list | اختر الرقم من قائمة Meta |
  | `registered` | Meta says so | Register the number | سجّل الرقم |
  | `receiving` | an address of the app receives | Switch receiving on | شغّل الاستقبال |
  | `sending` | switched on | Switch sending on | شغّل الإرسال |

- **R2 What Meta says** has its time, "12 minutes ago". If the last try brought no answer, a second line says so. Nothing here is worked out by the panel: it chooses words for codes (W).
- **R3 Two facts, two badges:** what a person paused, and what Meta blocked (EC-4). The state of a number is shown in Meta's own word (`CONNECTED`, `FLAGGED`, …), as Meta's pages show it.
- **R4 Warnings** of an organisation (FR-1551): a banner on Channels with one line each, and their number as a red badge in the menu. Read with one query for each page.

  | When | English | Arabic |
  |---|---|---|
  | an account is blocked | WhatsApp has blocked ":account": :reason | أوقف واتساب الحساب «:account»: :reason |
  | a number is blocked | WhatsApp has blocked the number ":number". | أوقف واتساب الرقم «:number». |
  | our app is not listed any more | Meta does not deliver messages of ":account" to us any more. | لم تعد Meta توصل إلينا رسائل الحساب «:account». |
  | the app secret is wrong, by the question or by the signatures (FR-1551) | Meta does not accept the app secret of ":app". Copy it again from Meta: App settings › Basic. | لا تقبل Meta سر التطبيق «:app». انسخه من جديد من Meta: ‏App settings › Basic. |
  | a token ends within 14 days | The access token :token ends :time. Renewing it has not worked yet. | ينتهي رمز الوصول :token ‏:time. لم ينجح تجديده بعد. |
  | a token ended | The access token :token has ended. Enter a new one. | انتهى رمز الوصول :token. أدخل رمزاً جديداً. |
  | payment | WhatsApp wants a payment method for ":account". | يطلب واتساب وسيلة دفع للحساب «:account». |
  | an own app is over its limit | The app ":app" gets more messages than allowed. They come later. | يستقبل التطبيق «:app» رسائل أكثر من المسموح. ستصل لاحقاً. |

- **R5 A token:** "Renews by itself, ends :date" · "Never ends" · "Not asked yet". The date is Meta's.
- **R6 The load of an app** (super admin; for an own app also its organisation): "Last 24 hours: :count deliveries, :size of :limit", and since when it is over.
- **R7 The last 24 hours of a number:** messages in by kind, files stored and waiting, replies out, refused and unconfirmed. Counts only.
- **R8 A template:** name, language, category, state, quality, when read. With **Read the templates now**. Its text is shown when it is opened. State and category in Meta's own words, like the state of a number (R3). 50 at first, and "Show more"; last those that Meta has no more.
- **R9 The result of the test message:** each state with its time, or the reason (W3, W4). It refreshes until it is delivered, refused or a minute old.

## H — History

- **H1** New actions, all in the group "channels":

  | Action | Metadata | English | Arabic |
  |---|---|---|---|
  | `whatsapp_account.tested` | `app_id` | Tested the connection of :w through :a | اختبار اتصال الحساب :w عبر :a |
  | `whatsapp_account.connected` | — | Connected the WhatsApp account :w for ever, confirmed by Meta | ربط حساب واتساب :w نهائياً بعد تأكيد Meta |
  | `whatsapp_account.subscribed` | — | Asked Meta to deliver the messages of :w | طلب توصيل رسائل الحساب :w من Meta |
  | `whatsapp_account.blocked` | `reason` | WhatsApp blocked the account :w: :reason | أوقف واتساب الحساب :w: ‏:reason |
  | `whatsapp_account.released` | — | WhatsApp released the account :w | أعاد واتساب تفعيل الحساب :w |
  | `channel_number.blocked` | — | WhatsApp blocked the number :n | أوقف واتساب الرقم :n |
  | `channel_number.released` | — | WhatsApp released the number :n | أعاد واتساب تفعيل الرقم :n |
  | `channel_number.registration_asked` | — | Asked to register the number :n | طلب تسجيل الرقم :n |
  | `channel_number.registered` | — | Registered the number :n | تسجيل الرقم :n |
  | `channel_number.sending_switched` | `enabled` | Switched on sending from :n · Switched off sending from :n | تشغيل الإرسال من :n · إيقاف الإرسال من :n |
  | `webhook_address.receiving_switched` | `app_id`, `enabled` | Switched on receiving for :a · Switched off receiving for :a | تشغيل الاستقبال للتطبيق :a · إيقاف الاستقبال للتطبيق :a |
  | `message_templates.asked` | — | Asked Meta for the templates of :w | طلب قوالب الحساب :w من Meta |
  | `access_token.renewed` | `fingerprint`, `former` | Renewed the access token :former, now :f | تجديد رمز الوصول :former، وأصبح :f |
  | `test_message.sent` | `message_kind` | Sent a test message from :n | إرسال رسالة تجريبية من :n |

- **H2** `blocked`, `released`, `registered` and `renewed` are written by the worker as the system. The others by the person.
- **H3** New kinds of value: `reason` (the codes of asking-meta A that block) and `message_kind` (`text`, `file`, `template`). To whom a test message went is not in the history: it is in the conversation.
- **H4** `whatsapp_account.confirmed` and the key `confirmed` of `whatsapp_account.added` stay readable, and are not written any more.

## S — System health

- **S1** A new part, **`files`**, "Channel files" · «ملفات القنوات»: stopped when no process serves `channel_media`; attention when the disk is nearly full or a file is due for over 10 minutes.
- **S2** The queue `channel_media`, "Channel files" · «ملفات القنوات». The jobs `channel_upkeep`, "Channel check" · «فحص القنوات», and `channel_tidy`, "File clean-up" · «تنظيف الملفات المؤقتة».
- **S3** New notes, counts and ages only:

  | Code | Part | English | Arabic | Attention |
  |---|---|---|---|---|
  | `files_gone` | files | No process is running. Files of customers are waiting. | لا توجد عملية عاملة. ملفات العملاء تنتظر. | stopped |
  | `files_waiting` | files | Files waiting: :count, oldest :duration | ملفات تنتظر: :count، أقدمها :duration | over 10 minutes |
  | `files_lost` | files | Files that could not be fetched in the last 7 days: :count | ملفات تعذّر جلبها خلال آخر 7 أيام: :count | — |
  | `disk_low` | files | The disk is nearly full. Files wait, messages do not. | القرص شبه ممتلئ. تنتظر الملفات ولا تنتظر الرسائل. | ✓ |
  | `accounts_blocked` | messaging | WhatsApp accounts blocked by Meta: :count | حسابات واتساب أوقفتها Meta: ‏:count | ✓ |
  | `app_secrets_wrong` | messaging | Meta apps whose secret Meta does not accept: :count | تطبيقات Meta لا تقبل Meta سرها: ‏:count | ✓ |
  | `apps_over_limit` | messaging | Meta apps over their limit: :count | تطبيقات Meta تجاوزت حدها: ‏:count | ✓ |
  | `replies_deferred` | messaging | Replies that wait because of WhatsApp's limits: :count | ردود تنتظر بسبب حدود واتساب: ‏:count | — |
  | `messages_unreadable` | messaging | Messages that could not be read in the last 7 days: :count | رسائل تعذّرت قراءتها في آخر 7 أيام: :count | ✓ |
  | `unknown_server` | files | Files that wait because Meta names a server that we do not know: :count | ملفات تنتظر لأن Meta تذكر خادماً لا نعرفه: :count | ✓ |

- **S4** `tokens_ending` counts by Meta's end date. `app_secrets_wrong` counts an app once, by the question to Meta or by the signatures: at least 10 wrong ones and no valid delivery in an hour, with a valid one in the 24 hours
  before it (FR-1551).

## W — The words

**W1 — Buttons and labels.** The two switches keep 022's words, "Receiving messages" and "Sending messages". "Sending" alone already means an alert on its way.

| English | Arabic |
|---|---|
| Test connection | اختبار الاتصال |
| Connect this account | ربط هذا الحساب |
| Subscribe again | الاشتراك من جديد |
| Register this number | تسجيل هذا الرقم |
| Read the templates now | قراءة القوالب الآن |
| Send a test message | إرسال رسالة تجريبية |
| Test message | رسالة تجريبية |
| Text | نص |
| Who wrote to this number in the last 24 hours. A template can go to everybody who ever wrote to it. | من كتب إلى هذا الرقم خلال آخر 24 ساعة. ويمكن إرسال القالب إلى كل من كتب إليه من قبل. |
| Title: :value | العنوان: :value |
| Link of button :number: :value | رابط الزر :number: :value |
| Meta says | تقول Meta |
| Last 24 hours | آخر 24 ساعة |
| Numbers in Meta | الأرقام في Meta |
| Message templates | قوالب الرسائل |
| PIN | رمز PIN |
| :count of 10 tries left | بقيت :count من 10 محاولات |
| To | إلى |
| :name — wrote :ago | :name — كتب :ago |
| Customer :number | العميل :number |
| Image or document | صورة أو مستند |
| Caption | التعليق |
| Template | القالب |
| Blocked by WhatsApp | موقوف من واتساب |
| Quality high · medium · low · not known | الجودة عالية · متوسطة · منخفضة · غير معروفة |
| Limit :limit people a day, :used used | الحد :limit شخصاً في اليوم، استُخدم :used |
| No limit | بلا حد |
| Renews by itself, ends :date | يتجدد تلقائياً، ينتهي في :date |
| Never ends | لا ينتهي |
| Not asked yet | لم يُسأل بعد |
| Asking Meta… | جارٍ سؤال Meta… |
| Meta did not answer the last question, :ago. | لم تُجب Meta عن آخر سؤال، :ago. |
| Phone number | رقم الهاتف |
| Receiving and sending | الاستقبال والإرسال |
| Numbers that Meta lists and that are not here yet. Test the connection to read the list again. | الأرقام التي تعرضها Meta ولم تُضف هنا بعد. اختبر الاتصال لقراءة القائمة من جديد. |
| Use a token of a System User. We ask Meta when it ends, and renew it before that. | استخدم رمزاً لمستخدم نظام. نسأل Meta متى ينتهي، ونجدده قبل ذلك. |
| No template yet. Templates are made in Meta. | لا يوجد قالب بعد. تُنشأ القوالب في Meta. |
| Read from Meta :ago | قُرئ من Meta ‏:ago |
| Show more | عرض المزيد |
| :shown of :all | :shown من :all |

**W2 — What a test found**

| Code | English | Arabic |
|---|---|---|
| `ok` | Meta confirms the token, the account and its numbers. | تؤكد Meta رمز الوصول والحساب وأرقامه. |
| `token_invalid` | Meta does not accept this access token any more: it has ended or was revoked. Enter a new one. | لم تعد Meta تقبل رمز الوصول هذا: انتهى أو أُلغي. أدخل رمزاً جديداً. |
| `wrong_app` | This access token belongs to another Meta app. | رمز الوصول هذا يخص تطبيق Meta آخر. |
| `missing_permission` | The access token has no right to :permissions. Give it to the System User in Meta, and make a new token. | لا يملك رمز الوصول صلاحية :permissions. امنحها لمستخدم النظام في Meta ثم أنشئ رمزاً جديداً. |
| `no_access` | This access token does not reach this WhatsApp account. Compare the ID, and give the System User access to the account. | لا يصل رمز الوصول هذا إلى حساب واتساب هذا. قارن المعرّف، وامنح مستخدم النظام حق الوصول إلى الحساب. |
| `wrong_app_secret` | Meta does not accept the app secret. Copy it again from App settings › Basic. | لا تقبل Meta سر التطبيق. انسخه من جديد من App settings › Basic. |
| `account_restricted` | Meta has restricted this account or its business. Look at Business Support Home in Meta. | قيّدت Meta هذا الحساب أو نشاطه التجاري. راجع Business Support Home في Meta. |
| `account_disabled` | Meta has disabled this account. Look at Business Support Home in Meta. | عطّلت Meta هذا الحساب. راجع Business Support Home في Meta. |
| `no_secret` | The app secret or the access token is missing, or our service cannot open it. | سر التطبيق أو رمز الوصول غير موجود، أو لا تستطيع خدمتنا فتحه. |
| `no_answer` | Meta did not answer. Nothing was changed. Try again in a moment. | لم تُجب Meta. لم يتغير شيء. حاول مرة أخرى بعد قليل. |
| `too_fast` | Meta asks us to wait before the next question. | تطلب Meta الانتظار قبل السؤال التالي. |
| `changed`, `interrupted` | The question was interrupted. Ask again. | انقطع السؤال. اسأل من جديد. |
| `other` | Meta answered with an error that we do not know. | أجابت Meta بخطأ لا نعرفه. |

**W3 — What became of a reply:** Waiting to be sent «في انتظار الإرسال» · Sent «أُرسل» and Delivered «وصل», which exist already · Read «قُرئ» · Refused «رُفض» · Not confirmed: it may have arrived. It is not sent again.
«غير مؤكد: ربما وصل. لن يُرسل مرة أخرى.» A refused or waiting one shows the sentence of its rule, exactly as 020's table has it (P1–P14), or one of W4. P14 has a second sentence, for what Meta blocks: "WhatsApp has blocked this
account or number. Nothing is sent until that ends." «أوقف واتساب هذا الحساب أو الرقم. لن يُرسل شيء حتى ينتهي ذلك.»

**W4 — Why Meta refused** (sending E)

| Codes | English | Arabic |
|---|---|---|
| `access` | WhatsApp does not accept our access any more. See the account's page. | لم يعد واتساب يقبل وصولنا. راجع صفحة الحساب. |
| `restricted` | WhatsApp has restricted this account or number. | قيّد واتساب هذا الحساب أو الرقم. |
| `not_registered` | This number is not registered with WhatsApp yet. | لم يُسجَّل هذا الرقم في واتساب بعد. |
| `temporary` after five tries | WhatsApp was not available. Nothing was sent. Try again later. | لم يكن واتساب متاحاً. لم يُرسل شيء. حاول لاحقاً. |
| 131026 | This person cannot be reached on WhatsApp, or uses a very old version. | لا يمكن الوصول إلى هذا الشخص عبر واتساب، أو يستخدم إصداراً قديماً جداً. |
| 130403 | Your business has blocked this person on WhatsApp. | نشاطك التجاري حظر هذا الشخص على واتساب. |
| 130497 | WhatsApp does not let this account write to people in this country. | لا يسمح واتساب لهذا الحساب بمراسلة أشخاص في هذا البلد. |
| 130472, 131049 | WhatsApp held this message back, to protect the person from too many messages. A new try today will hardly help. | حجب واتساب هذه الرسالة حتى لا يستلم الشخص رسائل كثيرة. لن تفيد محاولة جديدة اليوم غالباً. |
| 131050 | This person has stopped marketing messages in WhatsApp. | أوقف هذا الشخص الرسائل التسويقية في واتساب. |
| 131021 | The number cannot write to itself. | لا يمكن للرقم أن يراسل نفسه. |
| 131030 | A test number can only write to people on its list in Meta. Add this person there. | لا يراسل الرقم التجريبي إلا الأشخاص في قائمته في Meta. أضف هذا الشخص هناك. |
| `template` | WhatsApp refused the template: it was changed, paused, or a value does not fit. | رفض واتساب القالب: تغيّر أو أُوقف أو أن إحدى القيم لا تناسبه. |
| `content` | WhatsApp refused what the message contains. | رفض واتساب محتوى الرسالة. |
| 131037 | WhatsApp has not approved the number's display name yet. | لم يعتمد واتساب اسم عرض الرقم بعد. |
| `payment` | WhatsApp wants a payment method first. Add one in Meta. | يطلب واتساب وسيلة دفع أولاً. أضفها في Meta. |
| `file_not_allowed` | WhatsApp does not take this kind of file. | لا يقبل واتساب هذا النوع من الملفات. |
| `file_missing` | The file is not here any more. Choose it again. | لم يعد الملف موجوداً. اختره من جديد. |
| `disk_full` | There is no room for files at the moment. Tell the operator. | لا توجد مساحة للملفات في الوقت الحالي. أبلغ مشغّل النظام. |
| `no_address` | There is no address of this person that we may write to. | لا يوجد عنوان لهذا الشخص يمكننا مراسلته عليه. |
| any other | WhatsApp refused the message (:code). | رفض واتساب الرسالة (:code). |

**W5 — Registering:** 133005 "The PIN is wrong." «رمز PIN غير صحيح.» · 133008, 133009, 133016 "Too many tries. Meta asks you to wait." «محاولات كثيرة. تطلب Meta الانتظار.» · 133006 "Verify the number in Meta first."
«أكّد الرقم في Meta أولاً.» · 133000, 133015, 2494100 "Meta is still busy with this number. Try again in a few minutes." «ما زالت Meta تعالج هذا الرقم. حاول بعد بضع دقائق.» · `ok` "The number is registered."
«سُجّل الرقم.»

**W6 — In a conversation** (kept here for CM-M3, which shows them): "This kind of message cannot be shown." «لا يمكن عرض هذا النوع من الرسائل.» · "The customer edited a message. WhatsApp does not send us the new text."
«عدّل العميل رسالة. لا يرسل إلينا واتساب النص الجديد.» · "The file is no longer available." «لم يعد الملف متاحاً.» · "The file was not stored: it is not what WhatsApp announced." «لم يُحفظ الملف: يختلف عما أعلنه واتساب.»

## N — Never

- **N1** No typed secret or PIN in an answer, state, session, log, error or history (022 S holds for the PIN too).
- **N2** No text of a customer on these pages, and no phone number of one.
- **N3** No button that confirms without Meta, and none that removes "Blocked by WhatsApp".
- **N4** No sentence that says which other organisation has an account or number.
- **N5** No call to Meta from the panel, and none of its code can make one.

## L — Limitations

- **L1** An answer can take up to 15 seconds: the question waits for the dispatcher's next pass.
- **L2** A dedicated webhook address still has no button (PF-M9).
- **L3** Whether the time in "ends :time" is the token's last minute or day depends on Meta; the page shows date and hour.
