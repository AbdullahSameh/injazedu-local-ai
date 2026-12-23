<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Models\AuditEvent;
use App\Models\User;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Artisan;
use Livewire\Livewire;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\TestCase;

/**
 * Amended by PF-M3.1 (2026-12-20), FR-902, T958. A new set-up is asked for where the organisation's level needs the
 * authenticator, whatever the role, so this test raises InjazEdu to level 3 and gives the account one to clear.
 */
class MfaResetCommandTest extends TestCase
{
    use DatabaseTransactions;
    use ConfiguresSignIn;

    public function test_reset_clears_both_columns_audits_once_and_requires_setup_on_next_sign_in(): void
    {
        $user = User::factory()->withAuthenticator()->create();
        $this->minimum($this->tenant(), 3);
        $this->addMember($this->tenant(), $user, 'admin');
        $app = AppAuthentication::make()->recoverable();
        $app->saveRecoveryCodes($user, $app->generateRecoveryCodes());
        $last = AuditEvent::max('id') ?? 0;

        $this->assertSame(0, Artisan::call('app:mfa-reset', ['email' => $user->email]));
        $event = AuditEvent::where('id', '>', $last)->sole();
        $this->assertSame("user_id={$user->id} audit_event_id={$event->id}", trim(Artisan::output()));
        $this->assertNull($event->tenant_id);
        $this->assertNull($event->actor_user_id);
        $this->assertSame('system', $event->actor_kind);
        $this->assertSame('mfa.reset', $event->action);
        $this->assertSame('user', $event->subject_type);
        $this->assertSame($user->id, $event->subject_id);
        $this->assertSame([], $event->metadata);
        $user->refresh();
        $this->assertNull($user->getRawOriginal('app_authentication_secret'));
        $this->assertNull($user->getRawOriginal('app_authentication_recovery_codes'));

        Filament::setCurrentPanel('admin');
        Livewire::test(Login::class)->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors();
        $this->assertAuthenticatedAs($user);
        $this->get('/admin/injazedu')->assertRedirect(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
    }

    public function test_reset_refuses_an_unknown_account_without_echoing_the_email(): void
    {
        $before = AuditEvent::count();
        $email = fake()->unique()->safeEmail();
        $this->assertSame(1, Artisan::call('app:mfa-reset', ['email' => $email]));
        $this->assertStringNotContainsString($email, Artisan::output());
        $this->assertSame($before, AuditEvent::count());
    }
}
