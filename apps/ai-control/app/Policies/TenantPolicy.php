<?php

namespace App\Policies;

/** PF-M3.1 T941 (X2, P1, P4): Organisations is a Platform screen. Nothing is ever deleted. */
class TenantPolicy extends ScreenPolicy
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
