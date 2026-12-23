<?php

namespace App\Filament\Resources\Users\Schemas;

use App\Models\User;
use Filament\Forms\Components\TextInput;
use Filament\Forms\Components\Toggle;
use Filament\Schemas\Components\Utilities\Get;
use Filament\Schemas\Schema;
use Illuminate\Support\Facades\Auth;
use Illuminate\Validation\Rules\Password;
use SensitiveParameter;

/**
 * Name, email, password and the super admin switch. The password follows Filament's own profile page: blank on edit keeps
 * the current one, a confirmation appears once it is typed, and `User`'s `hashed` cast stores the hash. The switch is
 * never saved with the record: the page hands it to `SuperAdminService`, which holds the rules of P2.
 */
class UserForm
{
    public static function configure(Schema $schema): Schema
    {
        return $schema
            ->components([
                TextInput::make('name')
                    ->label(__('Name'))
                    ->required()
                    ->maxLength(255)
                    ->extraInputAttributes(['dir' => 'auto']),
                TextInput::make('email')
                    ->label(__('Email'))
                    ->email()
                    ->required()
                    ->maxLength(255)
                    ->unique(ignoreRecord: true),
                TextInput::make('password')
                    ->label(__('Password'))
                    ->password()
                    ->revealable()
                    ->autocomplete('new-password')
                    ->required(fn (string $operation): bool => $operation === 'create')
                    ->rule(Password::default())
                    ->dehydrated(fn (#[SensitiveParameter] ?string $state): bool => filled($state))
                    ->live(debounce: 500)
                    ->same('passwordConfirmation')
                    ->helperText(
                        fn (string $operation): ?string => $operation === 'edit'
                            ? __('Leave blank to keep the current password.')
                            : null
                    ),
                TextInput::make('passwordConfirmation')
                    ->label(__('Confirm password'))
                    ->password()
                    ->revealable()
                    ->autocomplete('new-password')
                    ->required()
                    ->visible(fn (Get $get): bool => filled($get('password')))
                    ->dehydrated(false),
                // Disabled on your own account: nobody withdraws their own mark (P2).
                Toggle::make('is_super_admin')
                    ->label(__('Super admin'))
                    ->default(false)
                    ->dehydrated(false)
                    ->disabled(fn (?User $record): bool => $record !== null && $record->is(Auth::user()))
                    ->helperText(__('A super admin controls every organisation and the Platform screens. Your own mark cannot be withdrawn, and the last one cannot be withdrawn by anyone.')),
            ]);
    }
}
