<?php

namespace App\Filament\Resources\Users;

use App\Models\User;
use App\Services\AccountSecurityService;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Notifications\Notification;

/** The two account repairs of P6, on the list and on the edit page. Both are for the super admin. */
final class UserActions
{
    public static function resetAuthenticator(): Action
    {
        return Action::make('reset_authenticator')
            ->label(__('Reset authenticator'))
            ->authorize('update')
            ->visible(fn (User $record, AccountSecurityService $service): bool => $service->hasAuthenticator($record))
            ->requiresConfirmation()
            ->modalDescription(__('The authenticator and its recovery codes are cleared. This person sets up a new one at the next sign-in that needs it.'))
            ->action(function (AccountSecurityService $service, User $record): void {
                $service->resetAuthenticator($record, Filament::auth()->user());
                Notification::make()->success()->title(__('Authenticator reset.'))->send();
            });
    }

    public static function unlock(): Action
    {
        return Action::make('unlock_sign_in')
            ->label(__('Unlock sign-in'))
            ->authorize('update')
            ->visible(fn (User $record, AccountSecurityService $service): bool => $service->isLocked($record))
            ->action(function (AccountSecurityService $service, User $record): void {
                $service->unlock($record->email, Filament::auth()->user());
                Notification::make()->success()->title(__('Sign-in unlocked.'))->send();
            });
    }
}
