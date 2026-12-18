<?php

namespace App\Services;

use App\Models\Tenant;
use App\Models\TenantRolePermission;
use App\Models\User;
use App\Support\Audit;
use Filament\Facades\Filament;
use Illuminate\Auth\Access\AuthorizationException;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Database\Query\JoinClause;
use Illuminate\Support\Facades\DB;

final class RolePermissionService
{
    /** @return list<string> P4 applies to both switches and resets. */
    public static function editableRoles(Tenant $tenant, User $actor): array
    {
        if (! in_array('role_permissions.manage', $actor->capabilitiesIn($tenant), true)) {
            return [];
        }

        // The Members resource's global scope follows the open panel. Bind this lookup
        // to the service's tenant explicitly, including when called outside the panel.
        $role = $actor->memberships()
            ->withoutGlobalScope(Filament::getPanel('inbox')->getTenancyScopeName())
            ->where('tenant_id', $tenant->id)->where('status', 'active')->value('role');

        return match ($role) {
            'owner' => ['admin', 'agent'],
            'admin' => ['agent'],
            default => [],
        };
    }

    public function set(Tenant $tenant, User $actor, string $role, string $capability, bool $granted): void
    {
        DB::transaction(function () use ($tenant, $actor, $role, $capability, $granted) {
            $row = $this->permissions($tenant, $actor, $role)
                ->where('tenant_role_permissions.capability_key', $capability)->first();
            if (! $row) {
                throw new AuthorizationException;
            }
            if ($row->granted === $granted) {
                return;
            }

            $this->update($row, $actor, $granted);
            Audit::record('role_permission.changed', $tenant->id, $actor, 'user', 'role_permission', $row->id, [
                'role' => $role, 'capability' => $capability, 'granted' => $granted,
            ]);
        });
    }

    public function resetToDefaults(Tenant $tenant, User $actor, string $role): void
    {
        DB::transaction(function () use ($tenant, $actor, $role) {
            $rows = $this->permissions($tenant, $actor, $role)->orderBy('tenant_role_permissions.id')->get();
            $changed = 0;
            foreach ($rows as $row) {
                if ($row->granted !== $row->default_granted) {
                    $this->update($row, $actor, $row->default_granted);
                    $changed++;
                }
            }

            Audit::record('role_permission.reset', $tenant->id, $actor, 'user', null, null, [
                'role' => $role, 'changed' => $changed,
            ]);
        });
    }

    /** @return Builder<TenantRolePermission> */
    private function permissions(Tenant $tenant, User $actor, string $role): Builder
    {
        if (! in_array($role, self::editableRoles($tenant, $actor), true)) {
            throw new AuthorizationException;
        }

        // P3: the catalogue has no agent pair for governance. ai_control can lock
        // the permission rows only, never the read-only catalogue joined to them.
        return $tenant->rolePermissions()->getQuery()
            ->select('tenant_role_permissions.*', 'pairs.default_granted')
            ->join('capability_roles as pairs', fn (JoinClause $join) => $join
                ->on('pairs.capability_key', 'tenant_role_permissions.capability_key')
                ->on('pairs.role', 'tenant_role_permissions.role'))
            ->where('tenant_role_permissions.role', $role)
            ->lock('for update of tenant_role_permissions');
    }

    private function update(TenantRolePermission $row, User $actor, bool $granted): void
    {
        $updated = TenantRolePermission::where('tenant_id', $row->tenant_id)->whereKey($row->id)->update([
            'granted' => $granted,
            'updated_by_user_id' => $actor->id,
            'updated_at' => now(),
        ]);
        if ($updated !== 1) {
            throw new AuthorizationException;
        }
    }
}
