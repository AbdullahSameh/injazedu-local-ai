<?php

namespace App\Livewire;

use App\Models\MessageTemplate;
use App\Models\Tenant;
use App\Models\User;
use App\Services\InboxRefused;
use App\Services\InboxRules;
use App\Services\InboxService;
use App\Support\InboxCustomer;
use App\Support\InboxPulse;
use App\Support\InboxTimeline;
use App\Support\InboxWords;
use App\Support\Permission;
use App\Support\ReplyWay;
use Closure;
use Filament\Facades\Filament;
use Illuminate\Contracts\View\View;
use Illuminate\Support\Facades\Gate;
use Livewire\Attributes\Locked;
use Livewire\Attributes\Renderless;
use Livewire\Component;
use Livewire\Features\SupportFileUploads\GenerateSignedUploadUrl;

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
    public function send(string $text, string $request, ?int $answers = null, ?string $file = null): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->reply($person, $tenant, $this->conversation, $request, $text, $answers, $file),
            ['already_assigned' => 'was_faster']);
    }

    /**
     * E7: the templates to choose from. The browser asks for them when somebody wants one, and fills them in itself.
     *
     * @return list<array{id: int, title: string, file: string|null, fields: array<string, string>, pieces: list<string|array{field: string}>}>
     */
    #[Renderless]
    public function templates(): array
    {
        if (! Filament::auth()->user()->can(Permission::InboxReply->value)) {
            return [];
        }
        try {
            $templates = app(InboxService::class)->templates(Filament::getTenant(), $this->conversation);
        } catch (InboxRefused) {
            return [];
        }

        return $templates->map(fn (MessageTemplate $template): array => [
            'id' => $template->getKey(), 'title' => $template->title(), 'file' => $template->values()->file,
            'fields' => $template->values()->fields(), 'pieces' => $template->values()->pieces($template->components),
        ])->values()->all();
    }

    /**
     * @param  array<string, mixed>  $values
     * @return array{why: string|null, says: string|null, goesTo: int|null}
     */
    public function sendTemplate(int $template, array $values, string $request, ?string $file = null): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->replyWithTemplate($person, $tenant, $this->conversation, $request, $template, $values, $file),
            ['already_assigned' => 'was_faster']);
    }

    /** Files U1: where the browser sends a file before its reply. `GuardUploads` asks there who it is. What it answers comes back with the reply. */
    #[Renderless]
    public function uploadAddress(): string
    {
        return app(GenerateSignedUploadUrl::class)->forLocal();
    }

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function setState(string $state, ?int $drawn): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->setState($person, $tenant, $this->conversation, $state, $drawn),
            ['another_conversation_open' => 'newer_conversation']);
    }

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function take(): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->take($person, $tenant, $this->conversation));
    }

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function assign(?int $to): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->assign($person, $tenant, $this->conversation, $to));
    }

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function cancel(int $reply): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->cancel($person, $tenant, $this->conversation, $reply));
    }

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function mark(int $file, string $kind): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->mark($person, $tenant, $this->conversation, $file, $kind));
    }

    /** @return array{why: string|null, says: string|null, goesTo: int|null} */
    public function clearMark(int $file): array
    {
        return $this->act(fn (InboxService $inbox, User $person, Tenant $tenant) => $inbox->mark($person, $tenant, $this->conversation, $file, null));
    }

    /**
     * What came of an act, for the browser: it has the text, and keeps it unless there is no reason why not.
     *
     * @param  Closure(InboxService, User, Tenant): mixed  $act
     * @param  array<string, string>  $says  the sentence of another code, where the usual one does not fit
     * @return array{why: string|null, says: string|null, goesTo: int|null} where it goes on, if the customer has a newer conversation (Together T5)
     */
    private function act(Closure $act, array $says = []): array
    {
        $inbox = app(InboxService::class);
        $tenant = Filament::getTenant();
        try {
            $act($inbox, Filament::auth()->user(), $tenant);
        } catch (InboxRefused $e) {
            return [
                'why' => $e->why,
                'says' => isset($says[$e->why]) ? InboxWords::refusal($says[$e->why], $e->names) : $e->getMessage(),
                'goesTo' => $e->why === 'another_conversation_open' ? $inbox->openOneOf($tenant, $this->conversation) : null,
            ];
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
        [$mayReply, $mayAssign] = [$person->can(Permission::InboxReply->value), $person->can(Permission::InboxAssign->value)];
        $isTheirTurn = InboxRules::isTheirTurn($customer?->holderId, $person->getKey(), $mayAssign);
        $way = $mayReply && $customer !== null ? ReplyWay::of($tenant, $this->conversation) : null;

        return view('filament.inbox.conversation', [
            'tenant' => $tenant,
            'person' => $person->getKey(),
            'mark' => $mark,
            'customer' => $customer,
            'mayReply' => $mayReply,
            'mayAssign' => $mayAssign,
            'mayClearMarks' => $person->can(Permission::InboxMarkedDocuments->value),
            'mayAct' => $mayReply && $isTheirTurn,
            'way' => $way,
            // E5: the first that is true stands in place of the field.
            'whyNot' => $way === null ? 'not_allowed' : ($way->closed ?? ($isTheirTurn ? $way->whyNot('text') : 'already_assigned')),
            'mayChooseTemplate' => $isTheirTurn && $way !== null && $way->whyNot('template') === null,
            'isFree' => $customer?->holderId === null && $customer?->state !== 'resolved',
            'hasIt' => $customer?->holderId === $person->getKey(),
            'colleagues' => $mayAssign && $customer !== null && $customer->state !== 'resolved' ? app(InboxService::class)->colleagues($tenant) : null,
            'timeline' => $customer === null ? null : new InboxTimeline($tenant, $person, $customer, $this->shown),
        ]);
    }
}
