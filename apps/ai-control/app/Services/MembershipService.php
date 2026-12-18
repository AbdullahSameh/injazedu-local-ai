<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\TenantMembership;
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
        string $role,
        ?string $name = null,
        #[SensitiveParameter] ?string $password = null,
    ): AuditEvent {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $email, $role, $name, $password) {
            $this->checkRole($role);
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
                    'is_panel_operator' => false,
                ]);
            }

            if ($tenant->memberships()->where('status', 'active')->where('user_id', $user->id)->exists()) {
                throw new DomainException(__('This account is already an active member.'));
            }

            $row = $this->insert($tenant, $user->id, $role, $actor);

            return $this->record('membership.created', $row, $actor, ['user_id' => $user->id, 'role' => $role]);
        });
    }

    public function changeRole(Tenant $tenant, User $actor, TenantMembership $member, string $role): AuditEvent
    {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $member, $role) {
            $this->checkRole($role);
            $old = $this->lockMember($tenant, $member);
            if ($old->role === $role) {
                throw new DomainException(__('Choose a different role.'));
            }
            $this->finish($old, $actor);
            $new = $this->insert($tenant, $old->user_id, $role, $actor);

            return $this->record('membership.role_changed', $new, $actor, [
                'user_id' => $old->user_id, 'from' => $old->role, 'to' => $role, 'ended_membership_id' => $old->id,
            ]);
        });
    }

    public function end(Tenant $tenant, User $actor, TenantMembership $member): AuditEvent
    {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $member) {
            $row = $this->lockMember($tenant, $member);
            $this->finish($row, $actor);

            return $this->record('membership.ended', $row, $actor, ['user_id' => $row->user_id, 'role' => $row->role]);
        });
    }

    /** Operator command only. The account need not have a membership yet (FR-804). */
    public function nameOwner(Tenant $tenant, User $user, bool $transfer = false): AuditEvent
    {
        return $this->transaction($tenant, null, function () use ($tenant, $user, $transfer) {
            $owner = $this->lockOwner($tenant);
            if ($owner && ! $transfer) {
                throw new DomainException(__('An owner already exists. Use --transfer to replace the owner.'));
            }
            if ($owner?->user_id === $user->id) {
                throw new DomainException(__('This account is already the owner.'));
            }

            $member = $tenant->memberships()->where('status', 'active')
                ->where('user_id', $user->id)->lockForUpdate()->first();

            return $this->replaceOwner($tenant, $owner, $user->id, $member, null);
        });
    }

    public function transferOwnership(Tenant $tenant, User $actor, TenantMembership $member): AuditEvent
    {
        return $this->transaction($tenant, $actor, function () use ($tenant, $actor, $member) {
            $owner = $this->lockOwner($tenant);
            if (! $owner || $owner->user_id !== $actor->id) {
                throw new DomainException(__('Only the owner can transfer ownership.'));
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

        $new = $this->insert($tenant, $userId, 'owner', $actor);
        if (! $owner) {
            return $this->record('ownership.named', $new, null, ['user_id' => $userId]);
        }
        $this->insert($tenant, $owner->user_id, 'admin', $actor);

        return $this->record('ownership.transferred', $new, $actor, [
            'from_user_id' => $owner->user_id, 'to_user_id' => $userId,
        ]);
    }

    private function lockOwner(Tenant $tenant): ?TenantMembership
    {
        return $tenant->memberships()->where('status', 'active')->where('role', 'owner')->lockForUpdate()->first();
    }

    /** Re-read by tenant and id so a stale or foreign record never supplies the role or user. */
    private function lockMember(Tenant $tenant, TenantMembership $member): TenantMembership
    {
        $row = $tenant->memberships()->whereKey($member->getKey())->where('status', 'active')->lockForUpdate()->first();
        if (! $row || $row->role === 'owner') {
            throw new DomainException(__('Choose an active member other than the owner.'));
        }

        return $row;
    }

    private function checkRole(string $role): void
    {
        if (! in_array($role, ['admin', 'agent'], true)) {
            throw new DomainException(__('The role must be admin or agent.'));
        }
    }

    private function finish(TenantMembership $row, ?User $actor): void
    {
        $row->status = 'ended';
        $row->ended_at = now();
        $row->ended_by_user_id = $actor?->id;
        $row->saveOrFail();
    }

    private function insert(Tenant $tenant, int $userId, string $role, ?User $actor): TenantMembership
    {
        $row = new TenantMembership;
        $row->tenant()->associate($tenant);
        $row->user_id = $userId;
        $row->role = $role;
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
                if ($actor && ! in_array('members.manage', $actor->capabilitiesIn($tenant), true)) {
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
