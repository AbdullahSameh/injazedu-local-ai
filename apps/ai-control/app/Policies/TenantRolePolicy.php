<?php

namespace App\Policies;

use App\Models\TenantRole;
use App\Models\User;
use App\Services\RoleService;
use Filament\Facades\Filament;
use Illuminate\Database\Eloquent\Model;

/**
 * PF-M3.1 T947 (X2): the Roles screen is seen and changed with `role_permissions.manage`. A role's page opens for
 * everyone with that permission, so the owner's and the Admin's own role can be read. Reset and archive are offered
 * only where RoleService would allow them, and RoleService refuses what is forged (R2, R5, R6, R8).
 */
class TenantRolePolicy extends ScreenPolicy
{
    public function __construct(private readonly RoleService $roles) {}

    protected function see(): string
    {
        return 'role_permissions.manage';
    }

    protected function change(): ?string
    {
        return 'role_permissions.manage';
    }

    public function view(User $user, Model $record): bool
    {
        return $this->inThisOrganisation($record) && parent::view($user, $record);
    }

    public function update(User $user, Model $record): bool
    {
        return $this->inThisOrganisation($record) && parent::update($user, $record);
    }

    public function reset(User $user, TenantRole $role): bool
    {
        return $role->isStarting() && $this->mayChange($user, $role);
    }

    public function archive(User $user, TenantRole $role): bool
    {
        return ! $role->isStarting() && $this->mayChange($user, $role);
    }

    private function mayChange(User $user, TenantRole $role): bool
    {
        return $this->update($user, $role) && $this->roles->blocker(Filament::getTenant(), $user, $role) === null;
    }

    private function inThisOrganisation(Model $role): bool
    {
        return $role->tenant_id === Filament::getTenant()?->getKey();
    }
}
