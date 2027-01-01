<?php

namespace App\Filament\Pages;

use App\Models\Tenant;
use App\Models\User;
use App\Support\InboxList;
use App\Support\InboxPulse;
use App\Support\Permission;
use BackedEnum;
use Filament\Facades\Filament;
use Filament\Pages\Page;
use Filament\Support\Enums\Width;
use Filament\Support\Icons\Heroicon;
use Illuminate\Contracts\Support\Htmlable;
use Livewire\Attributes\Locked;
use Livewire\Attributes\Url;
use UnitEnum;

/**
 * The inbox of an organisation (CM-M3 FR-1601…FR-1607, FR-1610; specs/024 contracts/inbox-page.md P, F, M and news-and-load.md J): the list, and beside it
 * the conversation that is open, which is a part of its own (`App\Livewire\InboxConversation`). The list is drawn again when `public/js/inbox.js` learns that
 * something in it changed.
 *
 * What stands in the address is a wish: `InboxList` takes what it knows and leaves the rest.
 */
class Inbox extends Page
{
    protected static ?int $navigationSort = 1;

    protected static ?string $slug = 'inbox';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedInbox;

    protected string $view = 'filament.inbox.page';

    protected Width|string|null $maxContentWidth = Width::Full;

    #[Url]
    public ?string $tab = null;

    #[Url(except: 'open')]
    public ?string $state = 'open';

    #[Url]
    public ?string $label = null;

    #[Url]
    public ?string $number = null;

    #[Url(history: true)]
    public ?string $conversation = null;

    #[Locked]
    public int $shown = InboxList::PAGE;

    /** Only the first drawing brings the marks. After that the browser has them from its own questions. */
    private bool $isFirst = false;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::InboxView->value);
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Inbox');
    }

    public static function getNavigationLabel(): string
    {
        return __('Inbox');
    }

    public function getTitle(): string
    {
        return __('Inbox');
    }

    /** It stands in the page itself, beside the number of new messages. */
    public function getHeading(): string|Htmlable|null
    {
        return null;
    }

    public function mount(): void
    {
        $this->isFirst = true;
    }

    /** Another tab or filter is another list, and begins at its top. */
    public function updated(string $property): void
    {
        if (in_array($property, ['tab', 'state', 'label', 'number'], true)) {
            $this->shown = InboxList::PAGE;
        }
    }

    public function showMore(): void
    {
        $this->shown += InboxList::PAGE;
    }

    protected function getViewData(): array
    {
        /** @var Tenant $tenant */
        $tenant = Filament::getTenant();
        /** @var User $person */
        $person = Filament::auth()->user();
        // Before the list: what changes in between is then new to the browser, and not missed.
        $pulse = $this->isFirst ? InboxPulse::of($tenant, $person) : null;
        $list = new InboxList($tenant, $person, $this->tab, $this->state, $this->label, $this->number);
        $rows = $list->rows($this->shown);
        $counts = $list->counts();

        return [
            'pulse' => $pulse,
            'list' => $list,
            'rows' => $rows,
            'counts' => $counts,
            'hasMore' => $counts[$list->tab] > count($rows),
            // Whether there is such a conversation here, the part says. No number at all is 0, which nothing has.
            'chosen' => $this->conversation === null ? null : InboxList::id($this->conversation) ?? 0,
            'empty' => $rows === [] ? $this->empty($list) : [],
            'address' => fn (?int $conversation): string => self::getUrl(array_filter([
                'tab' => $this->tab, 'state' => $list->state === 'open' ? null : $list->state, 'label' => $list->label, 'number' => $list->number,
                'conversation' => $conversation,
            ])),
        ];
    }

    /** @return list<string> F7 */
    private function empty(InboxList $list): array
    {
        return match (true) {
            ! $list->isNew() => [__('Nothing waits here.')],
            ! $list->isConnected() => [__('No number is connected yet.')],
            default => [__('When a customer writes to one of your numbers, the conversation appears here.')],
        };
    }
}
