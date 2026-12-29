<?php

namespace App\Filament\Pages;

use App\Models\Feature;
use App\Models\Tenant;
use App\Services\FeatureRefused;
use App\Services\FeatureService;
use BackedEnum;
use Filament\Actions\Action;
use Filament\Facades\Filament;
use Filament\Forms\Components\Select;
use Filament\Forms\Components\Toggle;
use Filament\Notifications\Notification;
use Filament\Pages\Page;
use Filament\Schemas\Components\EmbeddedTable;
use Filament\Schemas\Components\Section;
use Filament\Schemas\Components\Text;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Concerns\InteractsWithTable;
use Filament\Tables\Contracts\HasTable;
use Filament\Tables\Table;
use Illuminate\Support\Facades\Gate;
use UnitEnum;

/**
 * Features (PF-M3.1 T962, E6, FR-931, FR-932, F1–F3, R-12): the switch of each feature for the whole system and for each
 * organisation. A Platform screen, so only the super admin mark opens it. A switch hides a feature's screens and refuses
 * its addresses from the next request; recording, incident opening, alerts and the workers never read it (N1), and the
 * confirmation says so. A feature the organisation is not offered yet shows "not available yet" and no switch (F3).
 * The state is read from the database on every render, so a change shows at once.
 */
class Features extends Page implements HasTable
{
    use InteractsWithTable;

    protected static ?int $navigationSort = 106;

    protected static ?string $slug = 'features';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedPuzzlePiece;

    public static function canAccess(): bool
    {
        return Gate::allows('platform');
    }

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Platform');
    }

    public static function getNavigationLabel(): string
    {
        return __('Features');
    }

    public function getTitle(): string
    {
        return __('Features');
    }

    public function content(Schema $schema): Schema
    {
        $service = app(FeatureService::class);

        return $schema->components([
            Section::make(__('What a switch does'))
                ->description(__('A feature is on in an organisation only when it is on for the whole system and for that organisation. Switching it off hides its screens and refuses their addresses from the next request. It stops nothing in the background: for Telegram moderation, the bot keeps recording messages and sending alerts.').' '.self::channels())
                ->schema([
                    ...$service->features()->map(fn (Feature $feature): Text => Text::make(fn (): string => __(':feature for the whole system: :state', [
                        'feature' => __($feature->label),
                        'state' => $service->systemIsOn($feature->key) ? __('on') : __('off'),
                    ]))->badge()->color(fn (): string => $service->systemIsOn($feature->key) ? 'success' : 'gray'))->all(),
                ]),
            EmbeddedTable::make(),
        ]);
    }

    public function table(Table $table): Table
    {
        $service = app(FeatureService::class);
        $columns = $service->features()->map(fn (Feature $feature): TextColumn => TextColumn::make('feature_'.$feature->key)
            ->label(__($feature->label))
            ->getStateUsing(fn (Tenant $record): string => self::stateLabel($service->stateOf($record, $feature->key)))
            ->badge()
            ->color(fn (Tenant $record): string => match ($service->stateOf($record, $feature->key)) {
                FeatureService::ON => 'success',
                FeatureService::OFF => 'danger',
                default => 'gray',
            }))->all();

        return $table
            ->query(Tenant::query())
            ->columns([
                TextColumn::make('name')->label(__('Organisation'))->searchable()->extraAttributes(['dir' => 'auto']),
                TextColumn::make('slug')->label(__('Address'))->fontFamily('mono'),
                ...$columns,
            ])
            ->recordActions([
                Action::make('switch_organisation_feature')
                    ->label(__('Switch a feature'))
                    ->authorize('platform')
                    ->visible(fn (Tenant $record): bool => self::offeredTo($record) !== [])
                    ->modalHeading(fn (Tenant $record): string => __('Features of :name', ['name' => $record->name]))
                    ->modalDescription(self::confirmation())
                    ->fillForm(function (Tenant $record): array {
                        $first = array_key_first(self::offeredTo($record));

                        return ['feature' => $first, 'enabled' => $first !== null && app(FeatureService::class)->organisationRow($record, $first) === true];
                    })
                    ->schema(fn (Tenant $record): array => [
                        Select::make('feature')->label(__('Feature'))->required()->native(false)->live()
                            ->options(self::offeredTo($record))
                            ->afterStateUpdated(fn ($state, $set) => $set('enabled', $state !== null && app(FeatureService::class)->organisationRow($record, (string) $state) === true)),
                        Toggle::make('enabled')->label(__('On')),
                    ])
                    ->action(function (array $data, FeatureService $features, Tenant $record): void {
                        self::run(fn () => $features->switchOrganisation(Filament::auth()->user(), $record, (string) ($data['feature'] ?? ''), (bool) ($data['enabled'] ?? false)));
                    }),
            ])
            ->defaultSort('id')
            ->emptyStateHeading(__('No organisations'));
    }

    protected function getHeaderActions(): array
    {
        return [
            Action::make('switch_system_feature')
                ->label(__('Switch a feature for the whole system'))
                ->authorize('platform')
                ->modalHeading(__('Switch a feature for the whole system'))
                ->modalDescription(self::confirmation())
                ->fillForm(function (FeatureService $features): array {
                    $first = $features->features()->first();

                    return ['feature' => $first?->key, 'enabled' => $first !== null && $features->systemIsOn($first->key)];
                })
                ->schema(fn (FeatureService $features): array => [
                    Select::make('feature')->label(__('Feature'))->required()->native(false)->live()
                        ->options($features->features()->mapWithKeys(fn (Feature $f): array => [$f->key => __($f->label)])->all())
                        ->afterStateUpdated(fn ($state, $set) => $set('enabled', $state !== null && $features->systemIsOn((string) $state))),
                    Toggle::make('enabled')->label(__('On')),
                ])
                ->action(function (array $data, FeatureService $features): void {
                    self::run(fn () => $features->switchSystem(Filament::auth()->user(), (string) ($data['feature'] ?? ''), (bool) ($data['enabled'] ?? false)));
                }),
        ];
    }

    /** The words every confirmation carries (F2): a switch hides screens, and the background work carries on. */
    private static function confirmation(): string
    {
        return __('This hides the feature\'s screens and refuses their addresses from the next request, for everyone it covers. The bot keeps recording messages and sending alerts: nothing in the background reads this switch.').' '.self::channels();
    }

    /** PF-M4b (FR-1438). */
    private static function channels(): string
    {
        return __('For channels, customers\' messages keep arriving and are stored.');
    }

    /** @return array<string, string> the features the organisation is offered, by key */
    private static function offeredTo(Tenant $tenant): array
    {
        $service = app(FeatureService::class);

        return $service->features()
            ->filter(fn (Feature $f): bool => $service->stateOf($tenant, $f->key) !== FeatureService::UNAVAILABLE)
            ->mapWithKeys(fn (Feature $f): array => [$f->key => __($f->label)])->all();
    }

    private static function stateLabel(string $state): string
    {
        return match ($state) {
            FeatureService::ON => __('On'),
            FeatureService::OFF => __('Off'),
            FeatureService::SYSTEM_OFF => __('Off for the whole system'),
            default => __('Not available yet'),
        };
    }

    private static function run(callable $change): void
    {
        try {
            $change();
            Notification::make()->success()->title(__('Saved'))->send();
        } catch (FeatureRefused $e) {
            Notification::make()->danger()->title($e->getMessage())->send();
        }
    }
}
