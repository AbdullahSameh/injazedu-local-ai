<?php

namespace App\Filament\Pages;

use App\Filament\Pages\Concerns\ManagesChannels;
use App\Filament\Pages\Concerns\SendsTestMessages;
use App\Models\ChannelNumber;
use App\Services\MetaQuestionService;
use App\Services\TestMessageService;
use App\Support\ReplyResult;
use Filament\Pages\Page;
use Livewire\Attributes\Locked;

/**
 * One WhatsApp number (CM-M2 FR-1507…FR-1514, FR-1543, specs/023 contracts/channels-panel.md P2, A5, R1–R3, R9): what it still
 * needs, the two switches, what Meta says about it, and a test message. A number of another organisation is not found, like one
 * that never was.
 */
class ChannelNumberDetails extends Page
{
    use ManagesChannels;
    use SendsTestMessages;

    protected static bool $shouldRegisterNavigation = false;

    protected static ?string $slug = 'channels/numbers/{number}';

    protected string $view = 'filament.pages.channel-number';

    #[Locked]
    public int $numberId;

    /** Not the property's name, so Livewire does not assign "abc" to an int. */
    public function mount(string $number): void
    {
        abort_unless(ctype_digit($number) && strlen($number) < 19, 404);
        $this->numberId = (int) $number;
        $this->shown();
    }

    public function getTitle(): string
    {
        return $this->shown()->display_name;
    }

    /** @return array<string, string> */
    public function getBreadcrumbs(): array
    {
        return [Channels::getUrl() => __('Channels'), $this->getTitle()];
    }

    protected function getViewData(): array
    {
        $number = $this->shown();
        $overview = $this->overview();
        $account = $overview->accounts()[$number->whatsapp_account_id];
        $connection = $overview->connections()->firstWhere('id', $number->ready->connection_id);

        return [
            'overview' => $overview,
            'number' => $number,
            'account' => $account,
            'connection' => $connection,
            'answer' => $connection === null ? null : $overview->answer($connection),
            'meta' => $overview->metaNumber($number),
            'registration' => $overview->registration($number),
            'tries' => MetaQuestionService::tries($number->tenant_id, $number->getKey()),
            // Through which apps it receives. Of a platform app this page says no more than whether it works (022 R7).
            'cards' => collect($overview->apps())->whereIn('app.id', $overview->connections()->where('whatsapp_account_id', $account->getKey())->pluck('app_id')),
            'lastDay' => $overview->lastDay($number),
            'whyNot' => TestMessageService::whyNot($number, $number->ready),
            'testMessage' => $this->testMessageId === null ? null : ReplyResult::of($number, $this->testMessageId),
            'button' => $this->button(...),
        ];
    }

    protected function rowActions(): array
    {
        return [...$this->metaAppActions(), ...$this->numberActions(), ...$this->questionActions(), $this->testMessageAction()];
    }

    private function shown(): ChannelNumber
    {
        return $this->overview()->numbers()->firstWhere('id', $this->numberId) ?? abort(404);
    }
}
