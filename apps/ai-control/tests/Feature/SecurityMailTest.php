<?php

namespace Tests\Feature;

use App\Filament\Auth\EmailCodeMethod;
use App\Filament\Auth\Login;
use App\Models\AuditEvent;
use App\Models\User;
use App\Notifications\SecurityCode;
use App\Services\MailTest;
use App\Services\SignInRefused;
use App\Services\SignInSettings;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\Facades\Notification;
use Livewire\Livewire;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\TestCase;

/**
 * PF-M3.1 T952 (SC-909, SC-912; contract S7, S11, M1–M5; D-PF-78, D-PF-79). The code, its life and its limits; a mail
 * server that fails; a mailer that would write the code to a log; the mail test; and the rule that the panel sends one
 * kind of mail and nothing else. Mail is faked: nothing is sent.
 */
class SecurityMailTest extends TestCase
{
    use ConfiguresSignIn;
    use DatabaseTransactions;

    protected function setUp(): void
    {
        parent::setUp();
        Notification::fake();
        Filament::setCurrentPanel('admin');
        // Level 2 with email codes on: the only way past the password is a code by email.
        $this->switches(true, true);
        $this->minimum($this->tenant(), 2);
    }

    private function startSignIn(User $user): \Livewire\Features\SupportTesting\Testable
    {
        return Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password'])->call('authenticate');
    }

    private function code(User $user, int $nth = 0): string
    {
        $codes = Notification::sent($user, SecurityCode::class);

        return $codes[$nth]->code;
    }

    public function test_a_code_has_six_digits_works_once_and_expires_after_ten_minutes(): void
    {
        $user = $this->member();
        $login = $this->startSignIn($user);
        $code = $this->code($user);
        $this->assertMatchesRegularExpression('/^\d{6}$/', $code);
        $this->assertSame(10, Notification::sent($user, SecurityCode::class)[0]->codeExpiryMinutes);

        // 9 minutes in, it works. It is used once, so the same code fails the second time.
        $this->travel(9)->minutes();
        $login->set('data.multiFactor.email_code.code', $code)->call('authenticate')->assertHasNoErrors();
        $this->assertAuthenticatedAs($user);
        auth()->logout();
        $again = $this->startSignIn($user);
        $again->set('data.multiFactor.email_code.code', $code)->call('authenticate')
            ->assertHasErrors(['data.multiFactor.email_code.code']);
    }

    public function test_a_code_expires_after_ten_minutes(): void
    {
        $user = $this->member();
        $login = $this->startSignIn($user);
        $code = $this->code($user);

        $this->travel(11)->minutes();
        $login->set('data.multiFactor.email_code.code', $code)->call('authenticate')
            ->assertHasErrors(['data.multiFactor.email_code.code']);
        $this->assertGuest();
    }

    public function test_the_third_request_in_a_minute_is_refused(): void
    {
        $user = $this->member();
        $this->startSignIn($user); // The first request is the sign-in's own.
        $method = EmailCodeMethod::make();
        $this->assertTrue($method->sendCode($user)); // The second.
        Notification::assertSentToTimes($user, SecurityCode::class, 2);

        $this->assertFalse($method->sendCode($user)); // The third in the minute is refused.
        Notification::assertSentToTimes($user, SecurityCode::class, 2); // Nothing more was sent.

        $this->travel(61)->seconds();
        $this->assertTrue($method->sendCode($user)); // A minute later it works again.
    }

    public function test_a_wrong_code_counts_towards_the_lock(): void
    {
        $user = $this->member();
        $login = $this->startSignIn($user);
        for ($i = 0; $i < 4; $i++) {
            $login->set('data.multiFactor.email_code.code', '00000'.$i)->call('authenticate')
                ->assertHasErrors(['data.multiFactor.email_code.code']);
        }
        $this->assertSame(4, AuditEvent::where('action', 'sign_in.failed')->where('subject_id', $user->id)->count());

        $this->travel(61)->seconds(); // Filament's own per-minute limit is not what is being tested.
        $login->set('data.multiFactor.email_code.code', '000009')->call('authenticate')
            ->assertHasErrors(['data.multiFactor.email_code.code']);
        $this->assertSame(5, AuditEvent::where('action', 'sign_in.failed')->where('subject_id', $user->id)->count());
        // The fifth wrong code locks the account: even the right password is refused afterwards.
        $this->travel(1)->seconds();
        Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasErrors(['data.email']);
        $this->assertGuest();
    }

    public function test_a_failing_mail_server_shows_the_message_logs_no_address_or_code_and_is_not_a_failed_sign_in(): void
    {
        Log::spy();
        $user = $this->member();
        // A mail server that refuses: the notification throws as the transport would.
        $this->app->bind(SecurityCode::class, fn () => throw new \RuntimeException('connection refused '.$user->email));

        $before = AuditEvent::where('action', 'sign_in.failed')->count();
        $login = $this->startSignIn($user);

        $login->assertNotified(__('We could not send your code'));
        $this->assertSame($before, AuditEvent::where('action', 'sign_in.failed')->count()); // Not a failed sign-in.
        $this->assertGuest();
        Log::shouldHaveReceived('warning')->withArgs(function (string $message, array $context) use ($user): bool {
            // The account's id and the kind of error, and nothing else.
            return $message === 'security code not sent'
                && $context === ['user_id' => $user->id, 'error' => \RuntimeException::class];
        })->once();
    }

    public function test_the_authenticator_is_offered_when_the_mail_cannot_be_sent(): void
    {
        $user = $this->member('agent', true);
        $this->app->bind(SecurityCode::class, fn () => throw new \RuntimeException('down'));

        $login = $this->startSignIn($user);
        // Both are offered, the authenticator first, and no email is attempted until it is asked for (S5).
        $login->assertNotSet('userUndertakingMultiFactorAuthentication', null);
        $login->set('data.multiFactor.app.code', AppAuthentication::make()->getCurrentCode($user))
            ->call('authenticate')->assertHasNoErrors();
        $this->assertAuthenticatedAs($user);
    }

    public function test_a_mailer_that_leads_to_log_is_refused_directly_and_through_failover(): void
    {
        $mail = app(MailTest::class);
        $this->assertNull($mail->refusal()); // `array`, as the tests run.

        config(['mail.default' => 'log']);
        $this->assertNotNull($mail->refusal());

        config(['mail.default' => 'failover', 'mail.mailers.failover.mailers' => ['smtp', 'log']]);
        $this->assertNotNull($mail->refusal());

        config(['mail.mailers.failover.mailers' => ['smtp']]);
        $this->assertNull($mail->refusal());

        config(['mail.default' => 'roundrobin', 'mail.mailers.roundrobin.mailers' => ['failover', 'log']]);
        $this->assertNotNull($mail->refusal());
    }

    public function test_nothing_is_sent_when_the_mailer_would_write_to_a_log(): void
    {
        $user = $this->member();
        config(['mail.default' => 'log']);

        $this->startSignIn($user)->assertNotified(__('We could not send your code'));
        Notification::assertNothingSent();
    }

    public function test_the_mail_test_confirms_the_right_code_and_ends_after_five_wrong_ones(): void
    {
        $admin = $this->superAdmin();
        $mail = app(MailTest::class);
        DB::table('platform_security_settings')->where('id', 1)->update(['email_code_enabled' => false, 'mail_confirmed_at' => null, 'mail_settings_hmac' => null]);

        $this->assertTrue($mail->send($admin));
        $this->assertFalse($mail->confirm($admin, '000000'));
        $this->assertFalse($mail->isConfirmed());
        for ($i = 0; $i < 4; $i++) {
            $mail->confirm($admin, '00000'.$i);
        }
        // Five wrong answers ended the test: even the right code now fails.
        $this->assertFalse($mail->confirm($admin, $this->code($admin)));
        $this->assertFalse($mail->isConfirmed());

        $this->assertTrue($mail->send($admin));
        $this->assertTrue($mail->confirm($admin, $this->code($admin, 1)));
        $this->assertTrue($mail->isConfirmed());
        $this->assertSame(
            ['mail_test.sent', 'mail_test.sent', 'mail_test.confirmed'],
            AuditEvent::whereIn('action', ['mail_test.sent', 'mail_test.confirmed'])->orderBy('id')->pluck('action')->all(),
        );
    }

    public function test_only_a_super_admin_can_run_the_mail_test(): void
    {
        $member = $this->member('admin');

        $this->assertFalse(app(MailTest::class)->send($member));
        Notification::assertNothingSent();
    }

    public function test_changed_settings_need_a_new_test_before_switching_on_again(): void
    {
        $admin = $this->superAdmin();
        $mail = app(MailTest::class);
        $settings = app(SignInSettings::class);
        $this->switches(true, false);
        DB::table('platform_security_settings')->where('id', 1)->update(['mail_confirmed_at' => null, 'mail_settings_hmac' => null]);

        try {
            $settings->switchMethod($admin, 'email_code', true);
            $this->fail('Email codes went on without a test.');
        } catch (SignInRefused) {
            $this->assertFalse((bool) DB::table('platform_security_settings')->value('email_code_enabled'));
        }

        $mail->send($admin);
        $mail->confirm($admin, $this->code($admin));
        $settings->switchMethod($admin, 'email_code', true);
        $this->assertTrue((bool) DB::table('platform_security_settings')->value('email_code_enabled'));

        // The settings change. The switch stays on, and a new test is due (M5, EC-6).
        config(['mail.from.address' => 'someone.else@example.com']);
        $this->assertTrue((bool) DB::table('platform_security_settings')->value('email_code_enabled'));
        $this->assertTrue($mail->isDue());
        $this->assertFalse($mail->isConfirmed());

        // Switched off and on again after the change, it needs a new test.
        $settings->switchMethod($admin, 'email_code', false, 'password');
        try {
            $settings->switchMethod($admin, 'email_code', true);
            $this->fail('Email codes went on although the settings changed.');
        } catch (SignInRefused) {
            $this->assertFalse((bool) DB::table('platform_security_settings')->value('email_code_enabled'));
        }
    }

    public function test_the_confirmed_test_stays_valid_while_the_settings_do_not_change(): void
    {
        $admin = $this->superAdmin();
        $mail = app(MailTest::class);
        $settings = app(SignInSettings::class);
        $mail->send($admin);
        $mail->confirm($admin, $this->code($admin));

        $settings->switchMethod($admin, 'email_code', false, 'password');
        $settings->switchMethod($admin, 'email_code', true); // No new test (EC-6).
        $this->assertTrue((bool) DB::table('platform_security_settings')->value('email_code_enabled'));
    }

    public function test_the_database_refuses_email_codes_that_were_never_tested(): void
    {
        $this->expectException(\Illuminate\Database\QueryException::class);
        DB::table('platform_security_settings')->where('id', 1)
            ->update(['email_code_enabled' => true, 'mail_confirmed_at' => null, 'mail_settings_hmac' => null]);
    }

    public function test_a_stored_authenticator_cannot_be_overwritten_while_its_method_is_off(): void
    {
        $user = $this->member('agent', true);
        $secret = $user->getRawOriginal('app_authentication_secret');
        $this->switches(false, true);
        $this->actingAs($user);
        $app = \App\Filament\Auth\AppMethod::make();

        try {
            $app->saveSecret($user, $app->generateSecret());
        } catch (\Filament\Support\Exceptions\Halt) {
            // Refused, and said so.
        }

        $this->assertSame($secret, $user->fresh()->getRawOriginal('app_authentication_secret'));
        $this->switches(true, true); // While it is on, "set up" over an existing one is refused too.
        try {
            $app->saveSecret($user, $app->generateSecret());
        } catch (\Filament\Support\Exceptions\Halt) {
        }
        $this->assertSame($secret, $user->fresh()->getRawOriginal('app_authentication_secret'));
    }

    public function test_the_source_sends_no_other_mail(): void
    {
        $allowed = [
            app_path('Notifications/SecurityCode.php'),
        ];
        $offences = [];
        $iterator = new \RecursiveIteratorIterator(new \RecursiveDirectoryIterator(app_path()));
        foreach ($iterator as $file) {
            if (! $file->isFile() || $file->getExtension() !== 'php' || in_array($file->getPathname(), $allowed, true)) {
                continue;
            }
            $source = (string) file_get_contents($file->getPathname());
            foreach (['Mail::', 'Mailable', 'MailMessage', 'extends Notification', 'Notification::route', '->notify(', '->notifyNow(', 'Notification::send'] as $needle) {
                if (str_contains($source, $needle)) {
                    $offences[] = str_replace(app_path().'/', '', $file->getPathname())." uses {$needle}";
                }
            }
        }

        // The one sender is the mail test; the sign-in code goes through Filament's method, which `SecurityCode` replaces.
        sort($offences);
        $this->assertSame(['Services/MailTest.php uses ->notify('], $offences);
    }

    public function test_the_panel_has_no_password_reset_or_verification_mail(): void
    {
        $panel = Filament::getPanel('admin');

        $this->assertFalse($panel->hasPasswordReset());
        $this->assertFalse($panel->hasEmailVerification());
        $this->assertFalse($panel->hasEmailChangeVerification());
    }

    public function test_no_other_notification_is_ever_built(): void
    {
        $classes = glob(app_path('Notifications/*.php'));
        $this->assertSame([app_path('Notifications/SecurityCode.php')], $classes);
        $this->assertSame([], glob(app_path('Mail/*.php')) ?: []);
    }

    public function test_the_password_and_the_code_never_reach_the_audit_or_the_log(): void
    {
        Log::spy();
        $admin = $this->superAdmin();
        $mail = app(MailTest::class);
        $mail->send($admin);
        $code = $this->code($admin);
        $mail->confirm($admin, $code);

        $rows = json_encode(DB::table('audit_events')->whereIn('action', ['mail_test.sent', 'mail_test.confirmed'])->get(), JSON_THROW_ON_ERROR);
        $this->assertStringNotContainsString($code, $rows);
        $this->assertStringNotContainsString($admin->email, $rows);
        Log::shouldNotHaveReceived('info');
        Log::shouldNotHaveReceived('warning');
    }

    private function superAdmin(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $user;
    }
}
