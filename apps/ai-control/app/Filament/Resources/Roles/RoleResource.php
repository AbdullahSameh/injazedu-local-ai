<?php

namespace App\Filament\Resources\Roles;

use App\Filament\Resources\Roles\Pages\CreateRole;
use App\Filament\Resources\Roles\Pages\EditRole;
use App\Filament\Resources\Roles\Pages\ListRoles;
use App\Filament\Resources\Roles\Schemas\RoleForm;
use App\Filament\Resources\Roles\Tables\RolesTable;
use App\Models\TenantRole;
use App\Services\RoleService;
use BackedEnum;
use Filament\Facades\Filament;
use Filament\Resources\Resource;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Table;
use Illuminate\Database\Eloquent\Builder;

/**
 * Roles (PF-M3.1 T948, FR-923…FR-929, X2): an organisation's roles and what each may do. Seen and changed with
 * `role_permissions.manage`. Everything it does goes through `RoleService`, and a role of another organisation is not
 * found (R10). There is no delete: a role is archived.
 */
class RoleResource extends Resource
{
    protected static ?int $navigationSort = 91;

    protected static ?string $model = TenantRole::class;

    protected static ?string $slug = 'roles';

    /**
     * The screen names the open organisation itself (below), because Filament's own scope would be a global scope on
     * `TenantRole`, and then every query of any code for another organisation's roles would silently return nothing.
     */
    protected static bool $isScopedToTenant = false;

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedShieldCheck;

    public static function getNavigationGroup(): string
    {
        return __('Organisation');
    }

    public static function getModelLabel(): string
    {
        return __('role');
    }

    public static function getPluralModelLabel(): string
    {
        return __('Roles');
    }

    /** Only the open organisation's roles. A role of another organisation is not found (R10, A5). */
    public static function getEloquentQuery(): Builder
    {
        $tenant = Filament::getTenant();

        return parent::getEloquentQuery()->where('tenant_id', $tenant?->getKey() ?? 0);
    }

    /** Why the signed-in person may not change this role, or null (the form is then editable). */
    public static function blocker(?TenantRole $role): ?string
    {
        $user = Filament::auth()->user();

        return $role && $user ? app(RoleService::class)->blocker(Filament::getTenant(), $user, $role) : null;
    }

    public static function form(Schema $schema): Schema
    {
        return RoleForm::configure($schema);
    }

    public static function table(Table $table): Table
    {
        return RolesTable::configure($table);
    }

    public static function getPages(): array
    {
        return [
            'index' => ListRoles::route('/'),
            'create' => CreateRole::route('/create'),
            'edit' => EditRole::route('/{record}/edit'),
        ];
    }
}
