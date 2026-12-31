# Contract: Channels and Meta apps in the panel (PF-M4b)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Secrets**: [vault.md](vault.md) · **Extends**: 017's
`contracts/panel-access.md` (X2, R5) and 018's `contracts/audit-history.md` (S, F5)

The labels (P, A, C, S, R, H, T, N, L) are local to this contract.

## P — The pages

- **P1 Organisation › Channels**, `/admin/{organisation}/channels`. It needs `channels.manage`, and the feature "Channels" switched on. One page
  with four sections (D-PF-151): Numbers, WhatsApp accounts, Access tokens, Meta apps and webhook addresses.
- **P2 Platform › Meta apps**, `/admin/{organisation}/meta-apps`, for super admins:
  - every app with its owner. A platform app opens its own page; an organisation's app leads to that organisation's Channels page;
  - "Waiting for confirmation": accounts of all organisations, with the organisation's name. The oldest 100; if there are more, it says so.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` P4: the list "Waiting for confirmation" is gone, because only Meta confirms. New are
  the switch for receiving and the load of an app. One number and one account have pages of their own (P2, P3).*
- **P3 One platform app**, `/admin/{organisation}/meta-apps/{app}`: its secrets, its addresses, and the organisations that use it. For an
  organisation's app the page answers 404.
- **P4** The three counts of messages that belong to nobody ([deliveries.md](deliveries.md) U1) are shown to super admins only, on P3 and beside an
  own app on P1.
- **P5** A page reads the database only. It calls no service and not Meta (FR-1434).
- **P6** The pages refresh their status every 30 seconds, but not while a form is open.

## A — The acts

Each act: one method of a service, one transaction, one audit event. The service checks the permission, the organisation and the app again, whatever
the page showed. `App\Services\ChannelRefused` carries the sentence that the person reads.

| Act | On | Who |
|---|---|---|
| Add a number; edit it; pause, resume, disconnect, connect again; see its steps | Channels | `channels.manage` |
| Add an account; edit it; choose its access token; connect it through another app; choose the app that sends; end a connection | Channels | `channels.manage` |
| Add an access token; replace; revoke | Channels | `channels.manage` |
| Add an own app; rename; switch on or off; replace, set or revoke its app secret; end the former one; make a new verify token; revoke it; switch its address on or off | Channels | `channels.manage` |
| Confirm an account; suspend it and resume it *(D-PF-161)* | Channels; confirm also on Meta apps | super admin |
| The acts of an own app, on a platform app | Meta apps | super admin |
| Give a platform app to an organisation; withdraw it | Meta apps | super admin |
| Look for the owner again, per address (deliveries U6) | both | super admin |

- **A1** `channels.manage` is a management permission: R5 of 017 now covers five. It depends on the feature `channels`.
- **A2 Add an app:** name, App ID, app secret. In one step it makes the app, its access, its main address, the secret and the verify token. The page
  then shows the address and, once, the token.
- **A3 Add an account:** name, WABA ID, app, and, if there is one for that app, an access token. It makes the connection that sends. What a super
  admin adds is confirmed at once, so the form tells them that this is for ever.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` A2 and 023 `contracts/asking-meta.md` C: what a super admin adds is not confirmed
  either. "Test connection" asks Meta, and "Connect this account" confirms.*
- **A4 Add a number:** display name, phone number ID, account, time zone (the organisation's at first). Sending is off.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` A3: the ID is chosen from the numbers that Meta lists, and no longer typed.*
- **A5** The ID of an account can be changed while it is not confirmed; the ID of a number while it has no conversation.
- **A6** The ID of an account that another organisation has, confirmed: refused, without saying where. The same when an account is confirmed whose ID was
  confirmed elsewhere first. *(Review, 2026-12-28; D-PF-159)* The ID of a **number** is refused only if this organisation has it already: nobody checks
  it, so one typed first somewhere else must not block its owner. Whose a message is, the confirmed account decides (deliveries F).
- **A7** An account can be connected to an app only once at a time. Exactly one open connection sends: the first one, until another is chosen. If
  the one that sends is ended, the page asks which other one sends; the last one can be ended too, and then the account neither sends nor receives.
- **A8** The same value again: `ChannelRefused`, "already in use", nothing is written (US4.5). *(Found in the smoke, 2026-12-28)* Except when a
  service has said that it cannot open the current one: after a lost key (Vault K4 `new`) the same value is what the person has. Then only that copy
  ends (`replaced`), a former app secret keeps its days, and the event is `secret.replaced`. "It leaked" with the same value stays refused.
- **A12 The ID that was compared is the one that is confirmed** *(review, 2026-12-28; D-PF-160)*. The button carries the ID that stands beside it, the question
  shows that one, and the service refuses under the lock if the account has another by now.
  *Amended by CM-M2 (2026-12-30): there is no button that confirms any more. The database demands Meta's answer for exactly this ID, at most 15 minutes
  old (023 `data-model.md` §3).*
- **A13** Suspending an account, ending a connection and withdrawing an app first wait for the messages of all this organisation's numbers that are
  being stored (FR-1446). Confirming waits for them too: it changes numbers, and all acts take them in one order.
- **A17 A confirmation is for ever** *(2026-12-28; D-PF-161)*. No act of the panel takes it back, and the database refuses it too. **Suspend** stops receiving and
  sending for the account and its numbers. It stays the organisation's: nobody else can confirm its ID, and what arrives meanwhile waits for **Resume**. A reply that
  is being sent at that moment may still arrive, because nothing is locked during a call to Meta. Replies written meanwhile are refused, and stay so.
- **A18 What waited comes at once.** Confirming or resuming an account, connecting an app, giving an app, adding a number, changing its ID or its account, and
  connecting it again also ask for another look (deliveries U3), at the addresses of this organisation's apps. No other organisation's address is touched.
- **A14** A name is without characters that nobody can see (control and direction signs, empty letters), except the two joiners that Persian and faces need.
- **A15** An app secret is replaced only with an answer to "Did it leak?". On a page that still says "Set a value" while somebody has set one, it is refused.
- **A16** An act returns nothing to the browser.
- **A10** Ending the connection that sends, while others stay, writes two events: the other one now sends, and this one has ended. The
  form empties the choice of the token when another app is chosen, because a token belongs to one app.
- **A11** An end date in the past may be entered. The page marks the token, and System health counts it (addresses H3).
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` A4: the end date is not typed any more. It is Meta's (023 D-CM-27).*
- **A9** Two people at once: the second waits for the first, and then both are in the history.

## C — Questions before an act

Each names what stops, with the names of accounts and numbers from the database. "Leaked" has no default. For a platform app each organisation has a line
of its own, because an account's name is what its owner typed, and could look like another organisation's.

| Act | English | Arabic |
|---|---|---|
| Pause a number | Nothing is sent from it any more. Customers' messages keep arriving. | لن يُرسل منه شيء. تستمر رسائل العملاء في الوصول. |
| Disconnect a number | It neither sends nor receives any more. Messages that customers write meanwhile are not shown here. Its conversations stay, and you can connect it again. | لن يرسل ولن يستقبل. الرسائل التي يكتبها العملاء في هذه الأثناء لا تظهر هنا. تبقى محادثاته، ويمكنك ربطه من جديد. |
| End a connection | Deliveries for this account through this app are refused from now on: :list | من الآن تُرفض الرسائل الواردة لهذا الحساب عبر هذا التطبيق: :list |
| Switch an app off, an address off | Meta gets "not found" and tries again for up to 7 days. After that the messages are lost. This stops: :list | تتلقى Meta الرد «غير موجود» وتعيد المحاولة لمدة تصل إلى 7 أيام، ثم تضيع الرسائل. سيتوقف: :list |
| Withdraw an app | :organisation can no longer use this app. Its accounts on it stop sending and receiving: :list | لن تستطيع :organisation استخدام هذا التطبيق. تتوقف حساباتها عليه عن الإرسال والاستقبال: :list |
| Replace an app secret | Why is it replaced? | ما سبب الاستبدال؟ |
| — | A normal change. The former secret is still accepted for receiving for 7 days. | تغيير عادي. يبقى السر السابق مقبولاً للاستقبال لمدة 7 أيام. |
| — | It leaked. The former secret stops at once. | تسرّب السر. يتوقف السر السابق فوراً. |
| Revoke an app secret | Its addresses answer "not found" until a new secret is set. This stops: :list | ترد عناوينه بـ«غير موجود» حتى يُضبط سر جديد. سيتوقف: :list |
| Revoke an access token | Nothing can be sent with it any more. Customers' messages keep arriving. | لن يُرسل به شيء. تستمر رسائل العملاء في الوصول. |
| Make a new verify token | The token used so far stops at once. Meta needs the new one only when the address is entered there again. | يتوقف الرمز الحالي فوراً. تحتاج Meta إلى الرمز الجديد فقط عند إدخال العنوان هناك من جديد. |
| Revoke a verify token | The address answers "not found" until you make a new token. Then the sentence of "Switch an app off", because deliveries stop too. | يرد العنوان بـ«غير موجود» حتى تنشئ رمزاً جديداً. |
| Confirm an account | Compare the WABA ID with the one in :organisation's Meta business. From now on its messages go to this organisation. | قارن معرّف WABA بالمعرّف الموجود في حساب أعمال Meta الخاص بـ:organisation. من الآن تصل رسائله إلى هذه المنظمة. |
| — | This cannot be undone: the account stays with this organisation for good, and no other one can ever have it. | لا يمكن التراجع عن ذلك: يبقى الحساب لهذه المنظمة دائماً، ولا يمكن أن تحصل عليه منظمة أخرى أبداً. |
| Add an account, as a super admin | What you add here is confirmed at once. Then the sentence above, both beside the WABA ID. | ما تضيفه هنا يُؤكَّد فوراً. |
| Suspend an account | The account neither receives nor sends until it is resumed: :list | لا يستقبل الحساب ولا يرسل حتى يُستأنف: :list |
| — | It stays with this organisation, and so does what it received. Messages that arrive meanwhile are kept, and come after you resume it. | يبقى الحساب وما استقبله لهذه المنظمة. تُحفظ الرسائل التي تصل في هذه الأثناء، وتصل بعد استئناف الحساب. |
| — | Replies that are written meanwhile are not sent, not even later. One that is being sent right now may still arrive. | الردود التي تُكتب في هذه الأثناء لا تُرسل، ولا حتى لاحقاً. والرد الذي يجري إرساله الآن قد يصل. |
| Look for the owner again | :count deliveries with messages that belong to nobody are kept. Those whose account and number are registered by now go to their organisation, with the time the customer wrote them. The others stay. | يوجد :count من عمليات التسليم المحفوظة وفيها رسائل لا تخص أحداً. ما أصبح حسابه ورقمه مسجّلين يذهب إلى منظمته بالوقت الذي كتبه فيه العميل، ويبقى الباقي محفوظاً. |

The confirmation of the switch "Channels" on the Features page (FR-1438) gets one more sentence: "For channels, customers' messages keep arriving
and are stored." «بالنسبة للقنوات، تستمر رسائل العملاء في الوصول ويجري حفظها.»

## S — A secret in a form

- **S1** A password field without a "show" button, with `autocomplete="new-password"`. It is empty whenever the form opens.
- **S2** The page empties every secret field in Livewire's `dehydrate` step (F116). So no answer of the server holds a typed value, also not when
  another field is wrong; then it is typed again.
- **S3** The value goes from the form to `SecretService` and to `App\Support\Vault`, nowhere else. Each method marks it `#[SensitiveParameter]`. No
  event, job, notification or session gets it.
- **S4** An error while saving shows "It could not be saved. Nothing was changed." The value, and the database's message, are not in it and not in the log.
- **S5 The verify token** is sent to the browser once, in the answer that made it, as a browser event. The page shows it in a box with a copy button
  until the box is closed or the page is left. It is in no page state. *(2026-12-28)* Livewire writes the events of its last answer into the page
  (`wire:effects`), so closing the box takes them out there too.
- **S6 The proof** (`SecretsNeverLeaveTest`, part of `make check`): it types planted values through every form, on every path, also with each error
  we can cause: a field that is wrong, no key, a retired key, a refusing database. Then it searches: the answers and their page state, both history
  pages, the session, the cache, the log, and every table and column that the panel may read. Nothing may be found, except the verify token in the
  one answer that shows it.
- **S7** Shown of a secret: "Set" or "Not set", the fingerprint, who and when, the end date, its state (C3 of the vault contract), and until when a
  former one counts. Of a platform app's secret, an organisation sees only whether the app works (US2.6).
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` R5: the end of an access token is Meta's, and is shown with "Renews by itself". The
  PIN of a number is typed and sealed like a secret, and nothing of it is shown.*

## R — What is shown

- **R1 The steps of a number,** in this order, each done or missing; the first missing one says what to do: app secret set; address confirmed by
  Meta; account confirmed and not suspended; access token set; connection to WhatsApp. The last one is always "comes with the next release". They come from the view
  `channel_readiness`.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` R1: the steps are new, and the last one is no longer locked.*
- **R2 An app "works"** when it is on, its access is open, and it has an app secret that its services can open. Otherwise the first reason is shown.
- **R3 An address:** the full address with a copy button; what to do in Meta (T); confirmed by Meta and when; the last delivery; for the last hour
  the two numbers. Older than 2 minutes: "Not checked for :duration" stands in place of the numbers.
- **R4 Receiving messages and Sending messages** are shown, locked, with "Comes with the next release".
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` A and R1: both can be switched, a number and an address each.*
- **R8** While an app or address is off, the service does not look at its secrets. The page then says "Not checked while it is off" and not "Waiting for the service".
- **R5** An access token with an end date within 14 days, or past, is marked.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` R4: the mark is one of eight warnings, which also stand above the page and as a
  number in the menu.*
- **R6** After a replaced or revoked access token the page shows until it is left: "Revoke the former token in Meta too. We cannot do that."
  Not after the same token was entered again because its key was lost.
- **R7** An organisation sees, of a platform app: name, App ID, "managed by the platform", and whether it works. Not who else uses it.

## H — History

29 actions, group "Channels" «القنوات», in both histories. `:a` is an app, `:w` an account, `:n` a number, `:k` the kind of a secret, `:f` a
fingerprint, `:o` an organisation. Names are today's, by id.

| Action | Metadata | English | Arabic |
|---|---|---|---|
| `meta_app.added` | `fingerprint` | Added the Meta app :a, app secret :f | إضافة تطبيق Meta :a، سر التطبيق :f |
| `meta_app.renamed` | | Renamed the Meta app :a | تغيير اسم تطبيق Meta :a |
| `meta_app.switched` | `enabled` | Switched on the Meta app :a | تفعيل تطبيق Meta :a |
| | | Switched off the Meta app :a | إيقاف تطبيق Meta :a |
| `meta_app.given` | | Given the Meta app :a | منح المنظمة تطبيق Meta :a |
| `meta_app.withdrawn` | | Withdrew the Meta app :a | سحب تطبيق Meta :a |
| `whatsapp_account.added` | `app_id`, `confirmed` | Added the WhatsApp account :w | إضافة حساب واتساب :w |
| | | Added and confirmed the WhatsApp account :w | إضافة حساب واتساب :w وتأكيده |
| `whatsapp_account.changed` | `renamed`, `waba_id` | Changed the WhatsApp account :w | تغيير حساب واتساب :w |
| | | Changed the WhatsApp account :w, its ID included | تغيير حساب واتساب :w، بما في ذلك معرّفه |
| `whatsapp_account.confirmed` | | Confirmed the WhatsApp account :w | تأكيد حساب واتساب :w |
| `whatsapp_account.suspended` | | Suspended the WhatsApp account :w | إيقاف حساب واتساب :w |
| `whatsapp_account.resumed` | | Resumed the WhatsApp account :w | استئناف حساب واتساب :w |
| `whatsapp_connection.added` | `account_id`, `app_id` | Connected the WhatsApp account :w through :a | ربط حساب واتساب :w عبر :a |
| `whatsapp_connection.token_changed` | `account_id`, `app_id`, `fingerprint` | Chose the access token :f for :w | اختيار رمز الوصول :f للحساب :w |
| | without a token | Removed the access token of :w | إزالة رمز الوصول من الحساب :w |
| `whatsapp_connection.sending_chosen` | `account_id`, `app_id` | :w now sends through :a | يرسل :w الآن عبر :a |
| `whatsapp_connection.ended` | `account_id`, `app_id` | Ended the connection of :w through :a | إنهاء ربط :w عبر :a |
| `channel_number.added` | `account_id` | Added the number :n | إضافة الرقم :n |
| `channel_number.changed` | `renamed`, `external_id`, `account_id`, `timezone` | Changed the number :n | تغيير الرقم :n |
| `channel_number.paused` | | Paused sending from :n | إيقاف الإرسال مؤقتاً من :n |
| `channel_number.resumed` | | Resumed sending from :n | استئناف الإرسال من :n |
| `channel_number.disconnected` | | Disconnected the number :n | فصل الرقم :n |
| `channel_number.connected` | | Connected the number :n again | إعادة ربط الرقم :n |
| `webhook_address.switched` | `app_id`, `enabled` | Switched on the webhook address of :a | تفعيل عنوان الاستقبال للتطبيق :a |
| | | Switched off the webhook address of :a | إيقاف عنوان الاستقبال للتطبيق :a |
| `webhook_address.rechecked` | `app_id` | Asked to look for the owners of kept messages again, for :a | طلب البحث من جديد عن أصحاب الرسائل المحفوظة للتطبيق :a |
| `secret.set` | `kind`, `app_id`, `fingerprint` | Set :k :f for :a | ضبط :k :f للتطبيق :a |
| `secret.replaced` | `kind`, `app_id`, `former`, `fingerprint`, `leaked` | Replaced :k :former with :f, for :a | استبدال :k :former بـ:f للتطبيق :a |
| | | Replaced :k :former with :f, for :a, because it leaked | استبدال :k :former بـ:f للتطبيق :a بسبب تسرّبه |
| `secret.former_ended` | `kind`, `app_id`, `fingerprint` | Ended the former :k :f of :a | إنهاء :k السابق :f للتطبيق :a |
| `secret.revoked` | `kind`, `app_id`, `fingerprint` | Revoked :k :f of :a | إلغاء :k :f للتطبيق :a |
| `vault_key.created` | `reader` | Created the key of :r | إنشاء مفتاح :r |
| `vault_key.rotated` | `reader` | Replaced the key of :r and encrypted every secret again | استبدال مفتاح :r وإعادة تشفير كل القيم السرية |
| `vault_key.renewed` | `reader` | Made a new key for :r. Its secrets must be entered again. | إنشاء مفتاح جديد لـ:r. يجب إدخال قيمه السرية من جديد. |

- **H1** New kinds of value for metadata: `fingerprint` (8 hex digits), `secret_kind`, `reader`. A Meta ID, a name and an address are refused by `Audit`.
- **H2** An event belongs to the organisation that owns the app, account, number or token. Acts on a platform app have no organisation, except
  "given" and "withdrawn", which belong to the organisation that got or lost it.
- **H3** On the Platform's history, "given" and "withdrawn" say the organisation in its own column, as for every event.
- **H4** The key script writes its three actions as the system ("Server command").
- **H5** An organisation reads the name of a platform app in its own events only.

## T — The other words

**Names**

| English | Arabic |
|---|---|
| Channels | القنوات |
| Manage channels *(the permission)* | إدارة القنوات |
| Meta apps · Meta app | تطبيقات Meta · تطبيق Meta |
| Numbers · Number | الأرقام · الرقم |
| WhatsApp accounts · WhatsApp account | حسابات واتساب · حساب واتساب |
| Meta calls it a Messaging account. Its ID is the WABA ID. | اسمه في Meta هو «Messaging account»، ومعرّفه هو WABA ID. |
| Access tokens · Access token | رموز الوصول · رمز الوصول |
| Meta apps and webhook addresses | تطبيقات Meta وعناوين الاستقبال |
| App secret · Verify token | سر التطبيق · رمز التحقق |
| Main address · Dedicated address | العنوان الرئيسي · عنوان مخصص |
| App ID · WABA ID · Phone number ID | معرّف التطبيق · معرّف WABA · معرّف رقم الهاتف |
| Fingerprint · End date · Set by :person, :date | البصمة · تاريخ الانتهاء · ضبطه :person في :date |
| the public webhook service · the worker *(readers)* | خدمة الاستقبال العامة · خدمة التنفيذ |
| Used by · Waiting for confirmation | يستخدمه · في انتظار التأكيد |
| the platform · Managed by the platform | المنصة · تديره المنصة |

**Buttons**

| English | Arabic |
|---|---|
| Add number · Add account · Add token · Add own app · Add app | إضافة رقم · إضافة حساب · إضافة رمز · إضافة تطبيق خاص · إضافة تطبيق |
| Edit *(exists)* · Rename · Copy · Copied | تعديل · إعادة تسمية · نسخ · تم النسخ |
| Pause · Resume · Disconnect · Connect again · Steps | إيقاف مؤقت · استئناف · فصل · إعادة الربط · الخطوات |
| Confirm the account · Suspend *(exists)* · Resume | تأكيد الحساب · إيقاف · استئناف |
| Choose the token · Connect through another app · Send through this app · End the connection | اختيار الرمز · الربط عبر تطبيق آخر · الإرسال عبر هذا التطبيق · إنهاء الربط |
| Set a value · Replace · Revoke · End the former secret now · Make a new one | ضبط قيمة · استبدال · إلغاء · إنهاء السر السابق الآن · إنشاء رمز جديد |
| Give to an organisation · Withdraw | منحه لمنظمة · سحب |
| Look for the owner again *(clarified 2026-12-28)* | البحث عن أصحابها من جديد |

**States**

| English | Arabic |
|---|---|
| Set · Not set | مضبوط · غير مضبوط |
| In use · Waiting for the service · Cannot be opened | قيد الاستخدام · في انتظار الخدمة · لا يمكن فتحه |
| The former secret :fingerprint is still accepted for receiving until :time. | السر السابق :fingerprint مقبول للاستقبال حتى :time. |
| Ends in :count days · Ended on :date · No end date | ينتهي خلال :count يوماً · انتهى في :date · بلا تاريخ انتهاء |
| Confirmed · Not confirmed yet · Account suspended | مؤكد · غير مؤكد بعد · الحساب موقوف |
| Active · Paused · Restricted by WhatsApp · Disconnected | نشط · موقوف مؤقتاً · مقيّد من واتساب · مفصول |
| Works · Switched off · The app secret is missing · Its service cannot open the app secret · Withdrawn by the platform | يعمل · متوقف · سر التطبيق غير موجود · لا تستطيع خدمته فتح سر التطبيق · سحبته المنصة |
| Confirmed by Meta :time · Not confirmed by Meta yet | أكدته Meta في :time · لم تؤكده Meta بعد |
| Last delivery :ago · No delivery yet | آخر وصول :ago · لم يصل شيء بعد |
| Last hour: :signatures with a wrong signature, :unreadable not readable | آخر ساعة: :signatures بتوقيع خاطئ، :unreadable غير مقروءة |
| Last 7 days, for nobody here: :account unknown account, :number unknown number, :connection not connected to this app | آخر 7 أيام، لا تخص أحداً هنا: :account لحساب غير معروف، :number لرقم غير معروف، :connection غير مرتبطة بهذا التطبيق |
| Not checked for :duration | لم يُفحص منذ :duration |
| Kept, for nobody here: :count | محفوظة ولا تخص أحداً هنا: :count |
| The search was asked for :ago | طُلب البحث :ago |
| Receiving messages · Sending messages | استقبال الرسائل · إرسال الرسائل |
| Comes with the next release | يأتي مع الإصدار القادم |

**Steps**

| English | Arabic |
|---|---|
| :done of :all steps | :done من :all خطوات |
| Set the app secret | اضبط سر التطبيق |
| Enter the webhook address in Meta | أدخل عنوان الاستقبال في Meta |
| The account is confirmed by the platform, and not suspended | الحساب مؤكد من المنصة وغير موقوف |
| Choose an access token | اختر رمز وصول |
| Connect to WhatsApp | الاتصال بواتساب |

**What to do in Meta**

| English | Arabic |
|---|---|
| In Meta: open the app, then WhatsApp › Configuration. Enter this address and the verify token, and press "Verify and save". | في Meta: افتح التطبيق ثم WhatsApp › Configuration. أدخل هذا العنوان ورمز التحقق، ثم اضغط «Verify and save». |
| Copy the verify token now. It is not shown again. | انسخ رمز التحقق الآن. لن يظهر مرة أخرى. |
| Only the main address receives news about templates and accounts. | العنوان الرئيسي وحده يستقبل أخبار القوالب والحسابات. |
| Revoke the former token in Meta too. We cannot do that. | ألغِ الرمز السابق في Meta أيضاً. لا يمكننا فعل ذلك. |
| Use a token of a System User. If it has an end date in Meta, enter it here. *(corrected 2026-12-29: Meta can give it one)* | استخدم رمز مستخدم نظام (System User). إذا كان له تاريخ انتهاء في Meta، فأدخله هنا. |

**Refusals**

| English | Arabic |
|---|---|
| The server has no key for this secret yet, so it cannot be saved. The operator creates it with the key script. | لا يوجد على الخادم مفتاح لهذه القيمة بعد، لذلك لا يمكن حفظها. ينشئه مشغّل الخادم بأداة المفاتيح. |
| This is the value already in use. Nothing was changed. | هذه هي القيمة المستخدمة حالياً. لم يتغير شيء. |
| The value is empty, too long, or has a space inside. | القيمة فارغة أو طويلة جداً أو تحتوي على مسافة. |
| It could not be saved. Nothing was changed. | تعذّر الحفظ. لم يتغير شيء. |
| This App ID is already registered. | معرّف التطبيق مسجّل بالفعل. |
| This account is already registered. | هذا الحساب مسجّل بالفعل. |
| This number is already registered. | هذا الرقم مسجّل بالفعل. |
| The ID was changed in the meantime. Compare it again. | تغيّر المعرّف في هذه الأثناء. قارنه مرة أخرى. |
| Somebody has set a value in the meantime. Close this form and choose "Replace". | أدخل شخص آخر قيمة في هذه الأثناء. أغلق هذا النموذج واختر «استبدال». |
| Enter the ID as Meta shows it: 5 to 25 digits. | أدخل المعرّف كما تعرضه Meta: من 5 إلى 25 رقماً. |
| The ID of a confirmed account cannot be changed. | لا يمكن تغيير معرّف حساب مؤكد. |
| This number has conversations, so its ID cannot be changed. | لهذا الرقم محادثات، لذلك لا يمكن تغيير معرّفه. |
| Your organisation cannot use this app. | لا تستطيع منظمتك استخدام هذا التطبيق. |
| The account is already connected through this app. | الحساب مرتبط بالفعل عبر هذا التطبيق. |
| Choose first through which other app it sends. | اختر أولاً التطبيق الآخر الذي يرسل عبره. |
| This organisation already has the app. | لدى هذه المنظمة التطبيق بالفعل. |
| Only a super admin can confirm an account. | المشرف العام وحده يستطيع تأكيد حساب. |

**A long list**

| English | Arabic |
|---|---|
| The oldest :shown of :count are shown. The others are on the pages of their organisations. | يظهر هنا أقدم :shown من أصل :count. البقية في صفحات منظماتها. |

**Empty sections**

| English | Arabic |
|---|---|
| Start with a Meta app: add your own, or ask the platform for a shared one. | ابدأ بتطبيق Meta: أضف تطبيقك الخاص، أو اطلب من المنصة تطبيقاً مشتركاً. |
| No WhatsApp account yet · No number yet · No access token yet | لا يوجد حساب واتساب بعد · لا يوجد رقم بعد · لا يوجد رمز وصول بعد |
| No Meta app yet | لا يوجد تطبيق Meta بعد |

**Added while building** (2026-12-28)

| English | Arabic |
|---|---|
| nothing yet | لا شيء بعد |
| Close | إغلاق |
| Done · Missing | تم · ناقص |
| Not checked while it is off | لا يُفحص أثناء إيقافه |
| Sends through this app · Receives only | يرسل عبر هذا التطبيق · يستقبل فقط |
| No organisation uses it yet | لا تستخدمه أي منظمة بعد |
| Only a super admin can do this. | المشرف العام وحده يستطيع القيام بذلك. |
| You cannot manage channels here. | لا يمكنك إدارة القنوات هنا. |
| The name must be 1 to 80 characters. | يجب أن يكون الاسم من 1 إلى 80 حرفاً. |
| There is no value to revoke. | لا توجد قيمة لإلغائها. |
| There is no former secret any more. | لم يعد هناك سر سابق. |
| This organisation does not have the app. | ليس لدى هذه المنظمة هذا التطبيق. |
| Choose a date. | اختر تاريخاً. |
| This account is already confirmed. | هذا الحساب مؤكد بالفعل. |
| This account is not confirmed. | هذا الحساب غير مؤكد. |
| This account is already suspended. | هذا الحساب موقوف بالفعل. |
| This account is not suspended. | هذا الحساب ليس موقوفاً. |
| The number is :state now. | حالة الرقم الآن: :state. |
| This connection has ended. | انتهى هذا الربط. |
| This access token belongs to another app. | رمز الوصول هذا يخص تطبيقاً آخر. |
| Switched the Meta app :a on or off | تفعيل أو إيقاف تطبيق Meta :a |
| Switched the webhook address of :a on or off | تفعيل أو إيقاف عنوان الاستقبال للتطبيق :a |

"nothing yet" stands in a question's :list when nothing stops. The last two are for an event whose metadata does not say which.

A word that the panel already has keeps its Arabic. IDs, fingerprints and addresses are isolated and left to right; names have `dir="auto"`.

## N — Never

- **N1** No typed secret in an answer, state, session, cache, log, error or history (S).
- **N2** No screen, message or refusal names another organisation to a member (A6, R7).
- **N6** *(review, 2026-12-28)* No answer leaves with an action open that this person may not do, whatever the browser names (`HoldsRowActions`). And no
  question reads another organisation's row before it has asked for the right.
- **N3** No button that switches receiving or sending on, and no right in the database to do it.
  *Amended by CM-M2 (2026-12-30): both buttons and both rights exist now (023 `data-model.md` §7). The database allows them only for a number and an
  address that Meta has confirmed.*
- **N4** Nothing is deleted. Ended and disconnected rows stay in the history.
- **N5** No call to Meta or to one of our services from the panel.

## L — Limitations

- **L1** Until CM-M2, "Confirmed by Meta" is the only thing that Meta itself says here. Whether a token, an account ID or a number is right shows then.
  *Amended by CM-M2 (2026-12-30): gone. Meta's own answer about the token, the account and each number stands on the page.*
- **L2** The phone number itself, such as +966 5…, is not asked for. CM-M2 reads it from Meta. Until then the display name and the ID stand for it.
  *Amended by CM-M2 (2026-12-30): gone. The number is read from Meta.*
- **L3** A dedicated address is shown if there is one. Its button comes with CM-M2.
  *Amended by CM-M2 (2026-12-30): the button comes with PF-M9 (023 D-CM-41).*
- **L5** An App ID that somebody else has registered blocks its owner until that app is switched off: we cannot ask Meta whose it is before CM-M2. *(Review,
  2026-12-28; D-PF-159)* A super admin can switch it off on the page of that organisation, while "Channels" is on for it: with the feature off, that page
  is closed to everybody. Then the ID is free, and that app can be on again only when no other one with this ID is. The other side: whoever switches
  their own app off gives its ID free as well. The platform's apps keep theirs.
  *Amended by CM-M2 (2026-12-30): an App ID is still not asked about when an app is added. "Test connection" finds a wrong one (`wrong_app`).*
- **L4** Moving an account to another organisation is not possible, here or anywhere (A17). A company that is sold makes a new WhatsApp account; the number
  can move to it at Meta. After a mistaken confirmation: quickstart §8.
