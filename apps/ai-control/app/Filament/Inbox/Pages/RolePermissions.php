<?php

namespace App\Filament\Inbox\Pages;

use App\Models\Tenant;
use App\Models\User;
use App\Services\RolePermissionService;
use BackedEnum;
use Filament\Facades\Filament;
use Filament\Pages\Page;
use Filament\Support\Icons\Heroicon;
use Illuminate\Database\Query\JoinClause;
use Illuminate\Support\Facades\DB;

class RolePermissions extends Page
{
    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedAdjustmentsHorizontal;

    protected string $view = 'filament.inbox.pages.role-permissions';

    public static function getNavigationLabel(): string
    {
        return __('Role permissions');
    }

    public function getTitle(): string
    {
        return static::getNavigationLabel();
    }

    // Filament runs this on mount and on every Livewire hydration.
    public static function canAccess(): bool
    {
        $tenant = Filament::getTenant();
        $actor = Filament::auth()->user();

        return $tenant instanceof Tenant && $actor instanceof User
            && RolePermissionService::editableRoles($tenant, $actor) !== [];
    }

    public function setPermission(string $role, string $capability, bool $granted): void
    {
        app(RolePermissionService::class)->set(Filament::getTenant(), Filament::auth()->user(), $role, $capability, $granted);
    }

    public function resetToDefaults(string $role): void
    {
        app(RolePermissionService::class)->resetToDefaults(Filament::getTenant(), Filament::auth()->user(), $role);
    }

    protected function getViewData(): array
    {
        $tenant = Filament::getTenant();
        $capabilities = DB::table('capabilities as c')
            ->leftJoin('capability_roles as r', 'r.capability_key', 'c.key')
            ->leftJoin('tenant_role_permissions as p', fn (JoinClause $join) => $join
                ->on('p.capability_key', 'r.capability_key')->on('p.role', 'r.role')
                ->where('p.tenant_id', $tenant->id))
            ->orderBy('c.sort_order')->orderBy('c.key')
            ->get(['c.key', 'c.label', 'r.role', 'r.default_granted', 'p.granted'])
            ->groupBy('key');

        return [
            'capabilities' => $capabilities,
            'editable' => RolePermissionService::editableRoles($tenant, Filament::auth()->user()),
            'roles' => ['admin' => __('Admin'), 'agent' => __('Agent')],
        ];
    }
}
