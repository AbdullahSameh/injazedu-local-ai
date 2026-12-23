<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantRole;
use App\Models\TenantRoleCapability;
use App\Models\User;
use App\Support\Audit;
use Closure;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Support\Facades\DB;

/**
 * Create, change, reset and archive an organisation's roles (PF-M3.1 T947, D-PF-73; FR-923…FR-929; R1–R8, R10). Every
 * rule is checked here, whatever the form showed, so a forged request meets the same refusals as the screen.
 *
 * The role row is locked for update, then the actor's permissions are read again inside the transaction, so two people
 * editing one role are each checked against what is true when their turn comes. A role being assigned is locked for share
 * by `MembershipService`, so "archived while being assigned" settles the same way.
 *
 * The rules read a role's template and ids, never its name (N4). "Owner" means the active owner membership, found
 * through the owner template.
 */
final class RoleService
{
    /** The starting roles' names, the only ones a custom role may not take (R3). */
    private const STARTING_NAMES = ['Owner', 'Admin', 'Agent', 'Telegram moderator'];

    /** @param  list<string>  $keys the permissions the new role holds */
    public function create(Tenant $tenant, User $actor, string $name, array $keys): AuditEvent
    {
        return $this->transaction($tenant, $actor, function (array $held) use ($tenant, $actor, $name, $keys) {
            $name = $this->checkName($tenant, trim($name), null);
            $keys = $this->checkKeys($keys);
            $this->checkHeld($held, $keys);
            $this->checkManagement($actor, $tenant, $keys);

            $role = new TenantRole;
            $role->tenant_id = $tenant->getKey();
            $role->name = $name;
            $role->created_by_user_id = $actor->getKey();
            $role->saveOrFail();
            $this->grant($role, $keys, $actor);

            return $this->record('role.created', $role, $actor, ['added' => $keys]);
        });
    }

    /**
     * @param  list<string>  $keys the permissions the role holds afterwards
     * @return AuditEvent|null null when nothing changed
     */
    public function change(Tenant $tenant, User $actor, TenantRole $role, string $name, array $keys): ?AuditEvent
    {
        return $this->transaction($tenant, $actor, function (array $held) use ($tenant, $actor, $role, $name, $keys) {
            $row = $this->lockEditable($tenant, $actor, $role);
            $current = $this->keysOf($row);
            $keys = $this->checkKeys($keys);
            $name = trim($name);
            if ($row->isStarting()) {
                if ($name !== $row->name) {
                    throw new RoleRefused(__('A starting role keeps its name.'), 'name');
                }
            } else {
                $name = $this->checkName($tenant, $name, $row);
            }
            $added = array_values(array_diff($keys, $current));
            $removed = array_values(array_diff($current, $keys));
            $renamed = $name !== $row->name;
            $this->checkHeld($held, [...$added, ...$removed]);
            $this->checkManagement($actor, $tenant, [...$added, ...$removed]);
            if (! $added && ! $removed && ! $renamed) {
                return null;
            }

            $this->withdraw($row, $removed);
            $this->grant($row, $added, $actor);
            if ($renamed) {
                $row->name = $name;
                $row->saveOrFail();
            }

            return $this->record('role.changed', $row, $actor, ['added' => $added, 'removed' => $removed, 'renamed' => $renamed]);
        });
    }

    /**
     * "Back to defaults" (R7): a starting role gets exactly its default permissions, under R4–R6.
     *
     * @return AuditEvent|null null when it already holds exactly them
     */
    public function reset(Tenant $tenant, User $actor, TenantRole $role): ?AuditEvent
    {
        return $this->transaction($tenant, $actor, function (array $held) use ($tenant, $actor, $role) {
            $row = $this->lockEditable($tenant, $actor, $role);
            if (! $row->isStarting()) {
                throw new RoleRefused(__('Only a starting role has defaults.'));
            }
            $current = $this->keysOf($row);
            $defaults = DB::table('capability_roles')->where('role', $row->template)->where('default_granted', true)
                ->orderBy('capability_key')->pluck('capability_key')->all();
            $added = array_values(array_diff($defaults, $current));
            $removed = array_values(array_diff($current, $defaults));
            $this->checkHeld($held, [...$added, ...$removed]);
            $this->checkManagement($actor, $tenant, [...$added, ...$removed]);
            if (! $added && ! $removed) {
                return null;
            }

            $this->withdraw($row, $removed);
            $this->grant($row, $added, $actor);

            return $this->record('role.reset', $row, $actor, ['added' => $added, 'removed' => $removed]);
        });
    }

    public function archive(Tenant $tenant, User $actor, TenantRole $role): AuditEvent
    {
        return $this->transaction($tenant, $actor, function (array $held) use ($tenant, $actor, $role) {
            $row = $this->lockEditable($tenant, $actor, $role);
            if ($row->isStarting()) {
                throw new RoleRefused(__('A starting role cannot be archived.'));
            }
            $members = $row->memberships()->where('status', 'active')->count();
            if ($members > 0) {
                throw new RoleRefused(__('This role has :count active members. Move them to another role before archiving it.', ['count' => $members]));
            }

            $row->archived_at = now();
            $row->saveOrFail();

            return $this->record('role.archived', $row, $actor, []);
        });
    }

    /**
     * Why this person may not change, reset or archive this role, or null when they may (R2, R5, R6). The panel asks it to
     * decide what to show, and `lockEditable()` asks it again inside the transaction, so the screen and a forged
     * request meet the same answer.
     */
    public function blocker(Tenant $tenant, User $actor, TenantRole $role): ?string
    {
        if ($role->isArchived()) {
            return __('An archived role cannot be changed.');
        }
        if ($role->template === 'owner') {
            return __('The Owner role always holds every permission and cannot be changed.');
        }
        if (! $actor->isSuperAdmin() && $this->holdsRole($tenant, $actor, $role)) {
            return __('You cannot change the role you hold.');
        }
        if (! $this->handsOutManagement($tenant, $actor) && array_intersect($this->keysOf($role), $this->managementKeys())) {
            return __('Only the owner or a super admin can change a management permission, or a role that holds one.');
        }

        return null;
    }

    /** R5: the owner and a super admin may put a management permission in a role and take one out. */
    public function handsOutManagement(Tenant $tenant, User $actor): bool
    {
        return $actor->isSuperAdmin() || $this->isOwner($tenant, $actor);
    }

    /** @return list<string> the permissions only the owner or a super admin may hand out */
    public function managementKeys(): array
    {
        return DB::table('capabilities')->where('is_governance', true)->pluck('key')->all();
    }

    /** The role, locked for update, found only in this organisation (R10), and one the actor may change. */
    private function lockEditable(Tenant $tenant, User $actor, TenantRole $role): TenantRole
    {
        $row = TenantRole::withoutGlobalScopes()->where('tenant_id', $tenant->getKey())->whereKey($role->getKey())->lockForUpdate()->first();
        if (! $row) {
            throw new RoleRefused(__('This role does not exist.'));
        }
        if ($reason = $this->blocker($tenant, $actor, $row)) {
            throw new RoleRefused($reason);
        }

        return $row;
    }

    /**
     * R4: the actor may add or remove only what they hold. A super admin holds everything.
     *
     * @param  list<string>  $held
     * @param  list<string>  $changed
     */
    private function checkHeld(array $held, array $changed): void
    {
        $missing = array_values(array_diff(array_unique($changed), $held));
        if ($missing) {
            throw new RoleRefused(__('You cannot give or take away a permission you do not hold.'), 'permissions');
        }
    }

    /**
     * R5: only the owner or a super admin adds or removes a management permission.
     *
     * @param  list<string>  $changed  what this change adds or removes
     */
    private function checkManagement(User $actor, Tenant $tenant, array $changed): void
    {
        if (! $this->handsOutManagement($tenant, $actor) && array_intersect($changed, $this->managementKeys())) {
            throw new RoleRefused(__('Only the owner or a super admin can change a management permission, or a role that holds one.'), 'permissions');
        }
    }

    /**
     * R3: 1–60 characters, not a starting role's name in either language, and unique among the active roles,
     * ignoring case.
     */
    private function checkName(Tenant $tenant, string $name, ?TenantRole $own): string
    {
        $length = mb_strlen($name);
        if ($length < 1 || $length > 60) {
            throw new RoleRefused(__('The name must be 1 to 60 characters.'), 'name');
        }
        $starting = [];
        foreach (self::STARTING_NAMES as $english) {
            $starting[] = mb_strtolower($english);
            $starting[] = mb_strtolower(__($english, [], 'ar'));
        }
        if (in_array(mb_strtolower($name), $starting, true)) {
            throw new RoleRefused(__('This name belongs to a starting role.'), 'name');
        }
        $taken = TenantRole::withoutGlobalScopes()->where('tenant_id', $tenant->getKey())->whereNull('archived_at')
            ->whereRaw('lower(name) = ?', [mb_strtolower($name)])
            ->when($own, fn ($query) => $query->whereKeyNot($own->getKey()))->exists();
        if ($taken) {
            throw new RoleRefused(__('Another active role already has this name.'), 'name');
        }

        return $name;
    }

    /**
     * Every key must be a registered permission. The Owner has no rows, and nothing here adds one (data-model §6).
     *
     * @param  list<string>  $keys
     * @return list<string>
     */
    private function checkKeys(array $keys): array
    {
        $keys = array_values(array_unique($keys));
        $known = DB::table('capabilities')->whereIn('key', $keys)->pluck('key')->all();
        if (array_diff($keys, $known)) {
            throw new RoleRefused(__('Choose permissions from the list.'), 'permissions');
        }
        sort($keys);

        return $keys;
    }

    /** @return list<string> */
    private function keysOf(TenantRole $role): array
    {
        $keys = TenantRoleCapability::where('tenant_id', $role->tenant_id)->where('role_id', $role->getKey())
            ->pluck('capability_key')->all();
        sort($keys);

        return $keys;
    }

    /** @param  list<string>  $keys */
    private function grant(TenantRole $role, array $keys, User $actor): void
    {
        foreach ($keys as $key) {
            TenantRoleCapability::forceCreate([
                'tenant_id' => $role->tenant_id,
                'role_id' => $role->getKey(),
                'capability_key' => $key,
                'granted_by_user_id' => $actor->getKey(),
            ]);
        }
    }

    /** @param  list<string>  $keys */
    private function withdraw(TenantRole $role, array $keys): void
    {
        if ($keys) {
            TenantRoleCapability::where('tenant_id', $role->tenant_id)->where('role_id', $role->getKey())
                ->whereIn('capability_key', $keys)->delete();
        }
    }

    private function holdsRole(Tenant $tenant, User $actor, TenantRole $role): bool
    {
        return $tenant->memberships()->where('status', 'active')->where('user_id', $actor->getKey())
            ->where('role_id', $role->getKey())->exists();
    }

    private function isOwner(Tenant $tenant, User $actor): bool
    {
        return $tenant->memberships()->where('status', 'active')->where('user_id', $actor->getKey())
            ->whereHas('tenantRole', fn ($role) => $role->where('template', 'owner'))->exists();
    }

    private function record(string $action, TenantRole $role, User $actor, array $metadata): AuditEvent
    {
        return Audit::record($action, $role->tenant_id, $actor, 'user', 'role', $role->getKey(), $metadata);
    }

    /**
     * One transaction, started by someone who holds `role_permissions.manage` now. The callback gets everything the
     * actor holds now.
     *
     * @param  Closure(list<string>): AuditEvent|null  $change
     */
    private function transaction(Tenant $tenant, User $actor, Closure $change): ?AuditEvent
    {
        try {
            return DB::transaction(function () use ($tenant, $actor, $change) {
                $held = $actor->capabilitiesNow($tenant);
                if (! in_array('role_permissions.manage', $held, true)) {
                    throw new RoleRefused(__('You cannot manage roles here.'));
                }

                return $change($held);
            });
        } catch (UniqueConstraintViolationException) {
            // PostgreSQL has rolled back the failed statement; the name was taken in the meantime.
            throw new RoleRefused(__('Another active role already has this name.'), 'name');
        }
    }
}
