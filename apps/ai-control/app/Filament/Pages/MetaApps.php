<?php

namespace App\Filament\Pages;

use App\Filament\Pages\Concerns\ManagesMetaApps;
use App\Models\MetaApp;
use App\Models\Tenant;
use App\Models\WhatsappAccount;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Pages\Page;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Concerns\InteractsWithTable;
use Filament\Tables\Contracts\HasTable;
use Filament\Tables\Table;
use Illuminate\Support\Facades\Gate;
use UnitEnum;

/**
 * Platform › Meta apps (PF-M4b FR-1402, FR-1406; specs/022 contracts/channels-panel.md P2): every app with its owner, and the
 * WhatsApp accounts of all organisations that wait for a super admin. An organisation's own app is managed on its Channels page.
 */
class MetaApps extends Page implements HasTable
{
    use InteractsWithTable;
    use ManagesMetaApps;

    private const WAITING_SHOWN = 100;

    protected static ?int $navigationSort = 104;

    protected static ?string $slug = 'meta-apps';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedSquares2x2;

    protected string $view = 'filament.pages.meta-apps';

    public static function canAccess(): bool
    {
        return Gate::allows('platform');
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Platform');
    }

    public static function getNavigationLabel(): string
    {
        return __('Meta apps');
    }

    public function getTitle(): string
    {
        return __('Meta apps');
    }

    public function table(Table $table): Table
    {
        return $table
            ->query(MetaApp::query()->with('owner')
                ->withCount(['access as organisations' => fn ($query) => $query->whereNull('ended_at')]))
            ->defaultSort('id')
            ->columns([
                TextColumn::make('name')->label(__('Name'))->searchable()->extraAttributes(['dir' => 'auto']),
                TextColumn::make('meta_app_id')->label(__('App ID'))->fontFamily('mono')->extraAttributes(['dir' => 'ltr']),
                TextColumn::make('owner_tenant_id')->label(__('Owner'))->extraAttributes(['dir' => 'auto'])
                    ->getStateUsing(fn (MetaApp $record): string => $record->owner?->name ?? __('the platform')),
                TextColumn::make('organisations')->label(__('Organisations')),
                TextColumn::make('enabled')->label(__('Status'))->badge()
                    ->formatStateUsing(fn (bool $state): string => $state ? __('On') : __('Off'))
                    ->color(fn (bool $state): string => $state ? 'success' : 'gray'),
            ])
            ->recordUrl(fn (MetaApp $record): string => $record->isPlatforms()
                ? MetaAppDetails::getUrl(['app' => $record->getKey()])
                : Channels::getUrl(tenant: $record->owner))
            ->emptyStateIcon(Heroicon::OutlinedSquares2x2)
            ->emptyStateHeading(__('No Meta app yet'));
    }

    protected function getHeaderActions(): array
    {
        return [$this->addAppAction(Action::make('add_platform_app')->label(__('Add app')))];
    }

    protected function rowActions(): array
    {
        return $this->confirmationActions();
    }

    protected function getViewData(): array
    {
        return [
            'waiting' => $waiting = WhatsappAccount::query()->whereNull('confirmed_at')->with('tenant')->orderBy('id')->limit(self::WAITING_SHOWN)->get(),
            // One organisation could add more than that, and hide the others'. So the page says that there are more.
            'waitingCount' => $waiting->count() < self::WAITING_SHOWN ? $waiting->count() : WhatsappAccount::query()->whereNull('confirmed_at')->count(),
            'button' => $this->button(...),
        ];
    }

    protected function appsOf(): ?Tenant
    {
        return null;
    }

    protected function forget(): void
    {
        $this->flushCachedTableRecords();
    }
}
