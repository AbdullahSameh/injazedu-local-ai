<?php

namespace App\Filament\Auth;

use App\Services\SignInSecurity;
use Filament\Auth\MultiFactor\Contracts\MultiFactorAuthenticationProvider;
use Filament\Auth\MultiFactor\Pages\SetUpRequiredMultiFactorAuthentication;
use Filament\Facades\Filament;
use Filament\Schemas\Components\Component;
use Filament\Schemas\Components\Group;
use Filament\Schemas\Components\Section;

/**
 * The page a person reaches when their level needs an authenticator they have not set up (PF-M3.1 T954, D-PF-77,
 * contract S6). Filament's own page asks "is any method enabled?", which no longer means "is one required and missing?",
 * so this one asks `SignInSecurity`: it opens only for someone who must set one up, shows only the authenticator, and
 * lets them continue once it is saved. Set-up asks for the password again.
 */
class SetUpAuthenticator extends SetUpRequiredMultiFactorAuthentication
{
    public function mount(): void
    {
        if (! Filament::hasMultiFactorAuthentication() || ! $this->mustSetUp()) {
            redirect()->intended(Filament::getUrl());
        }
    }

    /** "Done" here means there is nothing left to set up. */
    public function isEnabled(): bool
    {
        return ! $this->mustSetUp();
    }

    private function mustSetUp(): bool
    {
        $user = Filament::auth()->user();

        return $user !== null && app(SignInSecurity::class)->mustSetUp($user);
    }

    public function getMultiFactorAuthenticationContentComponent(): Component
    {
        return Section::make()
            ->compact()
            ->divided()
            ->secondary()
            ->schema(collect(Filament::getMultiFactorAuthenticationProviders())
                ->filter(fn (MultiFactorAuthenticationProvider $provider): bool => $provider->getManagementSchemaComponents() !== [])
                ->map(fn (MultiFactorAuthenticationProvider $provider): Component => Group::make($provider->getManagementSchemaComponents())
                    ->statePath($provider->getId()))
                ->all());
    }
}
