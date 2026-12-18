<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Models\User;
use App\Services\MembershipService;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Illuminate\Support\Facades\Auth;
use Livewire\Livewire;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

class MultiFactorRequirementTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    public static function accounts(): iterable
    {
        foreach (['operator', 'owner', 'admin', 'agent'] as $role) {
            yield "$role enrolled" => [$role, true];
            yield "$role unenrolled" => [$role, false];
        }
    }

    #[DataProvider('accounts')]
    public function test_each_panel_checks_entry_then_requires_enrolment_for_privileged_people(string $role, bool $enrolled): void
    {
        $factory = User::factory();
        $user = ($enrolled ? $factory : $factory->withoutMultiFactor())->create(['is_panel_operator' => $role === 'operator']);
        $this->addMember($this->tenant(), $user, $role === 'operator' ? 'agent' : $role);

        $this->actingAs($user);
        foreach (['admin' => '/admin', 'inbox' => '/inbox/injazedu'] as $panel => $path) {
            $response = $this->get($path);
            if ($panel === 'admin' && $role !== 'operator') {
                $response->assertForbidden(); // S6 still applies to tenant owners and admins.
            } elseif ($enrolled || $role === 'agent') {
                $response->assertOk();
            } else {
                $setup = Filament::getPanel($panel)->getSetUpRequiredMultiFactorAuthenticationUrl();
                $response->assertRedirect($setup);
                $this->get($setup)->assertOk();
            }
        }
    }

    public function test_an_unenrolled_operator_can_log_out_from_setup(): void
    {
        $this->actingAs(User::factory()->withoutMultiFactor()->create());
        $this->post('/admin/logout')->assertRedirect('/admin/login');
        $this->assertGuest();
    }

    public function test_promotion_blocks_the_open_component_and_the_next_page(): void
    {
        $tenant = $this->tenant();
        $owner = User::factory()->create();
        $this->addMember($tenant, $owner, 'owner');
        $agent = User::factory()->nonOperator()->withoutMultiFactor()->create();
        $membership = $this->addMember($tenant, $agent);
        $this->actingAs($agent);
        $snapshot = $this->homeSnapshot();

        app(MembershipService::class)->changeRole($tenant, $owner, $membership, 'admin');

        $this->postUpdate($snapshot)->assertForbidden();
        $this->get('/inbox/injazedu')->assertRedirect(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
    }

    public function test_only_active_privileges_count_even_in_a_different_tenant(): void
    {
        $user = User::factory()->nonOperator()->withoutMultiFactor()->create();
        $this->addMember($this->tenant(), $user);
        $this->addMember($this->tenant('leakage-suspended'), $user, 'admin');
        $other = $this->tenant('leakage-two');
        $ended = $this->addMember($other, $user, 'admin');
        $ended->status = 'ended';
        $ended->ended_at = now();
        $ended->saveOrFail();

        $this->actingAs($user)->get('/inbox/injazedu')->assertOk();
        $this->addMember($other, $user, 'owner');
        $this->get('/inbox/injazedu')->assertRedirect(Filament::getSetUpRequiredMultiFactorAuthenticationUrl());
    }

    public function test_an_unenrolled_agent_can_sign_in_and_open_optional_setup(): void
    {
        $agent = User::factory()->nonOperator()->withoutMultiFactor()->create();
        $this->addMember($this->tenant(), $agent);
        Filament::setCurrentPanel('inbox');
        Livewire::test(Login::class)
            ->fillForm(['email' => $agent->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors();
        $this->assertAuthenticatedAs($agent);
        $this->get('/inbox/injazedu')->assertOk();
        $this->get(Filament::getSetUpRequiredMultiFactorAuthenticationUrl())->assertOk();
    }

    public function test_an_enrolled_agent_must_complete_the_challenge(): void
    {
        $agent = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $agent);
        Filament::setCurrentPanel('inbox');
        $login = Livewire::test(Login::class)
            ->fillForm(['email' => $agent->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors()->assertNotSet('userUndertakingMultiFactorAuthentication', null);
        $this->assertGuest();

        $login->set('data.multiFactor.app.code', AppAuthentication::make()->getCurrentCode($agent))
            ->call('authenticate')->assertHasNoErrors();
        $this->assertAuthenticatedAs($agent);
    }

    public function test_a_recovery_code_can_complete_only_one_challenge(): void
    {
        $user = User::factory()->create();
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
        Auth::logout();
        $attempt()->assertHasErrors(['data.multiFactor.app.recoveryCode']);
        $this->assertGuest();
    }
}
