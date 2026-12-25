<?php

namespace App\Filament\Support;

use App\Models\AuditEvent;
use App\Models\Tenant;
use App\Models\User;
use App\Support\AuditNames;
use App\Support\AuditSentence;
use Filament\Forms\Components\DatePicker;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Filters\Filter;
use Filament\Tables\Filters\SelectFilter;
use Filament\Tables\Table;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Support\Carbon;

/**
 * The one table behind both audit histories (PF-M3.2, D-PF-93; contracts/audit-history.md W, S, F): the whole platform's,
 * or one organisation's own. An organisation's reads its events through `AuditEvent::scopeForOrganisation()` and nothing
 * else (D-PF-92). It names, offers and matches only people with a membership row there (W2, F3, N3).
 */
final class AuditTable
{
    private const NO_ORGANISATION = 'none';

    /** Every event of every organisation, and those of none (G1). */
    public static function platform(Table $table): Table
    {
        return self::configure($table, null);
    }

    /** One organisation's own events (G2). It must be given one, so a missing organisation can never mean "all". */
    public static function organisation(Table $table, Tenant $organisation): Table
    {
        return self::configure($table, $organisation);
    }

    private static function configure(Table $table, ?Tenant $organisation): Table
    {
        // The names of the page's events, read once and again only when the page's events change (D-PF-91).
        $read = null;
        $names = null;
        $namesOf = function () use ($table, $organisation, &$read, &$names): AuditNames {
            $records = $table->getRecords();
            if ($names === null || $read !== $records) {
                $names = new AuditNames($records, $organisation);
                $read = $records;
            }

            return $names;
        };

        return $table
            ->query(fn (): Builder => $organisation
                ? AuditEvent::query()->forOrganisation($organisation)
                : AuditEvent::query())
            ->defaultSort(fn (Builder $query): Builder => $organisation
                ? $query->orderByDesc('occurred_at')->orderByDesc('id')
                : $query->orderByDesc('id'))
            ->columns([
                TextColumn::make('occurred_at')->label(__('Time'))->dateTime('Y-m-d H:i', 'Asia/Riyadh'),
                TextColumn::make('who')->label(__('Who'))
                    ->getStateUsing(fn (AuditEvent $record): string => $namesOf()->who($record))
                    ->extraAttributes(['dir' => 'auto']),
                ...($organisation ? [] : [
                    TextColumn::make('organisation')->label(__('Organisation'))
                        ->getStateUsing(fn (AuditEvent $record): string => $namesOf()->organisation($record->tenant_id))
                        ->extraAttributes(['dir' => 'auto']),
                ]),
                TextColumn::make('what')->label(__('What happened'))->wrap()
                    ->getStateUsing(fn (AuditEvent $record): string => AuditSentence::of($record, $namesOf()))
                    ->description(fn (AuditEvent $record): ?string => AuditSentence::details($record, $namesOf())),
            ])
            ->filters([
                ...($organisation ? [] : [self::organisationFilter()]),
                self::personFilter($organisation),
                self::kindFilter($organisation),
                self::daysFilter(),
            ])
            ->paginated([25])
            ->defaultPaginationPageOption(25)
            ->emptyStateIcon(Heroicon::OutlinedClock)
            ->emptyStateHeading(__('Nothing recorded yet'));
    }

    private static function organisationFilter(): SelectFilter
    {
        return SelectFilter::make('organisation')->label(__('Organisation'))->searchable()
            ->options(fn (): array => [self::NO_ORGANISATION => __('No organisation')] + Tenant::query()->orderBy('name')->pluck('name', 'id')->all())
            ->query(fn (Builder $query, array $data): Builder => match (true) {
                blank($data['value'] ?? null) => $query,
                $data['value'] === self::NO_ORGANISATION => $query->whereNull('tenant_id'),
                default => $query->where('tenant_id', (int) $data['value']),
            });
    }

    /** F2: what the person did, and what was done to them. */
    private static function personFilter(?Tenant $organisation): SelectFilter
    {
        $people = fn (): Builder => User::query()
            ->when($organisation, fn (Builder $query) => $query->whereIn('id', AuditNames::membersOf($organisation)));
        $label = fn (User $user): string => AuditNames::isolated($user->name)." (#{$user->getKey()})";

        $labels = fn (Builder $query): array => $query->orderBy('name')->orderBy('id')->get(['id', 'name'])
            ->mapWithKeys(fn (User $user): array => [$user->getKey() => $label($user)])->all();
        $filter = SelectFilter::make('person')->label(__('Person'))->searchable();
        // An organisation's people are a short list; the platform's are searched by name (F4).
        $organisation
            ? $filter->options(fn (): array => $labels($people()))
            : $filter->getSearchResultsUsing(fn (string $search): array => $labels(
                $people()->where('name', 'ilike', '%'.addcslashes($search, '%_\\').'%')->limit(50),
            ));

        return $filter
            ->getOptionLabelUsing(function ($value) use ($people, $label): ?string {
                $user = $people()->whereKey((int) $value)->first(['id', 'name']);

                return $user ? $label($user) : null;
            })
            ->query(function (Builder $query, array $data) use ($people, $organisation): Builder {
                if (blank($data['value'] ?? null)) {
                    return $query;
                }
                $id = (int) $data['value'];
                // F3: an id without a membership row there matches nothing, so it cannot be tried out (F45).
                if ($organisation && ! $people()->whereKey($id)->exists()) {
                    return $query->whereRaw('false');
                }

                return $query->where(fn (Builder $any) => $any
                    ->where('actor_user_id', $id)
                    ->orWhere(fn (Builder $subject) => $subject->where('subject_type', 'user')->where('subject_id', $id))
                    ->orWhereJsonContains('metadata->user_id', $id)
                    ->orWhereJsonContains('metadata->from_user_id', $id)
                    ->orWhereJsonContains('metadata->to_user_id', $id));
            });
    }

    private static function kindFilter(?Tenant $organisation): SelectFilter
    {
        $groups = $organisation
            ? array_intersect_key(AuditSentence::GROUPS, array_flip(AuditSentence::ORGANISATION_GROUPS))
            : AuditSentence::GROUPS;

        return SelectFilter::make('kind')->label(__('Kind'))
            ->options(fn (): array => array_map(fn (string $label): string => __($label), $groups))
            ->query(fn (Builder $query, array $data): Builder => blank($data['value'] ?? null)
                ? $query
                : $query->whereIn('action', AuditSentence::actionsOf((string) $data['value'])));
    }

    /** F6: Riyadh days, both included, as the half-open UTC bound [from, until + 1 day), as Alerts does. */
    private static function daysFilter(): Filter
    {
        $day = fn (string $date): Carbon => Carbon::parse($date, 'Asia/Riyadh')->startOfDay();

        return Filter::make('days')->label(__('Time'))
            ->schema([
                DatePicker::make('from')->label(__('From')),
                DatePicker::make('until')->label(__('Until')),
            ])
            ->query(fn (Builder $query, array $data): Builder => $query
                ->when(filled($data['from'] ?? null), fn (Builder $q) => $q->where('occurred_at', '>=', $day($data['from'])->utc()))
                ->when(filled($data['until'] ?? null), fn (Builder $q) => $q->where('occurred_at', '<', $day($data['until'])->addDay()->utc())));
    }
}
