<?php

namespace Tests\Support;

use App\Models\Capability;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\TenantRole;
use App\Models\TenantRoleCapability;
use App\Models\User;
use Filament\Facades\Filament;
use Tests\Feature\Concerns\UsesTenancyFixtures;

/**
 * Amended by PF-M3.1 (2026-12-20), FR-953, N6. Direct Livewire mounts need the same
 * panel and organisation as an HTTP request. Entry comes from membership or the mark.
 */
trait SignsIn
{
    use UsesTenancyFixtures;

    private function openPanel(User $user, Tenant $tenant): User
    {
        $this->actingAs($user);
        Filament::setCurrentPanel('admin');
        Filament::bootCurrentPanel();
        Filament::setTenant($tenant);

        return $user;
    }

    /** The Admin role in InjazEdu. */
    protected function signInAsModerator(): User
    {
        $user = User::factory()->create();
        $tenant = $this->tenant();
        $this->addMember($tenant, $user, 'admin');

        return $this->openPanel($user, $tenant);
    }

    protected function signInAsSuperAdmin(): User
    {
        $user = User::factory()->create();
        $user->forceFill(['is_super_admin' => true])->saveOrFail();

        return $this->openPanel($user, $this->tenant());
    }

    /**
     * A member of $tenant (InjazEdu by default) whose role holds exactly $permissions.
     *
     * @param  list<string>  $permissions
     */
    protected function signInWith(array $permissions, ?Tenant $tenant = null): User
    {
        $tenant ??= $this->tenant();
        $known = Capability::whereIn('key', $permissions)->pluck('key')->all();
        $unknown = array_diff($permissions, $known);
        $this->assertSame([], array_values($unknown), 'Unknown permissions: '.implode(', ', $unknown));

        $role = new TenantRole;
        $role->tenant_id = $tenant->getKey();
        $role->name = 'Test role '.bin2hex(random_bytes(4));
        $role->saveOrFail();
        foreach ($permissions as $key) {
            $grant = new TenantRoleCapability;
            $grant->tenant_id = $tenant->getKey();
            $grant->role_id = $role->getKey();
            $grant->capability_key = $key;
            $grant->saveOrFail();
        }

        $user = User::factory()->create();
        $membership = new TenantMembership;
        $membership->tenant_id = $tenant->getKey();
        $membership->user_id = $user->getKey();
        $membership->role_id = $role->getKey();
        // Filament's tenancy observer re-points a new membership at the current panel tenant.
        TenantMembership::withoutEvents(fn () => $membership->saveOrFail());

        return $this->openPanel($user, $tenant);
    }
}
