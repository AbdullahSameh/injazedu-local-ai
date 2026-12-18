<?php

namespace App\Observers;

use App\Models\User;
use App\Support\Audit;

final class UserMultiFactorObserver
{
    public function updated(User $user): void
    {
        $column = 'app_authentication_secret';
        $wasEnabled = $user->getRawOriginal($column) !== null;
        $enabled = isset($user->getAttributes()[$column]);
        if ($wasEnabled === $enabled) {
            return;
        }

        Audit::record($enabled ? 'mfa.enrolled' : 'mfa.disabled', null, $user, 'user', 'user', $user->getKey(), []);
    }
}
