<?php

namespace App\Listeners;

use App\Support\Audit;
use Filament\Facades\Filament;
use Illuminate\Auth\Events\Failed;
use Illuminate\Auth\Events\Login;

final class RecordSignIn
{
    // Explicit registration in AppServiceProvider. Laravel auto-discovers handle* methods.
    public function record(Login|Failed $event): void
    {
        $panel = Filament::getCurrentPanel();
        if (! $panel || $event->guard !== $panel->getAuthGuard()) {
            return;
        }

        $user = $event->user;
        Audit::record(
            $event instanceof Login ? 'sign_in.succeeded' : 'sign_in.failed',
            null,
            $event instanceof Login ? $user : null,
            'user',
            $user ? 'user' : null,
            $user?->getKey(),
            ['panel' => $panel->getId()],
        );
    }
}
