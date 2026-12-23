<?php

namespace App\Filament\Resources\Organisations;

use App\Models\Tenant;
use App\Services\OrganisationRefused;
use App\Services\OrganisationService;
use App\Services\SignInRefused;
use App\Services\SignInSecurity;
use App\Services\SignInSettings;
use Filament\Actions\Action;
use Filament\Forms\Components\Select;
use Filament\Facades\Filament;
use Filament\Notifications\Notification;

/** Suspend and reactivate, on the list and on the edit page. Both are for the super admin (X2, P4). */
final class OrganisationActions
{
    public static function suspend(): Action
    {
        return Action::make('suspend')
            ->label(__('Suspend'))
            ->color('danger')
            ->authorize('update')
            ->visible(fn (Tenant $record): bool => $record->status === 'active')
            ->requiresConfirmation()
            ->modalHeading(fn (Tenant $record): string => __('Suspend :name?', ['name' => $record->name]))
            ->modalDescription(fn (Tenant $record, OrganisationService $service): string => __(
                ':count active members will be refused on their next request. Nothing is deleted, and you can reactivate it.',
                ['count' => $service->activeMembers($record)],
            ))
            ->action(fn (OrganisationService $service, Tenant $record) => self::run(
                fn () => $service->suspend(Filament::auth()->user(), $record), __('Suspended.'),
            ));
    }

    /** The platform's choice of sign-in minimum for this organisation (FR-913, FR-934). It never goes below level 1. */
    public static function platformMinimum(): Action
    {
        return Action::make('set_platform_minimum')
            ->label(__('Platform sign-in minimum'))
            ->authorize('update')
            ->modalDescription(fn (): ?string => app(SignInSecurity::class)->emailCodeEnabled()
                ? null
                : __('Email codes are off, so members of an organisation at level 2 or 3 need an authenticator.'))
            ->fillForm(fn (Tenant $record): array => ['level' => (int) ($record->platform_min_level ?? 2)])
            ->schema([
                Select::make('level')->label(__('Level'))->required()->native(false)->options([
                    1 => __('Level 1: password'),
                    2 => __('Level 2: password and email code'),
                    3 => __('Level 3: password and authenticator'),
                ]),
            ])
            ->action(fn (array $data, SignInSettings $settings, Tenant $record) => self::run(
                fn () => $settings->setPlatformMinimum(Filament::auth()->user(), $record, (int) $data['level']), __('Saved'),
            ));
    }

    public static function reactivate(): Action
    {
        return Action::make('reactivate')
            ->label(__('Reactivate'))
            ->authorize('update')
            ->visible(fn (Tenant $record): bool => $record->status === 'suspended')
            ->requiresConfirmation()
            ->action(fn (OrganisationService $service, Tenant $record) => self::run(
                fn () => $service->reactivate(Filament::auth()->user(), $record), __('Reactivated.'),
            ));
    }

    private static function run(callable $change, string $done): void
    {
        try {
            $change();
            Notification::make()->success()->title($done)->send();
        } catch (OrganisationRefused|SignInRefused $e) {
            Notification::make()->danger()->title($e->getMessage())->send();
        }
    }
}
