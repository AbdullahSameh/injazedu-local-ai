<?php

namespace App\Policies;

/** PF-M3.1 T931 (X2): seen with incidents.view. Open, acknowledge, resolve and close are custom actions, each with its own permission. */
class ModerationIncidentPolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'incidents.view';
    }

}
