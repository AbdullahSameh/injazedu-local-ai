<?php

namespace App\Filament\Auth;

use App\Support\Audit;
use Filament\Auth\MultiFactor\Contracts\MultiFactorAuthenticationProvider;
use Filament\Auth\Pages\EditProfile;
use Filament\Facades\Filament;
use Filament\Forms\Components\TextInput;
use Filament\Panel;
use Filament\Schemas\Components\Component;
use Filament\Schemas\Components\Group;
use Filament\Schemas\Components\Section;
use Filament\Schemas\Components\Utilities\Get;
use Filament\Schemas\Schema;
use Illuminate\Contracts\Support\Htmlable;
use Illuminate\Database\Eloquent\Model;
use Illuminate\Support\Facades\DB;
use Illuminate\Validation\Rules\Password;
use SensitiveParameter;

/**
 * My sign-in security (PF-M3.1 T957, FR-945, EC-1, S14), Filament's profile page, for everyone: set up or remove an
 * authenticator (removal is hidden and refused while the person's level needs it), get new recovery codes, and change the
 * password by giving the current one. The name and the address are not edited here. A new password signs the other
 * browsers out, remembered ones included, and writes `password.changed`.
 */
class MySignInSecurity extends EditProfile
{
    protected static ?string $slug = 'my-sign-in-security';

    private ?string $newPassword = null;

    public static function getLabel(): string
    {
        return __('My sign-in security');
    }

    public static function getSlug(?Panel $panel = null): string
    {
        return 'my-sign-in-security';
    }

    public function getTitle(): string|Htmlable
    {
        return __('My sign-in security');
    }

    public function form(Schema $schema): Schema
    {
        return $schema->components([
            $this->getCurrentPasswordFormComponent(),
            $this->getPasswordFormComponent(),
            $this->getPasswordConfirmationFormComponent(),
        ]);
    }

    protected function getPasswordFormComponent(): Component
    {
        // The plain value: `handleRecordUpdate` hashes it once, and `logoutOtherDevices` needs it as typed.
        return TextInput::make('password')
            ->label(__('New password'))
            ->validationAttribute(__('new password'))
            ->password()
            ->revealable(filament()->arePasswordsRevealable())
            ->rule(Password::default())
            ->showAllValidationMessages()
            ->autocomplete('new-password')
            ->same('passwordConfirmation')
            ->live(debounce: 500);
    }

    protected function getCurrentPasswordFormComponent(): Component
    {
        return TextInput::make('currentPassword')
            ->label(__('Current password'))
            ->validationAttribute(__('current password'))
            ->belowContent(__('Needed to change your password. Other browsers are signed out afterwards.'))
            ->password()
            ->autocomplete('current-password')
            ->currentPassword(guard: Filament::getAuthGuard())
            ->revealable(filament()->arePasswordsRevealable())
            ->required(fn (Get $get): bool => filled($get('password')))
            ->dehydrated(false);
    }

    protected function getPasswordConfirmationFormComponent(): Component
    {
        return TextInput::make('passwordConfirmation')
            ->label(__('Confirm the new password'))
            ->validationAttribute(__('password confirmation'))
            ->password()
            ->autocomplete('new-password')
            ->revealable(filament()->arePasswordsRevealable())
            ->required(fn (Get $get): bool => filled($get('password')))
            ->dehydrated(false);
    }

    protected function fillForm(): void
    {
        $this->form->fill([]);
    }

    /** Keep the typed password out of `$data`: Filament would store its value as the session's hash, which is not ours. */
    protected function mutateFormDataBeforeSave(#[SensitiveParameter] array $data): array
    {
        $this->newPassword = filled($data['password'] ?? null) ? (string) $data['password'] : null;

        return [];
    }

    protected function handleRecordUpdate(Model $record, #[SensitiveParameter] array $data): Model
    {
        if ($this->newPassword === null) {
            return $record;
        }

        DB::transaction(function () use ($record): void {
            $record->password = $this->newPassword; // The model hashes it.
            $record->saveOrFail();
            Audit::record('password.changed', null, $record, 'user', 'user', $record->getKey(), []);
        });

        // Rehash for the session guard, which also signs out every other browser and keeps this one signed in.
        Filament::auth()->logoutOtherDevices($this->newPassword);
        $this->newPassword = null;

        return $record;
    }

    public function getMultiFactorAuthenticationContentComponent(): ?Component
    {
        if (! Filament::hasMultiFactorAuthentication()) {
            return null;
        }

        // Email codes have nothing to set up, so only the methods with something to manage are shown.
        $providers = collect(Filament::getMultiFactorAuthenticationProviders())
            ->filter(fn (MultiFactorAuthenticationProvider $provider): bool => $provider->getManagementSchemaComponents() !== []);

        return Section::make()
            ->label(__('filament-panels::auth/pages/edit-profile.multi_factor_authentication.label'))
            ->compact()
            ->divided()
            ->secondary()
            ->schema($providers
                ->map(fn (MultiFactorAuthenticationProvider $provider): Component => Group::make($provider->getManagementSchemaComponents())
                    ->statePath($provider->getId()))
                ->all());
    }
}
