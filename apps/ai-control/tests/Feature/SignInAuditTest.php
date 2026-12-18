<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Models\AuditEvent;
use App\Models\User;
use App\Services\MembershipService;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Artisan;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\Str;
use Livewire\Livewire;
use Tests\Feature\Concerns\SubmitsPanelLogin;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

class SignInAuditTest extends TestCase
{
    use DatabaseTransactions;
    use SubmitsPanelLogin;
    use UsesTenancyFixtures;

    public function test_audit_subjects_changes_and_sensitive_values_across_identity_actions(): void
    {
        $last = AuditEvent::max('id') ?? 0;
        Log::spy();
        $password = Str::random(24);
        $wrong = Str::random(24);
        $unknown = fake()->unique()->safeEmail();
        $ip = '192.0.2.73';
        $user = User::factory()->create(['password' => $password]);
        $app = AppAuthentication::make()->recoverable();
        $secret = $app->getSecret($user);
        $codes = $app->generateRecoveryCodes();
        $app->saveRecoveryCodes($user, $codes);
        $this->actingAs($user);
        Auth::logout();
        $this->assertSame($last, AuditEvent::max('id') ?? 0);

        $this->submitLogin('admin', $user->email, $wrong, $ip);
        $this->submitLogin('inbox', $unknown, $wrong, $ip);
        $this->assertGuest();

        Filament::setCurrentPanel('admin');
        $login = Livewire::test(Login::class)
            ->fillForm(['email' => $user->email, 'password' => $password])
            ->call('authenticate')->assertHasNoErrors();
        $this->assertGuest();
        $invalid = $this->incorrectCode($user);
        $login->set('data.multiFactor.app.code', $invalid)
            ->call('authenticate')->assertHasErrors(['data.multiFactor.app.code']);
        $this->assertGuest();
        $code = $app->getCurrentCode($user);
        $login->set('data.multiFactor.app.code', $code)->call('authenticate')->assertHasNoErrors();
        $this->assertAuthenticatedAs($user);
        Auth::logout();

        $app->saveSecret($user, null);
        $app->saveSecret($user, $secret);
        $replacement = $app->generateSecret();
        $app->saveSecret($user, $replacement); // Rotation is neither enrolment nor disabling.
        $this->assertSame(0, Artisan::call('app:mfa-reset', ['email' => $user->email]));

        $rows = AuditEvent::where('id', '>', $last)->orderBy('id')->get();
        $this->assertSame([
            ['sign_in.failed', null, $user->id, ['panel' => 'admin']],
            ['sign_in.failed', null, null, ['panel' => 'inbox']],
            ['sign_in.failed', null, $user->id, ['panel' => 'admin']],
            ['sign_in.succeeded', $user->id, $user->id, ['panel' => 'admin']],
            ['mfa.disabled', $user->id, $user->id, []],
            ['mfa.enrolled', $user->id, $user->id, []],
            ['mfa.reset', null, $user->id, []],
        ], $rows->map(function (AuditEvent $event): array {
            $this->assertNull($event->tenant_id);
            $this->assertSame($event->subject_id === null ? null : 'user', $event->subject_type);
            $this->assertSame($event->action === 'mfa.reset' ? 'system' : 'user', $event->actor_kind);

            return [$event->action, $event->actor_user_id, $event->subject_id, $event->metadata];
        })->all());

        // Other tests roll back. Exercise the T833 and T825 writers in this transaction too.
        $this->travel(61)->seconds();
        for ($i = 0; $i < 5; $i++) {
            $this->submitLogin('admin', $user->email, $wrong, $ip);
        }
        $this->submitLogin('admin', $user->email, $password, $ip);
        $this->assertGuest();
        $this->assertSame(0, Artisan::call('app:sign-in-unlock', ['email' => $user->email]));

        $tenant = $this->tenant();
        $service = app(MembershipService::class);
        $service->nameOwner($tenant, $user);
        $memberEmail = fake()->unique()->safeEmail();
        $created = $service->addMember($tenant, $user, $memberEmail, 'agent', 'Audit fixture', $password);
        $member = $tenant->memberships()->findOrFail($created->subject_id);
        $changed = $service->changeRole($tenant, $user, $member, 'admin');
        $service->end($tenant, $user, $tenant->memberships()->findOrFail($changed->subject_id));
        $service->transferOwnership($tenant, $user, $this->addMember($tenant, $member->user));

        $all = DB::table('audit_events')->where('id', '>', $last)->orderBy('id')->get();
        $this->assertSame([
            'sign_in.failed', 'sign_in.failed', 'sign_in.failed', 'sign_in.failed', 'sign_in.failed',
            'sign_in.locked', 'sign_in.unlocked', 'ownership.named', 'membership.created',
            'membership.role_changed', 'membership.ended', 'ownership.transferred',
        ], $all->pluck('action')->slice($rows->count())->values()->all());

        $sensitive = [$password, $wrong, $user->email, $unknown, $memberEmail, $code, $invalid,
            $secret, $replacement, ...$codes, $ip, '127.0.0.1'];
        $leaks = static function (...$values) use ($sensitive): bool {
            $text = json_encode($values, JSON_THROW_ON_ERROR);
            foreach ($sensitive as $value) {
                if (str_contains($text, $value)) {
                    return true;
                }
            }

            return false;
        };
        $this->assertFalse($leaks($all), 'Sensitive value in an audit row.');
        foreach (['emergency', 'alert', 'critical', 'error', 'warning', 'notice', 'info', 'debug', 'log', 'write', 'withContext', 'shareContext'] as $method) {
            Log::shouldNotHaveReceived($method, $leaks);
        }
    }
}
