<?php

namespace App\Filament\Pages;

use App\Filament\Resources\TelegramChats\TelegramChatResource;
use App\Models\ModelProfile;
use App\Models\SystemHealthPart;
use App\Support\HealthSentence;
use BackedEnum;
use Filament\Pages\Page;
use Filament\Schemas\Components\EmbeddedTable;
use Filament\Schemas\Components\Flex;
use Filament\Schemas\Components\Text;
use Filament\Schemas\Schema;
use Filament\Support\Enums\TextSize;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Concerns\InteractsWithTable;
use Filament\Tables\Contracts\HasTable;
use Filament\Tables\Table;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\Gate;
use Illuminate\Support\HtmlString;
use UnitEnum;

/**
 * System health (PF-M3.2 T1019, FR-1010–FR-1018, contracts/system-health.md V): what each part of the system is doing now.
 * A Platform screen, so only the super admin mark opens it. `ai-api` judges every part and writes the report; this page
 * reads it and asks nothing of the API, Redis, Telegram or the model. A report that is no longer fresh lists no part,
 * because an old "Working" would be a false one (V4).
 */
class SystemHealth extends Page implements HasTable
{
    use InteractsWithTable;

    protected static ?int $navigationSort = 108;

    protected static ?string $slug = 'system-health';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedHeart;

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
        return __('System health');
    }

    public function getTitle(): string
    {
        return __('System health');
    }

    public function content(Schema $schema): Schema
    {
        return $schema->components([
            Flex::make([
                Text::make(fn (): string => $this->headline())->badge()->size(TextSize::Large)->grow(false)
                    ->color(fn (): string => $this->headlineColor()),
                Text::make(fn (): string => $this->checkedLine()),
            ]),
            EmbeddedTable::make(),
        ]);
    }

    public function table(Table $table): Table
    {
        $order = "array_position(ARRAY['".implode("','", array_keys(HealthSentence::PARTS))."']::text[], part)";

        return $table
            ->query(SystemHealthPart::query()->reported()->orderByRaw($order)->orderBy('part'))
            ->paginated(false)
            // The poll renders the whole page again, the top line included (V5).
            ->poll('15s')
            ->columns([
                TextColumn::make('part')->label(__('Part'))
                    ->formatStateUsing(fn (string $state): string => HealthSentence::part($state)),
                TextColumn::make('state')->label(__('Status'))->badge()
                    ->formatStateUsing(fn (string $state): string => HealthSentence::state($state))
                    ->color(fn (string $state): string => HealthSentence::COLORS[$state] ?? 'danger'),
                TextColumn::make('since')->label(__('Since'))->dateTime('Y-m-d H:i', 'Asia/Riyadh')
                    ->description(fn (SystemHealthPart $record): string => $record->since->diffForHumans()),
                TextColumn::make('details')->label(__('Details'))->wrap()->listWithLineBreaks()->placeholder('—')
                    ->getStateUsing(fn (SystemHealthPart $record): array => $this->details($record)),
            ])
            ->emptyStateIcon(Heroicon::OutlinedHeart)
            ->emptyStateHeading(__('No part is listed without a fresh report'))
            ->emptyStateDescription(__('ai-api writes the report. If it is running, check that HEALTH_RECORD_INTERVAL_S in the server settings is not 0, which turns the report off.'));
    }

    private function headline(): string
    {
        $parts = $this->getTableRecords();
        if ($parts->isNotEmpty()) {
            return HealthSentence::state(HealthSentence::worst($parts->pluck('state')));
        }
        $last = SystemHealthPart::query()->max('checked_at');

        return $last === null
            ? __('No report yet')
            : __('No report since :time', ['time' => Carbon::parse($last)->timezone('Asia/Riyadh')->format('Y-m-d H:i')]);
    }

    private function headlineColor(): string
    {
        $parts = $this->getTableRecords();

        return $parts->isEmpty()
            ? 'danger'
            : (HealthSentence::COLORS[HealthSentence::worst($parts->pluck('state'))] ?? 'danger');
    }

    private function checkedLine(): string
    {
        $checkedAt = $this->getTableRecords()->first()?->checked_at;

        return $checkedAt === null ? '' : __('checked :ago', ['ago' => $checkedAt->diffForHumans()]);
    }

    /** @return list<string|HtmlString> */
    private function details(SystemHealthPart $part): array
    {
        $lines = [];
        foreach ($part->notes as $note) {
            $sentence = HealthSentence::of($note, $part->checked_at);
            $lines[] = ($note['code'] ?? null) === 'not_admin' ? $this->linkedToGroups($sentence) : $sentence;
        }
        if ($part->part === 'model') {
            $profile = ModelProfile::query()->where('role', 'moderation')->where('is_active', true)->value('name');
            $lines[] = $profile === null
                ? __('No moderation model is active.')
                // Isolates, so a Latin name does not turn an Arabic line around.
                : __('Active moderation model: :name', ['name' => "\u{2068}{$profile}\u{2069}"]);
        }

        return $lines;
    }

    /** V6: a link only for someone who may open the groups of the open organisation; otherwise plain text (017 X8). */
    private function linkedToGroups(string $sentence): string|HtmlString
    {
        if (! TelegramChatResource::canAccess()) {
            return $sentence;
        }

        return new HtmlString('<a class="fi-link underline" href="'.e(TelegramChatResource::getUrl('index')).'">'.e($sentence).'</a>');
    }
}
