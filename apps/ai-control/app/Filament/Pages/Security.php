<?php

namespace App\Filament\Pages;

use App\Models\Tenant;
use App\Models\TenantSecuritySettings;
use App\Services\SignInRefused;
use App\Services\SignInSecurity;
use App\Services\SignInSettings;
use App\Support\Permission;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\Select;
use Filament\Notifications\Notification;
use Filament\Pages\Page;
use Filament\Schemas\Components\Callout;
use Filament\Schemas\Components\Section;
use Filament\Schemas\Components\Text;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use UnitEnum;

/**
 * Security, in an organisation (PF-M3.1 T956, FR-934, FR-944, S2): the platform's minimum for this organisation, its own
 * choice, and which applies now. The organisation can raise its own choice and lower it again, and never below the
 * platform's. It needs `security.manage`, and the service checks it again inside the transaction.
 */
class Security extends Page
{
    protected static ?int $navigationSort = 92;

    protected static ?string $slug = 'security';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedLockClosed;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::SecurityManage->value);
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Organisation');
    }

    public static function getNavigationLabel(): string
    {
        return __('Security');
    }

    public function getTitle(): string
    {
        return __('Security');
    }

    private function settings(): ?TenantSecuritySettings
    {
        $tenant = Filament::getTenant();

        return $tenant instanceof Tenant ? TenantSecuritySettings::query()->where('tenant_id', $tenant->getKey())->first() : null;
    }

    public function content(Schema $schema): Schema
    {
        return $schema->components([
            Callout::make(__('Members need an authenticator'))
                ->description(__('Email codes are switched off for the whole system, so everyone who must pass level 2 or 3 sets up an authenticator app first.'))
                ->warning()
                ->visible(fn (): bool => ! app(SignInSecurity::class)->emailCodeEnabled() && ($this->effective() ?? 1) >= 2),
            Section::make(__('Sign-in minimum'))
                ->description(__('Everyone in this organisation, whatever their role, signs in at least at the level that applies. The platform sets one choice and you may set your own; the stricter one applies.'))
                ->schema([
                    Text::make(fn (): string => __('Platform minimum: level :level', ['level' => $this->settings()?->platform_min_level ?? 2])),
                    Text::make(fn (): string => $this->settings()?->own_min_level
                        ? __('Our own choice: level :level', ['level' => $this->settings()->own_min_level])
                        : __('Our own choice: none')),
                    Text::make(fn (): string => __('Applies now: level :level', ['level' => $this->effective() ?? 2]))->badge()->color('primary'),
                ]),
        ]);
    }

    private function effective(): ?int
    {
        return $this->settings()?->effectiveMinLevel();
    }

    protected function getHeaderActions(): array
    {
        return [
            Action::make('set_own_minimum')
                ->label(__('Change our minimum'))
                ->authorize(Permission::SecurityManage->value)
                ->fillForm(fn (): array => ['level' => $this->settings()?->own_min_level])
                ->schema([
                    Select::make('level')->label(__('Our own minimum'))->native(false)
                        ->placeholder(__('No choice of our own'))
                        ->options([
                            1 => __('Level 1: password'),
                            2 => __('Level 2: password and email code'),
                            3 => __('Level 3: password and authenticator'),
                        ]),
                ])
                ->action(function (array $data, SignInSettings $settings): void {
                    try {
                        $level = filled($data['level'] ?? null) ? (int) $data['level'] : null;
                        $settings->setOwnMinimum(Filament::auth()->user(), Filament::getTenant(), $level);
                        Notification::make()->success()->title(__('Saved'))->send();
                    } catch (SignInRefused $e) {
                        Notification::make()->danger()->title($e->getMessage())->send();
                    }
                }),
        ];
    }
}
