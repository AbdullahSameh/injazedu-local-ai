<?php

namespace App\Providers\Filament;

use App\Filament\Auth\AppMethod;
use App\Filament\Auth\EmailCodeMethod;
use App\Filament\Auth\Login;
use App\Filament\Auth\MySignInSecurity;
use App\Filament\Auth\SetUpAuthenticator;
use App\Http\Controllers\DownloadAttachment;
use App\Http\Controllers\DownloadSentFile;
use App\Http\Controllers\InboxNews;
use App\Http\Controllers\RedirectOldAddress;
use App\Http\Controllers\SwitchPanelLocale;
use App\Http\Middleware\AssertNoTenantDatabaseContext;
use App\Http\Middleware\AuthenticatePanel;
use App\Http\Middleware\RecordOrganisationOpened;
use App\Http\Middleware\RequireSignInLevel;
use App\Http\Middleware\SetPanelLocale;
use App\Http\Middleware\SetTenantDatabaseContext;
use App\Models\Tenant;
use App\Support\InitialsAvatar;
use App\Support\PanelLocale;
use Filament\Actions\Action;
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

class AdminPanelProvider extends PanelProvider
{
    public function panel(Panel $panel): Panel
    {
        return $panel
            ->default()
            ->id('admin')
            ->path('admin')
            ->login(Login::class)
            // PF-M3.1 T957 (EC-1, S14): the panel's profile page, open to everyone, is the person's own sign-in security.
            ->profile(MySignInSecurity::class)
            // PF-M3.1 T953/T954 (D-PF-75, D-PF-78): both methods stay registered, the authenticator first, and each one
            // asks `SignInSecurity` whether it is offered, so a switch needs no restart. Filament fixes its routes at start-up,
            // so the set-up route exists, and `RequireSignInLevel` decides who may pass (replacing PF-M3's privileged-only rule).
            ->multiFactorAuthentication(
                [AppMethod::make()->recoverable(), EmailCodeMethod::make()],
                setUpRequiredAction: SetUpAuthenticator::class,
                isRequired: true,
            )
            ->multiFactorAuthenticationRequiredMiddlewareName(RequireSignInLevel::class)
            // Replay on every update where Filament requires it. Setup, logout and login stay reachable.
            ->persistentMiddleware([RequireSignInLevel::class])
            ->tenant(Tenant::class, slugAttribute: 'slug')
            ->searchableTenantMenu()
            // PF-M3.1 T931: a model without a policy method is an error, never a silent yes (D-PF-71).
            ->strictAuthorization()
            ->colors([
                'primary' => Color::Amber,
            ])
            // CM-M3 (specs/024 contracts/inbox-page.md N1): no page of the panel asks another server.
            ->defaultAvatarProvider(InitialsAvatar::class)
            ->discoverResources(in: app_path('Filament/Resources'), for: 'App\Filament\Resources')
            ->discoverPages(in: app_path('Filament/Pages'), for: 'App\Filament\Pages')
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
            // Persistent, so Livewire's update requests (sorting, filters, actions, polling)
            // render in the page's language too (`tg-panel-bilingual-plan.md` §1).
            ->middleware([
                SetPanelLocale::class,
            ], isPersistent: true)
            ->authMiddleware([AuthenticatePanel::class], isPersistent: true)
            ->tenantMiddleware([SetTenantDatabaseContext::class, RecordOrganisationOpened::class], isPersistent: true)
            ->routes(function (): void {
                foreach (RedirectOldAddress::SCREENS as $screen) {
                    Route::get("{$screen}/{rest?}", RedirectOldAddress::class)
                        ->where('rest', '.*')->name("legacy.{$screen}");
                }
            })
            ->authenticatedRoutes(function (): void {
                Route::post('/locale/{locale}', SwitchPanelLocale::class)
                    ->whereIn('locale', array_keys(PanelLocale::SUPPORTED))
                    ->name('locale');
            })
            // Files of customers (PF-M4a; `MessageAttachmentPolicy` says who) and of replies (CM-M3, specs/024 contracts/files.md R1).
            ->authenticatedTenantRoutes(function (): void {
                Route::get('/attachments/{attachment}', DownloadAttachment::class)
                    ->where('attachment', '[0-9]{1,18}')
                    ->name('attachments.download');
                Route::get('/sent-files/{reply}', DownloadSentFile::class)
                    ->where('reply', '[0-9]{1,18}')
                    ->name('sent-files.download');
                // CM-M3 (specs/024 contracts/news-and-load.md Q). A POST, so nothing of it is in an address or a log.
                Route::post('/inbox/news', InboxNews::class)->name('inbox.news');
            })
            // Offers the language not in use, named in its own script; posted like Filament's
            // own logout item.
            ->userMenuItems([
                Action::make('locale')
                    ->label(fn (): string => PanelLocale::SUPPORTED[PanelLocale::other(app()->getLocale())])
                    ->icon(Heroicon::OutlinedLanguage)
                    ->url(fn (): string => route('filament.admin.locale', [
                        'locale' => PanelLocale::other(app()->getLocale()),
                    ]))
                    ->postToUrl(),
            ]);
    }
}
