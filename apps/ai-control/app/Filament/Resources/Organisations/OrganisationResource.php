<?php

namespace App\Filament\Resources\Organisations;

use App\Filament\Resources\Organisations\Pages\CreateOrganisation;
use App\Filament\Resources\Organisations\Pages\EditOrganisation;
use App\Filament\Resources\Organisations\Pages\ListOrganisations;
use App\Filament\Resources\Organisations\Schemas\OrganisationForm;
use App\Filament\Resources\Organisations\Tables\OrganisationsTable;
use App\Models\Tenant;
use BackedEnum;
use Filament\Resources\Resource;
use Filament\Schemas\Schema;
use Filament\Support\Icons\Heroicon;
use Filament\Tables\Table;
use Illuminate\Database\Eloquent\Builder;
use Illuminate\Support\Facades\DB;
use UnitEnum;

/**
 * Organisations (PF-M3.1 T941, FR-913, P4): a Platform screen, so only the super admin mark opens it. It lists every
 * organisation, so it is not scoped to the open one (F31), and it reads the owner and the members across organisations
 * with plain queries. PF-M5's row-level security will hide those rows, and then this loops over organisations (L2).
 * There is no delete, and the address never changes.
 */
class OrganisationResource extends Resource
{
    protected static ?int $navigationSort = 95;

    protected static bool $isScopedToTenant = false;

    protected static ?string $model = Tenant::class;

    protected static ?string $slug = 'organisations';

    protected static string|BackedEnum|null $navigationIcon = Heroicon::OutlinedBuildingOffice2;

    public static function getNavigationGroup(): string|UnitEnum|null
    {
        return __('Platform');
    }

    public static function getModelLabel(): string
    {
        return __('organisation');
    }

    public static function getPluralModelLabel(): string
    {
        return __('Organisations');
    }

    public static function getEloquentQuery(): Builder
    {
        $members = DB::table('tenant_memberships as m')->selectRaw('count(*)')
            ->whereColumn('m.tenant_id', 'tenants.id')->where('m.status', 'active');
        $owner = DB::table('tenant_memberships as m')
            ->join('tenant_roles as r', fn ($join) => $join->on('r.tenant_id', 'm.tenant_id')->on('r.id', 'm.role_id'))
            ->join('users as u', 'u.id', 'm.user_id')
            ->select('u.name')->whereColumn('m.tenant_id', 'tenants.id')
            ->where('m.status', 'active')->where('r.template', 'owner')->limit(1);

        $platformMin = DB::table('tenant_security_settings as s')->select('s.platform_min_level')->whereColumn('s.tenant_id', 'tenants.id');
        $ownMin = DB::table('tenant_security_settings as s')->select('s.own_min_level')->whereColumn('s.tenant_id', 'tenants.id');

        return parent::getEloquentQuery()->select('tenants.*')
            ->selectSub($members, 'active_members')->selectSub($owner, 'owner_name')
            ->selectSub($platformMin, 'platform_min_level')->selectSub($ownMin, 'own_min_level');
    }

    public static function form(Schema $schema): Schema
    {
        return OrganisationForm::configure($schema);
    }

    public static function table(Table $table): Table
    {
        return OrganisationsTable::configure($table);
    }

    public static function getPages(): array
    {
        return [
            'index' => ListOrganisations::route('/'),
            'create' => CreateOrganisation::route('/create'),
            'edit' => EditOrganisation::route('/{record}/edit'),
        ];
    }
}
