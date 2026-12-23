<?php

namespace App\Policies;

use App\Models\ModelProfile;
use Illuminate\Database\Eloquent\Model;

/** PF-M3.1 T931 (X2, P1): a Platform screen. Only the super admin mark opens it, in any organisation. */
class ModelProfilePolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'platform';
    }

    protected function change(): ?string
    {
        return 'platform';
    }

    // The panel deletes a model profile today, so a super admin still can.
    public function delete(\App\Models\User $user, Model $record): bool
    {
        return $user->can('platform');
    }

    public function deleteAny(\App\Models\User $user): bool
    {
        return $user->can('platform');
    }
}
