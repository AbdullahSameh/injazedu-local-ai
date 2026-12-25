<?php

namespace App\Filament\Pages;

use App\Filament\Support\LabelQuestions;
use App\Models\LabelRound;
use App\Models\LabelSample;
use App\Services\LabelRefused;
use App\Services\LabelService;
use App\Support\LabelBurst;
use App\Support\Permission;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Notifications\Notification;
use Filament\Pages\Page;
use Filament\Schemas\Components\Actions;
use Filament\Schemas\Components\EmbeddedSchema;
use Filament\Schemas\Components\EmptyState;
use Filament\Schemas\Components\Flex;
use Filament\Schemas\Components\Form;
use Filament\Schemas\Components\Group;
use Filament\Schemas\Components\Section;
use Filament\Schemas\Components\Text;
use Filament\Schemas\Components\View;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Livewire\Attributes\Locked;
use UnitEnum;

/**
 * Labelling › Label messages (DE-M1a T1130, FR-1113…FR-1120, contracts/labelling.md B, Q, V): one sampled burst at a time and
 * four questions about it. The page is blind: what a browser holds is the sample's id, locked, and the four answers, and no
 * query of the page names an item, an incident, a classification, a judgement, an alert or a stratum (B2, B6).
 */
class Labelling extends Page
{
    private const GUIDE_SEEN = 'labelling.guide_seen';

    protected static ?int $navigationSort = 85;

    protected static ?string $slug = 'labelling';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedTag;

    #[Locked]
    public ?int $sampleId = null;

    /** @var array<string, ?string>|null */
    public ?array $answers = [];

    /** Whether this request is the first visit of the session. Not public, so an update never carries it. */
    private bool $firstVisit = false;

    /** What this request has read already; false is "not yet". */
    private LabelRound|false|null $round = false;

    private LabelSample|false|null $sample = false;

    /** @var array{mine: int, waiting: int}|null */
    private ?array $progress = null;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::LabelsCreate->value);
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Labelling');
    }

    public static function getNavigationLabel(): string
    {
        return __('Label messages');
    }

    public function getTitle(): string
    {
        return __('Label messages');
    }

    public function mount(): void
    {
        $this->firstVisit = ! session()->has(self::GUIDE_SEEN);
        session()->put(self::GUIDE_SEEN, true);
        $this->moveOn();
    }

    public function form(Schema $schema): Schema
    {
        return $schema->statePath('answers')->components(LabelQuestions::fields());
    }

    /** Every part is a closure: Filament builds this once per request, and a save changes the burst after that. */
    public function content(Schema $schema): Schema
    {
        return $schema->components([
            Section::make()->schema([View::make('filament.labelling.guide')->viewData(['open' => $this->firstVisit])]),
            Group::make([
                Flex::make([
                    Text::make(fn (): string => __('You have labelled :n in this round.', ['n' => $this->progress()['mine']])),
                    Text::make(fn (): string => __('Still waiting for a label: :n', ['n' => $this->progress()['waiting']])),
                ]),
                Section::make()->schema([
                    View::make('filament.labelling.burst')->viewData(fn (): array => ['burst' => LabelBurst::of($this->sample())]),
                ]),
                Form::make([EmbeddedSchema::make('form')])->id('form')->livewireSubmitHandler('save')->footer([
                    Actions::make([Action::make('save_label')->label(__('Save and next'))->submit('form')])->key('form-actions'),
                ]),
            ])->visible(fn (): bool => $this->sample() !== null),
            EmptyState::make(__('No round is open'))->icon(Heroicon::OutlinedTag)
                ->description(__('When a manager starts a round, the messages to label appear here.'))
                ->visible(fn (): bool => $this->round() === null),
            EmptyState::make(__('Nothing is left for you'))->icon(Heroicon::OutlinedCheckCircle)
                ->description(__('Thank you. What still waits needs another person.'))
                ->visible(fn (): bool => $this->round() !== null && $this->sample() === null),
        ]);
    }

    public function save(): void
    {
        $answers = $this->form->getState();
        try {
            app(LabelService::class)->save(Filament::auth()->user(), Filament::getTenant(), (int) $this->sampleId, $answers);
        } catch (LabelRefused $e) {
            Notification::make()->danger()->title($e->getMessage())->send();
        }
        $this->forget();
        $this->moveOn();
    }

    protected function getHeaderActions(): array
    {
        return [
            Action::make('correct_last_label')
                ->label(__('Correct my last label'))
                ->color('gray')
                ->authorize(Permission::LabelsCreate->value)
                ->visible(fn (LabelService $labels): bool => $this->round() !== null
                    && $labels->correctable(Filament::auth()->user(), $this->round()) !== null)
                ->action(function (LabelService $labels): void {
                    $label = $labels->correctable(Filament::auth()->user(), $this->round());
                    if ($label === null) {
                        $this->moveOn();

                        return;
                    }
                    $this->turnTo($label->sample_id);
                    $this->form->fill($label->answers());
                }),
        ];
    }

    /** The next burst for this person, with nothing chosen (Q2, V3). */
    private function moveOn(): void
    {
        $round = $this->round();
        $this->turnTo($round === null ? null : app(LabelService::class)->next(Filament::auth()->user(), $round)?->getKey());
        $this->form->fill();
    }

    private function turnTo(?int $sampleId): void
    {
        $this->sampleId = $sampleId;
        $this->sample = false;
    }

    private function round(): ?LabelRound
    {
        if ($this->round === false) {
            $this->round = app(LabelService::class)->readyRound(Filament::getTenant());
        }

        return $this->round;
    }

    /** The burst on the page, looked up again in the ready round on every request (X3). */
    private function sample(): ?LabelSample
    {
        if ($this->sample === false) {
            $this->sample = $this->round() === null ? null : app(LabelService::class)->sample($this->round(), $this->sampleId);
        }

        return $this->sample;
    }

    /** @return array{mine: int, waiting: int} */
    private function progress(): array
    {
        return $this->progress ??= app(LabelService::class)->progress(Filament::auth()->user(), $this->round());
    }

    /** What this request has read is read again: after a save, or when the page turns to another burst. */
    private function forget(): void
    {
        $this->round = $this->sample = false;
        $this->progress = null;
    }
}
