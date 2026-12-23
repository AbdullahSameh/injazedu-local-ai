<?php

namespace App\Policies;

/** PF-M3.1 T931 (X2): seen with telegram_groups.view, saved with telegram_groups.manage. */
class TelegramChatPolicy extends ScreenPolicy
{
    protected function see(): string
    {
        return 'telegram_groups.view';
    }

    protected function change(): ?string
    {
        return 'telegram_groups.manage';
    }
}
