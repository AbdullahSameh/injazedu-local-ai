<?php

namespace App\Policies;

use App\Models\ModeratorGroupAssignment;
use App\Models\User;
use Illuminate\Database\Eloquent\Model;

/**
 * PF-M3.1 T931 (X2): the team rows are seen on a group's page or a moderator's page, and changed with
 * group_teams.manage from either. They are ended, never deleted.
 */
class ModeratorGroupAssignmentPolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'telegram_groups.view';
    }

    protected function change(): ?string
    {
        return 'group_teams.manage';
    }

    public function viewAny(User $user): bool
    {
        return $user->can('telegram_groups.view') || $user->can('moderators.view');
    }

    public function view(User $user, Model $record): bool
    {
        return $this->viewAny($user);
    }
}
