<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Models\User;
use App\Notifications\SecurityCode;
use App\Services\SignInSecurity;
use App\Services\SignInStamp;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Notification;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\TestCase;

/**
 * PF-M3.1 T950 (SC-908, SC-910; contract S1–S6). Contract S5's table is the data provider, row by row, for the levels,
 * the switches and an authenticator that is or is not set up. The same expectations are then run through the real
 * sign-in page. It replaces `MultiFactorRequirementTest`, whose cases it lists here as kept or replaced:
 *
 *  - "the panel requires enrolment for privileged people": replaced. The role no longer matters (S3); the level does.
 *  - "an unenrolled operator can log out from setup": kept, as `test_someone_who_must_set_up_can_still_log_out`.
 *  - "promotion blocks the open component and the next page": replaced by SignInSessionTest (a raised minimum).
 *  - "only active privileges count, even in a different tenant": kept, as the active-membership test below.
 *  - "an unenrolled agent can sign in and open optional setup": replaced. An agent at level 1 meets the same rule.
 *  - "an enrolled agent must complete the challenge": kept, as the authenticator rows of the page test.
 *  - "a recovery code can complete only one challenge": kept, as `test_a_recovery_code_works_once`.
 */
class SignInLevelsTest extends TestCase
{
    use ConfiguresSignIn;
    use DatabaseTransactions;

    /** @return iterable<string, array{bool, bool, int, bool, string}> contract S5, transcribed */
    public static function table(): iterable
    {
        // Columns: level 1 without, level 1 with, level 2 without, level 2 with, level 3 without, level 3 with an authenticator.
        $table = [
            'both off' => [false, false, ['nothing', 'nothing', 'nothing', 'nothing', 'nothing', 'nothing']],
            'email code only' => [false, true, ['nothing', 'nothing', 'email', 'email', 'email', 'email']],
            'authenticator only' => [true, false, ['nothing', 'app', 'set up', 'app', 'set up', 'app']],
            'both on' => [true, true, ['nothing', 'app or email', 'email', 'app or email', 'set up', 'app']],
        ];
        foreach ($table as $switches => [$app, $email, $answers]) {
            foreach ($answers as $index => $answer) {
                $level = intdiv($index, 2) + 1;
                $has = $index % 2 === 1;
                yield "{$switches}, level {$level}, ".($has ? 'has' : 'no').' authenticator' => [$app, $email, $level, $has, $answer];
            }
        }
    }

    #[DataProvider('table')]
    public function test_s5_gives_each_answer_for_one_organisation(bool $app, bool $email, int $level, bool $has, string $answer): void
    {
        $this->switches($app, $email);
        $this->minimum($this->tenant(), $level);
        $user = $this->member('agent', $has);

        $this->assertSame($level, app(SignInSecurity::class)->level($user));
        $this->assertAnswer($answer, $user);
    }

    #[DataProvider('table')]
    public function test_s5_gives_each_answer_for_two_organisations(bool $app, bool $email, int $level, bool $has, string $answer): void
    {
        // The strictest minimum counts, in whichever organisation it sits (S3).
        $this->switches($app, $email);
        $this->minimum($this->tenant(), 1);
        $this->minimum($this->tenant('leakage-two'), $level);
        $user = $this->member('agent', $has);
        $this->addMember($this->tenant('leakage-two'), $user, 'admin');

        $this->assertSame($level, app(SignInSecurity::class)->level($user));
        $this->assertAnswer($answer, $user);
    }

    #[DataProvider('table')]
    public function test_s5_gives_each_answer_for_a_super_admin_with_a_raised_minimum(bool $app, bool $email, int $level, bool $has, string $answer): void
    {
        $this->switches($app, $email);
        $this->superAdminMinimum($level);
        $user = ($has ? User::factory()->withAuthenticator() : User::factory())->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        $this->assertSame($level, app(SignInSecurity::class)->level($user));
        $this->assertAnswer($answer, $user);
    }

    private function assertAnswer(string $answer, User $user): void
    {
        $security = app(SignInSecurity::class);
        $expected = match ($answer) {
            'nothing', 'set up' => [],
            'app' => ['app'],
            'email' => ['email_code'],
            'app or email' => ['app', 'email_code'],
        };
        $this->assertSame($expected, $security->offered($user), $answer);
        $this->assertSame($answer === 'set up', $security->mustSetUp($user), $answer);
    }

    public function test_the_effective_level_is_limited_by_the_switches(): void
    {
        $user = $this->member();
        $this->minimum($this->tenant(), 3);
        $security = app(SignInSecurity::class);

        $this->switches(true, true);
        $this->assertSame(3, $security->effectiveLevel($user));
        $this->switches(false, true); // Level 3 with the authenticator off is 2 (S4).
        $this->assertSame(2, $security->effectiveLevel($user));
        $this->switches(true, false);
        $this->assertSame(3, $security->effectiveLevel($user));
        $this->switches(false, false); // Both off is 1.
        $this->assertSame(1, $security->effectiveLevel($user));
    }

    public function test_the_role_does_not_matter_only_the_organisation_does(): void
    {
        $this->switches(true, true);
        $this->minimum($this->tenant(), 2);

        foreach (['owner', 'admin', 'agent', 'telegram_moderator'] as $role) {
            $this->assertSame(2, app(SignInSecurity::class)->level($this->member($role)), $role);
        }
    }

    public function test_an_organisations_minimum_is_the_stricter_of_the_platforms_and_its_own(): void
    {
        $user = $this->member();
        $security = app(SignInSecurity::class);

        $this->minimum($this->tenant(), 1, 3);
        $this->assertSame(3, $security->level($user));
        $this->minimum($this->tenant(), 2, 1); // A choice below the platform's never lowers it (S2).
        $this->assertSame(2, $security->level($user));
        $this->minimum($this->tenant(), 1, null);
        $this->assertSame(1, $security->level($user));
    }

    public function test_only_active_memberships_in_active_organisations_count(): void
    {
        $user = $this->member();
        $suspended = $this->tenant('leakage-suspended');
        $this->minimum($suspended, 3);
        $this->addMember($suspended, $user, 'admin');
        $other = $this->tenant('leakage-two');
        $this->minimum($other, 3);
        $ended = $this->addMember($other, $user, 'admin');
        $ended->status = 'ended';
        $ended->ended_at = now();
        $ended->saveOrFail();

        $this->assertSame(1, app(SignInSecurity::class)->level($user)); // InjazEdu's alone.

        $this->addMember($this->tenant('leakage-two'), $user, 'owner'); // A second, active membership counts.
        $this->assertSame(3, app(SignInSecurity::class)->level($user));
    }

    public function test_a_missing_settings_row_counts_as_level_two(): void
    {
        $user = $this->member();
        // The panel's database user may not delete a settings row, so the rule is shown where it is applied.
        $this->assertSame(2, SignInSecurity::minimumOf(null, null));
        $this->assertSame(2, SignInSecurity::minimumOf(null, 3)); // Nothing to compare against: level 2.
        $this->assertSame(1, app(SignInSecurity::class)->level($user)); // A present row still gives its own.
    }

    public function test_the_day_of_the_deploy_an_injazedu_member_signs_in_with_the_password_alone(): void
    {
        // SC-910: the seeded minimum for InjazEdu is level 1, and the authenticator is on while email codes are off.
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user, 'admin');

        $this->assertSame(1, app(SignInSecurity::class)->level($user));
        Filament::setCurrentPanel('admin');
        Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors();
        $this->assertAuthenticatedAs($user);
    }

    /** @return iterable<string, array{string, bool, bool, int, bool}> one real sign-in for each kind of answer */
    public static function pages(): iterable
    {
        yield 'nothing' => ['nothing', true, true, 1, false];
        yield 'authenticator' => ['app', true, false, 3, true];
        yield 'email code' => ['email', false, true, 2, false];
        yield 'either' => ['app or email', true, true, 2, true];
        yield 'set up' => ['set up', true, false, 3, false];
    }

    #[DataProvider('pages')]
    public function test_the_sign_in_page_asks_for_what_the_table_says(string $answer, bool $app, bool $email, int $level, bool $has): void
    {
        Notification::fake();
        $this->switches($app, $email);
        $this->minimum($this->tenant(), $level);
        $user = $this->member('agent', $has);
        Filament::setCurrentPanel('admin');

        $login = Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors();

        switch ($answer) {
            case 'nothing':
                $this->assertAuthenticatedAs($user);
                $this->assertSame('password', session(SignInStamp::SESSION_METHOD));
                break;
            case 'set up':
                $this->assertAuthenticatedAs($user); // The password signs in, and nothing else opens (S6).
                $this->assertTrue(session(SignInStamp::SESSION_MUST_SET_UP));
                $this->get('/admin/injazedu')->assertRedirect(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
                $this->get(Filament::getSetUpRequiredMultiFactorAuthenticationUrl())->assertOk();
                break;
            case 'app':
                $this->assertGuest();
                Notification::assertNothingSent(); // No email is sent unless it is asked for.
                $login->set('data.multiFactor.app.code', AppAuthentication::make()->getCurrentCode($user))
                    ->call('authenticate')->assertHasNoErrors();
                $this->assertAuthenticatedAs($user);
                $this->assertSame('app', session(SignInStamp::SESSION_METHOD));
                break;
            case 'email':
                $this->assertGuest();
                Notification::assertSentToTimes($user, SecurityCode::class, 1);
                $code = $this->sentCode($user);
                $login->set('data.multiFactor.email_code.code', $code)->call('authenticate')->assertHasNoErrors();
                $this->assertAuthenticatedAs($user);
                $this->assertSame('email_code', session(SignInStamp::SESSION_METHOD));
                break;
            case 'app or email':
                $this->assertGuest();
                Notification::assertNothingSent(); // The authenticator comes first, and nothing is mailed until it is asked for.
                $login->set('data.multiFactor.provider', 'email_code');
                Notification::assertSentToTimes($user, SecurityCode::class, 1);
                $login->set('data.multiFactor.email_code.code', $this->sentCode($user))
                    ->call('authenticate')->assertHasNoErrors();
                $this->assertAuthenticatedAs($user);
                $this->assertSame('email_code', session(SignInStamp::SESSION_METHOD));
                break;
        }
    }

    public function test_someone_who_must_set_up_can_still_log_out(): void
    {
        $this->switches(true, false);
        $this->minimum($this->tenant(), 3);
        $user = $this->member();
        Filament::setCurrentPanel('admin');
        Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors();

        $this->post('/admin/logout')->assertRedirect('/admin/login');
        $this->assertGuest();
    }

    public function test_a_recovery_code_works_once(): void
    {
        $this->switches(true, false);
        $this->minimum($this->tenant(), 3);
        $user = $this->member('admin', true);
        $app = AppAuthentication::make()->recoverable();
        $codes = $app->generateRecoveryCodes();
        $app->saveRecoveryCodes($user, $codes);
        Filament::setCurrentPanel('admin');

        $attempt = fn () => Livewire::test(Login::class)
            ->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertNotSet('userUndertakingMultiFactorAuthentication', null)
            ->set('data.multiFactor.app.useRecoveryCode', true)
            ->set('data.multiFactor.app.recoveryCode', $codes[0])
            ->call('authenticate');

        $attempt()->assertHasNoErrors();
        $this->assertAuthenticatedAs($user);
        $this->assertCount(count($codes) - 1, $user->fresh()->getAppAuthenticationRecoveryCodes());
        \Illuminate\Support\Facades\Auth::logout();
        $attempt()->assertHasErrors(['data.multiFactor.app.recoveryCode']);
        $this->assertGuest();
    }

    /** The code in the one mail sent to this person. */
    private function sentCode(User $user): string
    {
        $code = null;
        Notification::assertSentTo($user, SecurityCode::class, function (SecurityCode $notification) use (&$code): bool {
            $code = $notification->code;

            return true;
        });

        return (string) $code;
    }
}
