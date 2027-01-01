# Contract: audit history (PF-M3.2)

**Spec**: [../spec.md](../spec.md) · **Data**: [../data-model.md](../data-model.md) · **Health**:
[system-health.md](system-health.md)

The labels (G, W, S, F, E, N, L) are local to this contract. It extends 017's `contracts/panel-access.md` (X2, R5, L2).

## G — Who may read what

- **G1** Platform › Audit history: every event, for super admins only.
- **G2** Organisation › Audit history: the events whose organisation is the open one, for a holder of `audit.view` there.
  Events with no organisation (sign-ins, accounts, the system's switches) are never listed.
- **G3** Everyone else is refused by address (403) and by update, and the menu does not list the screen (017 X6).
- **G4** `audit.view` is a management permission: R5 of 017 now covers four permissions. It depends on no feature.
- **G5** Neither screen writes anything, and neither offers an edit, a delete, an export or a bulk action.

## W — Who did it

- **W1** On the Platform screen: the person's name; "Server command" for the system; "—" when nobody is known.
- **W2** In an organisation: the name of a person who has a membership row there, active or ended. Anyone else, and a
  server command, is "Platform".
- **W3** W2 also holds for every name inside a sentence of an organisation's history.
- **W4** No email address is shown on either screen.

## S — Sentences

- **S1** One definition per action gives its group and its sentence. `Audit::actions()` and the definitions are one set
  (tested).
- **S2** Names of people, roles and organisations are today's, by id, and are isolated for reading direction. An id with
  no row is shown as "#12".
- **S3** A sentence uses only the keys its action may carry. A row that lacks a key still has a readable sentence.
- **S4** An action with no definition is shown as its key, and nothing else of the row is shown.
- **S5** For `role.created`, `role.changed` and `role.reset`, a second line names the permissions added and removed, as
  the Roles screen does.
  *Amended by CM-M2 (2026-12-30), 023 `contracts/channels-panel.md` H: the group Channels has more actions, some of them written by the worker, and two
  new kinds of value: a reason and a kind of message.*

*Amended by PF-M4b (2026-12-28): a group Channels with 28 actions, and three new kinds of value for metadata: a fingerprint, a kind of secret and a
reader (022 `contracts/channels-panel.md` H).*

`:o` is an organisation, `:u` a person, `:r` a role.

| Action | English | Arabic |
|---|---|---|
| **Sign-in** | | **تسجيل الدخول** |
| `sign_in.succeeded` | Signed in | تسجيل دخول |
| `sign_in.failed` | Failed sign-in to the account of :u | محاولة دخول فاشلة إلى حساب :u |
| — no account | Failed sign-in, unknown account | محاولة دخول فاشلة، حساب غير معروف |
| `sign_in.locked` | Sign-in locked after repeated failures: :u | قفل تسجيل الدخول بعد محاولات متكررة: :u |
| — no account | Sign-in locked after repeated failures, unknown account | قفل تسجيل الدخول بعد محاولات متكررة، حساب غير معروف |
| `sign_in.unlocked` | Unlocked the sign-in of :u | فك قفل تسجيل دخول :u |
| — no account | Unlocked the sign-in of an unknown account | فك قفل تسجيل دخول حساب غير معروف |
| **Accounts** | | **الحسابات** |
| `user.created` | Created the account of :u | إنشاء حساب :u |
| `user.updated` — name | Changed the name of :u | تغيير اسم :u |
| — email | Changed the email address of :u | تغيير البريد الإلكتروني لحساب :u |
| — both | Changed the name and the email address of :u | تغيير الاسم والبريد الإلكتروني لحساب :u |
| `password.changed` — own | Changed their own password | تغيير كلمة مرور الحساب نفسه |
| — another's | Changed the password of :u | تغيير كلمة مرور :u |
| `mfa.enrolled` | Set up an authenticator app | إعداد تطبيق المصادقة |
| `mfa.disabled` | Removed their authenticator app | إزالة تطبيق المصادقة |
| `mfa.reset` | Reset the authenticator app of :u | إعادة ضبط تطبيق المصادقة لحساب :u |
| `super_admin.given` | Made :u a super admin | منح :u علامة المشرف العام |
| `super_admin.removed` | Withdrew the super admin mark from :u | سحب علامة المشرف العام من :u |
| **Organisations** | | **المنظمات** |
| `tenant.created` | Created the organisation :o | إنشاء المنظمة :o |
| — `synthetic` | Created the test organisation :o | إنشاء المنظمة التجريبية :o |
| `tenant.updated` | Changed the details of :o: :fields | تغيير بيانات :o: :fields |
| `tenant.status_changed` — to `suspended` | Suspended :o | إيقاف :o |
| — to `active` | Reactivated :o | إعادة تفعيل :o |
| `tenant.opened` | Opened :o without being a member | فتح :o دون عضوية فيها |
| **Roles** | | **الأدوار** |
| `role.created` | Created the role :r | إنشاء الدور :r |
| `role.changed` | Changed the role :r | تغيير الدور :r |
| — `renamed` | Changed the role :r, its name included | تغيير الدور :r، بما في ذلك اسمه |
| `role.reset` | Set the role :r back to its defaults | إعادة الدور :r إلى صلاحياته الافتراضية |
| `role.archived` | Archived the role :r | أرشفة الدور :r |
| second line | Added: :list · Removed: :list | أُضيفت: :list · أُزيلت: :list |
| **Members** | | **الأعضاء** |
| `membership.created` | Added :u as :r | إضافة :u بدور :r |
| `membership.ended` | Ended the membership of :u (:r) | إنهاء عضوية :u (:r) |
| `membership.role_changed` | Changed the role of :u: :from → :to | تغيير دور :u من :from إلى :to |
| `ownership.named` | Named :u as the owner | تسمية :u مالكاً |
| `ownership.transferred` | Transferred ownership from :from to :to | نقل الملكية من :from إلى :to |
| **Features** | | **الميزات** |
| `feature.switched` — organisation | Switched on for the organisation: :feature | تفعيل للمنظمة: :feature |
| | Switched off for the organisation: :feature | تعطيل للمنظمة: :feature |
| — whole system | Switched on for the whole system: :feature | تفعيل للنظام كله: :feature |
| | Switched off for the whole system: :feature | تعطيل للنظام كله: :feature |
| **Sign-in security** | | **أمان تسجيل الدخول** |
| `sign_in_method.switched` | Switched on for the whole system: :method | تفعيل للنظام كله: :method |
| | Switched off for the whole system: :method | تعطيل للنظام كله: :method |
| `sign_in_minimum.changed` — `platform` | Changed the platform's minimum sign-in for :o: :from → :to | تغيير الحد الأدنى الذي تفرضه المنصة على :o من :from إلى :to |
| — `own` | Changed the organisation's own minimum sign-in: :from → :to | تغيير الحد الأدنى الذي اختارته المنظمة من :from إلى :to |
| — `super_admins` | Changed the super admin minimum: :from → :to | تغيير الحد الأدنى للمشرف العام من :from إلى :to |
| `mail_test.sent` | Sent a test email | إرسال بريد اختبار |
| `mail_test.confirmed` | Confirmed the test email | تأكيد بريد الاختبار |

**A row that lacks a key (S3).** No writer leaves one out today; these keep such a row readable.

| Action | English | Arabic |
|---|---|---|
| `user.updated` | Changed the account of :u | تغيير حساب :u |
| `tenant.updated` | Changed the details of :o | تغيير بيانات :o |
| `tenant.status_changed` | Changed the status of :o | تغيير حالة :o |
| `feature.switched` | Switched: :feature | تبديل: :feature |
| `sign_in_method.switched` | Switched: :method | تبديل: :method |
| `sign_in_minimum.changed` | Changed a minimum sign-in: :from → :to | تغيير حد أدنى لتسجيل الدخول من :from إلى :to |

A minimum is shown as "level 2", or "none" for 0. Existing strings are reused where the panel has them: features, methods,
role names and permission labels.

| Shown elsewhere | English | Arabic |
|---|---|---|
| Title and menu, both screens | Audit history | سجل التغييرات |
| Columns | Time · Who · Organisation · What happened | الوقت · من · المنظمة · ما الذي حدث |
| W1, W2 | Server command · Platform | أمر من الخادم · المنصة |
| Filters | Person · Kind · No organisation | الشخص · النوع · بلا منظمة |
| Empty | Nothing recorded yet | لا يوجد شيء مسجل بعد |
| Permission | See the audit history | الاطلاع على سجل التغييرات |

## F — Filters

- **F1** Organisation (Platform only): one organisation, or "No organisation".
- **F2** Person: what the person did, and what was done to them. That is the actor, the person who is the subject, or a
  person named in the event's metadata.
- **F3** In an organisation, Person offers only people with a membership row there. Any other id matches nothing (W2).
- **F4** Each person in the filter carries their number, so two people with one name can be told apart. On the Platform
  screen the filter is searched by name.
- **F5** Kind: the groups of S1. An organisation's history offers Organisations, Roles, Members, Features and Sign-in
  security.
  *Amended by PF-M4b (2026-12-28): and Channels.*
- **F6** From and until are Riyadh days, both included.

## E — Account events

- **E1** `user.created` for each account created, by Users, by Members › Add member, and by `app:seed-admin`.
- **E2** `user.updated` when a saved name or email differs from the one before, by Users and by `app:seed-admin`. Saving
  the same values writes nothing.
- **E3** Both have no organisation, and are written in the transaction of the change. A refused save leaves neither.
- **E4** `app:seed-admin` writes `password.changed` when it sets the password of an existing account.

## N — Never

- **N1** No email address, typed name, password, code or raw metadata on either screen, in a log line or in an address.
- **N2** No event of another organisation in an organisation's history, whatever the filter, the page number or the update
  says.
- **N3** No name of a person without a membership row there, in any part of an organisation's page: rows, filters or options.
- **N4** No change to an audit row, and no new writer beside `App\Support\Audit` and `app/scripts/tenancy.py`.

## L — Limitations

- **L1** Names are today's. A renamed person or role is shown with the new name on old events.
- **L2** PF-M5's row-level security will hide other organisations' events from the Platform screen, so PF-M5 must give it
  another way to read (017 L2).
- **L3** Changes to model profiles, alert rules, groups and moderators are not recorded yet (part b). What moderators did
  to incidents and questions is on those screens.
- **L4** The history has no retention rule and no export until PF-M6a.
