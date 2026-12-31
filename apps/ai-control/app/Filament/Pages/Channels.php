<?php

namespace App\Filament\Pages;

use App\Filament\Pages\Concerns\ManagesChannels;
use App\Support\ChannelWarnings;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Pages\Page;
use Filament\Support\Icons\Heroicon;
use UnitEnum;

/**
 * Organisation › Channels (PF-M4b FR-1405…FR-1411, FR-1427, FR-1437, specs/022 contracts/channels-panel.md P1, A, C, R; CM-M2,
 * 023 P1): the numbers, WhatsApp accounts, access tokens and Meta apps of one organisation, on one page. Each number and each
 * account has a page of its own as well.
 */
class Channels extends Page
{
    use ManagesChannels;

    protected static ?int $navigationSort = 94;

    protected static ?string $slug = 'channels';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedChatBubbleLeftRight;

    protected string $view = 'filament.pages.channels';

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Organisation');
    }

    public static function getNavigationLabel(): string
    {
        return __('Channels');
    }

    /** 023 R4: how much needs somebody, on every page. */
    public static function getNavigationBadge(): ?string
    {
        return ((string) ChannelWarnings::count(self::organisation())) ?: null;
    }

    public static function getNavigationBadgeColor(): string
    {
        return 'danger';
    }

    public function getTitle(): string
    {
        return __('Channels');
    }

    protected function getViewData(): array
    {
        return [
            'overview' => $this->overview(),
            'warnings' => ChannelWarnings::of(self::organisation()),
            'button' => $this->button(...),
            'superAdmin' => self::person()->isSuperAdmin(),
        ];
    }

    protected function rowActions(): array
    {
        return [
            ...$this->metaAppActions(), ...$this->numberActions(), ...$this->accountActions(), ...$this->questionActions(),
            ...$this->suspensionActions(), ...$this->tokenActions(),
            $this->addAppAction(Action::make('add_own_app')->label(__('Add own app'))),
        ];
    }
}
