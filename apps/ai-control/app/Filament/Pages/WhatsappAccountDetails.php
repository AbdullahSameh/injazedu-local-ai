<?php

namespace App\Filament\Pages;

use App\Filament\Pages\Concerns\ManagesChannels;
use App\Models\WhatsappAccount;
use App\Support\Permission;
use Filament\Actions\Action;
use Filament\Pages\Page;
use Livewire\Attributes\Locked;

/**
 * One WhatsApp account (CM-M2 FR-1501…FR-1505, specs/023 contracts/channels-panel.md P3): what Meta says about it through each
 * app, Meta's list of its numbers, and its templates (R8). An account of another organisation is not found, like one that never was.
 */
class WhatsappAccountDetails extends Page
{
    use ManagesChannels;

    protected static bool $shouldRegisterNavigation = false;

    protected static ?string $slug = 'channels/accounts/{account}';

    protected string $view = 'filament.pages.whatsapp-account';

    private const TEMPLATES = 50;

    #[Locked]
    public int $accountId;

    #[Locked]
    public int $mostTemplates = self::TEMPLATES;

    public function mount(string $account): void
    {
        abort_unless(ctype_digit($account) && strlen($account) < 19, 404);
        $this->accountId = (int) $account;
        $this->shown();
    }

    public function getTitle(): string
    {
        return $this->shown()->name;
    }

    /** @return array<string, string> */
    public function getBreadcrumbs(): array
    {
        return [Channels::getUrl() => __('Channels'), $this->getTitle()];
    }

    protected function getViewData(): array
    {
        $account = $this->shown();
        $connections = $this->overview()->connections()->where('whatsapp_account_id', $account->getKey());
        $sending = $connections->firstWhere('for_sending', true);

        return [
            'overview' => $this->overview(),
            'account' => $account,
            'connections' => $connections,
            'sending' => $sending,
            'reading' => $sending === null ? null : $this->overview()->templatesReading($sending),
            'templates' => $this->overview()->templates($account, $this->mostTemplates),
            'listed' => $this->overview()->listedNumbers($account),
            'ours' => $this->overview()->numbers()->keyBy('external_id'),
            'button' => $this->button(...),
            'superAdmin' => self::person()->isSuperAdmin(),
        ];
    }

    protected function rowActions(): array
    {
        return [...$this->numberActions(), ...$this->accountActions(), ...$this->questionActions(), ...$this->suspensionActions(),
            Action::make('more_templates')->label(__('Show more'))->authorize(Permission::ChannelsManage->value)
                ->action(function (): void {
                    $this->mostTemplates += self::TEMPLATES;
                }),
        ];
    }

    private function shown(): WhatsappAccount
    {
        return $this->overview()->accounts()->get($this->accountId) ?? abort(404);
    }
}
