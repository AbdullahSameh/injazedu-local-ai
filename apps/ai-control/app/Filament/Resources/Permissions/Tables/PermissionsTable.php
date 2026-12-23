<?php

namespace App\Filament\Resources\Permissions\Tables;

use App\Models\Capability;
use Filament\Tables\Columns\IconColumn;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Table;

/** FR-917 and D9: one row per permission, no action and no bulk action, and no way to change a row. */
class PermissionsTable
{
    public static function configure(Table $table): Table
    {
        return $table
            ->columns([
                TextColumn::make('group_label')->label(__('Group'))
                    ->formatStateUsing(fn (string $state): string => __($state)),
                TextColumn::make('key')->label(__('Permission'))->fontFamily('mono')->searchable(),
                TextColumn::make('label_en')->label(__('Label (English)'))
                    ->state(fn (Capability $record): string => __($record->label, [], 'en'))
                    ->extraAttributes(['dir' => 'ltr']),
                TextColumn::make('label_ar')->label(__('Label (Arabic)'))
                    ->state(fn (Capability $record): string => __($record->label, [], 'ar'))
                    ->extraAttributes(['dir' => 'rtl']),
                TextColumn::make('feature_key')->label(__('Feature'))->placeholder('—'),
                IconColumn::make('is_governance')->label(__('Owner or super admin only to grant'))->boolean(),
                IconColumn::make('owner_granted')->label(__('Owner'))->boolean()->state(true),
                IconColumn::make('admin_granted')->label(__('Admin'))->boolean(),
                IconColumn::make('agent_granted')->label(__('Agent'))->boolean(),
                IconColumn::make('telegram_moderator_granted')->label(__('Telegram moderator'))->boolean(),
            ])
            ->paginated(false)
            ->defaultSort('sort_order');
    }
}
