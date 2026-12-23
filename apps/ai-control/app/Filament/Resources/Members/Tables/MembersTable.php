<?php

namespace App\Filament\Resources\Members\Tables;

use App\Filament\Resources\Members\MemberActions;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Filters\SelectFilter;
use Filament\Tables\Table;

class MembersTable
{
    public static function configure(Table $table): Table
    {
        $statuses = ['active' => __('Active'), 'ended' => __('Ended')];

        return $table
            ->modifyQueryUsing(fn ($query) => $query->with('tenantRole'))
            ->columns([
                TextColumn::make('user.name')->label(__('Name'))->searchable()->extraAttributes(['dir' => 'auto']),
                TextColumn::make('user.email')->label(__('Email'))->searchable()->extraAttributes(['dir' => 'ltr']),
                // The starting roles hold their English name, translated here (data-model §5).
                TextColumn::make('tenantRole.name')->label(__('Role'))
                    ->formatStateUsing(fn (string $state, $record): string => $record->tenantRole->label()),
                TextColumn::make('status')->label(__('Status'))->formatStateUsing(fn (string $state): string => $statuses[$state]),
                TextColumn::make('created_at')->label(__('Since'))->dateTime()->sortable(),
            ])
            ->filters([
                SelectFilter::make('status')->label(__('Status'))->options($statuses)->default('active'),
            ])
            ->recordActions([
                MemberActions::changeRole(),
                MemberActions::endMembership(),
                MemberActions::makeOwner(),
            ])
            ->defaultSort('id', 'desc');
    }
}
