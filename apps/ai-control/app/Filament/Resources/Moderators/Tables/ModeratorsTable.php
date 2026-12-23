<?php

namespace App\Filament\Resources\Moderators\Tables;

use Filament\Actions\EditAction;
use Filament\Tables\Columns\IconColumn;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Table;
use Illuminate\Support\Facades\Gate;

/**
 * Display name (`dir="auto"`, D-TG-56) · platform id and handle · active · organisation
 * reference (`control-panel-moderation.md` §3, FR-047). No delete action — a moderator's record
 * and history are not discarded; deactivation (FR-030) is the retirement path.
 */
class ModeratorsTable
{
    public static function configure(Table $table): Table
    {
        return $table
            ->columns([
                TextColumn::make('display_name')
                    ->label(__('Name'))
                    ->searchable()
                    ->extraAttributes(['dir' => 'auto']),
                TextColumn::make('telegramUser.tg_user_id')->label(__('Platform id')),
                TextColumn::make('telegramUser.username')
                    ->label(__('Handle'))
                    ->placeholder('—')
                    ->formatStateUsing(fn (?string $state): ?string => $state ? "@{$state}" : null),
                IconColumn::make('is_active')->label(__('Active'))->boolean()->sortable(),
                TextColumn::make('injaz_user_id')->label(__('Org reference'))->placeholder('—'),
                TextColumn::make('user.name')
                    ->label(__('Panel account'))
                    ->placeholder('—')
                    ->extraAttributes(['dir' => 'auto']),
                TextColumn::make('updated_at')
                    ->label(__('Updated at'))
                    ->dateTime()
                    ->sortable()
                    ->toggleable(isToggledHiddenByDefault: true),
            ])
            ->recordActions([
                // D-PF-72: the row opens for everyone who may see it, and reads "View" without the right to change it.
                EditAction::make()
                    ->label(fn ($record): string => Gate::allows('update', $record) ? __('Edit') : __('View'))
                    ->authorize(fn ($record): bool => Gate::allows('view', $record)),
            ])
            ->defaultSort('display_name')
            ->emptyStateHeading(__('No moderators yet'))
            ->emptyStateDescription(
                __('Add one by a numeric platform id before they have posted, or from an already-observed sender.')
            );
    }
}
