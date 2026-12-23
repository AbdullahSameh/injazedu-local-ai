<?php

namespace App\Filament\Resources\Roles\Tables;

use App\Filament\Resources\Roles\RoleActions;
use App\Models\Capability;
use App\Models\TenantRole;
use Filament\Actions\EditAction;
use Filament\Tables\Columns\TextColumn;
use Filament\Tables\Filters\SelectFilter;
use Filament\Tables\Table;
use Illuminate\Database\Eloquent\Builder;

/**
 * FR-925: each role with its kind, its active members and its permissions. Starting roles come first. An archived role
 * is hidden until the filter asks for it, and keeps its name on the memberships it once had (FR-929).
 */
class RolesTable
{
    public static function configure(Table $table): Table
    {
        $kinds = fn (TenantRole $role): string => match (true) {
            $role->template === 'owner' => __('Owner role'),
            $role->isStarting() => __('Starting role'),
            default => __('Custom role'),
        };

        return $table
            ->modifyQueryUsing(fn (Builder $query) => $query
                ->withCount(['memberships as active_members' => fn ($members) => $members->where('status', 'active')])
                ->withCount('capabilities')
                ->orderByRaw('template is null')->orderBy('name'))
            ->columns([
                TextColumn::make('name')->label(__('Name'))->searchable()
                    ->state(fn (TenantRole $role): string => $role->label())->extraAttributes(['dir' => 'auto']),
                TextColumn::make('kind')->label(__('Kind'))->badge()->state($kinds),
                TextColumn::make('active_members')->label(__('Active members'))->numeric(),
                // The Owner holds every permission by definition and has no rows (data-model §6).
                TextColumn::make('permission_count')->label(__('Permissions'))->numeric()
                    ->state(fn (TenantRole $role): int => $role->template === 'owner' ? Capability::count() : $role->capabilities_count),
                TextColumn::make('archived_at')->label(__('Archived'))->dateTime()->placeholder('—'),
            ])
            ->filters([
                SelectFilter::make('state')->label(__('Status'))->default('active')
                    ->options(['active' => __('Active'), 'archived' => __('Archived')])
                    ->query(fn (Builder $query, array $data): Builder => match ($data['value'] ?? null) {
                        'active' => $query->whereNull('archived_at'),
                        'archived' => $query->whereNotNull('archived_at'),
                        default => $query,
                    }),
            ])
            ->recordActions([
                EditAction::make(),
                RoleActions::reset(),
                RoleActions::archive(),
            ]);
    }
}
