<?php

namespace Tests\Feature;

use App\Filament\Auth\Login;
use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\User;
use Filament\Facades\Filament;
use Filament\Panel;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Livewire;
use Livewire\Mechanisms\HandleComponents\Checksum;
use PHPUnit\Framework\Attributes\DataProvider;
use Tests\Feature\Concerns\ConfiguresSignIn;
use Tests\TestCase;

/** Amended by PF-M3.1 (2026-12-20), FR-901–903, A5, A7, X1. Includes the former InboxAccessTest. */
class PanelAccessTest extends TestCase
{
    use DatabaseTransactions;
    use ConfiguresSignIn;

    public function test_unauthenticated_request_to_admin_redirects_to_sign_in(): void
    {
        $response = $this->get('/admin');

        $response->assertRedirect('/admin/login');
    }

    public function test_an_incorrect_password_establishes_no_session(): void
    {
        $user = User::factory()->create([
            'password' => bcrypt('the-correct-password'),
        ]);

        $this->addMember($this->tenant(), $user);
        Livewire::test(Login::class)
            ->fillForm([
                'email' => $user->email,
                'password' => 'a-wrong-password',
            ])
            ->call('authenticate')
            ->assertHasFormErrors();

        $this->assertGuest();

        $this->get('/admin')->assertRedirect('/admin/login');
    }

    public static function refusedAccounts(): iterable
    {
        foreach (['none', 'ended', 'suspended', 'operator only'] as $reason) {
            yield $reason => [$reason];
        }
    }

    #[DataProvider('refusedAccounts')]
    public function test_refused_at_login_and_on_the_next_page_and_update(string $reason): void
    {
        $tenant = $this->tenant();
        $user = User::factory()->withoutMultiFactor()->create();
        if ($reason === 'operator only') {
            // A negative control only. This flag can never grant access.
            $user->forceFill(['is_panel_operator' => true])->saveOrFail();
        }
        if (in_array($reason, ['ended', 'suspended'], true)) {
            $membership = $this->addMember($tenant, $user);
        }

        Filament::setCurrentPanel('admin');
        if ($reason === 'ended') {
            $membership->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail();
        } elseif ($reason === 'suspended') {
            $tenant->forceFill(['status' => 'suspended'])->saveOrFail();
        }
        Livewire::test(Login::class)
            ->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasErrors(['data.email']);
        $this->assertGuest();
        $this->assertSame(['panel' => 'admin'], AuditEvent::where('subject_id', $user->id)
            ->where('action', 'sign_in.failed')->sole()->metadata);
        $this->assertFalse($user->canAccessPanel(Panel::make()->id('unknown')));
        $this->assertTrue($user->getTenants(Filament::getPanel('admin'))->isEmpty());
        $this->actingAs($user)->get('/admin')->assertForbidden();
        $this->get('/admin/injazedu')->assertNotFound();

        // Re-signing is unnecessary here. Replay a real page after the session loses access.
        $admin = User::factory()->create();
        $admin->forceFill(['is_super_admin' => true])->saveOrFail();
        $this->actingAs($admin);
        $snapshot = $this->homeSnapshot();
        $this->actingAs($user);
        $this->postUpdate($snapshot)->assertNotFound();
    }

    public function test_one_organisation_then_two_in_creation_order(): void
    {
        $user = User::factory()->withoutMultiFactor()->create();
        $second = $this->tenant('leakage-two');
        // Amended by PF-M3.1 (2026-12-20), T958: this test is about the menu, so the second organisation asks for the password alone.
        $this->minimum($second, 1);
        $this->addMember($second, $user);
        $this->addMember($this->tenant('leakage-suspended'), $user);
        Filament::setCurrentPanel('admin');
        Livewire::test(Login::class)
            ->fillForm(['email' => $user->email, 'password' => 'password'])
            ->call('authenticate')->assertHasNoErrors()->assertRedirect(url('/admin/leakage-two'));
        $this->assertAuthenticatedAs($user);
        $this->get('/admin')->assertRedirect('/admin/leakage-two');
        $this->get('/admin/leakage-two')->assertOk()->assertSee('Home')->assertDontSee('/admin/injazedu');
        $this->assertSame([$second->id], $user->getTenants(Filament::getPanel('admin'))->modelKeys());

        $this->addMember($this->tenant(), $user);
        // Amended by PF-M3.1 (2026-12-21), T963: the organisation list is read once per request, so the next request starts here.
        $this->app->instance('request', \Illuminate\Http\Request::create('/'));
        $this->assertSame(['injazedu', 'leakage-two'], $user->getTenants(Filament::getPanel('admin'))->pluck('slug')->all());
        $this->get('/admin')->assertRedirect('/admin/injazedu');
        $this->get('/admin/injazedu')->assertOk()->assertSee($second->name)
            ->assertDontSee($this->tenant('leakage-suspended')->name);
    }

    public function test_super_admin_can_switch_to_every_organisation_including_suspended_ones(): void
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();
        $suspended = $this->tenant('leakage-suspended');
        $this->assertSame(Tenant::orderBy('id')->pluck('id')->all(), $user->getTenants(Filament::getPanel('admin'))->modelKeys());
        $this->actingAs($user)->get('/admin/injazedu')->assertOk()->assertSee($suspended->name.' (suspended)');
        $this->get('/admin/leakage-suspended')->assertOk();
    }

    public function test_home_uses_the_shared_language_cookie(): void
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user);
        $this->actingAs($user)->withCookie('panel_locale', 'ar')
            ->get('/admin/injazedu')->assertOk()->assertSee('الرئيسية')->assertSee('dir="rtl"', false);
    }

    public function test_an_update_naming_another_tenant_is_not_found(): void
    {
        $user = User::factory()->create();
        $this->addMember($this->tenant(), $user);
        $this->tenant('leakage-two');
        $this->actingAs($user);
        $snapshot = $this->homeSnapshot();
        $this->postUpdate($snapshot)->assertOk();

        // Reach IdentifyTenant even though a real client cannot re-sign a changed memo.
        foreach (['leakage-two', 'no-such-tenant'] as $slug) {
            $this->get("/admin/{$slug}")->assertNotFound();
            $snapshot['memo']['path'] = "admin/{$slug}";
            unset($snapshot['checksum']);
            $snapshot['checksum'] = Checksum::generate($snapshot);
            $this->postUpdate($snapshot)->assertNotFound();
        }
    }

    public static function revocations(): array
    {
        return [['ended'], ['suspended']];
    }

    #[DataProvider('revocations')]
    public function test_losing_access_blocks_the_open_component_and_the_page(string $reason): void
    {
        $user = User::factory()->create();
        $membership = $this->addMember($this->tenant(), $user);
        $this->actingAs($user);
        $snapshot = $this->homeSnapshot();

        if ($reason === 'ended') {
            $membership->forceFill(['status' => 'ended', 'ended_at' => now()])->saveOrFail();
        } else {
            $this->tenant()->forceFill(['status' => 'suspended'])->saveOrFail();
        }

        $this->postUpdate($snapshot)->assertNotFound();
        $this->get('/admin/injazedu')->assertNotFound();
        $this->get('/admin')->assertForbidden();
    }

    public function test_a_suspended_tenant_is_hidden_and_grants_no_panel_access(): void
    {
        $user = User::factory()->create();
        $tenant = $this->tenant('leakage-suspended');
        $this->assertSame('suspended', $tenant->status);
        $this->addMember($tenant, $user);

        $this->assertTrue($user->getTenants(Filament::getPanel('admin'))->isEmpty());
        $this->assertFalse($user->canAccessTenant($tenant));
        $this->actingAs($user)->get('/admin/leakage-suspended')->assertNotFound();
        $this->get('/admin')->assertForbidden();
    }

    public function test_capabilities_follow_the_view_per_tenant_and_request(): void
    {
        $user = User::factory()->create();
        $first = $this->tenant();
        $second = $this->tenant('leakage-two');
        $this->addMember($first, $user, 'admin');
        $this->addMember($second, $user, 'admin');
        $this->setRolePermission($first, 'admin', 'members.manage', true);
        $this->setRolePermission($second, 'admin', 'members.manage', false);

        $this->assertContains('members.manage', $user->capabilitiesIn($first));
        $this->assertNotContains('members.manage', $user->capabilitiesIn($second));
        $this->setRolePermission($first, 'admin', 'members.manage', false);
        $this->assertContains('members.manage', $user->capabilitiesIn($first));

        $this->actingAs($user)->get('/admin/injazedu')->assertOk();
        $this->assertNotContains('members.manage', $user->capabilitiesIn($first));
    }
}
