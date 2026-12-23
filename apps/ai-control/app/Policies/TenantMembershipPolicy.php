<?php

namespace App\Policies;

use App\Models\TenantMembership;
use App\Models\TenantRoleCapability;
use App\Models\User;
use Filament\Facades\Filament;

class TenantMembershipPolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'members.manage';
    }

    protected function change(): ?string
    {
        return 'members.manage';
    }

    public function changeRole(User $user, TenantMembership $member): bool
    {
        return $this->canManageMember($user, $member);
    }

    public function endMembership(User $user, TenantMembership $member): bool
    {
        return $this->canManageMember($user, $member);
    }

    /** The owner, or a super admin, may make another member the owner (FR-930, B4). */
    public function makeOwner(User $user, TenantMembership $member): bool
    {
        if (! $this->canManageMember($user, $member)) {
            return false;
        }

        return $user->isSuperAdmin()
            || ($member->user_id !== $user->id
                && $user->memberships()->where('tenant_id', $member->tenant_id)
                    ->where('status', 'active')
                    ->whereHas('tenantRole', fn ($role) => $role->where('template', 'owner'))->exists());
    }

    private function canManageMember(User $user, TenantMembership $member): bool
    {
        return $this->viewAny($user)
            && $member->tenant_id === Filament::getTenant()->getKey()
            && $member->status === 'active'
            && $member->tenantRole?->template !== 'owner'
            && $this->holdsEverythingIn($user, $member);
    }

    /** B3: changing or ending a membership needs every permission of that member's role. The service asks again. */
    private function holdsEverythingIn(User $user, TenantMembership $member): bool
    {
        $needed = TenantRoleCapability::where('tenant_id', $member->tenant_id)->where('role_id', $member->role_id)
            ->pluck('capability_key')->all();

        return ! array_diff($needed, $user->capabilitiesIn(Filament::getTenant()));
    }
}
