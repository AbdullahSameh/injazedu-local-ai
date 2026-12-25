<?php

namespace App\Filament\Pages;

use App\Filament\Support\LabelQuestions;
use App\Models\DecisionLabel;
use App\Models\LabelRound;
use App\Models\LabelSample;
use App\Services\LabelRefused;
use App\Services\LabelRoundService;
use App\Services\LabelService;
use App\Support\LabelBurst;
use App\Support\LabelCounts;
use App\Support\Permission;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Infolists\Components\TextEntry;
use Filament\Notifications\Notification;
use Filament\Pages\Page;
use Filament\Schemas\Components\EmbeddedTable;
use Filament\Schemas\Components\Section;
use Filament\Schemas\Components\Text;
use Filament\Schemas\Components\View;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Concerns\InteractsWithTable;
use Filament\Tables\Contracts\HasTable;
use Filament\Tables\Table;
use Livewire\Attributes\Locked;
use Symfony\Component\HttpFoundation\StreamedResponse;

/**
 * One label round (DE-M1a T1133, T1134; FR-1122…FR-1125, contracts/labelling.md D2–D5, E): its settings, the counts per
 * stratum, the disagreements to settle, the export, and closing. It is opened from its row in Label rounds.
 *
 * A disagreement shows the burst as the labellers saw it, and their labels without names. Like the Labelling page, this one
 * reads no item, incident, classification, judgement or alert.
 */
class LabelRoundDetails extends Page implements HasTable
{
    use InteractsWithTable;

    protected static bool $shouldRegisterNavigation = false;

    protected static ?string $slug = 'label-rounds/{round}';

    #[Locked]
    public int $number;

    /** What this request has read already. */
    private ?LabelRound $round = null;

    private ?LabelCounts $counts = null;

    /** @var array<int, list<DecisionLabel>>|null */
    private ?array $labels = null;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::LabelRoundsManage->value);
    }

    /** The address carries the round's number. It is not the property's name, so Livewire does not assign "abc" to an int. */
    public function mount(string $round): void
    {
        abort_unless(ctype_digit($round) && strlen($round) < 10, 404);
        $this->number = (int) $round;
        $this->round();
    }

    public function getTitle(): string
    {
        return __('Round :n', ['n' => $this->number]);
    }

    /** @return array<string, string> */
    public function getBreadcrumbs(): array
    {
        return [LabelRounds::getUrl() => __('Label rounds'), $this->getTitle()];
    }

    public function content(Schema $schema): Schema
    {
        $drawn = fn (): bool => $this->round()->drawn_at !== null;

        return $schema->components([
            Section::make()->columns(4)->schema([
                TextEntry::make('state')->label(__('Status'))->state(fn (): string => $this->round()->stateLabel()),
                TextEntry::make('group')->label(__('Group'))->state(fn (): string => $this->round()->groupTitle())->extraAttributes(['dir' => 'auto']),
                TextEntry::make('period')->label(__('Period'))->state(fn (): string => $this->round()->period()),
                TextEntry::make('size_open')->label(__('Bursts the rules open'))->state(fn (): int => $this->round()->size_open),
                TextEntry::make('size_declined')->label(__('Bursts the rules decline'))->state(fn (): int => $this->round()->size_declined),
                TextEntry::make('twice_each')->label(__('Labelled twice, of each'))->state(fn (): int => $this->round()->twice_each),
            ]),
            Section::make()->visible($drawn)->schema([
                View::make('filament.labelling.counts')->viewData(fn (): array => ['counts' => $this->counts()]),
                Text::make(fn (): string => __('Left out: :x without text, :y acknowledgements', [
                    'x' => $this->round()->without_text, 'y' => $this->round()->acknowledgements,
                ])),
                Text::make(fn (): string => __('Labelled by two people: :x of :y agree', [
                    'x' => $this->counts()->total('agreed_twice'), 'y' => $this->counts()->total('labelled_twice'),
                ])),
            ]),
            EmbeddedTable::make()->visible($drawn),
        ]);
    }

    public function table(Table $table): Table
    {
        return $table
            ->heading(__('Disagreements'))
            ->query(fn () => app(LabelService::class)->disagreements($this->round()))
            ->defaultPaginationPageOption(10)
            ->columns([
                TextColumn::make('label_a')->label(__('Label A'))->wrap()->getStateUsing(fn (LabelSample $record): ?string => $this->label($record, 0)),
                TextColumn::make('label_b')->label(__('Label B'))->wrap()->getStateUsing(fn (LabelSample $record): ?string => $this->label($record, 1)),
            ])
            ->recordActions([
                Action::make('settle_disagreement')
                    ->label(__('Settle'))
                    ->authorize(Permission::LabelRoundsManage->value)
                    ->visible(fn (): bool => $this->round()->status === 'ready')
                    ->schema(fn (LabelSample $record): array => [
                        View::make('filament.labelling.burst')->viewData(fn (): array => ['burst' => LabelBurst::of($record)]),
                        ...$this->labelEntries($record),
                        ...LabelQuestions::fields(),
                    ])
                    ->action(function (LabelSample $record, array $data, LabelService $service): void {
                        $this->attempt(
                            fn () => $service->settle(Filament::auth()->user(), Filament::getTenant(), $record->getKey(), $data),
                            __('Settled'),
                        );
                    }),
            ])
            ->emptyStateIcon(Heroicon::OutlinedCheckCircle)
            ->emptyStateHeading(__('No disagreement is open'));
    }

    protected function getHeaderActions(): array
    {
        return [
            Action::make('export_label_counts')
                ->label(__('Export the counts'))
                ->color('gray')
                ->authorize(Permission::LabelRoundsManage->value)
                ->visible(fn (): bool => $this->round()->drawn_at !== null)
                ->action(fn (): StreamedResponse => response()->streamDownload(
                    function (): void {
                        echo $this->counts()->csv();
                    },
                    $this->counts()->fileName(),
                    ['Content-Type' => 'text/csv; charset=UTF-8'],
                )),
            Action::make('close_label_round')
                ->label(__('Close the round'))
                ->color('danger')
                ->authorize(Permission::LabelRoundsManage->value)
                ->visible(fn (): bool => in_array($this->round()->status, LabelRound::OPEN, true))
                ->requiresConfirmation()
                ->modalDescription(fn (): string => __(':x bursts still need a label, and :y disagreements are open. A closed round takes no more labels and cannot be reopened.', [
                    'x' => $this->counts()->total('waiting'), 'y' => $this->counts()->total('disagreed'),
                ]))
                ->action(function (LabelRoundService $rounds): void {
                    $this->attempt(
                        fn () => $rounds->close(Filament::auth()->user(), Filament::getTenant(), $this->number),
                        __('Round closed'),
                    );
                }),
        ];
    }

    private function attempt(callable $change, string $done): void
    {
        try {
            $change();
            Notification::make()->success()->title($done)->send();
        } catch (LabelRefused $e) {
            Notification::make()->danger()->title($e->getMessage())->send();
        }
        $this->round = $this->counts = $this->labels = null;
        $this->flushCachedTableRecords();
    }

    /** The open organisation's round of this number. Another organisation's is not found, like one that never was. */
    private function round(): LabelRound
    {
        return $this->round ??= LabelRound::query()->where('tenant_id', Filament::getTenant()->getKey())
            ->where('number', $this->number)->with('group')->firstOrFail();
    }

    private function counts(): LabelCounts
    {
        return $this->counts ??= LabelCounts::of($this->round());
    }

    private function label(LabelSample $sample, int $index): ?string
    {
        return ($this->labelsOf($sample)[$index] ?? null)?->inWords();
    }

    /** @return list<TextEntry> */
    private function labelEntries(LabelSample $sample): array
    {
        $entries = [];
        foreach ($this->labelsOf($sample) as $i => $label) {
            // Two people can save the same burst at once (V5), so a third label is possible.
            $name = [__('Label A'), __('Label B')][$i] ?? __('Another label');
            $entries[] = TextEntry::make("label_{$i}")->label($name)->state($label->inWords());
        }

        return $entries;
    }

    /** @return list<DecisionLabel> the labels of one burst, read together with those of the whole page */
    private function labelsOf(LabelSample $sample): array
    {
        if (! isset($this->labels[$sample->getKey()])) {
            $this->labels = app(LabelService::class)->labelsOf($this->round(), [...$this->getTableRecords(), $sample]);
        }

        return $this->labels[$sample->getKey()] ?? [];
    }
}
