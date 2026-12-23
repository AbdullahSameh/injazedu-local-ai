<?php

namespace App\Filament\Resources\Roles;

use App\Models\TenantRole;
use App\Services\RoleRefused;
use App\Services\RoleService;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Notifications\Notification;

/** Back to defaults and archive, on the list and on the edit page (X2). Both go through RoleService alone. */
final class RoleActions
{
    public static function reset(): Action
    {
        return Action::make('reset_role')
            ->label(__('Back to defaults'))
            ->authorize('reset')
            ->requiresConfirmation()
            ->modalDescription(__('The role gets exactly its starting permissions again.'))
            ->action(fn (RoleService $service, TenantRole $record) => self::run(
                fn () => $service->reset(Filament::getTenant(), Filament::auth()->user(), $record) !== null
                    ? __('The role is back to its defaults.')
                    : __('The role already holds its defaults.'),
            ));
    }

    public static function archive(): Action
    {
        return Action::make('archive_role')
            ->label(__('Archive'))
            ->color('danger')
            ->authorize('archive')
            ->requiresConfirmation()
            ->modalDescription(__('An archived role cannot be given to anyone. Memberships it had still show its name.'))
            ->action(fn (RoleService $service, TenantRole $record) => self::run(function () use ($service, $record): string {
                $service->archive(Filament::getTenant(), Filament::auth()->user(), $record);

                return __('Archived.');
            }));
    }

    /** @param  callable(): string  $change returns the message to show */
    private static function run(callable $change): void
    {
        try {
            Notification::make()->success()->title($change())->send();
        } catch (RoleRefused $e) {
            Notification::make()->danger()->title($e->getMessage())->send();
        }
    }
}
