<?php

namespace Tests\Feature;

use App\Filament\Inbox\Pages\RolePermissions;
use App\Models\AuditEvent;
use App\Models\TenantRolePermission;
use App\Models\User;
use App\Services\RolePermissionService;
use Filament\Facades\Filament;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use Livewire\Livewire;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

class RolePermissionsPageTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    private function openAs(string $role): User
    {
        $user = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $user, $role);
        $this->actingAs($user);
        Filament::setCurrentPanel('inbox');
        Filament::bootCurrentPanel();
        Filament::setTenant($this->tenant());

        return $user;
    }

    public function test_owner_sees_grantable_pairs_and_defaults_in_catalogue_order(): void
    {
        $probe = $this->probeKey();
        $this->openAs('owner');
        $this->get('/inbox/injazedu/role-permissions')->assertOk();
        Livewire::test(RolePermissions::class)
            ->assertSeeHtmlInOrder([
                'Defaults',
                'Manage members and roles', "setPermission('admin', 'members.manage', false)",
                'Admin — Granted', 'Agent — Not available',
                'Manage role permissions', "setPermission('admin', 'role_permissions.manage', false)",
                'Admin — Granted', 'Agent — Not available',
                'Test probe', "setPermission('admin', '{$probe}', false)", "setPermission('agent', '{$probe}', true)",
                'Admin — Granted', 'Agent — Not granted',
            ])
            ->assertDontSeeHtml(["setPermission('agent', 'members.manage'", "setPermission('agent', 'role_permissions.manage'",
                "setPermission('owner'", "resetToDefaults('owner'"])
            ->assertSeeHtml(["resetToDefaults('admin')", "resetToDefaults('agent')"])
            ->call('setPermission', 'admin', 'members.manage', false)
            ->assertSeeHtmlInOrder(["setPermission('admin', 'members.manage', true)", 'Admin — Granted'])
            ->call('resetToDefaults', 'admin')
            ->assertSeeHtml("setPermission('admin', 'members.manage', false)");
    }

    public function test_admin_can_only_switch_and_reset_agents_even_when_owner_elsewhere(): void
    {
        $probe = $this->probeKey();
        $admin = $this->openAs('admin');
        $this->addMember($this->tenant('leakage-two'), $admin, 'owner');
        $this->get('/inbox/injazedu/role-permissions')->assertOk();
        Livewire::test(RolePermissions::class)
            ->assertDontSeeHtml(["setPermission('admin'", "resetToDefaults('admin')"])
            ->assertSeeHtmlInOrder(['Manage members and roles', 'Granted', 'Not available', 'Admin — Granted'])
            ->assertSeeHtml(["setPermission('agent', '{$probe}', true)", "resetToDefaults('agent')"])
            ->call('setPermission', 'agent', $probe, true)
            ->assertSeeHtml("setPermission('agent', '{$probe}', false)")
            ->call('resetToDefaults', 'agent')
            ->assertSeeHtml("setPermission('agent', '{$probe}', true)");

        Livewire::test(RolePermissions::class)->call('setPermission', 'admin', $probe, false)->assertForbidden();
        Livewire::test(RolePermissions::class)->call('resetToDefaults', 'admin')->assertForbidden();
    }

    public function test_arabic_page_translates_the_catalogue_and_keeps_the_test_probe_in_english(): void
    {
        $this->probeKey();
        $this->openAs('owner');
        $this->withCookie('panel_locale', 'ar')->get('/inbox/injazedu/role-permissions')
            ->assertOk()
            ->assertSee('إدارة الأعضاء والأدوار')
            ->assertSee('إدارة صلاحيات الأدوار')
            ->assertSee('استعادة القيم الافتراضية')
            ->assertSee('Test probe');
    }

    public function test_revoked_admin_and_agent_are_forbidden_on_get_and_both_direct_actions(): void
    {
        $probe = $this->probeKey();
        $this->openAs('admin');
        $owner = User::factory()->create();
        $this->addMember($this->tenant(), $owner, 'owner');
        $agent = User::factory()->nonOperator()->create();
        $this->addMember($this->tenant(), $agent);
        $set = Livewire::test(RolePermissions::class);
        $reset = Livewire::test(RolePermissions::class);

        app(RolePermissionService::class)->set($this->tenant(), $owner, 'admin', 'role_permissions.manage', false);
        $before = AuditEvent::count();
        $set->call('setPermission', 'agent', $probe, true)->assertForbidden();
        $reset->call('resetToDefaults', 'agent')->assertForbidden();
        $this->get('/inbox/injazedu/role-permissions')->assertForbidden();

        $this->actingAs($owner);
        $set = Livewire::test(RolePermissions::class);
        $reset = Livewire::test(RolePermissions::class);
        $this->actingAs($agent);
        $set->call('setPermission', 'agent', $probe, true)->assertForbidden();
        $reset->call('resetToDefaults', 'agent')->assertForbidden();
        $this->get('/inbox/injazedu/role-permissions')->assertForbidden();
        $this->assertSame($before, AuditEvent::count());
    }

    public function test_forged_foreign_id_owner_and_governance_calls_are_refused_without_writes(): void
    {
        $owner = $this->openAs('owner');
        $other = $this->tenant('leakage-two');
        $this->addMember($other, $owner, 'owner');
        $id = $other->rolePermissions()->where('role', 'agent')->where('capability_key', $this->probeKey())->sole()->id;
        $before = TenantRolePermission::orderBy('id')->get()->toArray();
        $events = AuditEvent::count();

        // The action accepts a catalogue key only, even for an owner of both tenants.
        Livewire::test(RolePermissions::class)->call('setPermission', 'agent', (string) $id, true)->assertForbidden();
        Livewire::test(RolePermissions::class)->call('setPermission', 'agent', 'members.manage', true)->assertForbidden();
        Livewire::test(RolePermissions::class)->call('setPermission', 'owner', 'members.manage', false)->assertForbidden();
        Livewire::test(RolePermissions::class)->call('resetToDefaults', 'owner')->assertForbidden();

        $this->assertSame($before, TenantRolePermission::orderBy('id')->get()->toArray());
        $this->assertSame($events, AuditEvent::count());
    }
}
