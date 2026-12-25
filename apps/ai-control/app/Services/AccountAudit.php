<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\User;
use App\Support\Audit;

/**
 * The events of an account's creation and of a changed name or email (PF-M3.2 T1028, D-PF-94; contracts/audit-history.md E).
 * Every route that writes an account calls this inside its own transaction, so a refused save leaves neither the change nor
 * the event. The event says which of the two changed, and never a value. The command has no actor.
 */
final class AccountAudit
{
    public function created(User $user, ?User $actor): AuditEvent
    {
        return $this->record('user.created', $user, $actor, []);
    }

    /**
     * @param  array{name: string, email: string}  $before  the account's values before the save
     * @return AuditEvent|null null when neither changed
     */
    public function updated(User $user, ?User $actor, array $before): ?AuditEvent
    {
        $changed = ['name' => $user->name !== $before['name'], 'email' => $user->email !== $before['email']];

        return in_array(true, $changed, true) ? $this->record('user.updated', $user, $actor, $changed) : null;
    }

    /** @param array<string, bool> $metadata */
    private function record(string $action, User $user, ?User $actor, array $metadata): AuditEvent
    {
        return Audit::record($action, null, $actor, $actor ? 'user' : 'system', 'user', $user->getKey(), $metadata);
    }
}
