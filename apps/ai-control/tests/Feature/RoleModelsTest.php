<?php

namespace Tests\Feature;

use App\Models\Capability;
use App\Models\PlatformSecuritySettings;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\TenantRole;
use App\Models\TenantSecuritySettings;
use App\Models\User;
use Illuminate\Foundation\Testing\DatabaseTransactions;
use LogicException;
use Tests\Feature\Concerns\UsesTenancyFixtures;
use Tests\TestCase;

/**
 * PF-M3.1 T910: the models over revision 0016 (data-model §2-§10, D-PF-65, D-PF-69).
 * Amended by PF-M3.1 (2026-12-20), N6. The factory now defaults to an ordinary account.
 */
class RoleModelsTest extends TestCase
{
    use DatabaseTransactions;
    use UsesTenancyFixtures;

    public function test_a_role_is_never_deleted(): void
    {
        $role = TenantRole::where('tenant_id', $this->tenant()->id)->where('template', 'agent')->sole();
        $this->expectException(LogicException::class);
        $role->delete();
    }

    public function test_starting_roles_are_marked_and_a_custom_role_is_not(): void
    {
        $roles = $this->tenant()->roles()->whereNotNull('template')->pluck('name', 'template')->all();
        $this->assertSame(
            ['admin' => 'Admin', 'agent' => 'Agent', 'owner' => 'Owner', 'telegram_moderator' => 'Telegram moderator'],
            collect($roles)->sortKeys()->all(),
        );
        $custom = new TenantRole;
        $custom->tenant_id = $this->tenant()->id;
        $custom->name = 'Reviewer';
        $custom->saveOrFail();
        $this->assertFalse($custom->fresh()->isStarting());
        $this->assertTrue(TenantRole::where('template', 'admin')->first()->isStarting());
    }

    public function test_the_super_admin_mark_cannot_be_mass_assigned(): void
    {
        $user = User::create([
            'name' => 'Mass', 'email' => fake()->unique()->safeEmail(), 'password' => 'x',
            'is_super_admin' => true,
        ]);
        $this->assertFalse($user->fresh()->isSuperAdmin());
        $user->update(['is_super_admin' => true]);
        $this->assertFalse($user->fresh()->isSuperAdmin());
        $user->forceFill(['is_super_admin' => true])->saveOrFail();
        $this->assertTrue($user->fresh()->isSuperAdmin());
    }

    public function test_a_membership_reads_its_role_by_id_and_the_legacy_column_follows(): void
    {
        $member = $this->addMember($this->tenant(), User::factory()->create(), 'admin');
        $this->assertSame('Admin', TenantMembership::find($member->id)->tenantRole->name);
        $this->assertSame('admin', $member->role);
    }

    public function test_the_catalogue_relations_and_the_settings_rows(): void
    {
        $capability = Capability::find('incidents.view');
        $this->assertSame('Incidents', $capability->group_label);
        $this->assertSame('telegram_moderation', $capability->feature->key);
        $this->assertTrue($capability->feature->enabled);
        $this->assertNull(Capability::find('members.manage')->feature_key);

        $this->assertSame(1, $this->tenant()->securitySettings->effectiveMinLevel());
        $this->assertSame(2, $this->tenant('leakage-two')->securitySettings->effectiveMinLevel());
        $this->assertTrue(PlatformSecuritySettings::current()->app_enabled);
        $this->assertFalse(PlatformSecuritySettings::current()->email_code_enabled);
        $settings = new TenantSecuritySettings;
        $settings->platform_min_level = 2;
        $settings->own_min_level = 3;
        $this->assertSame(3, $settings->effectiveMinLevel());
        $this->assertInstanceOf(Tenant::class, $this->tenant()->roles()->first()->tenant);
    }
}
