<?php

namespace App\Filament\Pages;

use App\Filament\Pages\Concerns\ManagesMetaApps;
use App\Models\ChannelNumber;
use App\Models\MetaApp;
use App\Models\MetaAppAccess;
use App\Models\Tenant;
use App\Models\WhatsappConnection;
use App\Services\MetaAppService;
use App\Support\ChannelImpact;
use App\Support\ChannelsOverview;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\Select;
use Filament\Pages\Page;
use Illuminate\Support\Facades\Gate;
use Livewire\Attributes\Locked;

/**
 * One platform app (PF-M4b FR-1402, FR-1404; specs/022 contracts/channels-panel.md P3): its secrets, its addresses, and which
 * organisations use it. An organisation's own app is not found here.
 */
class MetaAppDetails extends Page
{
    use ManagesMetaApps;

    protected static bool $shouldRegisterNavigation = false;

    protected static ?string $slug = 'meta-apps/{app}';

    protected string $view = 'filament.pages.meta-app-details';

    #[Locked]
    public int $appId;

    private ?MetaApp $platformApp = null;

    public static function canAccess(): bool
    {
        return Gate::allows('platform');
    }

    /** Not the property's name, so Livewire does not assign "abc" to an int. */
    public function mount(string $app): void
    {
        abort_unless(ctype_digit($app) && strlen($app) < 10, 404);
        $this->appId = (int) $app;
        $this->platformApp();
    }

    public function getTitle(): string
    {
        return $this->platformApp()->name;
    }

    /** @return array<string, string> */
    public function getBreadcrumbs(): array
    {
        return [MetaApps::getUrl() => __('Meta apps'), $this->getTitle()];
    }

    protected function getViewData(): array
    {
        $overview = ChannelsOverview::ofPlatformApp($this->platformApp());

        return [
            'overview' => $overview,
            'card' => $overview->apps()[0],
            'organisations' => $this->organisations(),
            'button' => $this->button(...),
        ];
    }

    protected function rowActions(): array
    {
        return [
            ...$this->metaAppActions(),

            Action::make('give_app')
                ->label(__('Give to an organisation'))
                ->authorize('platform')
                ->schema(fn (): array => [
                    Select::make('organisation')->label(__('Organisation'))->required()->native(false)
                        ->options(Tenant::query()->where('status', 'active')
                            ->whereNotIn('id', MetaAppAccess::query()->where('app_id', $this->appId)->whereNull('ended_at')->select('tenant_id'))
                            ->orderBy('name')->pluck('name', 'id')->all()),
                ])
                ->action(fn (Action $action, array $data, MetaAppService $apps) => $this->attempt($action,
                    fn () => $apps->give(Filament::auth()->user(), $this->platformApp(), Tenant::query()->findOrFail((int) $data['organisation'])))),

            Action::make('withdraw_app')
                ->label(__('Withdraw'))
                ->color('danger')
                ->authorize('platform')
                ->requiresConfirmation()
                ->modalDescription(fn (array $arguments): string => __(':organisation can no longer use this app. Its accounts on it stop sending and receiving: :list', [
                    'organisation' => ($organisation = $this->organisationOf($arguments))->name,
                    'list' => ChannelImpact::ofApp($this->appId, $organisation->getKey()),
                ]))
                ->action(fn (Action $action, array $arguments, MetaAppService $apps) => $this->attempt($action,
                    fn () => $apps->withdraw(Filament::auth()->user(), $this->platformApp(), $this->organisationOf($arguments)))),
        ];
    }

    /** @return list<array{id: int, name: string, accounts: int, numbers: int}> */
    private function organisations(): array
    {
        $open = WhatsappConnection::query()->where('app_id', $this->appId)->whereNull('ended_at')->get(['tenant_id', 'whatsapp_account_id']);
        $numbers = ChannelNumber::query()->whereIn('whatsapp_account_id', $open->pluck('whatsapp_account_id'))
            ->where('status', '<>', 'disconnected')->get(['tenant_id'])->countBy('tenant_id');

        return MetaAppAccess::query()->where('app_id', $this->appId)->whereNull('ended_at')->with('tenant')->orderBy('id')->get()
            ->map(fn (MetaAppAccess $access): array => [
                'id' => $access->tenant_id,
                'name' => $access->tenant->name,
                'accounts' => $open->where('tenant_id', $access->tenant_id)->count(),
                'numbers' => $numbers[$access->tenant_id] ?? 0,
            ])->all();
    }

    private function organisationOf(array $arguments): Tenant
    {
        return Tenant::query()->findOrFail((int) ($arguments['organisation'] ?? 0));
    }

    private function platformApp(): MetaApp
    {
        return $this->platformApp ??= MetaApp::query()->whereNull('owner_tenant_id')->findOrFail($this->appId);
    }

    protected function appsOf(): ?Tenant
    {
        return null;
    }

    protected function forget(): void
    {
        $this->platformApp = null;
    }
}
