<?php

namespace App\Providers\Filament;

use App\Filament\Auth\Login;
use App\Http\Controllers\SwitchPanelLocale;
use App\Http\Middleware\AssertNoTenantDatabaseContext;
use App\Http\Middleware\AuthenticateInbox;
use App\Http\Middleware\RequireMultiFactorForPrivileged;
use App\Http\Middleware\SetPanelLocale;
use App\Http\Middleware\SetTenantDatabaseContext;
use App\Models\Tenant;
use App\Support\PanelLocale;
use Filament\Actions\Action;
use Filament\Auth\MultiFactor\App\AppAuthentication;
use Filament\Http\Middleware\AuthenticateSession;
use Filament\Http\Middleware\DisableBladeIconComponents;
use Filament\Http\Middleware\DispatchServingFilamentEvent;
use Filament\Panel;
use Filament\PanelProvider;
use Filament\Support\Colors\Color;
use Filament\Support\Icons\Heroicon;
use Illuminate\Cookie\Middleware\AddQueuedCookiesToResponse;
use Illuminate\Cookie\Middleware\EncryptCookies;
use Illuminate\Foundation\Http\Middleware\VerifyCsrfToken;
use Illuminate\Routing\Middleware\SubstituteBindings;
use Illuminate\Session\Middleware\StartSession;
use Illuminate\Support\Facades\Route;
use Illuminate\View\Middleware\ShareErrorsFromSession;

class InboxPanelProvider extends PanelProvider
{
    public function panel(Panel $panel): Panel
    {
        return $panel
            ->id('inbox')
            ->path('inbox')
            ->login(Login::class)
            ->multiFactorAuthentication([AppAuthentication::make()->recoverable()], isRequired: true)
            ->multiFactorAuthenticationRequiredMiddlewareName(RequireMultiFactorForPrivileged::class)
            // Replay only where Filament requires MFA. Setup, logout and login stay reachable.
            ->persistentMiddleware([RequireMultiFactorForPrivileged::class])
            ->tenant(Tenant::class, slugAttribute: 'slug')
            ->colors([
                'primary' => Color::Teal,
            ])
            ->discoverResources(in: app_path('Filament/Inbox/Resources'), for: 'App\Filament\Inbox\Resources')
            ->discoverPages(in: app_path('Filament/Inbox/Pages'), for: 'App\Filament\Inbox\Pages')
            // Check before membership lookups, including the login and tenant redirect routes.
            ->middleware([AssertNoTenantDatabaseContext::class], isPersistent: true)
            ->middleware([
                EncryptCookies::class,
                AddQueuedCookiesToResponse::class,
                StartSession::class,
                AuthenticateSession::class,
                ShareErrorsFromSession::class,
                VerifyCsrfToken::class,
                SubstituteBindings::class,
                DisableBladeIconComponents::class,
                DispatchServingFilamentEvent::class,
            ])
            ->middleware([SetPanelLocale::class], isPersistent: true)
            ->authMiddleware([AuthenticateInbox::class], isPersistent: true)
            ->tenantMiddleware([SetTenantDatabaseContext::class], isPersistent: true)
            ->authenticatedRoutes(function (): void {
                Route::post('/locale/{locale}', SwitchPanelLocale::class)
                    ->whereIn('locale', array_keys(PanelLocale::SUPPORTED))
                    ->name('locale');
            })
            ->userMenuItems([
                Action::make('locale')
                    ->label(fn (): string => PanelLocale::SUPPORTED[PanelLocale::other(app()->getLocale())])
                    ->icon(Heroicon::OutlinedLanguage)
                    ->url(fn (): string => route('filament.inbox.locale', [
                        'locale' => PanelLocale::other(app()->getLocale()),
                    ]))
                    ->postToUrl(),
            ]);
    }
}
