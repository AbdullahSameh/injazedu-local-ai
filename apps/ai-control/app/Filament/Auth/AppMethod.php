<?php

namespace App\Filament\Auth;

use App\Models\User;
use App\Services\SignInSecurity;
use App\Services\SignInStamp;
use Filament\Auth\MultiFactor\App\Actions\DisableAppAuthenticationAction;
use Filament\Auth\MultiFactor\App\Actions\RegenerateAppAuthenticationRecoveryCodesAction;
use Filament\Auth\MultiFactor\App\Actions\SetUpAppAuthenticationAction;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Auth\MultiFactor\App\Contracts\HasAppAuthentication;
use Filament\Facades\Filament;
use Filament\Notifications\Notification;
use Filament\Schemas\Components\Actions;
use Filament\Schemas\Components\Text;
use Filament\Support\Exceptions\Halt;
use Illuminate\Contracts\Auth\Authenticatable;
use SensitiveParameter;

/**
 * Filament's authenticator, answering our settings (PF-M3.1 T954, D-PF-78, contract S5, S11, S14, F33). It is on for a
 * person only when `SignInSecurity` offers it. What is stored is judged by the secret itself: "Set up" is never
 * offered over an existing one, nothing is offered while the method is off, and removal is hidden and refused while the
 * person's level can be met only with it. A recovery code is accepted wherever the authenticator is.
 */
class AppMethod extends AppAuthentication
{
    public function isEnabled(Authenticatable $user): bool
    {
        return in_array(SignInSecurity::APP, app(SignInSecurity::class)->offered($user), true);
    }

    private function isSetUp(?Authenticatable $user): bool
    {
        return $user instanceof User && app(SignInSecurity::class)->hasAuthenticator($user);
    }

    private function methodIsOn(): bool
    {
        return app(SignInSecurity::class)->appEnabled();
    }

    /** True when the person's level can be met only with the authenticator. */
    private function isNeeded(?Authenticatable $user): bool
    {
        return $user instanceof User && app(SignInSecurity::class)->plan($user)['needs_authenticator'];
    }

    public function getActions(): array
    {
        $user = Filament::auth()->user();

        return [
            SetUpAppAuthenticationAction::make($this)
                ->visible(fn (): bool => $this->methodIsOn() && ! $this->isSetUp($user)),
            RegenerateAppAuthenticationRecoveryCodesAction::make($this)
                ->visible(fn (): bool => $this->methodIsOn() && $this->isSetUp($user) && $this->isRecoverable() && $this->canRegenerateRecoveryCodes()),
            DisableAppAuthenticationAction::make($this)
                ->visible(fn (): bool => $this->methodIsOn() && $this->isSetUp($user) && ! $this->isNeeded($user)),
        ];
    }

    public function getManagementSchemaComponents(): array
    {
        $user = Filament::auth()->user();

        return [
            Actions::make($this->getActions())
                ->label(__('filament-panels::auth/multi-factor/app/provider.management_schema.actions.label'))
                ->belowContent(__('filament-panels::auth/multi-factor/app/provider.management_schema.actions.below_content'))
                ->afterLabel(fn (): Text => $this->isSetUp($user)
                    ? Text::make(__('filament-panels::auth/multi-factor/app/provider.management_schema.actions.messages.enabled'))
                        ->badge()
                        ->color('success')
                    : Text::make(__('filament-panels::auth/multi-factor/app/provider.management_schema.actions.messages.disabled'))
                        ->badge()),
        ];
    }

    /**
     * Every save of the secret passes here, from the set-up and the removal actions, and from a forged call of either
     * (the action's visibility is checked on a call too, and this is the second check).
     */
    public function saveSecret(HasAppAuthentication $user, #[SensitiveParameter] ?string $secret): void
    {
        $security = app(SignInSecurity::class);
        $refusal = match (true) {
            $secret !== null && ! $security->appEnabled() => __('The authenticator is switched off.'),
            $secret !== null && $user instanceof User && $security->hasAuthenticator($user) => __('An authenticator is already set up.'),
            $secret === null && $user instanceof User && $this->isNeeded($user) => __('Your sign-in level needs the authenticator. You cannot remove it.'),
            default => null,
        };
        if ($refusal !== null) {
            Notification::make()->title($refusal)->danger()->send();

            throw new Halt;
        }

        parent::saveSecret($user, $secret);

        if ($secret !== null && $user instanceof User) {
            // The session has just passed a code of this authenticator, so it is signed in by it (D-PF-77).
            app(SignInStamp::class)->raise(request(), $user, SignInSecurity::APP);
        }
    }
}
