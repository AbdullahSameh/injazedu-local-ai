<?php

namespace Tests\Feature;

use App\Filament\Pages\Security;
use App\Filament\Pages\SystemSecurity;
use App\Filament\Resources\Organisations\Pages\ListOrganisations;
use App\Models\AuditEvent;
use App\Models\User;
use App\Notifications\SecurityCode;
use App\Services\MailTest;
use Filament\Actions\Testing\TestAction;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Notification;
use Livewire\Livewire;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\Support\SignsIn;
use Tests\TestCase;

/**
 * PF-M3.1 T956 (SC-910, SC-911, SC-913; contract S2, S12, R-12). The three screens that control sign-in: the
 * organisation's Security page, the platform's System security page and the Organisations list. Each control is tried
 * as the person who may use it, and the refusals are tried as forged calls. Every change leaves one audit row.
 */
class SecurityPagesTest extends TestCase
{
    use ConfiguresSignIn;
    use DatabaseTransactions;
    use SignsIn;

    protected function setUp(): void
    {
        parent::setUp();
        Notification::fake();
    }

    // --- The organisation's own page -----------------------------------------------------------------------------

    public function test_an_organisation_may_ask_for_more_than_the_platform_does_and_it_is_audited(): void
    {
        $this->minimum($this->tenant(), 1);
        $this->signInWith(['security.manage']);
        $before = AuditEvent::where('action', 'sign_in_minimum.changed')->count();

        Livewire::test(Security::class)
            ->callAction('set_own_minimum', ['level' => 3])->assertHasNoActionErrors();

        $this->assertSame(3, (int) DB::table('tenant_security_settings')->where('tenant_id', $this->tenant()->getKey())->value('own_min_level'));
        $this->assertSame($before + 1, AuditEvent::where('action', 'sign_in_minimum.changed')->count());
        $row = AuditEvent::where('action', 'sign_in_minimum.changed')->latest('id')->first();
        $this->assertEquals(['to' => 3, 'from' => 0, 'scope' => 'own'], $row->metadata);
    }

    public function test_an_organisation_may_not_go_below_the_platforms_minimum_even_when_forged(): void
    {
        $this->minimum($this->tenant(), 2);
        $this->signInWith(['security.manage']);
        $before = AuditEvent::where('action', 'sign_in_minimum.changed')->count();

        Livewire::test(Security::class)->callAction('set_own_minimum', ['level' => 1]);

        // The page does not set a level below the platform's: its own choice stays empty, and nothing is audited.
        $this->assertNull(DB::table('tenant_security_settings')->where('tenant_id', $this->tenant()->getKey())->value('own_min_level'));
        $this->assertSame($before, AuditEvent::where('action', 'sign_in_minimum.changed')->count());
        $this->assertSame(2, (int) DB::table('tenant_security_settings')->where('tenant_id', $this->tenant()->getKey())->value('platform_min_level'));
    }

    public function test_an_own_choice_can_be_taken_back(): void
    {
        $this->minimum($this->tenant(), 1, 3);
        $this->signInWith(['security.manage']);

        Livewire::test(Security::class)->callAction('set_own_minimum', ['level' => null]);

        $this->assertNull(DB::table('tenant_security_settings')->where('tenant_id', $this->tenant()->getKey())->value('own_min_level'));
    }

    public function test_the_security_page_is_for_those_who_manage_security_only(): void
    {
        $this->signInWith(['members.manage']);

        $this->get('/admin/injazedu/security')->assertForbidden();
    }

    public function test_the_security_page_only_changes_the_open_organisation(): void
    {
        $this->minimum($this->tenant(), 1);
        $this->minimum($this->tenant('leakage-two'), 1);
        $this->signInWith(['security.manage']);

        Livewire::test(Security::class)->callAction('set_own_minimum', ['level' => 2]);

        $this->assertNull(DB::table('tenant_security_settings')->where('tenant_id', $this->tenant('leakage-two')->getKey())->value('own_min_level'));
    }

    public function test_members_are_told_when_an_authenticator_is_needed_and_email_codes_are_off(): void
    {
        $this->switches(true, false);
        $this->minimum($this->tenant(), 2);
        $this->signInWith(['security.manage']);

        Livewire::test(Security::class)->assertSee(__('Members need an authenticator'));

        $this->switches(true, true);
        Livewire::test(Security::class)->assertDontSee(__('Members need an authenticator'));
    }

    // --- The platform's page -------------------------------------------------------------------------------------

    private function superAdmin(): User
    {
        return $this->signInAsSuperAdmin();
    }

    public function test_only_a_super_admin_reaches_system_security(): void
    {
        $this->signInWith(['security.manage']);

        $this->get('/admin/injazedu/system-security')->assertForbidden();
    }

    public function test_switching_a_method_off_asks_for_the_password_and_lists_who_is_affected(): void
    {
        $this->switches(true, true);
        $this->minimum($this->tenant(), 3);
        $this->member('agent', true);
        $admin = $this->superAdmin();

        $page = Livewire::test(SystemSecurity::class);
        $page->callAction('switch_app', ['password' => 'wrong'])->assertNotified();
        $this->assertTrue((bool) DB::table('platform_security_settings')->value('app_enabled'));

        $page->callAction('switch_app', ['password' => 'password']);
        $this->assertFalse((bool) DB::table('platform_security_settings')->value('app_enabled'));
        $row = AuditEvent::where('action', 'sign_in_method.switched')->sole();
        $this->assertEquals(['method' => 'app', 'enabled' => false], $row->metadata);
        $this->assertSame($admin->id, (int) $row->actor_user_id);
    }

    public function test_the_off_switch_lists_the_organisations_and_their_member_counts(): void
    {
        $this->switches(true, true);
        $this->minimum($this->tenant(), 3);
        $this->member('agent', true);
        $this->superAdmin();

        $affected = app(\App\Services\SignInSettings::class)->affected('app');

        $this->assertNotEmpty($affected);
        $this->assertSame($this->tenant()->getKey(), $affected[0]['id']);
        $this->assertGreaterThanOrEqual(1, $affected[0]['members']);
    }

    public function test_email_codes_cannot_go_on_before_a_mail_test_passed(): void
    {
        $this->switches(true, false);
        DB::table('platform_security_settings')->where('id', 1)->update(['mail_confirmed_at' => null, 'mail_settings_hmac' => null]);
        $this->superAdmin();

        Livewire::test(SystemSecurity::class)->callAction('switch_email_code', [])->assertNotified();

        $this->assertFalse((bool) DB::table('platform_security_settings')->value('email_code_enabled'));
    }

    public function test_the_mail_test_runs_from_the_page_and_then_email_codes_can_go_on(): void
    {
        $this->switches(true, false);
        DB::table('platform_security_settings')->where('id', 1)->update(['mail_confirmed_at' => null, 'mail_settings_hmac' => null]);
        $admin = $this->superAdmin();

        $page = Livewire::test(SystemSecurity::class);
        $page->callAction('send_test_email')->assertNotified(__('Test email sent'));
        $code = Notification::sent($admin, SecurityCode::class)[0]->code;
        $page->callAction('confirm_test_email', ['code' => '000000'])->assertNotified(__('That code is wrong or has expired. Send a new test email.'));
        $page->callAction('confirm_test_email', ['code' => $code])->assertNotified(__('The test passed'));
        $this->assertTrue(app(MailTest::class)->isConfirmed());

        $page->callAction('switch_email_code', [])->assertNotified(__('Saved'));
        $this->assertTrue((bool) DB::table('platform_security_settings')->value('email_code_enabled'));
        $this->assertSame(
            1,
            AuditEvent::where('action', 'sign_in_method.switched')->count(),
        );
    }

    public function test_the_super_admin_minimum_is_set_from_the_page_and_audited(): void
    {
        $this->superAdminMinimum(1);
        $this->superAdmin();

        $page = Livewire::test(SystemSecurity::class)->assertSee(__('Super admins may sign in with the password alone'));
        $page->callAction('set_super_admin_minimum', ['level' => 3])->assertNotified(__('Saved'));

        $this->assertSame(3, (int) DB::table('platform_security_settings')->value('super_admin_min_level'));
        $this->assertTrue(AuditEvent::where('action', 'sign_in_minimum.changed')->exists());
        Livewire::test(SystemSecurity::class)->assertDontSee(__('Super admins may sign in with the password alone'));
    }

    public function test_no_screen_shows_a_mail_setting_beyond_the_sender_and_whether_the_test_passed(): void
    {
        config(['mail.mailers.smtp.host' => 'smtp.secret-host.test', 'mail.mailers.smtp.password' => 'mail-secret-value']);
        $this->superAdmin();

        $page = Livewire::test(SystemSecurity::class);
        $page->assertSee((string) config('mail.from.address'))
            ->assertDontSee('smtp.secret-host.test')
            ->assertDontSee('mail-secret-value');
    }

    // --- The Organisations list ----------------------------------------------------------------------------------

    public function test_the_platform_sets_an_organisations_minimum_from_the_list_and_it_is_audited(): void
    {
        $this->superAdmin();
        $other = $this->tenant('leakage-two');

        Livewire::test(ListOrganisations::class)
            ->assertTableColumnExists('sign_in_minimum')
            ->callTableAction('set_platform_minimum', $other, ['level' => 3])->assertHasNoTableActionErrors();

        $this->assertSame(3, (int) DB::table('tenant_security_settings')->where('tenant_id', $other->getKey())->value('platform_min_level'));
        $this->assertTrue(AuditEvent::where('action', 'sign_in_minimum.changed')->exists());
    }

    public function test_the_platform_can_not_lower_below_an_organisations_own_choice_in_effect(): void
    {
        $this->superAdmin();
        $other = $this->tenant('leakage-two');
        $this->minimum($other, 2, 3);

        Livewire::test(ListOrganisations::class)->callTableAction('set_platform_minimum', $other, ['level' => 1]);

        // The platform's minimum is 1 and the organisation's own is 3: the stricter, 3, is what applies (S2).
        $this->assertSame(3, \App\Services\SignInSecurity::minimumOf(1, 3));
        $this->assertSame(3, (int) DB::table('tenant_security_settings')->where('tenant_id', $other->getKey())->value('own_min_level'));
    }

    public function test_only_a_super_admin_can_use_the_platform_actions(): void
    {
        $this->signInWith(['security.manage', 'members.manage', 'role_permissions.manage']);

        $this->get('/admin/injazedu/organisations')->assertForbidden();
    }
}
