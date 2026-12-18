<?php

namespace App\Policies;

use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\User;
use Filament\Facades\Filament;

class TenantMembershipPolicy
{
    public function viewAny(User $user): bool
    {
        $tenant = Filament::getTenant();

        return $tenant instanceof Tenant && in_array('members.manage', $user->capabilitiesIn($tenant), true);
    }

    public function create(User $user): bool
    {
        return $this->viewAny($user);
    }

    public function changeRole(User $user, TenantMembership $member): bool
    {
        return $this->canManageMember($user, $member);
    }

    public function endMembership(User $user, TenantMembership $member): bool
    {
        return $this->canManageMember($user, $member);
    }

    public function makeOwner(User $user, TenantMembership $member): bool
    {
        return $this->canManageMember($user, $member)
            && $member->user_id !== $user->id
            && $user->memberships()->where('tenant_id', $member->tenant_id)
                ->where('status', 'active')->where('role', 'owner')->exists();
    }

    private function canManageMember(User $user, TenantMembership $member): bool
    {
        return $this->viewAny($user)
            && $member->tenant_id === Filament::getTenant()->getKey()
            && $member->status === 'active'
            && $member->role !== 'owner';
    }
}
