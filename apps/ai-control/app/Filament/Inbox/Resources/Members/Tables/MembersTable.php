<?php

namespace App\Filament\Inbox\Resources\Members\Tables;

use App\Filament\Inbox\Resources\Members\MemberActions;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Filters\SelectFilter;
use Filament\Tables\Table;

class MembersTable
{
    public static function configure(Table $table): Table
    {
        $statuses = ['active' => __('Active'), 'ended' => __('Ended')];

        return $table
            ->columns([
                TextColumn::make('user.name')->label(__('Name'))->searchable()->extraAttributes(['dir' => 'auto']),
                TextColumn::make('user.email')->label(__('Email'))->searchable()->extraAttributes(['dir' => 'ltr']),
                TextColumn::make('role')->label(__('Role'))->formatStateUsing(fn (string $state): string => match ($state) {
                    'owner' => __('Owner'),
                    'admin' => __('Admin'),
                    'agent' => __('Agent'),
                }),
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
