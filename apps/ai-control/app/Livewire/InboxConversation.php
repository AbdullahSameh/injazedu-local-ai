<?php

namespace App\Livewire;

use App\Models\Tenant;
use App\Models\User;
use App\Support\InboxCustomer;
use App\Support\InboxPulse;
use App\Support\InboxTimeline;
use App\Support\Permission;
use Filament\Facades\Filament;
use Illuminate\Contracts\View\View;
use Illuminate\Support\Facades\Gate;
use Livewire\Attributes\Locked;
use Livewire\Component;

/**
 * The open conversation with its customer, a part of the inbox (CM-M3 FR-1611…FR-1616; specs/024 contracts/inbox-page.md C, K and news-and-load.md J,
 * D-CM-94). It is drawn again alone, when `public/js/inbox.js` learns that something in it changed.
 */
class InboxConversation extends Component
{
    #[Locked]
    public int $conversation;

    #[Locked]
    public int $shown = InboxTimeline::PAGE;

    /** Only the first drawing brings the mark. After that the browser has it from its own questions. */
    private bool $isFirst = false;

    /** P4, F183: before every call. The panel asks a page for its permission, and a part only whether somebody is signed in. */
    public function boot(): void
    {
        Gate::authorize(Permission::InboxView->value);
    }

    public function mount(int $conversation): void
    {
        $this->conversation = $conversation;
        $this->isFirst = true;
    }

    public function showEarlier(): void
    {
        $this->shown += InboxTimeline::PAGE;
    }

    public function render(): View
    {
        /** @var Tenant $tenant */
        $tenant = Filament::getTenant();
        /** @var User $person */
        $person = Filament::auth()->user();
        // Before the messages: what comes in between is then new to the browser, and not missed.
        $mark = $this->isFirst ? InboxPulse::of($tenant, $person, $this->conversation)->conversation : null;
        $customer = InboxCustomer::of($tenant, $this->conversation);

        return view('filament.inbox.conversation', [
            'tenant' => $tenant,
            'mark' => $mark,
            'customer' => $customer,
            'timeline' => $customer === null ? null : new InboxTimeline($tenant, $person, $customer, $this->shown),
        ]);
    }
}
