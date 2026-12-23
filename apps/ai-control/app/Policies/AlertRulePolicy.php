<?php

namespace App\Policies;

/** PF-M3.1 T931 (X2): seen with alert_rules.view, created and edited with alert_rules.manage. There is no delete. */
class AlertRulePolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'alert_rules.view';
    }

    protected function change(): ?string
    {
        return 'alert_rules.manage';
    }
}
