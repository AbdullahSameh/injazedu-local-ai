<?php

namespace Tests\Feature;

use App\Models\AuditEvent;
use App\Models\InboxLabel;
use App\Models\TenantRole;
use App\Models\User;
use App\Support\Audit;
use App\Support\AuditNames;
use App\Support\AuditSentence;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Tests\Feature\Concerns\SeedsAuditEvents;
use Tests\Feature\Concerns\SeedsChannels;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * PF-M3.2 T1020 (FR-1004, SC-1002, contracts/audit-history.md S1–S5): every action `Audit` may write has one group and one
 * sentence, in both languages, for each of its variants. A new action without one is named here.
 */
class AuditSentenceTest extends TestCase
{
    use DatabaseTransactions;
    use SeedsAuditEvents;
    use SeedsChannels;
    use UsesTenancyFixtures;

    private User $person;

    private User $other;

    private TenantRole $role;

    /** @var array{0: int, 1: int, 2: int} a Meta app, a WhatsApp account and a number */
    private array $channel;

    private InboxLabel $label;

    protected function setUp(): void
    {
        parent::setUp();
        $this->person = $this->person('Leila Haddad');
        $this->other = $this->person('سامي');
        $this->role = TenantRole::forceCreate(['tenant_id' => $this->tenant()->getKey(), 'name' => 'مراجعون']);
        $app = $this->app_($this->tenant(), $admin = $this->superAdmin(), 'تطبيقنا');
        $account = $this->account($admin, $this->tenant(), $app, 'Main account');
        $this->label = InboxLabel::forceCreate(['tenant_id' => $this->tenant()->id, 'name' => 'مهتم', 'color' => 'green']);
        $this->channel = [$app->id, $account->id, $this->number($admin, $this->tenant(), $account, 'القبول')->id];
    }

    /**
     * The contract's table: action, variant, English, Arabic. ":u" is one person, ":v" another, ":r" a custom role, ":a" the
     * Admin role and ":o" the organisation.
     *
     * @return list<array{0: string, 1: array<string, mixed>, 2: string, 3: string}>
     */
    private function table(): array
    {
        $u = ['subject' => ['user', $this->person->id]];
        $o = ['tenant' => true];
        $r = [...$o, 'subject' => ['role', $this->role->id]];
        $p = $this->person->id;
        $v = $this->other->id;
        $role = $this->role->id;
        $admin = $this->startingRole($this->tenant(), 'admin')->id;
        $feature = 'telegram_moderation';
        [$app, $account, $number] = $this->channel;

        return [
            ['sign_in.succeeded', $u, 'Signed in', 'تسجيل دخول'],
            ['sign_in.failed', $u, 'Failed sign-in to the account of :u', 'محاولة دخول فاشلة إلى حساب :u'],
            ['sign_in.failed', [], 'Failed sign-in, unknown account', 'محاولة دخول فاشلة، حساب غير معروف'],
            ['sign_in.locked', $u, 'Sign-in locked after repeated failures: :u', 'قفل تسجيل الدخول بعد محاولات متكررة: :u'],
            ['sign_in.locked', [], 'Sign-in locked after repeated failures, unknown account', 'قفل تسجيل الدخول بعد محاولات متكررة، حساب غير معروف'],
            ['sign_in.unlocked', $u, 'Unlocked the sign-in of :u', 'فك قفل تسجيل دخول :u'],
            ['sign_in.unlocked', [], 'Unlocked the sign-in of an unknown account', 'فك قفل تسجيل دخول حساب غير معروف'],
            ['user.created', $u, 'Created the account of :u', 'إنشاء حساب :u'],
            ['user.updated', [...$u, 'name' => true], 'Changed the name of :u', 'تغيير اسم :u'],
            ['user.updated', [...$u, 'name' => false, 'email' => true], 'Changed the email address of :u', 'تغيير البريد الإلكتروني لحساب :u'],
            ['user.updated', [...$u, 'name' => true, 'email' => true], 'Changed the name and the email address of :u', 'تغيير الاسم والبريد الإلكتروني لحساب :u'],
            ['user.updated', $u, 'Changed the account of :u', 'تغيير حساب :u'],
            ['password.changed', [...$u, 'actor' => $this->person], 'Changed their own password', 'تغيير كلمة مرور الحساب نفسه'],
            ['password.changed', [...$u, 'actor' => $this->other], 'Changed the password of :u', 'تغيير كلمة مرور :u'],
            ['password.changed', $u, 'Changed the password of :u', 'تغيير كلمة مرور :u'],
            ['mfa.enrolled', $u, 'Set up an authenticator app', 'إعداد تطبيق المصادقة'],
            ['mfa.disabled', $u, 'Removed their authenticator app', 'إزالة تطبيق المصادقة'],
            ['mfa.reset', $u, 'Reset the authenticator app of :u', 'إعادة ضبط تطبيق المصادقة لحساب :u'],
            ['super_admin.given', $u, 'Made :u a super admin', 'منح :u علامة المشرف العام'],
            ['super_admin.removed', $u, 'Withdrew the super admin mark from :u', 'سحب علامة المشرف العام من :u'],
            ['tenant.created', $o, 'Created the organisation :o', 'إنشاء المنظمة :o'],
            ['tenant.created', [...$o, 'synthetic' => true], 'Created the test organisation :o', 'إنشاء المنظمة التجريبية :o'],
            ['tenant.updated', [...$o, 'name' => true, 'default_locale' => true, 'timezone' => true], 'Changed the details of :o: Name, Language, Time zone', 'تغيير بيانات :o: الاسم، اللغة، المنطقة الزمنية'],
            ['tenant.updated', [...$o, 'name' => false, 'timezone' => true], 'Changed the details of :o: Time zone', 'تغيير بيانات :o: المنطقة الزمنية'],
            ['tenant.updated', $o, 'Changed the details of :o', 'تغيير بيانات :o'],
            ['tenant.status_changed', [...$o, 'from' => 'active', 'to' => 'suspended'], 'Suspended :o', 'إيقاف :o'],
            ['tenant.status_changed', [...$o, 'from' => 'suspended', 'to' => 'active'], 'Reactivated :o', 'إعادة تفعيل :o'],
            ['tenant.status_changed', $o, 'Changed the status of :o', 'تغيير حالة :o'],
            ['tenant.opened', $o, 'Opened :o without being a member', 'فتح :o دون عضوية فيها'],
            ['role.created', $r, 'Created the role :r', 'إنشاء الدور :r'],
            ['role.changed', [...$r, 'renamed' => false], 'Changed the role :r', 'تغيير الدور :r'],
            ['role.changed', [...$r, 'renamed' => true], 'Changed the role :r, its name included', 'تغيير الدور :r، بما في ذلك اسمه'],
            ['role.reset', $r, 'Set the role :r back to its defaults', 'إعادة الدور :r إلى صلاحياته الافتراضية'],
            ['role.archived', $r, 'Archived the role :r', 'أرشفة الدور :r'],
            ['membership.created', [...$o, 'user_id' => $p, 'role_id' => $role], 'Added :u as :r', 'إضافة :u بدور :r'],
            ['membership.ended', [...$o, 'user_id' => $p, 'role_id' => $role], 'Ended the membership of :u (:r)', 'إنهاء عضوية :u (:r)'],
            ['membership.role_changed', [...$o, 'user_id' => $p, 'from_role_id' => $role, 'to_role_id' => $admin], 'Changed the role of :u: :r → :a', 'تغيير دور :u من :r إلى :a'],
            ['ownership.named', [...$o, 'user_id' => $p], 'Named :u as the owner', 'تسمية :u مالكاً'],
            ['ownership.transferred', [...$o, 'from_user_id' => $p, 'to_user_id' => $v], 'Transferred ownership from :u to :v', 'نقل الملكية من :u إلى :v'],
            ['feature.switched', [...$o, 'feature' => $feature, 'enabled' => true], 'Switched on for the organisation: Telegram moderation screens', 'تفعيل للمنظمة: شاشات إشراف تيليجرام'],
            ['feature.switched', [...$o, 'feature' => $feature, 'enabled' => false], 'Switched off for the organisation: Telegram moderation screens', 'تعطيل للمنظمة: شاشات إشراف تيليجرام'],
            ['feature.switched', ['feature' => $feature, 'enabled' => true], 'Switched on for the whole system: Telegram moderation screens', 'تفعيل للنظام كله: شاشات إشراف تيليجرام'],
            ['feature.switched', ['feature' => $feature, 'enabled' => false], 'Switched off for the whole system: Telegram moderation screens', 'تعطيل للنظام كله: شاشات إشراف تيليجرام'],
            ['sign_in_method.switched', ['method' => 'app', 'enabled' => true], 'Switched on for the whole system: the authenticator app', 'تفعيل للنظام كله: تطبيق المصادقة'],
            ['sign_in_method.switched', ['method' => 'email_code', 'enabled' => false], 'Switched off for the whole system: email codes', 'تعطيل للنظام كله: رموز البريد الإلكتروني'],
            ['sign_in_minimum.changed', [...$o, 'scope' => 'platform', 'from' => 1, 'to' => 2], "Changed the platform's minimum sign-in for :o: level 1 → level 2", 'تغيير الحد الأدنى الذي تفرضه المنصة على :o من المستوى 1 إلى المستوى 2'],
            ['sign_in_minimum.changed', [...$o, 'scope' => 'own', 'from' => 0, 'to' => 3], "Changed the organisation's own minimum sign-in: none → level 3", 'تغيير الحد الأدنى الذي اختارته المنظمة من لا شيء إلى المستوى 3'],
            ['sign_in_minimum.changed', ['scope' => 'super_admins', 'from' => 1, 'to' => 3], 'Changed the super admin minimum: level 1 → level 3', 'تغيير الحد الأدنى للمشرف العام من المستوى 1 إلى المستوى 3'],
            ['mail_test.sent', [], 'Sent a test email', 'إرسال بريد اختبار'],
            ['mail_test.confirmed', [], 'Confirmed the test email', 'تأكيد بريد الاختبار'],
            // Amended by DE-M1a (2026-12-25), FR-1128.
            ['label_round.started', [...$o, 'number' => 4], 'Started label round 4', 'بدء جولة الوسم 4'],
            ['label_round.started', $o, 'Started label round —', 'بدء جولة الوسم —'],
            ['label_round.closed', [...$o, 'number' => 4], 'Closed label round 4', 'إغلاق جولة الوسم 4'],
            // Amended by PF-M4b (2026-12-28), FR-1439: ":m" is a Meta app, ":w" a WhatsApp account, ":n" a number, ":f" and ":g" fingerprints.
            ['meta_app.added', [...$o, 'subject' => ['meta_app', $app], 'fingerprint' => '0a1b2c3d'], 'Added the Meta app :m, app secret :f', 'إضافة تطبيق Meta :m، سر التطبيق :f'],
            ['meta_app.renamed', [...$o, 'subject' => ['meta_app', $app]], 'Renamed the Meta app :m', 'تغيير اسم تطبيق Meta :m'],
            ['meta_app.switched', [...$o, 'subject' => ['meta_app', $app], 'enabled' => true], 'Switched on the Meta app :m', 'تفعيل تطبيق Meta :m'],
            ['meta_app.switched', [...$o, 'subject' => ['meta_app', $app], 'enabled' => false], 'Switched off the Meta app :m', 'إيقاف تطبيق Meta :m'],
            ['meta_app.switched', [...$o, 'subject' => ['meta_app', $app]], 'Switched the Meta app :m on or off', 'تفعيل أو إيقاف تطبيق Meta :m'],
            ['meta_app.given', [...$o, 'subject' => ['meta_app', $app]], 'Given the Meta app :m', 'منح المنظمة تطبيق Meta :m'],
            ['meta_app.withdrawn', [...$o, 'subject' => ['meta_app', $app]], 'Withdrew the Meta app :m', 'سحب تطبيق Meta :m'],
            ['whatsapp_account.added', [...$o, 'subject' => ['whatsapp_account', $account], 'app_id' => $app, 'confirmed' => false], 'Added the WhatsApp account :w', 'إضافة حساب واتساب :w'],
            ['whatsapp_account.added', [...$o, 'subject' => ['whatsapp_account', $account], 'app_id' => $app, 'confirmed' => true], 'Added and confirmed the WhatsApp account :w', 'إضافة حساب واتساب :w وتأكيده'],
            ['whatsapp_account.changed', [...$o, 'subject' => ['whatsapp_account', $account], 'renamed' => true, 'waba_id' => false], 'Changed the WhatsApp account :w', 'تغيير حساب واتساب :w'],
            ['whatsapp_account.changed', [...$o, 'subject' => ['whatsapp_account', $account], 'renamed' => false, 'waba_id' => true], 'Changed the WhatsApp account :w, its ID included', 'تغيير حساب واتساب :w، بما في ذلك معرّفه'],
            ['whatsapp_account.confirmed', [...$o, 'subject' => ['whatsapp_account', $account]], 'Confirmed the WhatsApp account :w', 'تأكيد حساب واتساب :w'],
            ['whatsapp_account.suspended', [...$o, 'subject' => ['whatsapp_account', $account]], 'Suspended the WhatsApp account :w', 'إيقاف حساب واتساب :w'],
            ['whatsapp_account.resumed', [...$o, 'subject' => ['whatsapp_account', $account]], 'Resumed the WhatsApp account :w', 'استئناف حساب واتساب :w'],
            ['whatsapp_connection.added', [...$o, 'account_id' => $account, 'app_id' => $app], 'Connected the WhatsApp account :w through :m', 'ربط حساب واتساب :w عبر :m'],
            ['whatsapp_connection.token_changed', [...$o, 'account_id' => $account, 'app_id' => $app, 'fingerprint' => '0a1b2c3d'], 'Chose the access token :f for :w', 'اختيار رمز الوصول :f للحساب :w'],
            ['whatsapp_connection.token_changed', [...$o, 'account_id' => $account, 'app_id' => $app], 'Removed the access token of :w', 'إزالة رمز الوصول من الحساب :w'],
            ['whatsapp_connection.sending_chosen', [...$o, 'account_id' => $account, 'app_id' => $app], ':w now sends through :m', 'يرسل :w الآن عبر :m'],
            ['whatsapp_connection.ended', [...$o, 'account_id' => $account, 'app_id' => $app], 'Ended the connection of :w through :m', 'إنهاء ربط :w عبر :m'],
            ['channel_number.added', [...$o, 'subject' => ['channel_number', $number], 'account_id' => $account], 'Added the number :n', 'إضافة الرقم :n'],
            ['channel_number.changed', [...$o, 'subject' => ['channel_number', $number], 'renamed' => true], 'Changed the number :n', 'تغيير الرقم :n'],
            ['channel_number.paused', [...$o, 'subject' => ['channel_number', $number]], 'Paused sending from :n', 'إيقاف الإرسال مؤقتاً من :n'],
            ['channel_number.resumed', [...$o, 'subject' => ['channel_number', $number]], 'Resumed sending from :n', 'استئناف الإرسال من :n'],
            ['channel_number.disconnected', [...$o, 'subject' => ['channel_number', $number]], 'Disconnected the number :n', 'فصل الرقم :n'],
            ['channel_number.connected', [...$o, 'subject' => ['channel_number', $number]], 'Connected the number :n again', 'إعادة ربط الرقم :n'],
            ['webhook_address.switched', [...$o, 'app_id' => $app, 'enabled' => true], 'Switched on the webhook address of :m', 'تفعيل عنوان الاستقبال للتطبيق :m'],
            ['webhook_address.switched', [...$o, 'app_id' => $app, 'enabled' => false], 'Switched off the webhook address of :m', 'إيقاف عنوان الاستقبال للتطبيق :m'],
            ['webhook_address.switched', [...$o, 'app_id' => $app], 'Switched the webhook address of :m on or off', 'تفعيل أو إيقاف عنوان الاستقبال للتطبيق :m'],
            ['webhook_address.rechecked', [...$o, 'app_id' => $app], 'Asked to look for the owners of kept messages again, for :m', 'طلب البحث من جديد عن أصحاب الرسائل المحفوظة للتطبيق :m'],
            ['secret.set', [...$o, 'kind' => 'app_secret', 'app_id' => $app, 'fingerprint' => '0a1b2c3d'], 'Set app secret :f for :m', 'ضبط سر التطبيق :f للتطبيق :m'],
            ['secret.set', [...$o, 'kind' => 'verify_token', 'app_id' => $app, 'fingerprint' => '0a1b2c3d'], 'Set verify token :f for :m', 'ضبط رمز التحقق :f للتطبيق :m'],
            ['secret.replaced', [...$o, 'kind' => 'access_token', 'app_id' => $app, 'fingerprint' => '0a1b2c3d', 'former' => 'ffffffff', 'leaked' => false], 'Replaced access token :g with :f, for :m', 'استبدال رمز الوصول :g بـ:f للتطبيق :m'],
            ['secret.replaced', [...$o, 'kind' => 'app_secret', 'app_id' => $app, 'fingerprint' => '0a1b2c3d', 'former' => 'ffffffff', 'leaked' => true], 'Replaced app secret :g with :f, for :m, because it leaked', 'استبدال سر التطبيق :g بـ:f للتطبيق :m بسبب تسرّبه'],
            ['secret.former_ended', [...$o, 'kind' => 'app_secret', 'app_id' => $app, 'fingerprint' => '0a1b2c3d'], 'Ended the former app secret :f of :m', 'إنهاء سر التطبيق السابق :f للتطبيق :m'],
            ['secret.revoked', [...$o, 'kind' => 'access_token', 'app_id' => $app, 'fingerprint' => '0a1b2c3d'], 'Revoked access token :f of :m', 'إلغاء رمز الوصول :f للتطبيق :m'],
            // Amended by CM-M2 (2026-12-30), 023 channels-panel.md H1.
            ['whatsapp_account.tested', [...$o, 'subject' => ['whatsapp_account', $account], 'app_id' => $app], 'Tested the connection of :w through :m', 'اختبار اتصال الحساب :w عبر :m'],
            ['whatsapp_account.connected', [...$o, 'subject' => ['whatsapp_account', $account]], 'Connected the WhatsApp account :w for ever, confirmed by Meta', 'ربط حساب واتساب :w نهائياً بعد تأكيد Meta'],
            ['whatsapp_account.subscribed', [...$o, 'subject' => ['whatsapp_account', $account]], 'Asked Meta to deliver the messages of :w', 'طلب توصيل رسائل الحساب :w من Meta'],
            ['whatsapp_account.blocked', [...$o, 'subject' => ['whatsapp_account', $account], 'reason' => 'account_disabled'], 'WhatsApp blocked the account :w: Meta has disabled this account. Look at Business Support Home in Meta.', 'أوقف واتساب الحساب :w: ‏عطّلت Meta هذا الحساب. راجع Business Support Home في Meta.'],
            ['whatsapp_account.released', [...$o, 'subject' => ['whatsapp_account', $account]], 'WhatsApp released the account :w', 'أعاد واتساب تفعيل الحساب :w'],
            ['channel_number.blocked', [...$o, 'subject' => ['channel_number', $number]], 'WhatsApp blocked the number :n', 'أوقف واتساب الرقم :n'],
            ['channel_number.released', [...$o, 'subject' => ['channel_number', $number]], 'WhatsApp released the number :n', 'أعاد واتساب تفعيل الرقم :n'],
            ['channel_number.registration_asked', [...$o, 'subject' => ['channel_number', $number]], 'Asked to register the number :n', 'طلب تسجيل الرقم :n'],
            ['channel_number.registered', [...$o, 'subject' => ['channel_number', $number]], 'Registered the number :n', 'تسجيل الرقم :n'],
            ['channel_number.sending_switched', [...$o, 'subject' => ['channel_number', $number], 'enabled' => true], 'Switched on sending from :n', 'تشغيل الإرسال من :n'],
            ['channel_number.sending_switched', [...$o, 'subject' => ['channel_number', $number], 'enabled' => false], 'Switched off sending from :n', 'إيقاف الإرسال من :n'],
            ['channel_number.sending_switched', [...$o, 'subject' => ['channel_number', $number]], 'Switched sending from :n on or off', 'تشغيل أو إيقاف الإرسال من :n'],
            ['webhook_address.receiving_switched', [...$o, 'app_id' => $app, 'enabled' => true], 'Switched on receiving for :m', 'تشغيل الاستقبال للتطبيق :m'],
            ['webhook_address.receiving_switched', [...$o, 'app_id' => $app, 'enabled' => false], 'Switched off receiving for :m', 'إيقاف الاستقبال للتطبيق :m'],
            ['webhook_address.receiving_switched', [...$o, 'app_id' => $app], 'Switched receiving for :m on or off', 'تشغيل أو إيقاف الاستقبال للتطبيق :m'],
            ['message_templates.asked', [...$o, 'subject' => ['whatsapp_account', $account]], 'Asked Meta for the templates of :w', 'طلب قوالب الحساب :w من Meta'],
            ['access_token.renewed', [...$o, 'app_id' => $app, 'fingerprint' => '0a1b2c3d', 'former' => 'ffffffff'], 'Renewed the access token :g, now :f', 'تجديد رمز الوصول :g، وأصبح :f'],
            ['test_message.sent', [...$o, 'subject' => ['channel_number', $number], 'message_kind' => 'text'], 'Sent a test message from :n', 'إرسال رسالة تجريبية من :n'],
            // Amended by CM-M3 (2027-01-01), 024 inbox-page.md H2: 41 is a file, 52 a customer, ":l" a label.
            ['document.marked', [...$o, 'subject' => ['attachment', 41], 'document_kind' => 'identity_document'], 'Marked file 41 as an identity document', 'تمييز الملف 41 كوثيقة هوية'],
            ['document.marked', [...$o, 'subject' => ['attachment', 41], 'document_kind' => 'payment_receipt'], 'Marked file 41 as a payment receipt', 'تمييز الملف 41 كإيصال دفع'],
            ['document.marked', [...$o, 'subject' => ['attachment', 41]], 'Marked file 41', 'تمييز الملف 41'],
            ['document.mark_cleared', [...$o, 'subject' => ['attachment', 41]], 'Removed the mark of file 41', 'إزالة تمييز الملف 41'],
            ['document.opened', [...$o, 'subject' => ['attachment', 41]], 'Opened the marked file 41', 'فتح الملف المميّز 41'],
            ['stop.recorded', [...$o, 'subject' => ['contact', 52], 'stop' => 'offers'], 'Recorded for customer 52: no offers', "تسجيل طلب العميل 52: \u{200F}بلا عروض"],
            ['stop.recorded', [...$o, 'subject' => ['contact', 52], 'stop' => 'everything'], 'Recorded for customer 52: no messages at all', "تسجيل طلب العميل 52: \u{200F}بلا أي رسائل"],
            ['stop.recorded', [...$o, 'subject' => ['contact', 52]], 'Recorded a stop for customer 52', 'تسجيل إيقاف الرسائل للعميل 52'],
            ['stop.taken_back', [...$o, 'subject' => ['contact', 52], 'mistake' => false], 'Took back the stop of customer 52', 'إلغاء إيقاف الرسائل للعميل 52'],
            ['stop.taken_back', [...$o, 'subject' => ['contact', 52], 'mistake' => true], 'Took back the stop of customer 52, which was a mistake', 'إلغاء إيقاف الرسائل للعميل 52 لأنه سُجّل بالخطأ'],
            ['agreement.recorded', [...$o, 'subject' => ['contact', 52]], 'Recorded that customer 52 agreed to offers', 'تسجيل موافقة العميل 52 على العروض'],
            ['label.added', [...$o, 'subject' => ['label', $this->label->id]], 'Added the label :l', 'إضافة التصنيف :l'],
            ['label.changed', [...$o, 'subject' => ['label', $this->label->id]], 'Changed the label :l', 'تعديل التصنيف :l'],
            ['label.archived', [...$o, 'subject' => ['label', $this->label->id]], 'Archived the label :l', 'أرشفة التصنيف :l'],
            ['label.restored', [...$o, 'subject' => ['label', $this->label->id]], 'Brought back the label :l', 'استعادة التصنيف :l'],
            ['quick_reply.added', [...$o, 'subject' => ['quick_reply', 7]], 'Added a quick reply', 'إضافة رد جاهز'],
            ['quick_reply.changed', [...$o, 'subject' => ['quick_reply', 7]], 'Changed a quick reply', 'تعديل رد جاهز'],
            ['quick_reply.archived', [...$o, 'subject' => ['quick_reply', 7]], 'Archived a quick reply', 'أرشفة رد جاهز'],
            ['quick_reply.restored', [...$o, 'subject' => ['quick_reply', 7]], 'Brought back a quick reply', 'استعادة رد جاهز'],
            ['vault_key.created', ['reader' => 'ingress'], 'Created the key of the public webhook service', 'إنشاء مفتاح خدمة الاستقبال العامة'],
            ['vault_key.rotated', ['reader' => 'worker'], 'Replaced the key of the worker and encrypted every secret again', 'استبدال مفتاح خدمة التنفيذ وإعادة تشفير كل القيم السرية'],
            ['vault_key.renewed', ['reader' => 'worker'], 'Made a new key for the worker. Its secrets must be entered again.', 'إنشاء مفتاح جديد لـخدمة التنفيذ. يجب إدخال قيمه السرية من جديد.'],
        ];
    }

    /** @param array<string, mixed> $variant */
    private function written(string $action, array $variant): AuditEvent
    {
        [$type, $id] = $variant['subject'] ?? [null, null];

        return $this->event(
            $action, isset($variant['tenant']) ? $this->tenant() : null, $variant['actor'] ?? null,
            array_diff_key($variant, array_flip(['tenant', 'actor', 'subject'])), $type, $id,
        )->fresh();
    }

    private function sentence(AuditEvent $event): string
    {
        return AuditSentence::of($event, new AuditNames([$event]));
    }

    public function test_every_action_that_may_be_written_has_a_sentence_and_the_other_way_round(): void
    {
        $this->assertSame([], $this->findings(Audit::actions()));
        $this->assertSame(['probe.planted has no sentence'], $this->findings([...Audit::actions(), 'probe.planted']));
        $this->assertSame(['mail_test.sent is never written'], $this->findings(array_values(array_diff(Audit::actions(), ['mail_test.sent']))));
    }

    /**
     * @param  list<string>  $written
     * @return list<string>
     */
    private function findings(array $written): array
    {
        return [
            ...array_map(fn (string $a): string => "{$a} has no sentence", array_values(array_diff($written, AuditSentence::actions()))),
            ...array_map(fn (string $a): string => "{$a} is never written", array_values(array_diff(AuditSentence::actions(), $written))),
        ];
    }

    public function test_every_action_is_in_one_group_and_the_groups_are_the_contracts(): void
    {
        $grouped = [];
        foreach (array_keys(AuditSentence::GROUPS) as $group) {
            $this->assertNotSame([], AuditSentence::actionsOf($group), $group);
            $grouped = [...$grouped, ...AuditSentence::actionsOf($group)];
        }
        $this->assertSame(AuditSentence::actions(), $grouped);
        $this->assertSame([], AuditSentence::actionsOf('made_up'));

        // Amended by DE-M1a (2026-12-25), FR-1128: Labelling is the eighth.
        // Amended by PF-M4b (2026-12-28), FR-1439: Channels is the ninth.
        // Amended by CM-M3 (2027-01-01), FR-1647: Inbox is the tenth.
        $this->assertSame(['Sign-in', 'Accounts', 'Organisations', 'Roles', 'Members', 'Features', 'Sign-in security', 'Labelling', 'Channels', 'Inbox'], array_values(AuditSentence::GROUPS));
        $arabic = json_decode(file_get_contents(lang_path('ar.json')), true, flags: JSON_THROW_ON_ERROR);
        $this->assertSame(
            ['تسجيل الدخول', 'الحسابات', 'المنظمات', 'الأدوار', 'الأعضاء', 'الميزات', 'أمان تسجيل الدخول', 'وسم الرسائل', 'القنوات', 'صندوق الوارد'],
            array_map(fn (string $label): string => $arabic[$label], array_values(AuditSentence::GROUPS)),
        );
    }

    public function test_each_action_and_variant_reads_as_the_contract_writes_it_in_both_languages(): void
    {
        $table = $this->table();
        $this->assertEqualsCanonicalizing(Audit::actions(), array_values(array_unique(array_column($table, 0))), 'Every action has a line in the table.');

        foreach ($table as [$action, $variant, $english, $arabic]) {
            $event = $this->written($action, $variant);
            foreach (['en' => $english, 'ar' => $arabic] as $locale => $expected) {
                app()->setLocale($locale);
                $this->assertSame(strtr($expected, [
                    ':u' => "\u{2068}Leila Haddad\u{2069}",
                    ':v' => "\u{2068}سامي\u{2069}",
                    ':r' => "\u{2068}مراجعون\u{2069}",
                    ':a' => "\u{2068}".__('Admin')."\u{2069}",
                    ':o' => "\u{2068}{$this->tenant()->name}\u{2069}",
                    ':m' => "\u{2068}تطبيقنا\u{2069}",
                    ':w' => "\u{2068}Main account\u{2069}",
                    ':n' => "\u{2068}القبول\u{2069}",
                    ':f' => "\u{2068}0a1b2c3d\u{2069}",
                    ':g' => "\u{2068}ffffffff\u{2069}",
                    ':l' => "\u{2068}مهتم\u{2069}",
                ]), $this->sentence($event), "{$action} in {$locale}");
            }
            app()->setLocale('en');
        }
    }

    public function test_a_row_without_its_keys_or_with_ids_of_nobody_still_reads(): void
    {
        foreach (Audit::actions() as $action) {
            foreach (['en', 'ar'] as $locale) {
                app()->setLocale($locale);
                $sentence = $this->sentence($this->event($action)->fresh());
                $this->assertNotSame($action, $sentence);
                $this->assertDoesNotMatchRegularExpression('~:[a-z]|^\s*$~', $sentence, "{$action} in {$locale}");
            }
        }
        app()->setLocale('en');

        $gone = 2_000_000_000;
        $this->assertSame("Created the account of #{$gone}", $this->sentence($this->event('user.created', subjectType: 'user', subjectId: $gone)));
        $this->assertSame("Added #{$gone} as #{$gone}", $this->sentence($this->event('membership.created', $this->tenant(), metadata: ['user_id' => $gone, 'role_id' => $gone])->fresh()));
    }

    /** CM-M3 (024 inbox-page.md H3): a label's name is looked up when it is shown, and only in the organisation that reads. */
    public function test_a_label_of_another_organisation_is_only_a_number(): void
    {
        $event = $this->event('label.added', $this->tenant(), subjectType: 'label', subjectId: $this->label->id)->fresh();
        $this->label->forceFill(['name' => 'VIP'])->save();
        $this->assertSame("Added the label \u{2068}VIP\u{2069}", AuditSentence::of($event, new AuditNames([$event], $this->tenant())));
        $this->assertSame("Added the label #{$this->label->id}", AuditSentence::of($event, new AuditNames([$event], $this->tenant('leakage-two'))));
    }

    public function test_an_action_without_a_definition_is_its_key_and_shows_nothing_else(): void
    {
        $event = AuditEvent::forceCreate([
            'tenant_id' => null, 'actor_kind' => 'system', 'action' => 'probe.planted',
            'metadata' => (object) ['note' => 'someone@example.test', 'added' => ['alerts.view']],
        ])->fresh();

        $this->assertSame('probe.planted', $this->sentence($event));
        $this->assertNull(AuditSentence::details($event, new AuditNames([$event])));
    }

    public function test_the_second_line_names_the_permissions_a_role_gained_and_lost(): void
    {
        $details = function (string $action, array $metadata): ?string {
            $event = $this->event($action, $this->tenant(), null, $metadata, 'role', $this->role->id)->fresh();

            return AuditSentence::details($event, new AuditNames([$event]));
        };

        $this->assertSame('Added: See alerts, See incidents · Removed: Resolve', $details('role.changed', ['added' => ['alerts.view', 'incidents.view'], 'removed' => ['incidents.resolve']]));
        $this->assertSame('Added: See the audit history', $details('role.created', ['added' => ['audit.view']]));
        $this->assertSame('Removed: See alerts', $details('role.reset', ['added' => [], 'removed' => ['alerts.view']]));
        $this->assertNull($details('role.changed', ['added' => [], 'removed' => [], 'renamed' => true]));
        $this->assertNull($details('role.archived', []));

        app()->setLocale('ar');
        $this->assertSame('أُضيفت: عرض التنبيهات، عرض المخالفات · أُزيلت: الاطلاع على سجل التغييرات', $details('role.changed', ['added' => ['alerts.view', 'incidents.view'], 'removed' => ['audit.view']]));
    }
}
