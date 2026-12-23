<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Models\User;
use App\Services\SignInSecurity;
use App\Services\SignInStamp;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Http\Request;
use Livewire\Livewire;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\Support\LivewireRequests;
use Tests\TestCase;

/**
 * PF-M3.1 T951 (SC-911; contract S6, S8–S10; D-PF-76, D-PF-77). A session keeps the method it passed, and a remembered
 * browser keeps it in a cookie. A raised minimum signs out the browsers that fall below it, and nobody else; lowering a
 * minimum or switching a method off signs nobody out. Each "browser" here is a session value or a cookie held by the test.
 */
class SignInSessionTest extends TestCase
{
    use ConfiguresSignIn;
    use DatabaseTransactions;
    use LivewireRequests;

    protected bool $stampsSessions = false;

    private const HOME = '/admin/injazedu';

    private function browser(User $user, ?string $session = null, ?string $cookie = null): static
    {
        $this->actingAs($user);
        $session === null || $this->withSession([SignInStamp::SESSION_METHOD => $session]);
        $cookie === null || $this->withCookie(SignInStamp::COOKIE, app(SignInStamp::class)->cookieValue($user, $cookie));

        return $this;
    }

    public function test_a_raised_minimum_signs_out_a_password_session_on_its_next_page_and_returns_it_afterwards(): void
    {
        $this->switches(true, true);
        $user = $this->member();
        $this->browser($user, session: 'password')->get(self::HOME)->assertOk();

        $this->minimum($this->tenant(), 2);
        $this->get(self::HOME)->assertRedirect('/admin/login');
        $this->assertGuest();
        $this->assertSame(url(self::HOME), session('url.intended'));

        // After signing in again, the person returns to the address they wanted.
        Filament::setCurrentPanel('admin');
        $login = Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password'])->call('authenticate');
        $login->assertNotSet('userUndertakingMultiFactorAuthentication', null); // The email code is asked for now.
    }

    public function test_the_sign_in_page_explains_why(): void
    {
        $this->switches(true, true);
        $user = $this->member();
        $this->minimum($this->tenant(), 2);
        $this->browser($user, session: 'password')->get(self::HOME)->assertRedirect('/admin/login');
        Filament::setCurrentPanel('admin');
        Livewire::test(Login::class)->assertNotified(__('Please sign in again'));
    }

    public function test_an_open_page_gets_a_419_when_its_session_falls_below(): void
    {
        $this->switches(true, true);
        $user = $this->member();
        $this->browser($user, session: 'password');
        $snapshot = $this->homeSnapshot();

        $this->minimum($this->tenant(), 2);
        $this->postUpdate($snapshot)->assertStatus(419);
        $this->assertGuest();
    }

    public function test_a_raised_minimum_signs_out_a_remembered_browser_that_passed_only_a_password(): void
    {
        $this->switches(true, true);
        $user = $this->member();
        $this->minimum($this->tenant(), 2);

        // No session value: the browser is signed in by its remember cookie, which holds the method it passed.
        $this->browser($user, cookie: 'password')->get(self::HOME)->assertRedirect('/admin/login');
        $this->assertGuest();
    }

    public function test_a_remembered_browser_with_no_cookie_counts_as_password_only(): void
    {
        $this->switches(true, true);
        $user = $this->member();
        $this->minimum($this->tenant(), 2);

        $this->browser($user)->get(self::HOME)->assertRedirect('/admin/login');
    }

    public function test_a_remembered_browser_that_passed_a_code_is_not_asked_again(): void
    {
        $this->switches(true, true);
        $user = $this->member();
        $this->minimum($this->tenant(), 2);

        $this->browser($user, cookie: 'email_code');
        $this->get(self::HOME)->assertOk();
        $this->get(self::HOME)->assertOk();
        $this->assertAuthenticatedAs($user);
    }

    public function test_browsers_that_already_meet_the_new_minimum_stay_signed_in(): void
    {
        $this->switches(true, true);
        $user = $this->member('agent', true);
        $this->minimum($this->tenant(), 2);

        $this->browser($user, session: 'app')->get(self::HOME)->assertOk();
        $this->assertAuthenticatedAs($user);

        $other = $this->member();
        $this->browser($other, session: 'email_code')->get(self::HOME)->assertOk();
        $this->assertAuthenticatedAs($other);
    }

    public function test_a_method_ranks_by_the_level_it_meets(): void
    {
        $this->assertSame(1, SignInSecurity::rank('password'));
        $this->assertSame(2, SignInSecurity::rank('email_code'));
        $this->assertSame(3, SignInSecurity::rank('app'));

        $this->switches(true, true);
        $user = $this->member('agent', true);
        $this->minimum($this->tenant(), 3);
        // An email code does not meet level 3, and the authenticator does.
        $this->browser($user, session: 'email_code')->get(self::HOME)->assertRedirect('/admin/login');
        $this->browser($user, session: 'app')->get(self::HOME)->assertOk();
    }

    public function test_lowering_a_minimum_signs_nobody_out(): void
    {
        $this->switches(true, true);
        $user = $this->member('agent', true);
        $this->minimum($this->tenant(), 3);
        $this->browser($user, session: 'app')->get(self::HOME)->assertOk();

        $this->minimum($this->tenant(), 1);
        $this->get(self::HOME)->assertOk();
        $this->assertAuthenticatedAs($user);
    }

    public function test_switching_a_method_off_signs_nobody_out(): void
    {
        $this->switches(true, true);
        $this->minimum($this->tenant(), 2);
        $user = $this->member();
        $this->browser($user, session: 'email_code')->get(self::HOME)->assertOk();

        $this->switches(true, false); // Email codes off: the person's session still passes what it passed.
        $this->get(self::HOME)->assertOk();
        $this->switches(false, false);
        $this->get(self::HOME)->assertOk();
        $this->assertAuthenticatedAs($user);
    }

    public function test_someone_who_must_set_up_reaches_only_setup_logout_and_the_language_switch(): void
    {
        $this->switches(true, false);
        $this->minimum($this->tenant(), 3);
        $user = $this->member();
        $this->browser($user, session: 'password')->withSession([SignInStamp::SESSION_MUST_SET_UP => true]);
        $setUp = Filament::getPanel('admin')->getSetUpRequiredMultiFactorAuthenticationUrl();

        foreach ([self::HOME, '/admin/injazedu/incidents', '/admin/my-sign-in-security'] as $path) {
            $this->get($path)->assertRedirect($setUp);
        }
        $this->get($setUp)->assertOk();
        $this->post('/admin/locale/ar')->assertRedirect();
        $this->assertAuthenticatedAs($user);
        $this->post('/admin/logout')->assertRedirect('/admin/login');
        $this->assertGuest();
    }

    public function test_a_session_without_the_must_set_up_mark_is_sent_to_sign_in_again_instead(): void
    {
        $this->switches(true, false);
        $this->minimum($this->tenant(), 3);
        $user = $this->member();

        $this->browser($user, session: 'password')->get(self::HOME)->assertRedirect('/admin/login');
        $this->assertGuest();
    }

    public function test_a_cookie_of_another_person_counts_for_nothing(): void
    {
        $this->switches(true, true);
        $this->minimum($this->tenant(), 2);
        $user = $this->member('agent', true);
        $other = $this->member('agent', true);

        $this->actingAs($user)->withCookie(SignInStamp::COOKIE, app(SignInStamp::class)->cookieValue($other, 'app'));
        $this->get(self::HOME)->assertRedirect('/admin/login');
    }

    public function test_a_cookie_from_before_a_password_change_counts_for_nothing(): void
    {
        $user = $this->member('agent', true);
        $stamp = app(SignInStamp::class);
        $request = Request::create('/', 'GET', cookies: [SignInStamp::COOKIE => $stamp->cookieValue($user, 'app')]);
        $request->setLaravelSession(app('session.store'));

        $this->assertSame('app', $stamp->method($request, $user));

        $user->password = 'a new password';
        $user->saveOrFail();
        $this->assertSame('password', $stamp->method($request, $user->fresh()));

        // A cookie that was altered counts for nothing, too.
        $forged = Request::create('/', 'GET', cookies: [SignInStamp::COOKIE => "app.{$user->getKey()}.".str_repeat('0', 64)]);
        $forged->setLaravelSession(app('session.store'));
        $this->assertSame('password', $stamp->method($forged, $user));
    }

    public function test_signing_in_with_remember_me_keeps_the_method_in_a_cookie(): void
    {
        $this->switches(true, false);
        $user = $this->member('agent', true);
        Filament::setCurrentPanel('admin');

        Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password', 'remember' => true])
            ->call('authenticate')->assertNotSet('userUndertakingMultiFactorAuthentication', null)
            ->set('data.multiFactor.app.code', \Filament\Auth\MultiFactor\App\AppAuthentication::make()->getCurrentCode($user))
            ->call('authenticate')->assertHasNoErrors();

        $this->assertTrue(\Illuminate\Support\Facades\Cookie::hasQueued(SignInStamp::COOKIE));
        $this->assertSame(
            app(SignInStamp::class)->cookieValue($user->fresh(), 'app'),
            \Illuminate\Support\Facades\Cookie::queued(SignInStamp::COOKIE)->getValue(),
        );
    }
}
