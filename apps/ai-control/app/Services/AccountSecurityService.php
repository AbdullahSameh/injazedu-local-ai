<?php

namespace App\Services;

use App\Models\AuditEvent;
use App\Models\User;
use App\Support\Audit;
use App\Support\SignInThrottle;
use Illuminate\Support\Facades\DB;

/**
 * What the commands `app:mfa-reset` and `app:sign-in-unlock` do, as one service, so the Users screen does the same thing
 * (PF-M3.1 T942, FR-916, P6). With no actor the event is the system's, as before. Nothing here returns or writes a
 * secret, a code or an email address into the audit row.
 */
final class AccountSecurityService
{
    /** Clear the authenticator and its recovery codes. The next sign-in asks for a new one where the level requires it. */
    public function resetAuthenticator(User $target, ?User $actor): ?AuditEvent
    {
        return DB::transaction(function () use ($target, $actor) {
            $user = User::whereKey($target->getKey())->lockForUpdate()->first();
            if (! $user) {
                return null;
            }

            $user->app_authentication_secret = null;
            $user->app_authentication_recovery_codes = null;
            $user->saveQuietly(); // A reset has its own event, distinct from mfa.disabled.

            return $this->record('mfa.reset', $user, $actor);
        });
    }

    /** Lift the sign-in limit for an email address. The address need not belong to an account. */
    public function unlock(string $email, ?User $actor): AuditEvent
    {
        $email = trim($email);
        $throttle = new SignInThrottle($email);

        return $throttle->synchronized(function () use ($email, $throttle, $actor) {
            $user = User::where('email', $email)->first();
            $throttle->clear();

            return $this->record('sign_in.unlocked', $user, $actor);
        });
    }

    public function isLocked(User $user): bool
    {
        return (new SignInThrottle($user->email))->locked();
    }

    public function hasAuthenticator(User $user): bool
    {
        return filled($user->getRawOriginal('app_authentication_secret'));
    }

    private function record(string $action, ?User $subject, ?User $actor): AuditEvent
    {
        return Audit::record(
            $action, null, $actor, $actor ? 'user' : 'system', $subject ? 'user' : null, $subject?->getKey(), [],
        );
    }
}
