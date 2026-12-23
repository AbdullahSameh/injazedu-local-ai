<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Models\AuditEvent;
use App\Models\User;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Artisan;
use Illuminate\Support\Facades\Auth;
use Livewire\Livewire;
use Tests\Feature\Concerns\SubmitsPanelLogin;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/** Amended by PF-M3.1 (2026-12-20), FR-901, FR-902. Both attempts now use admin with a member account. */
class SignInThrottleTest extends TestCase
{
    use DatabaseTransactions;
    use SubmitsPanelLogin;
    use UsesTenancyFixtures;

    private const FIRST = '192.0.2.10';

    private const SECOND = '192.0.2.11';

    private int $lastEvent;

    protected function setUp(): void
    {
        parent::setUp();
        $this->lastEvent = AuditEvent::max('id') ?? 0;
    }

    private function failPasswords(string $email, int $count = 5): void
    {
        for ($i = 0; $i < $count; $i++) {
            $errors = $this->submitLogin('admin', $email, 'incorrect', self::FIRST);
            $this->assertArrayHasKey('data.email', $errors);
            $this->assertGuest();
        }
    }

    private function assertLocked(string $email, ?User $user): void
    {
        $events = AuditEvent::where('id', '>', $this->lastEvent);
        $this->assertSame(5, (clone $events)->where('action', 'sign_in.failed')->count());
        $this->assertFalse((clone $events)->where('action', 'sign_in.locked')->exists());

        for ($attempt = 0; $attempt < 2; $attempt++) {
            $errors = $this->submitLogin('admin', $email, 'password', self::SECOND);
            $this->assertArrayHasKey('data.email', $errors);
            $this->assertGuest();
        }

        $event = (clone $events)->where('action', 'sign_in.locked')->sole();
        $this->assertSame(6, $events->count());
        $this->assertNull($event->tenant_id);
        $this->assertNull($event->actor_user_id);
        $this->assertSame('user', $event->actor_kind);
        $this->assertSame($user ? 'user' : null, $event->subject_type);
        $this->assertSame($user?->id, $event->subject_id);
        $this->assertSame(['panel' => 'admin'], $event->metadata);
    }

    public function test_the_lock_follows_the_account_across_addresses_until_unlocked(): void
    {
        $user = User::factory()->withoutMultiFactor()->create();
        $this->addMember($this->tenant(), $user);
        $this->failPasswords($user->email);
        $this->assertLocked($user->email, $user);

        $this->unlock($user->email, $user);
        $this->assertSame([], $this->submitLogin('admin', $user->email, 'password', self::SECOND));
        $this->assertAuthenticatedAs($user);
        $success = AuditEvent::where('id', '>', $this->lastEvent)->where('action', 'sign_in.succeeded')->sole();
        $this->assertSame(['panel' => 'admin'], $success->metadata);
    }

    public function test_unknown_emails_have_the_same_lock_and_can_be_unlocked(): void
    {
        $email = fake()->unique()->safeEmail();
        $this->failPasswords($email);
        $this->assertLocked($email, null);
        $this->unlock($email, null);
        $this->lastEvent = AuditEvent::max('id');
        $this->travel(61)->seconds();
        $this->failPasswords(strtoupper($email));
        $this->assertLocked($email, null); // The previous lock marker must have gone too.
    }

    public function test_the_ip_limit_still_applies_to_a_different_account(): void
    {
        $user = User::factory()->withoutMultiFactor()->create();
        $this->addMember($this->tenant(), $user);
        $this->failPasswords(fake()->unique()->safeEmail());
        $this->submitLogin('admin', $user->email, 'password', self::FIRST);
        $this->assertGuest();
        $this->submitLogin('admin', $user->email, 'password', self::SECOND);
        $this->assertAuthenticatedAs($user);
    }

    private function unlock(string $email, ?User $user): void
    {
        $this->assertSame(0, Artisan::call('app:sign-in-unlock', ['email' => $email]));
        $event = AuditEvent::where('id', '>', $this->lastEvent)->where('action', 'sign_in.unlocked')->sole();
        $this->assertSame('system', $event->actor_kind);
        $this->assertNull($event->actor_user_id);
        $this->assertNull($event->tenant_id);
        $this->assertSame($user ? 'user' : null, $event->subject_type);
        $this->assertSame($user?->id, $event->subject_id);
        $this->assertSame([], $event->metadata);
        $id = $user?->id ?? 'NULL';
        $this->assertSame("user_id=$id audit_event_id={$event->id}", trim(Artisan::output()));
    }

    public function test_a_success_before_the_fifth_failure_clears_the_count(): void
    {
        $user = User::factory()->withoutMultiFactor()->create();
        $this->addMember($this->tenant(), $user);
        $this->failPasswords($user->email, 4);
        $this->submitLogin('admin', $user->email, 'password', self::FIRST);
        $this->assertAuthenticatedAs($user);
        Auth::logout();
        $this->travel(61)->seconds(); // Let the separate IP limiter expire.
        $this->failPasswords($user->email, 1);
        $this->submitLogin('admin', $user->email, 'password', self::SECOND);
        $this->assertAuthenticatedAs($user);
    }

    public function test_a_bad_totp_counts_but_the_challenge_prompt_does_not(): void
    {
        // Amended by PF-M3.1 (2026-12-20), T958: an account starts with no authenticator, so this one sets one up.
        $user = User::factory()->withAuthenticator()->create();
        $this->addMember($this->tenant(), $user);
        $this->failPasswords($user->email, 4);
        $this->travel(61)->seconds();
        Filament::setCurrentPanel('admin');

        $login = Livewire::test(Login::class)
            ->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors()
            ->set('data.multiFactor.app.code', $this->incorrectCode($user))
            ->call('authenticate')->assertHasErrors(['data.multiFactor.app.code']);
        $this->assertGuest();
        $login->set('data.multiFactor.app.code', AppAuthentication::make()->getCurrentCode($user))
            ->call('authenticate')->assertHasErrors(['data.email']);
        $this->assertGuest();
        $this->assertSame(5, AuditEvent::where('id', '>', $this->lastEvent)->where('action', 'sign_in.failed')->count());
        $this->assertSame(1, AuditEvent::where('id', '>', $this->lastEvent)->where('action', 'sign_in.locked')->count());
    }

    public function test_the_lock_lasts_900_seconds_from_the_fifth_failure(): void
    {
        $user = User::factory()->withoutMultiFactor()->create();
        $this->addMember($this->tenant(), $user);
        $this->freezeTime();
        $this->failPasswords($user->email, 4);
        $this->travel(120)->seconds();
        $this->failPasswords($user->email, 1);
        $this->travel(899)->seconds();
        $this->submitLogin('admin', $user->email, 'password', self::SECOND);
        $this->assertGuest();
        $this->travel(2)->seconds();
        $this->submitLogin('admin', $user->email, 'password', self::SECOND);
        $this->assertAuthenticatedAs($user);
    }

    public function test_failures_older_than_the_window_do_not_lock_an_account(): void
    {
        $user = User::factory()->withoutMultiFactor()->create();
        $this->addMember($this->tenant(), $user);
        $this->failPasswords($user->email, 4);
        $this->travel(901)->seconds();
        $this->failPasswords($user->email, 1);
        $this->submitLogin('admin', $user->email, 'password', self::SECOND);
        $this->assertAuthenticatedAs($user);
    }
}
