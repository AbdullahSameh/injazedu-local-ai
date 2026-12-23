<?php

namespace App\Filament\Resources\Organisations\Tables;

use App\Filament\Resources\Organisations\OrganisationActions;
use Filament\Actions\EditAction;
use Filament\Tables\Columns\IconColumn;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Table;

/** FR-913: name, address, status, test or real, owner, members, and the sign-in minimum (T956). No delete. */
class OrganisationsTable
{
    public static function configure(Table $table): Table
    {
        return $table
            ->columns([
                TextColumn::make('name')->label(__('Name'))->searchable()->sortable()->extraAttributes(['dir' => 'auto']),
                TextColumn::make('slug')->label(__('Address'))->searchable()->fontFamily('mono'),
                TextColumn::make('status')->label(__('Status'))->badge()
                    ->formatStateUsing(fn (string $state): string => $state === 'suspended' ? __('Suspended') : __('Active'))
                    ->color(fn (string $state): string => $state === 'suspended' ? 'danger' : 'success'),
                IconColumn::make('is_synthetic')->label(__('Test organisation'))->boolean(),
                TextColumn::make('owner_name')->label(__('Owner'))->placeholder('—')->extraAttributes(['dir' => 'auto']),
                TextColumn::make('active_members')->label(__('Members'))->numeric(),
                TextColumn::make('sign_in_minimum')->label(__('Sign-in minimum'))
                    ->getStateUsing(fn ($record): string => __('Level :level', ['level' => max((int) ($record->platform_min_level ?? 2), (int) ($record->own_min_level ?? 0))]))
                    ->description(fn ($record): string => __('Platform: :platform. Own choice: :own.', [
                        'platform' => (int) ($record->platform_min_level ?? 2),
                        'own' => $record->own_min_level ? (int) $record->own_min_level : __('none'),
                    ]))
                    ->badge(),
                TextColumn::make('created_at')->label(__('Created at'))->dateTime()->sortable(),
            ])
            ->recordActions([
                EditAction::make(),
                OrganisationActions::platformMinimum(),
                OrganisationActions::suspend(),
                OrganisationActions::reactivate(),
            ])
            ->defaultSort('created_at');
    }
}
