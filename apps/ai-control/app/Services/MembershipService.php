<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantMembership;
use App\Models\TenantRole;
use App\Models\TenantRoleCapability;
use App\Models\User;
use App\Support\Audit;
use Closure;
use DomainException;
use Illuminate\Database\UniqueConstraintViolationException;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;
use LogicException;
use SensitiveParameter;

final class MembershipService
{
    /** Only the break-glass command passes a null actor. It cannot create an account. */
    public function addMember(
        Tenant $tenant,
        ?User $actor,
        string $email,
        int|string $role,
        ?string $name = null,
        #[SensitiveParameter] ?string $password = null,
    ): AuditEvent {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $email, $role, $name, $password) {
            $roleRow = $this->assignableRole($tenant, $actor, $role);
            $user = User::where('email', $email)->first();
            if (! $user) {
                if (! $actor) {
                    throw new DomainException(__('Unknown account.'));
                }
                if (blank($name) || blank($password)) {
                    throw new DomainException(__('A new account requires a name and password.'));
                }
                $user = User::create([
                    'name' => $name,
                    'email' => $email,
                    'password' => Hash::make($password),
                ]);
                app(AccountAudit::class)->created($user, $actor);
            }

            if ($tenant->memberships()->where('status', 'active')->where('user_id', $user->id)->exists()) {
                throw new DomainException(__('This account is already an active member.'));
            }

            $row = $this->insert($tenant, $user->id, $roleRow, $actor);

            return $this->record('membership.created', $row, $actor, ['user_id' => $user->id, 'role_id' => $roleRow->id]);
        });
    }

    public function changeRole(Tenant $tenant, User $actor, TenantMembership $member, int|string $role): AuditEvent
    {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $member, $role) {
            $roleRow = $this->assignableRole($tenant, $actor, $role);
            $old = $this->lockMember($tenant, $member, $actor);
            if ($old->role_id === $roleRow->id) {
                throw new DomainException(__('Choose a different role.'));
            }
            $this->finish($old, $actor);
            $new = $this->insert($tenant, $old->user_id, $roleRow, $actor);

            return $this->record('membership.role_changed', $new, $actor, [
                'user_id' => $old->user_id, 'from_role_id' => $old->role_id, 'to_role_id' => $roleRow->id,
                'ended_membership_id' => $old->id,
            ]);
        });
    }

    public function end(Tenant $tenant, User $actor, TenantMembership $member): AuditEvent
    {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $member) {
            $row = $this->lockMember($tenant, $member, $actor);
            $this->finish($row, $actor);

            return $this->record('membership.ended', $row, $actor, ['user_id' => $row->user_id, 'role_id' => $row->role_id]);
        });
    }

    /**
     * The break-glass command (no actor) or a super admin names the owner. The account need not have a membership yet
     * (FR-804, FR-930). A super admin names only the first owner; replacing one goes through a transfer.
     */
    public function nameOwner(Tenant $tenant, User $user, bool $transfer = false, ?User $actor = null): AuditEvent
    {
        return $this->transaction($tenant, $actor, function () use ($tenant, $user, $transfer, $actor) {
            if ($actor && ! $actor->isSuperAdmin()) {
                throw new DomainException(__('Only a super admin can name an owner.'));
            }
            if ($actor && $transfer) {
                throw new DomainException(__('A super admin names the first owner. To replace the owner, transfer ownership.'));
            }
            $owner = $this->lockOwner($tenant);
            if ($owner && ! $transfer) {
                throw new DomainException(__('An owner already exists. Use --transfer to replace the owner.'));
            }
            if ($owner?->user_id === $user->id) {
                throw new DomainException(__('This account is already the owner.'));
            }

            $member = $tenant->memberships()->where('status', 'active')
                ->where('user_id', $user->id)->lockForUpdate()->first();

            return $this->replaceOwner($tenant, $owner, $user->id, $member, $actor);
        });
    }

    /** The owner, or a super admin (FR-930, B4), replaces the owner. The old owner becomes an Admin. */
    public function transferOwnership(Tenant $tenant, User $actor, TenantMembership $member): AuditEvent
    {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $member) {
            $owner = $this->lockOwner($tenant);
            if (! $owner || ($owner->user_id !== $actor->id && ! $actor->isSuperAdmin())) {
                throw new DomainException(__('Only the owner or a super admin can transfer ownership.'));
            }
            $target = $this->lockMember($tenant, $member);

            return $this->replaceOwner($tenant, $owner, $target->user_id, $target, $actor);
        });
    }

    private function replaceOwner(
        Tenant $tenant,
        ?TenantMembership $owner,
        int $userId,
        ?TenantMembership $target,
        ?User $actor,
    ): AuditEvent {
        // Free both partial unique indexes before inserting either replacement.
        if ($owner) {
            $this->finish($owner, $actor);
        }
        if ($target) {
            $this->finish($target, $actor);
        }

        $new = $this->insert($tenant, $userId, $this->startingRole($tenant, 'owner'), $actor);
        if (! $owner) {
            return $this->record('ownership.named', $new, $actor, ['user_id' => $userId]);
        }
        $this->insert($tenant, $owner->user_id, $this->startingRole($tenant, 'admin'), $actor);

        return $this->record('ownership.transferred', $new, $actor, [
            'from_user_id' => $owner->user_id, 'to_user_id' => $userId,
        ]);
    }

    private function lockOwner(Tenant $tenant): ?TenantMembership
    {
        return $tenant->memberships()->where('status', 'active')
            ->where('role_id', $this->startingRole($tenant, 'owner')->id)->lockForUpdate()->first();
    }

    /**
     * Re-read by tenant and id so a stale or foreign record never supplies the role or user. When someone is changing or
     * ending the membership, they must hold everything in that member's role (B3, FR-927).
     */
    private function lockMember(Tenant $tenant, TenantMembership $member, ?User $actor = null): TenantMembership
    {
        $row = $tenant->memberships()->whereKey($member->getKey())->where('status', 'active')->lockForUpdate()->first();
        if (! $row || $row->role_id === $this->startingRole($tenant, 'owner')->id) {
            throw new DomainException(__('Choose an active member other than the owner.'));
        }
        if ($actor && ! $this->holdsAll($actor, $tenant, $row->role_id)) {
            throw new DomainException(__('You cannot manage a member whose role holds permissions you do not hold.'));
        }

        return $row;
    }

    /**
     * The role to give: an id from a screen, or the name of a starting role from a command. It must be one of the
     * organisation's active roles, other than the Owner, which is named or transferred and never assigned (R2).
     * The row is locked for share, so an archive that is running waits, and an archived role is not found (D-PF-73).
     * Someone assigning must hold everything in it (B2).
     */
    private function assignableRole(Tenant $tenant, ?User $actor, int|string $role): TenantRole
    {
        $query = TenantRole::withoutGlobalScopes()->where('tenant_id', $tenant->getKey())->whereNull('archived_at')
            ->where(fn ($q) => $q->whereNull('template')->orWhere('template', '!=', 'owner'));
        if (is_string($role)) {
            if (! in_array($role, ['admin', 'agent', 'telegram_moderator'], true)) {
                throw new DomainException(__('The role must be admin, agent or telegram_moderator.'));
            }
            $query->where('template', $role);
        } else {
            $query->whereKey($role);
        }
        $row = $query->sharedLock()->first();
        if (! $row) {
            throw new DomainException(__('Choose one of the organisation\'s active roles.'));
        }
        if ($actor && ! $this->holdsAll($actor, $tenant, $row->id)) {
            throw new DomainException(__('You cannot give a role that holds permissions you do not hold.'));
        }

        return $row;
    }

    /** Whether the actor holds, right now, every permission the role holds. */
    private function holdsAll(User $actor, Tenant $tenant, int $roleId): bool
    {
        $needed = TenantRoleCapability::where('tenant_id', $tenant->getKey())->where('role_id', $roleId)
            ->pluck('capability_key')->all();

        return ! array_diff($needed, $actor->capabilitiesNow($tenant));
    }

    /** One of the organisation's four starting roles, by its template. */
    private function startingRole(Tenant $tenant, string $template): TenantRole
    {
        return TenantRole::withoutGlobalScopes()->where('tenant_id', $tenant->getKey())->where('template', $template)->firstOrFail();
    }

    private function finish(TenantMembership $row, ?User $actor): void
    {
        $row->status = 'ended';
        $row->ended_at = now();
        $row->ended_by_user_id = $actor?->id;
        $row->saveOrFail();
    }

    /** The legacy `role` column is filled by the database from `role_id` (D-PF-66); it is never set here. */
    private function insert(Tenant $tenant, int $userId, TenantRole $role, ?User $actor): TenantMembership
    {
        $row = new TenantMembership;
        $row->tenant()->associate($tenant);
        $row->user_id = $userId;
        $row->role_id = $role->id;
        $row->status = 'active';
        $row->created_by_user_id = $actor?->id;
        $row->saveOrFail();
        // Filament's tenancy observer associates the current panel tenant on create. Refuse silently
        // re-pointed rows; the transaction rolls back.
        if ($row->tenant_id !== $tenant->getKey()) {
            throw new LogicException('Membership tenant mismatch.');
        }

        return $row;
    }

    private function record(string $action, TenantMembership $row, ?User $actor, array $metadata): AuditEvent
    {
        return Audit::record($action, $row->tenant_id, $actor, $actor ? 'user' : 'system', 'membership', $row->id, $metadata);
    }

    private function transaction(Tenant $tenant, ?User $actor, Closure $change): AuditEvent
    {
        try {
            return DB::transaction(function () use ($tenant, $actor, $change) {
                if ($actor && ! in_array('members.manage', $actor->capabilitiesNow($tenant), true)) {
                    throw new DomainException(__('You cannot manage members here.'));
                }

                return $change();
            });
        } catch (UniqueConstraintViolationException) {
            // PostgreSQL must roll back the failed statement before the caller can continue.
            throw new DomainException(__('The account or membership changed. Refresh and try again.'));
        }
    }
}
