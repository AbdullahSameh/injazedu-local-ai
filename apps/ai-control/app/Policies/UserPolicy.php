<?php

namespace App\Policies;

use App\Models\User;
use Illuminate\Database\Eloquent\Model;

/** PF-M3.1 T931 (X2, P1): a Platform screen. Only the super admin mark opens it, in any organisation. */
class UserPolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'platform';
    }

    protected function change(): ?string
    {
        return 'platform';
    }

}
