<?php

namespace App\Livewire;

use App\Models\Tenant;
use App\Models\User;
use App\Services\InboxRefused;
use App\Services\InboxService;
use App\Support\InboxCustomer;
use App\Support\InboxPulse;
use App\Support\InboxTimeline;
use App\Support\Permission;
use Closure;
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

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function send(string $text, string $request, ?int $answers = null): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->reply($person, $tenant, $this->conversation, $request, $text, $answers));
    }

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function setState(string $state, ?int $drawn): array
    {
        $answer = $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->setState($person, $tenant, $this->conversation, $state, $drawn));

        return $answer['goesTo'] === null ? $answer : ['says' => __('The customer has a newer open conversation.')] + $answer;
    }

    /**
     * What came of an act, for the browser: it has the text, and keeps it unless there is no reason why not.
     *
     * @param  Closure(InboxService, User, Tenant): mixed  $act
     * @return array{why: string|null, says: string|null, goesTo: int|null} where it goes on, if the customer has a newer conversation (Together T5)
     */
    private function act(Closure $act): array
    {
        $inbox = app(InboxService::class);
        $tenant = Filament::getTenant();
        try {
            $act($inbox, Filament::auth()->user(), $tenant);
        } catch (InboxRefused $e) {
            return ['why' => $e->why, 'says' => $e->getMessage(), 'goesTo' => $e->why === 'another_conversation_open' ? $inbox->openOneOf($tenant, $this->conversation) : null];
        }

        return ['why' => null, 'says' => null, 'goesTo' => null];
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
            'mayReply' => $person->can(Permission::InboxReply->value),
            'timeline' => $customer === null ? null : new InboxTimeline($tenant, $person, $customer, $this->shown),
        ]);
    }
}
