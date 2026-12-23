<?php

namespace App\Filament\Resources\Permissions;

use App\Filament\Resources\Permissions\Pages\ListPermissions;
use App\Filament\Resources\Permissions\Tables\PermissionsTable;
use App\Models\Capability;
use BackedEnum;
use Filament\Resources\Resource;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Table;
use Illuminate\Database\Eloquent\Builder;
use UnitEnum;

/**
 * Permissions (PF-M3.1 T942, FR-917, P7, D9): the catalogue, read-only. Each permission with its group, its label in both
 * languages and the starting roles that hold it. A migration adds a permission; no screen does, and nothing on this
 * screen can be changed.
 */
class PermissionResource extends Resource
{
    protected static ?int $navigationSort = 105;

    protected static bool $isScopedToTenant = false;

    protected static ?string $model = Capability::class;

    protected static ?string $slug = 'permissions';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedKey;

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Platform');
    }

    public static function getModelLabel(): string
    {
        return __('permission');
    }

    public static function getPluralModelLabel(): string
    {
        return __('Permissions');
    }

    /** Whether each starting role holds the permission by default, from `capability_roles`. The owner holds all. */
    public static function getEloquentQuery(): Builder
    {
        $query = parent::getEloquentQuery()->select('capabilities.*')->orderBy('sort_order');
        foreach (['admin', 'agent', 'telegram_moderator'] as $role) {
            $query->selectRaw(
                "exists(select 1 from capability_roles cr where cr.capability_key = capabilities.key and cr.role = '{$role}' and cr.default_granted) as {$role}_granted",
            );
        }

        return $query;
    }

    public static function table(Table $table): Table
    {
        return PermissionsTable::configure($table);
    }

    public static function getPages(): array
    {
        return ['index' => ListPermissions::route('/')];
    }
}
