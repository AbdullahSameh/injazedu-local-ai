<?php

namespace App\Policies;

/** PF-M3.1 T942 (X2, P7): Permissions is a Platform screen with no action. The catalogue changes by migration only. */
class CapabilityPolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'platform';
    }
}
