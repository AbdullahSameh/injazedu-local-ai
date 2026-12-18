<?php

namespace Tests\Feature;

use App\Models\User;
use Filament\Facades\Filament;
use Filament\Panel;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Mechanisms\HandleComponents\Checksum;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

class InboxAccessTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    public function test_both_kinds_of_account_need_a_membership(): void
    {
        $this->get('/inbox')->assertRedirect('/inbox/login');
        $this->actingAs(User::factory()->nonOperator()->create())->get('/inbox')->assertForbidden();

        $operator = User::factory()->create();
        $this->actingAs($operator)->get('/inbox')->assertForbidden();
        $this->get('/admin')->assertOk();
        $this->assertFalse($operator->canAccessPanel(Panel::make()->id('unknown')));
    }

    public function test_member_lands_at_home_and_cannot_open_another_tenant_or_admin(): void
    {
        $user = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $user);
        $other = $this->tenant('leakage-two');

        $this->actingAs($user)->get('/inbox')->assertRedirect('/inbox/injazedu');
        $this->get('/inbox/injazedu')->assertOk()->assertSee('Home')->assertDontSee($other->name);
        $this->get('/inbox/leakage-two')->assertNotFound();
        $this->get('/admin')->assertForbidden();
    }

    public function test_home_uses_the_shared_language_cookie(): void
    {
        $user = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $user);
        $this->actingAs($user)->withCookie('panel_locale', 'ar')
            ->get('/inbox/injazedu')->assertOk()->assertSee('الرئيسية')->assertSee('dir="rtl"', false);
    }

    public function test_an_update_naming_another_tenant_is_not_found(): void
    {
        $user = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $user);
        $this->tenant('leakage-two');
        $this->actingAs($user);
        $snapshot = $this->homeSnapshot();
        $this->postUpdate($snapshot)->assertOk();

        // Reach IdentifyTenant even though a real client cannot re-sign a changed memo.
        $snapshot['memo']['path'] = 'inbox/leakage-two';
        unset($snapshot['checksum']);
        $snapshot['checksum'] = Checksum::generate($snapshot);
        $this->postUpdate($snapshot)->assertNotFound();
    }

    public function test_ending_membership_blocks_the_open_component_and_the_page(): void
    {
        $user = User::factory()->nonOperator()->create();
        $membership = $this->addMember($this->tenant(), $user);
        $this->actingAs($user);
        $snapshot = $this->homeSnapshot();

        $membership->status = 'ended';
        $membership->ended_at = now();
        $membership->saveOrFail();

        $this->postUpdate($snapshot)->assertNotFound();
        $this->get('/inbox/injazedu')->assertNotFound();
        $this->get('/inbox')->assertForbidden();
    }

    public function test_a_suspended_tenant_is_hidden_and_grants_no_panel_access(): void
    {
        $user = User::factory()->nonOperator()->create();
        $tenant = $this->tenant('leakage-suspended');
        $this->assertSame('suspended', $tenant->status);
        $this->addMember($tenant, $user);

        $this->assertTrue($user->getTenants(Filament::getPanel('inbox'))->isEmpty());
        $this->assertFalse($user->canAccessTenant($tenant));
        $this->actingAs($user)->get('/inbox/leakage-suspended')->assertNotFound();
        $this->get('/inbox')->assertForbidden();
    }

    public function test_capabilities_follow_the_view_per_tenant_and_request(): void
    {
        $user = User::factory()->nonOperator()->create();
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

        $this->actingAs($user)->get('/inbox/injazedu')->assertOk();
        $this->assertNotContains('members.manage', $user->capabilitiesIn($first));
    }
}
