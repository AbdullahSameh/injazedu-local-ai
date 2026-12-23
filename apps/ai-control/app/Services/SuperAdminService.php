<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\User;
use App\Support\Audit;
use DomainException;
use Illuminate\Support\Facades\DB;

/**
 * The only place that writes the super admin mark (PF-M3.1 T940, D-PF-74, FR-910…FR-912, P1, P2). The mark is not
 * mass-assignable, so no form can give it. Taking it away locks every marked account first, so two people cannot
 * withdraw each other's mark at once and leave none.
 */
final class SuperAdminService
{
    public function give(User $target, ?User $actor): AuditEvent
    {
        return DB::transaction(function () use ($target, $actor) {
            $row = User::whereKey($target->getKey())->lockForUpdate()->firstOrFail();
            if ($row->isSuperAdmin()) {
                throw new DomainException(__('This account is already a super admin.'));
            }
            $row->forceFill(['is_super_admin' => true])->saveOrFail();

            return $this->record('super_admin.given', $row, $actor);
        });
    }

    public function withdraw(User $target, ?User $actor): AuditEvent
    {
        return DB::transaction(function () use ($target, $actor) {
            if ($actor && $actor->is($target)) {
                throw new DomainException(__('You cannot withdraw your own super admin mark.'));
            }
            // Every marked account, in one order. A second withdrawal waits here and then sees only what is left.
            $marked = User::where('is_super_admin', true)->orderBy('id')->lockForUpdate()->get();
            $row = $marked->firstWhere('id', $target->getKey());
            if (! $row) {
                throw new DomainException(__('This account is not a super admin.'));
            }
            if ($marked->count() === 1) {
                throw new DomainException(__('The last super admin mark cannot be withdrawn.'));
            }
            $row->forceFill(['is_super_admin' => false])->saveOrFail();

            return $this->record('super_admin.removed', $row, $actor);
        });
    }

    private function record(string $action, User $subject, ?User $actor): AuditEvent
    {
        return Audit::record($action, null, $actor, $actor ? 'user' : 'system', 'user', $subject->getKey(), []);
    }
}
