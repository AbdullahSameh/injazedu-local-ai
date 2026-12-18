<?php

namespace App\Filament\Inbox\Resources\Members;

use App\Models\TenantMembership;
use App\Services\MembershipService;
use Closure;
use DomainException;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\TextInput;
use Filament\Notifications\Notification;
use Illuminate\Validation\Rules\Password;
use SensitiveParameter;

final class MemberActions
{
    public static function addMember(): Action
    {
        return Action::make('addMember')
            ->label(__('Add member'))
            ->authorize(fn (): bool => MemberResource::canCreate())
            ->schema([
                TextInput::make('email')->label(__('Email'))->required()->email()->maxLength(255)
                    ->helperText(__('For an existing account, enter only the email and role.')),
                TextInput::make('name')->label(__('Name'))->maxLength(255)->extraInputAttributes(['dir' => 'auto']),
                TextInput::make('password')->label(__('Password'))->password()->autocomplete('new-password')
                    ->rule(Password::default())->same('passwordConfirmation'),
                TextInput::make('passwordConfirmation')->label(__('Confirm password'))->password()
                    ->autocomplete('new-password')->dehydrated(false),
                self::role(),
            ])
            ->action(fn (MembershipService $service, #[SensitiveParameter] array $data) => self::run(
                fn () => $service->addMember(Filament::getTenant(), Filament::auth()->user(),
                    $data['email'], $data['role'], $data['name'] ?? null, $data['password'] ?? null),
            ));
    }

    public static function changeRole(): Action
    {
        return Action::make('changeRole')
            ->label(__('Change role'))
            ->authorize('changeRole')
            ->schema([self::role()])
            ->action(fn (MembershipService $service, TenantMembership $record, array $data) => self::run(
                fn () => $service->changeRole(Filament::getTenant(), Filament::auth()->user(), $record, $data['role']),
            ));
    }

    public static function endMembership(): Action
    {
        return Action::make('endMembership')
            ->label(__('End membership'))
            ->authorize('endMembership')
            ->requiresConfirmation()
            ->action(fn (MembershipService $service, TenantMembership $record) => self::run(
                fn () => $service->end(Filament::getTenant(), Filament::auth()->user(), $record),
            ));
    }

    public static function makeOwner(): Action
    {
        return Action::make('makeOwner')
            ->label(__('Make owner'))
            ->authorize('makeOwner')
            ->requiresConfirmation()
            ->modalDescription(__('This member will become the owner and you will become an admin.'))
            ->action(fn (MembershipService $service, TenantMembership $record) => self::run(
                fn () => $service->transferOwnership(Filament::getTenant(), Filament::auth()->user(), $record),
            ));
    }

    private static function role(): Select
    {
        return Select::make('role')->label(__('Role'))->required()
            ->options(['admin' => __('Admin'), 'agent' => __('Agent')]);
    }

    private static function run(Closure $change): void
    {
        try {
            $change();
        } catch (DomainException $e) {
            Notification::make()->danger()->title($e->getMessage())->send();
        }
    }
}
