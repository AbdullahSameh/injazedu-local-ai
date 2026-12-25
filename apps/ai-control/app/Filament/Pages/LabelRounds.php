<?php

namespace App\Filament\Pages;

use App\Models\LabelRound;
use App\Models\TelegramChat;
use App\Services\LabelRefused;
use App\Services\LabelRoundService;
use App\Support\Permission;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\DatePicker;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\TextInput;
use Filament\Notifications\Notification;
use Filament\Pages\Page;
use Filament\Schemas\Components\EmbeddedTable;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Concerns\InteractsWithTable;
use Filament\Tables\Contracts\HasTable;
use Filament\Tables\Table;
use UnitEnum;

/**
 * Labelling › Label rounds (DE-M1a T1123, FR-1101…FR-1103, contracts/labelling.md X, D1): the organisation's rounds and the
 * form that starts one. The panel only asks for a round; the job `label_rounds` draws it, so the list looks again every ten
 * seconds while one waits.
 */
class LabelRounds extends Page implements HasTable
{
    use InteractsWithTable;

    protected static ?int $navigationSort = 86;

    protected static ?string $slug = 'label-rounds';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedRectangleStack;

    public static function canAccess(): bool
    {
        return (bool) Filament::auth()->user()?->can(Permission::LabelRoundsManage->value);
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Labelling');
    }

    public static function getNavigationLabel(): string
    {
        return __('Label rounds');
    }

    public function getTitle(): string
    {
        return __('Label rounds');
    }

    public function content(Schema $schema): Schema
    {
        return $schema->components([EmbeddedTable::make()]);
    }

    public function table(Table $table): Table
    {
        return $table
            ->query(LabelRound::query()->where('tenant_id', Filament::getTenant()->getKey())->with('group'))
            ->defaultSort('number', 'desc')
            ->poll(fn (): ?string => $this->getTableRecords()->contains('status', 'requested') ? '10s' : null)
            ->columns([
                TextColumn::make('number')->label(__('Round'))
                    ->formatStateUsing(fn (int $state): string => __('Round :n', ['n' => $state])),
                TextColumn::make('group_id')->label(__('Group'))
                    ->formatStateUsing(fn (LabelRound $record): string => $record->groupTitle())
                    ->extraAttributes(['dir' => 'auto']),
                TextColumn::make('first_day')->label(__('Period'))
                    ->formatStateUsing(fn (LabelRound $record): string => $record->period()),
                TextColumn::make('status')->label(__('Status'))->badge()
                    ->formatStateUsing(fn (LabelRound $record): string => $record->stateLabel())
                    ->color(fn (string $state): string => match ($state) {
                        'ready' => 'success',
                        'failed' => 'danger',
                        'requested' => 'warning',
                        default => 'gray',
                    }),
            ])
            ->recordUrl(fn (LabelRound $record): string => LabelRoundDetails::getUrl(['round' => $record->number]))
            ->emptyStateIcon(Heroicon::OutlinedRectangleStack)
            ->emptyStateHeading(__('No rounds yet'))
            ->emptyStateDescription(__('A round is a fair sample of the messages of one group and period, for people to label.'));
    }

    protected function getHeaderActions(): array
    {
        return [
            Action::make('start_label_round')
                ->label(__('Start a round'))
                ->authorize(Permission::LabelRoundsManage->value)
                ->fillForm(fn (): array => [
                    'group' => count($groups = self::groups()) === 1 ? array_key_first($groups) : null,
                    'last_day' => LabelRoundService::latestDay(),
                    'weeks' => 4,
                    'size_open' => 100,
                    'size_declined' => 100,
                    'twice_each' => 20,
                ])
                ->schema([
                    Select::make('group')->label(__('Group'))->required()->native(false)->options(fn (): array => self::groups()),
                    DatePicker::make('last_day')->label(__('Last day'))->required()
                        ->maxDate(fn (): string => LabelRoundService::latestDay())
                        ->validationMessages(['before_or_equal' => __('The last day must be at least one full day ago, so that replies have had time.')]),
                    Select::make('weeks')->label(__('Weeks'))->required()->native(false)
                        ->options(array_combine($weeks = range(...LabelRoundService::WEEKS), $weeks)),
                    self::size('size_open', LabelRoundService::SIZES)->label(__('Bursts the rules open')),
                    self::size('size_declined', LabelRoundService::SIZES)->label(__('Bursts the rules decline')),
                    self::size('twice_each', LabelRoundService::TWICE)->label(__('Labelled twice, of each')),
                ])
                ->action(function (array $data, LabelRoundService $rounds): void {
                    try {
                        $rounds->start(
                            Filament::auth()->user(),
                            Filament::getTenant(),
                            groupId: (int) $data['group'],
                            lastDay: substr((string) $data['last_day'], 0, 10),
                            weeks: (int) $data['weeks'],
                            sizeOpen: (int) $data['size_open'],
                            sizeDeclined: (int) $data['size_declined'],
                            twiceEach: (int) $data['twice_each'],
                        );
                        Notification::make()->success()->title(__('The round will be drawn within about two minutes.'))->send();
                    } catch (LabelRefused $e) {
                        Notification::make()->danger()->title($e->getMessage())->send();
                    }
                }),
        ];
    }

    /** @param  array{0: int, 1: int}  $limits */
    private static function size(string $name, array $limits): TextInput
    {
        return TextInput::make($name)->required()->integer()->minValue($limits[0])->maxValue($limits[1]);
    }

    /** @return array<int, string> the monitored groups, the only ones a round may cover (FR-1101) */
    private static function groups(): array
    {
        return TelegramChat::query()->where('is_monitored', true)->orderBy('title')->get(['id', 'title'])
            ->mapWithKeys(fn (TelegramChat $chat): array => [$chat->id => $chat->title ?? __('(untitled)')])->all();
    }
}
