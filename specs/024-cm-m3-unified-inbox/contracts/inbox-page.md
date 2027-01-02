# Contract: the pages of the inbox

**Requirements**: FR-1601…FR-1616, FR-1623…FR-1632, FR-1640…FR-1648, FR-1653…FR-1656 · **Decisions**: D-CM-83, D-CM-94, D-CM-95, D-CM-101, D-CM-106 · **Amends**: 017 `panel-access.md` X2; 018 `audit-history.md` S

## P — Pages and access

- **P1** Group "Inbox", between Home and the moderation groups:

  | Page | Address | Permission |
  |---|---|---|
  | Inbox | `/inbox` | `inbox.view` |
  | Quick replies | `/quick-replies` | `inbox.manage` |
  | Labels | `/inbox-labels` | `inbox.manage` |

- **P2** All three need the feature "Inbox". Whoever may not see a page does not see it in the menu, and gets 403 at its address.
- **P3** `/inbox?conversation=812&tab=mine&state=open&label=4&number=2`. A number that does not exist here: "This conversation is not here." without saying why.
- **P4** Each act has its permission in `AccessMap`, and so has every public method of the page and of its part (F183). A part asks for its permission itself at each call, because the panel does that only for pages.
- **P5 Queries:** the inbox costs the same number with 10 and with 1,000 conversations. Other pages: one more, for the number in the menu, and none for who has no `inbox.view`.

## F — The list

- **F1** Tabs "Mine", "Unassigned", "All", each with its number of conversations in the chosen state. First tab: "All" with `inbox.assign`, otherwise "Mine".
  **Settled (2027-01-01, D-CM-120):** the number counts with every filter that is chosen. A resolved conversation has nobody (D-CM-100), so "Mine" is empty there.
- **F2** Filters: state (Open at first, Pending customer, Resolved), label, and the organisation's number once it has two.
- **F3 Order:** open ones by `waits_since`, the oldest first; then those that wait for nothing, the latest message first. Pending: the latest message first. Resolved: the latest resolved first. 30, then "Show more".
- **F4 A row:** name; the mark for new; the last message in one line, with "You:" or the colleague's name before a reply, or its kind (W3); "waits 12 min" or "answered"; who has it, in the tab All; labels; the organisation's number, if it has two; the sign of the last
  reply (refused, not confirmed, waiting).
  **Settled (2027-01-01, D-CM-121):** the last reply of a person, and "waiting" only if a rule holds it back.
- **F5 The name:** the profile's name, cleaned (no control or invisible characters, one line, at most 60 characters); otherwise the phone number; otherwise "Customer 812".
- **F6 Finding:** from 2 letters of a name, or 4 digits of a number. Spaces, `+`, `-`, brackets and leading zeros do not count, and Arabic digits are digits. It looks at live addresses only, in every state and tab, and shows up to 30, the latest first.
  The word is in no address, log or session.
- **F7 Empty:** W1.

## C — The conversation

- **C1** The last 50 items of `conversation_timeline`, the newest below. "Show earlier" adds 50, first of this conversation, then of the former ones of the same customer on the same number, with a line between (EC-10).
- **C2 Forms:**

  | Item | Form |
  |---|---|
  | customer's message | on the side where the line begins; text, or the form of its kind (W3, files V) |
  | reply | on the other side; author's name, state and time (023 W3), and the reason if there is one |
  | the system's message | like a reply, "Automatic message" |
  | note | across the whole width, other colour, "Note · only your team sees this" |
  | event | one small line in the middle (W2) |
  | reaction | on the message it belongs to; not a line of its own |

  **Settled (2027-01-02, D-CM-143):** under a reply stands first when it was written, then its state. The state has a time of its own only if that is a later minute. Of a reply that waits, the sentence says for what.

- **C3** A message that answers another shows two lines of it above. Pressed, the page goes there if it is loaded.
- **C4 Text** is escaped, keeps its lines, and has its own direction (`dir="auto"`). Only `http://` and `https://` addresses become links, with their whole address as their text, `rel="noopener noreferrer"`, in a new tab.
- **C5 A place** has a link to a map with its coordinates. Contact cards are shown as lines of text.
  **Settled (2027-01-01, D-CM-126):** Google Maps, in a new tab, and nothing of it is fetched by our page.
- **C6 A template** shows its text with the values that were sent, from the version that was used, and its name.
- **C7** The menu of a customer's message: Answer this message · Record a stop of offers · Record a stop of everything · Take the stop back · Record an agreement to offers · for a file: Mark as identity document · Mark as payment receipt · Remove the mark. Each is there
  only if the person may do it and it makes sense now.
  **Settled (2027-01-01, D-CM-135):** "Answer this message" is a button of its own, at the customer's messages of this conversation, until T1744 brings the second entry and with it the menu.
  **Settled (2027-01-02, D-CM-146, which replaces the end of D-CM-135):** it stays a button, and the menu beside it has everything else. The three entries of files are built.
- **C8** Above it all: name, who has it, and the buttons Take or Assign, the state, and on a phone "Back" and "Customer".
  **Settled (2027-01-01, D-CM-134):** the three states stand beside each other as buttons, and the one that is true is pressed. Who may not reply sees the word only.
  **Settled (2027-01-02, D-CM-137):** "Assign to" opens a menu with the names, a mark at the one who has it, and "Nobody" at the end. In a colleague's conversation only who may assign has Take, Assign, the states or "Answer this message". A resolved
  conversation offers neither Take nor "Assign to".

## E — The field

- **E1** Two sides: Reply, Note. The note's side has another colour and another button: "Add note".
- **E2** Enter: a new line. Ctrl or ⌘ with Enter: send (EC-11). A count from 3,900 characters on.
- **E3** Beside it: a file, quick replies (with a field to look through them; `/` at the beginning opens them too), templates.
- **E4** Each conversation keeps its own unsent text while the page is open, also when one goes to another conversation and back.
  **Settled (2027-01-01):** with the message it answers, and what the last press of Send was told. "Copy text" copies the text of the open conversation.
- **E5 In place of the field** stands the first of these that is true: the organisation is suspended; sending is off or the number is paused; blocked by WhatsApp; the customer stopped everything and has not written since; a colleague has it; the 24 hours are over (then with
  "Choose a template"). With a text already typed, the text stays beside it, with "Copy text". The note's side stays usable in the first five, except in a colleague's conversation.
  **Settled (2027-01-02, D-CM-138):** "a colleague has it" is built. A typed text stays in the field, to be read and copied only, and can be sent again as soon as the conversation is free. Who may assign keeps the field, with the sentence above it.
  **Settled (2027-01-02, D-CM-139):** all six are built (`App\Support\ReplyWay`), and the service asks them again. Who may not reply has no field. If the permission is taken away while somebody types, the text stays, to be copied. The first sentence is
  read by a super admin only: a member of a suspended organisation reaches none of its pages (016), and an open page tells them to copy their text.
- **E6** "23 h 41 min left" runs in the browser. At the end E5 takes over, without a call.
- **E7 A template:** choose, fill in the values and the file, and see the finished text beside. "Send" is possible only when nothing is missing.
  **Settled (2027-01-02, D-CM-140, D-CM-141):** it opens in place of the field, and a typed text is there again afterwards. What is missing stands marked in the finished text. Only what would leave now is offered. Templates with a file come with T1745.
  **Settled (2027-01-02, T1745):** they are offered, and "Send" needs their file too. Another template takes the file away.
- **E8** A refused reply has "Write again": its text goes into the field. If something is typed there, the page asks first. A "not confirmed" one has nothing.
  **Settled (2027-01-02, D-CM-142):** at refused texts of this conversation, whoever wrote them, for who may write in it now. Templates are chosen again instead.
  **Settled (2027-01-02, T1745):** a refused reply with a file has no "Write again" either. The file has to be chosen again, and its caption can be copied from the reply.
- **E9** A reply that waits has "Cancel" for its author and for who may assign.
  **Settled (2027-01-02, D-CM-142):** pressed, it is cancelled without a question: nothing has left, and the text stays to be read.

## K — The customer

- **K1** Name; phone number with "Copy", or "WhatsApp gave no number"; which number they wrote to; "Customer since"; labels, with adding and removing; stops (W2); earlier conversations and how many.
- **K2** EC-12: "Another customer had the same phone number. It may be a different person.", with a link to that one's latest conversation.
  **Settled (2027-01-01, D-CM-129):** only on the same number of ours. Labels are shown in group 6; adding and removing them comes with T1751.

## M — On a phone, by keyboard, for a screen reader

- **M1** Below 1,024 points one part at a time: the list, the conversation, the customer. From 1,024 on the list and the conversation, and the customer on a press. From 1,400 on all three.
- **M2** Everything is reached with Tab in the order of reading. In the list, the arrows go up and down, and Enter opens. Escape closes the customer or the window above.
- **M3** New messages of the open conversation are read out (`aria-live="polite"`), in the list only the number. Every sign has its word. Colour never stands alone.
- **M4** The page uses only sides that turn with the language (start, end), so Arabic needs no second stylesheet.

## Q — The two small pages

- **Q1 Quick replies:** a table with title and beginning of the text; New, Edit, Archive, Bring back.
- **Q2 Labels:** name, colour, on how many open conversations; New, Edit, Archive, Bring back.
- **Q3** Nothing is deleted.

## H — History

- **H1** In the conversation: 020's events, and `reply_cancelled`, `document_marked`, `mark_cleared`.
- **H2** In the organisation's history, a new group "Inbox" «صندوق الوارد»:

  | Action | Metadata | English | Arabic |
  |---|---|---|---|
  | `document.marked` | `document_kind` | Marked file :f as an identity document · as a payment receipt | تمييز الملف :f كوثيقة هوية · كإيصال دفع |
  | `document.mark_cleared` | — | Removed the mark of file :f | إزالة تمييز الملف :f |
  | `document.opened` | — | Opened the marked file :f | فتح الملف المميّز :f |
  | `stop.recorded` | `stop` | Recorded for customer :c: no offers · no messages at all | تسجيل طلب العميل :c: ‏بلا عروض · بلا أي رسائل |
  | `stop.taken_back` | `mistake` | Took back the stop of customer :c · which was a mistake | إلغاء إيقاف الرسائل للعميل :c · لأنه سُجّل بالخطأ |
  | `agreement.recorded` | — | Recorded that customer :c agreed to offers | تسجيل موافقة العميل :c على العروض |
  | `label.added`, `.changed`, `.archived`, `.restored` | — | Added · Changed · Archived · Brought back the label :l | إضافة · تعديل · أرشفة · استعادة التصنيف :l |
  | `quick_reply.added`, `.changed`, `.archived`, `.restored` | — | Added · Changed · Archived · Brought back a quick reply | إضافة · تعديل · أرشفة · استعادة رد جاهز |

- **H3** `:f` and `:c` are our own numbers. New kinds of value: `document_kind` (`identity_document`, `payment_receipt`) and `stop` (`offers`, `everything`). A label's name is the organisation's own word, looked up when shown; it is not stored in the history.

## W — Words

Words that exist already keep their Arabic. Marked with ¹: 023 or 020.

**W1 — The list and the page**

| English | Arabic |
|---|---|
| Inbox | صندوق الوارد |
| Quick replies | الردود الجاهزة |
| Labels | التصنيفات |
| Find a name or number | ابحث باسم أو رقم |
| Mine · Unassigned · All | الخاصة بي · غير مُسندة · الكل |
| Open · Pending customer · Resolved | مفتوحة · بانتظار العميل · محلولة |
| All labels · All numbers | كل التصنيفات · كل الأرقام |
| waits :time · answered | ينتظر منذ :time · أُجيب |
| You: · New message | أنت: · رسالة جديدة |
| New messages: :count | رسائل جديدة: :count |
| Nothing waits here. | لا شيء ينتظر هنا. |
| When a customer writes to one of your numbers, the conversation appears here. | عندما يكتب عميل إلى أحد أرقامك تظهر المحادثة هنا. |
| No number is connected yet. | لا يوجد رقم مرتبط بعد. |
| Nobody was found with this name or number. | لا يوجد عميل بهذا الاسم أو الرقم. |
| Type at least two letters or four digits. | اكتب حرفين على الأقل أو أربعة أرقام. |
| Choose a conversation. | اختر محادثة. |
| This conversation is not here. | هذه المحادثة غير موجودة هنا. |
| Not up to date. Trying again… | البيانات ليست محدّثة. نحاول من جديد… |
| You are signed out, or may no longer see this. Copy your text before you leave. | انتهى تسجيل دخولك أو لم تعد لديك صلاحية. انسخ نصك قبل المغادرة. |
| Copy text · Back · Show earlier | نسخ النص · رجوع · عرض الأقدم |

**W2 — In the conversation**

| English | Arabic |
|---|---|
| Take · Assign to · Nobody | استلام · إسناد إلى · لا أحد |
| :name has this conversation. | المحادثة لدى :name. |
| Nobody has this conversation. Your first reply takes it. | المحادثة ليست لدى أحد. ردك الأول يُسندها إليك. |
| :name took the conversation | :name استلم المحادثة |
| :name gave the conversation to :other | :name أسند المحادثة إلى :other |
| :name set the conversation free | :name أتاح المحادثة للجميع |
| Opened · Opened again | فُتحت · فُتحت من جديد |
| :name set it to: :state | :name غيّر الحالة إلى: :state |
| Resolved by :name, :date | حلّها :name، ‏:date |
| :name added the label :label · removed the label :label | :name أضاف التصنيف :label · أزال التصنيف :label |
| :name cancelled a reply | :name ألغى رداً |
| :name marked a document · removed a mark | :name ميّز وثيقة · أزال تمييزاً |
| Automatic message | رسالة تلقائية |
| Note · only your team sees this | ملاحظة · يراها فريقك فقط |
| Offers stopped · Everything stopped | العروض متوقفة · كل الرسائل متوقفة |
| :date, written by the customer · with a button · in WhatsApp's settings · recorded by :name | :date، كتبه العميل · بزر · من إعدادات واتساب · سجّله :name |
| Customer since :date | عميل منذ :date |
| WhatsApp gave no number | لم يعطِ واتساب رقماً |
| Wrote to: :number | كتب إلى: :number |
| Earlier conversations: :count | محادثات سابقة: :count |
| Another customer had the same phone number. It may be a different person. | كان لعميل آخر رقم الهاتف نفسه. قد يكون شخصاً مختلفاً. |
| *Added on 2027-01-01 (group 6):* Customer · Next conversation | العميل · المحادثة التالية |
| This text is no longer kept. | لم يعد هذا النص محفوظاً. |
| Messages allowed again · Agreed to offers | الرسائل مسموحة من جديد · وافق على العروض |
| Stop taken back: it was a mistake | أُلغي الإيقاف: سُجّل بالخطأ |

**W3 — Kinds:** Picture «صورة» · Voice message or audio «رسالة صوتية أو صوت» · Video «فيديو» · Document «مستند» · Sticker «ملصق» · Place «موقع» · Contact card «بطاقة جهة اتصال» · Pressed: :text «ضغط على: :text» · Template :name «قالب :name» ·
Show on a map «عرض على الخريطة»

**W4 — Files and marks**

| English | Arabic |
|---|---|
| The file is on its way. | الملف في الطريق. |
| The file is no longer available.¹ | لم يعد الملف متاحاً. |
| The file was not stored: it is not what WhatsApp announced.¹ | لم يُحفظ الملف: يختلف عما أعلنه واتساب. |
| Download · Open the file | تنزيل · فتح الملف |
| Identity document · Payment receipt | وثيقة هوية · إيصال دفع |
| Mark as identity document · Mark as payment receipt · Remove the mark | تمييز كوثيقة هوية · تمييز كإيصال دفع · إزالة التمييز |
| Only some may open this file. Each opening is recorded. | لا يفتح هذا الملف إلا بعض أعضاء الفريق. يُسجَّل كل فتح. |

**W5 — The field and refusals**

| English | Arabic |
|---|---|
| Reply · Note | رد · ملاحظة |
| Write a reply… · Write a note for your team… | اكتب رداً… · اكتب ملاحظة لفريقك… |
| Send · Add note | إرسال · إضافة الملاحظة |
| Ctrl or ⌘ with Enter sends. | يُرسل بالضغط على Ctrl أو ⌘ مع Enter. |
| Attach a file · Choose a template | إرفاق ملف · اختيار قالب |
| :time left for free replies | متبقٍ :time للردود الحرة |
| The customer wrote more than 24 hours ago. WhatsApp allows only approved templates now. | مرّت أكثر من 24 ساعة على آخر رسالة من العميل. لا يسمح واتساب الآن إلا بالقوالب المعتمدة. |
| Your organisation is suspended. Nothing can be sent. | منظمتك موقوفة. لا يمكن إرسال شيء. |
| Answer this message · Answering: :text | الرد على هذه الرسالة · رداً على: :text |
| Write again · Cancel this reply | الكتابة من جديد · إلغاء هذا الرد |
| Replace the text you have typed? | هل تستبدل النص الذي كتبته؟ |
| :name was faster and has this conversation now. Your text is still here. | سبقك :name وأصبحت المحادثة لديه. نصك ما زال هنا. |
| The customer has a newer open conversation. Your text is there now. | للعميل محادثة مفتوحة أحدث. انتقل نصك إليها. |
| A new message has arrived. Read it before you resolve. | وصلت رسالة جديدة. اقرأها قبل الحل. |
| Too late: this reply is already being sent. | فات الأوان: يجري إرسال هذا الرد. |
| You cannot do this here. | لا يمكنك فعل ذلك هنا. |
| This label is archived. | هذا التصنيف مؤرشف. |
| The message has more than 4,096 characters. | تتجاوز الرسالة 4096 حرفاً. |
| *Added on 2027-01-02 (group 10):* Remove the file | إزالة الملف |
| Uploading the file: :percent % | جارٍ رفع الملف: :percent % |
| The file did not arrive. Choose it again. | لم يصل الملف. اختره من جديد. |
| A text beside a file may have up to 1,024 characters. | يمكن أن يصل النص المرافق للملف إلى 1024 حرفاً. |
| *Added on 2027-01-02 (group 9):* There is no approved template that fits here. | لا يوجد قالب معتمد يناسب هذه المحادثة. |
| This is what the customer gets | هذا ما سيصل إلى العميل |
| *Added on 2027-01-02 (group 8):* This person cannot reply here any more. Choose somebody else. | لم يعد بإمكان هذا الشخص الرد هنا. اختر شخصاً آخر. |
| *Added on 2027-01-01 (group 7):* The customer has a newer open conversation. | للعميل محادثة مفتوحة أحدث. |
| An earlier version of this text is already on its way. Press Send again to send this one too. | نسخة سابقة من هذا النص في طريقها إلى العميل. اضغط «إرسال» من جديد لإرسال هذه أيضاً. |
| No answer came. Your text is still here. Press Send again: it will not be sent twice. | لم يصل رد من الخادم. نصك ما زال هنا. اضغط «إرسال» من جديد: لن يُرسل مرتين. |

**W6 — Stops**

| English | Arabic |
|---|---|
| Record: no offers · Record: no messages at all | تسجيل: بلا عروض · تسجيل: بلا أي رسائل |
| From this message on, no offers leave for this customer, from any of your numbers. | ابتداءً من هذه الرسالة لا تُرسل عروض إلى هذا العميل من أي رقم من أرقامك. |
| From this message on, nothing leaves for this customer until they write again. | ابتداءً من هذه الرسالة لا يُرسل شيء إلى هذا العميل حتى يكتب من جديد. |
| Take the stop back · Record an agreement to offers | إلغاء الإيقاف · تسجيل موافقة على العروض |
| Replies are possible again. Offers stay stopped. | أصبحت الردود ممكنة من جديد. تبقى العروض متوقفة. |
| The stop was a mistake and no longer counts. Offers need a new agreement. | سُجّل الإيقاف بالخطأ ولم يعد سارياً. تحتاج العروض إلى موافقة جديدة. |
| From now on approved offers may leave for this customer from this number. | من الآن يمكن إرسال العروض المعتمدة إلى هذا العميل من هذا الرقم. |
| The customer agreed again later. Nothing was changed. | وافق العميل من جديد لاحقاً. لم يتغير شيء. |
| Choose a message that the customer wrote after the stop. | اختر رسالة كتبها العميل بعد الإيقاف. |

**W7 — Permissions, in Roles**

| Key | English | Arabic |
|---|---|---|
| `inbox.view` | See conversations, phone numbers and files | عرض المحادثات وأرقام الهواتف والملفات |
| `inbox.reply` | Reply, and work in own and free conversations | الرد والعمل في محادثاته والمحادثات المتاحة |
| `inbox.assign` | Assign to others, and act in their conversations | الإسناد إلى الآخرين والعمل في محادثاتهم |
| `inbox.agreements` | Take back a stop, and record an agreement to offers | إلغاء الإيقاف وتسجيل الموافقة على العروض |
| `inbox.marked_documents` | Open every marked document, and remove marks | فتح كل الوثائق المميّزة وإزالة التمييز |
| `inbox.manage` | Manage labels and quick replies | إدارة التصنيفات والردود الجاهزة |

**W8 — The small pages:** New quick reply «رد جاهز جديد» · New label «تصنيف جديد» · Text «نص» · Colour «اللون» · Bring back «استعادة» · On open conversations: :count «على محادثات مفتوحة: :count» · This name exists already, in the archive. Bring it back?
«هذا الاسم موجود في الأرشيف. هل تستعيده؟» · Gray «رمادي» · Red «أحمر» · Orange «برتقالي» · Yellow «أصفر» · Green «أخضر» · Blue «أزرق» · Purple «بنفسجي» · Pink «وردي»

You (O2) look at the Arabic before the release. A better word changes only this table and `lang/ar.json`.

## N — Never

- **N1** No text of a customer that is run, and no address, picture or preview that is fetched from another server. Check 6 reads the views, the stylesheet and the script, and looks for questions to other servers in the whole panel (B12).
- **N2** No text, name, phone number, file name or searched word in an address, a log, a session or the history.
- **N3** Nothing that tells the customer that somebody read, typed or took the conversation.
- **N4** No state, waiting time or "who has it" worked out in PHP or in the browser. The clocks count from a time of the database.
- **N5** No button without its permission asked again by the service.

## L — Limitations

- **L1** A name is found by its letters as they were written: `أحمد` does not find `احمد`. That comes with CM-M7.
- **L2** Unsent texts are gone when the page is loaded anew or closed.
- **L3** Whoever loads hundreds of earlier messages gets a slower page, only for themselves.
- **L4** Below 1,024 points Filament's own menu is folded, as on every page.
- **L5** (2027-01-01) The last 50 items are shown. So while somebody reads the oldest of them and new ones arrive, as many leave the page above. "Show earlier" brings them back.
