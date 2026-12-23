<?php

namespace App\Filament\Resources\Users\Tables;

use App\Filament\Resources\Users\UserActions;
use App\Models\User;
use App\Services\AccountSecurityService;
use Filament\Actions\EditAction;
use Filament\Tables\Columns\IconColumn;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Table;

/**
 * Name · email · organisations · super admin · authenticator · locked · the moderator the account is linked to. An account
 * with no organisation and no mark is marked "Cannot sign in yet". No delete and no bulk action (`UserResource`).
 */
class UsersTable
{
    public static function configure(Table $table): Table
    {
        return $table
            ->columns([
                TextColumn::make('name')
                    ->label(__('Name'))
                    ->searchable()
                    ->extraAttributes(['dir' => 'auto']),
                TextColumn::make('email')
                    ->label(__('Email'))
                    ->searchable(),
                TextColumn::make('organisation_names')
                    ->label(__('Organisations'))
                    ->placeholder('—')
                    ->extraAttributes(['dir' => 'auto']),
                TextColumn::make('sign_in_state')
                    ->label(__('Sign-in'))
                    ->badge()
                    ->state(fn (User $record): ?string => ! $record->isSuperAdmin() && (int) $record->organisation_count === 0
                        ? __('Cannot sign in yet') : null)
                    ->color('warning')
                    ->placeholder('—'),
                IconColumn::make('is_super_admin')
                    ->label(__('Super admin'))
                    ->boolean()
                    ->sortable(),
                IconColumn::make('authenticator')
                    ->label(__('Authenticator'))
                    ->boolean()
                    ->state(fn (User $record): bool => app(AccountSecurityService::class)->hasAuthenticator($record)),
                IconColumn::make('locked')
                    ->label(__('Locked'))
                    ->boolean()
                    ->trueColor('danger')
                    ->falseColor('gray')
                    ->state(fn (User $record): bool => app(AccountSecurityService::class)->isLocked($record)),
                TextColumn::make('moderator.display_name')
                    ->label(__('Moderator'))
                    ->placeholder('—')
                    ->extraAttributes(['dir' => 'auto']),
                TextColumn::make('created_at')
                    ->label(__('Created at'))
                    ->dateTime()
                    ->sortable(),
            ])
            ->recordActions([
                EditAction::make(),
                UserActions::resetAuthenticator(),
                UserActions::unlock(),
            ])
            ->defaultSort('name');
    }
}
