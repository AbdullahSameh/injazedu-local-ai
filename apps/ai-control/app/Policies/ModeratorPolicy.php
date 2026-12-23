<?php

namespace App\Policies;

/** PF-M3.1 T931 (X2): seen with moderators.view, created and saved with moderators.manage. */
class ModeratorPolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'moderators.view';
    }

    protected function change(): ?string
    {
        return 'moderators.manage';
    }
}
